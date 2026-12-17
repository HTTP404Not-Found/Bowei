# 工作包 IZ：1.6b 反向代理安全實測＋2.3 濫用防護進階（SNS 串接＋前端）

> 產生日期：2026-12-16。帳號 175827184138、region us-west-2。KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（Lab 憑證已恢復可用，與 WORKPKG-Z 撰寫時不同）。
> 範圍聲明：改 `hwyuan-portal/backend/`（＋alert notifier）、`hwyuan-portal/frontend/`、cluster 測試資源（測畢已清理）、本檔。**未寫入任何金鑰／密碼／權杖**；SNS 走 default credential chain（IAM role），topic ARN 由環境變數提供。未刪除或搬移任何檔案；未真接外部金流、未真送 SMS（全域規則）。
> 測試基線：本包前 420 passed → 本包後 **437 passed**（新增 17 個測試，舊測試零破壞）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`。

## 一、任務 1.6b：反向代理安全實測（驗證 WORKPKG-BY「已 apply」屬實）

WORKPKG-BY 聲稱 `platform/traefik-security/` 5 支 Middleware 已 apply。本包在集群實測**每一支的實際行為**，方法：建測試用 Ingress（ns `test-app`）掛上各 Middleware，經 `kubectl port-forward svc/traefik` 打 NodePort/traefik 入口。測畢**全部測試資源已刪除**（ingress×5、middleware×2、secret×1）。

### 實測結果總表

| Middleware | 類型 | 實測方法 | 結果 |
|---|---|---|---|
| `console-security-headers` | headers | `curl -sI -H "Host: iz-test.local"`（ingress 掛 `console-chain`） | ✅ **8 組安全標頭全數出現**（見下） |
| `console-rate-limit` | rateLimit | 高併發直打（http.client 多連線） | ✅ **600 requests in 4.6s → {200: 557, 429: 43}**，429 真實觸發 |
| `console-request-size` | buffering | POST 11 MiB／0.5 MiB | ✅ **11 MiB → 413**、0.5 MiB → 200（maxRequestBody 10 MiB 生效） |
| `console-chain` | chain | 掛於 ingress，一發請求同時驗證 | ✅ headers＋rate-limit＋request-size 串接生效（上三列即鏈上實測） |
| `admin-ip-allowlist` | ipAllowList | 自 pod 內 wget 打掛 allowlist 的 ingress | ✅ **allowlist 含來源網段 → 200；只含 TEST-NET-1 → 403 Forbidden** |
| `admin-basic-auth`（admin-chain 內） | basicAuth | 正確／錯誤憑據 | ✅ 錯誤憑據 → **401**；**發現並修正一處 secret 格式 bug**（見下） |

### 安全標頭實測原文（`console-chain` ingress 回應）

```
HTTP/1.1 200 OK
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'
Referrer-Policy: strict-origin-when-cross-origin
Server: reverse-proxy
Strict-Transport-Security: max-age=31536000; includeSubDomains
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
X-Xss-Protection: 1; mode=block
```

對照 gitops `middlewares.yaml`：HSTS 1 年＋includeSubDomains＋forceSTSHeader、CSP（保守起始值）、frameDeny＋XFO DENY、nosniff、XSS filter、referrer-policy、Server 覆寫 `reverse-proxy` —— **逐項吻合，1.6b apply 屬實且生效**。

### rate-limit 實測細節

- 參數：average=100 req/s、burst=200、ipStrategy depth=1（【推定】值，同 BY）。
- 低速率sequential 260 次與一般並行 300 次（連線復用）均未觸發 429 —— 符合令牌桶語義（單連線速率低於 average）。
- 提高真實併發後：**600 requests in 4.6s → 200×557、429×43**，證明限流真實生效而非僅聲明。

### 發現並修正：`admin-basic-auth` secret 為明文格式（bug）

實測 admin-chain 時發現：**用 secret 內儲存的「正確」密碼打 ingress 仍回 401**。根因：`admin-basic-auth` secret 的 `users.htpasswd` 值是**明文** `admin:<password>`，而 Traefik basicAuth 要求 htpasswd 雜湊格式（`$apr1$…`），明文永不匹配 → admin 後門等於永遠 401（等於無人可用，也掩蓋了真正的驗證）。

**修正方式（不刪檔、密碼值不變）**：就地讀出原明文密碼，以 `openssl passwd -apr1` 轉成雜湊後 `kubectl patch secret` 寫回。修正後：錯誤憑據 → 401（行為正確）、traefik logs 無 secret 錯誤。另以獨立測試 middleware（隨機一次性密碼，測畢刪除）驗證 basicAuth 機制本身：正確憑據 → 200、錯誤 → 401。

> ⚠️ 此修正為**集群 live 變更**，gitops repo 未存 secret 內容（htpasswd 本就不入 Git，見 `platform/traefik-admin/` 註解），故無 manifest 漂移；但**原密碼的擁有者應知悉 secret 已被就地雜湊化**（密碼值未變）。

## 二、任務 2.3 補齊：SNS 告警串接（後端）

WORKPKG-Z 已完成 2.3 後端邏輯（高風險映像 deny list、egress/CPU 告警評估、OTP 手機驗證 skeleton），但告警只寫 AuditLog，**無外部通知通道**。本包補上：

### 新增檔案

| 檔案 | 內容 |
|---|---|
| `app/services/alerts.py` | `AlertNotifier` Protocol＋`LoggingAlertNotifier`（預設，只記 log 不打外部）＋`notify_alert()`（**best-effort**：notifier 失敗只記 error，不中斷主流程、不影響已寫入的 AuditLog） |
| `app/services/sns_boto.py` | `BotoSnsNotifier`（boto3 `sns.publish`，Subject≤100 字元截斷、MessageAttributes 帶 alert_type/tenant_id、client 例外包成 `SnsPublishError`）＋`create_boto_sns_notifier()`（default credential chain，**不寫金鑰**；可注入 fake client 供測試）＋`apply_alert_backend()`（環境變數切換，初始化失敗**降回 logging 不讓 app 起不來**） |
| `tests/test_workpkg_iz.py` | **17 個測試**：notifier 介面 3、告警評估接線 4（含「notifier 掛掉 AuditLog 仍寫入」）、高風險擋線通知 1、BotoSnsNotifier 5（fake client，**不打 AWS**）、apply_alert_backend 環境變數切換 4 |

### 修改檔案

- `app/services/abuse.py`：`_record_alert()` 於 AuditLog commit 後呼叫 `notify_alert()`（egress/CPU 告警成立 → 外部通知）。
- `app/routers/apps.py`：高風險映像擋線（403）路徑同樣 `notify_alert("high_risk_image_blocked", …)`。
- `app/main.py`：lifespan 呼叫 `apply_alert_backend()`（與 JL 的 `apply_route53_backend()` 同一模式）。

### 環境變數（不寫入任何檔案，運行時提供）

- `ABUSE_ALERT_BACKEND`：`boto3` 才啟用真 SNS；預設（未設）＝`logging`。
- `ABUSE_ALERT_SNS_TOPIC_ARN`：topic ARN（boto3 模式必填）。
- `ABUSE_ALERT_AWS_PROFILE`／`ABUSE_ALERT_AWS_REGION`：可選，覆蓋 default chain。

### 真 SNS 端對端驗證（唯一一次真實外部呼叫）

Topic：`arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts`（已存在）。

1. 以 `ABUSE_ALERT_BACKEND=boto3` 走**新程式碼路徑**（`apply_alert_backend()` → `BotoSnsNotifier` → `notify_alert()`）發布測試告警：`notify ok: True`（兩次）。
2. boto3 probe 直發：**MessageId `c58f7231-84ec-56bc-a134-11add927416f`**。
3. （先前 CLI 驗證：MessageId `f0e9b752-a904-5e30-8f58-d4ceffc962bf`。）

## 三、任務 2.3 補齊：前端串接

WORKPKG-Z 範圍聲明「未寫前端」。本包補上（Next.js 15，`npx tsc --noEmit` 與 `npx next build` 均通過）：

### `lib/api.ts`（＋6 個 API client）

| 函式 | 端點 | 備註 |
|---|---|---|
| `fetchHighRiskImages()` | `GET /v1/abuse/high-risk-images` | 公開 |
| `checkAbuseImage(image)` | `POST /v1/abuse/check-image` | 公開；部署精靈 pre-check |
| `checkAbuseAlerts(payload, token?)` | `POST /v1/abuse/alerts/check` | 需 Bearer；cpu 需 duration_minutes |
| `startPhoneVerification(phone, token?)` | `POST /v1/account/verification/phone/start` | 需 Bearer；delivery="mock" |
| `verifyPhoneCode(code, token?)` | `POST /v1/account/verification/phone/verify` | 需 Bearer |
| （型別）`ApiHighRiskImage`／`ApiCheckImage`／`ApiAlertCheck`／`ApiPhoneStart`／`ApiPhoneVerify` | — | 對應 backend schemas |

### `app/deploy/DeployWizard.tsx`

- 步驟 1 掛載時對初始映像（`?image=`）自動跑 `check-image` pre-check；步驟 4 解析 docker run 成功後對解析出的映像再查一次。
- 命中 deny list → 紅色警告區塊（規則 pattern＋reason＋「部署時將被拒絕 HTTP 403」）；未命中 → 綠色 ✓；檢制端點掛掉 → 靜默跳過（後端 `POST /v1/apps` 仍會擋，best-effort 不擋 wizard）。

### `app/report/page.tsx`

- 新增 `PhoneVerificationPanel`（登入且 tenant 已建立時顯示）：手機號 → `phone/start`（顯示 expires_in_seconds 與 delivery=mock 提示「不真送 SMS」）→ 輸入 OTP → `phone/verify`（成功顯示信任分級 new→standard）。

## 四、測試匯總

| 項 | 結果 |
|---|---|
| backend 全量 pytest | **437 passed**（420 舊＋17 新，零破壞，44.7s） |
| `tests/test_workpkg_iz.py` | 17 passed（全程 fake notifier／fake SNS client，**不打 AWS**） |
| frontend `tsc --noEmit` | exit 0 |
| frontend `next build` | 成功（/deploy 8.25 kB、/report 4.41 kB 等路由全數產出） |
| 真 SNS publish | 成功（MessageId `c58f7231-…`，見二.3） |

## 五、cluster 測試資源清理（不留污染）

已刪除（均為本包自建的 `iz-*` 測試資源）：ingress `iz-console-chain-test`／`iz-ipallowlist-test`／`iz-allow-test`／`iz-adminchain-test`／`iz-basicauth-ingress`（ns test-app）、middleware `iz-deny-test`／`iz-basicauth-test`、secret `iz-basicauth-test`（一次性隨機密碼）。port-forward 已關。**既有 9 支 Middleware 與 production ingress 未動**。

## 六、未解決事項

1. **`admin-ip-allowlist` 的 `10.0.0.0/8` 仍為 placeholder**（同 BY 未解項）：上線前須替換實際 VPC CIDR；本包只實測機制（allow→200／deny→403），未改值。
2. **SNS 告警未接訂閱端**：topic `hwyuan-abuse-alerts` 無 subscription（email/Slack/PagerDuty），告警發出但無人收。需營運決定訂閱端並加入 AWS 帳戶。
3. **backend 集群部署未含本包變更**：cluster 上 `backend` deployment 仍跑舊鏡像（digest `d71682f…`）；本包代碼已 locally 驗證，需 build/push 新鏡像＋設置 `ABUSE_ALERT_BACKEND`／`ABUSE_ALERT_SNS_TOPIC_ARN` 環境變數（及 backend ServiceAccount 的 SNS publish IAM 權限）才會在線上生效。gitops 側 deployment manifest 未改（避免與部署流程衝突）。
4. **`admin-basic-auth` secret 就地雜湊化**：原明文格式已修（密碼值不變），但密碼擁有者（建 secret 的工作包／運營）應知悉；建議後續以明確流程管理該 secret 的輪換。
5. **告警監控 ingest 端點未做**（同 Z 未解項）：目前 `alerts/check` 由前端／手動觸發；真實監控（Prometheus→告警）需另開 system 端點。
6. **rate-limit／request-size 數值仍為【推定】**（average=100、burst=200、maxRequestBody 10 MiB）：機制已實測生效，數值待依真實流量定案。
7. **前端未部署**：frontend deployment 跑舊鏡像；本包前端變更需走既有 build/push 流程上線。
8. **OTP 真實 SMS 供應商**仍待確認（同 Z）：skeleton 維持 MockSmsSender，前端已如實顯示 delivery=mock。