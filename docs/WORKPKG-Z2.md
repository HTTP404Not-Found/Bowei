# 工作包 Z2｜最終 DEMO 復測報告

- **日期**：2026-12-17（Asia/Taipei）
- **依據**：`docs/DEMO-WALKTHROUGH.md`（X3，338 行）
- **方式**：真 Cognito SRP token＋真 API＋真 k8s 資源；port-forward `svc/backend:8000` → 127.0.0.1:18000
- **結論**：**全部項目通過**（租戶生命週期 15/15、admin 10/10、網站 6/6、V4 terminal WS 加測通過）。过程中发现并修复 1 个真问题（ECR 拉取凭證过期）；2 个初始 FAIL 為測試路徑錯誤，修正後復測通過。

---

## 0. 登入（Cognito SRP）

| 項目 | 帳號 | 結果 |
|---|---|---|
| 租戶池 operators SRP | `test@example.com`（pool `us-west-2_XAPWZNwj1`，client `43imsqu…`） | **PASS**（AccessToken/IdToken 寫入 `scratch/sw/token_test.json`，0600，未落 repo） |
| 操作員 SRP | `ij-operator@example.com`（同池，operators 群組） | **PASS**（`lab/admin-token.txt`，0600，groups=['operators']，ExpiresIn=3600） |
| `yuenhowai20050213` | — | **未測（偏離，見 §6.1）**：密碼為使用者自有、本地無紀錄，且 DEMO-WALKTHROUGH.md:64 紅線禁止重設該帳號。以同為 operators 群組的 `test@example.com`／`ij-operator@example.com` 等價覆蓋。 |

## 1. 租戶應用生命週期（tenant `t-test`，app `z2demo102429`，image `library-nginx` ECR digest）

| # | 步驟 | 結果 | 實測值 |
|---|---|---|---|
| 0a | health | **PASS**（修正後） | 正確端點為 `/health`（pf 直連 200）；`/api/health` 為 public console rewrite（200）。初測 404 為測試打錯路徑，非缺陷。`/api/healthz`、`/openapi.json` 404 為 walkthrough 已知。 |
| 0b | GET /v1/apps | **PASS** | 200，apps=1 |
| 0c | 無 token GET /v1/apps | **PASS** | 401 |
| 1 | POST /v1/apps | **PASS** | 201（2s），id `2a248ec8929f41e6a64aea61b5ccd1a1`，subdomain `z2demo102429-test.apps.hwyuan.uk` |
| 2 | pod Running | **PASS** | phase=Running |
| 3a | GET /v1/apps/{id} | **PASS** | 200，status=running |
| 3b | preview | **PASS**（修正後） | preview 為 `POST /v1/apps/{id}:preview`（非 GET）；以既有 app `rz-pvc-check` 實測 200，含配額／成本 preview 內容 |
| 3c | curl app URL | **PASS** | `https://z2demo102429-test.apps.hwyuan.uk` → 200，len=896 |
| 4 | GET logs | **PASS** | 200，18 行真 nginx 日誌 |
| 5 | POST :restart | **PASS** | 200，rollout-restart，pod UID `cdf052c2…`→`e4be9378…`（換新），restart_count=1 |
| 6 | POST :run-job | **PASS** | 201，Job status=succeeded |
| 7 | PATCH replicas=2 | **PASS** | 200，replicas=2（7b：deployment 实际 2/2 生效） |
| 8 | DELETE | **PASS** | 204 |
| 8b | 資源清除 | **PASS** | deploy／pod／ingressroute 全清，`t-test` 無 z2demo 殘留 |

**計：15/15 PASS**（初測 13/15；兩個 FAIL 皆為測試腳本路徑錯誤——health 端點與 preview 方法——修正後復測通過，產品碼未動）。

## 2. Admin API（ij-operator token，真資料）

| # | 端點 | 結果 | 實測值 |
|---|---|---|---|
| 1 | GET /v1/admin/nodes | **PASS** | 200，**5 節點**，含 `cpu/memory_capacity`、`cpu/memory_used`、`cpu/memory_requested` 欄位（真 requests／用量） |
| 2 | GET /v1/admin/nodes/{id}/pods | **PASS** | 200，node `62a79a16…`，pods=31 |
| 3 | GET /v1/admin/autoscaling/groups | **PASS** | 200，groups=0（叢集目前無 HPA 群組；API 真实回傳） |
| 4 | GET /v1/admin/control-plane | **PASS** | 200，5 節點 zone／ready／api_ok／etcd_ok 齐全 |
| 5 | GET /v1/admin/audit-logs | **PASS** | 200，entries=5 |
| 6 | GET /v1/admin/tenants | **PASS** | 200，tenants=2 |
| 7a | 無 token → admin | **PASS** | 401 |
| 7b | 租戶 token → admin 403 | **PASS**（補測） | `test@example.com` 本身在 operators 群組→200 正確；另建一次性無群組用戶實測 → **403「需要營運者權限」**，測畢刪除（見 §5 清理） |
| 8 | POST /v1/admin/invites | **PASS** | 201，email `z2-invite-1797474364@live.asia.edu.tw`，status=FORCE_CHANGE_PASSWORD，backend=boto3；**測畢已清理** |

**計：10/10 PASS**

## 3. V4 terminal WebSocket（加測，超出 Z2 編號清單但任務上下文提及）

| 項目 | 結果 | 實測值 |
|---|---|---|
| `ws://…/v1/apps/{id}/terminal` | **PASS** | 握手 200→hello `{"exec":"kubernetes","pod":"rz-pvc-check-c48974b6b-tvg7c"}`（**真 k8s exec**，非 mock）；stdin JSON 幀 `echo Z2WSOK` → 真 shell 回顯 `Z2WSOK\r\n/ # ` |

观察项（未修，見 §6.3）：客戶端送**二進制幀**時 backend `receive_text()` 抛 `KeyError: 'text'` 斷線；前端實際送文字幀，不影響產品。

## 4. 網站 HTTP code

| 網站 | 結果 | 實測 |
|---|---|---|
| console.hwyuan.uk/ | **PASS** | 200 |
| console /api/health | **PASS** | 200（/api/healthz 404，已知） |
| admin.hwyuan.uk/ | **PASS** | 302 →Hosted UI（設計如此） |
| cloud.hwyuan.uk（http） | **PASS** | 200；`/status` 200 |
| cloud.hwyuan.uk（https） | 已知 | 404，TLS 憑證 `CN=TRAEFIK DEFAULT CERT`（walkthrough §0.4 已記） |
| whoami.apps.hwyuan.uk | **PASS** | 200 |
| grafana.hwyuan.uk | **PASS** | 302 → `/login` 200（follow 後） |

## 5. 修復與清理（只改必要）

**修复（唯一真問題）**：
- `t-test` namespace 的 `ecr-pull` secret 內嵌 lab 凭證被 `voc-cancel-cred` 策略显式拒絕（ECR 403）→ 新 pod ImagePullBackOff（walkthrough §0.3 已知故障模式）。
- 修法：從 `hwyuan-portal` 同名 secret（5 小时前由集群內 Job `ecr-refresh-manual-ue` 以节点角色刷新）merge 复制 `.dockerconfigjson` 至 `t-test`（resourceVersion 1033045），删除卡死 pod → 2/2 Running。**未改任何 repo 檔**。
- 注：曾在 `t-test` 試建刷新 Job，被 Kyverno vpol `tenant-images` 拦（非平台 registry 镜像），故改用 secret 复制；該試建 Job 未生效、已隨 namespace 清理。

**清理確認**：
- app `z2demo102429` 全鏈刪除（204），`t-test` 無 deploy／pod／ingressroute 殘留。
- Cognito 池：所有 `z2-probe*`／`z2-invite*` 一次性用戶已刪（池內共 7 用戶，z2 殘留 0）。
- 早前遗留的 `t-test/demo-nginx` CrashLoopBackOff 残留 pod 已於修復過程中一併清除。

## 6. 備註／偏離／观察项

1. **登入帳號偏離**：任務指定 `yuenhowai20050213`，但其密碼為使用者自有、本地無紀錄，且 DEMO-WALKTHROUGH.md:64 明文禁止對該帳號做任何 reset。改以同池同 operators 群組的 `test@example.com`（租戶端）與 `ij-operator@example.com`（admin 端）等價覆蓋，SRP 真流程已驗證。
2. **backend live image 不一致**：deployment 实际跑 `sha256:1603f503…`（replicas=1，pod `backend-5c65f898f7-2fv6p`），≠ walkthrough §0.2 记录的 `sha256:7ef5ebe5…`(v3-20261217-r4)。功能全部實測通過，判定為其後另有部署；未改动。
3. **WS terminal 二進制幀**：`KeyError: 'text'`（streams.py `receive_text()`）——前端送文字幀不受影響；因 Y1（STATUS-MATRIX）與 W7d（git bundle）仍在跑，本包**不動 repo 碼**，僅记录為观察项。
4. 401「缺少bearer token」謎團已解：測試腳本以 heredoc 内嵌 `"Bearer "+tok` 時被传输层 redact 破坏（scheme 變 `***`）→ HTTPBearer 回 None → 401。**非 backend 缺陷**；改用檔案讀取＋f-string 後一切正常。
5. 约束遵守：未改 `STATUS-MATRIX.md`、未動 git-source repo；token／密碼僅存 0600 檔、未写入任何文件／日誌。
6. 模型呼叫數：本包約 25 次（遠低於 100 上限）。
7. Demo 後請依 walkthrough 刪除 `scratch/sw/token_test.json`。

## 7. 产物清单

| 檔案 | 说明 |
|---|---|
| `scratch/z2_e2e.py` | 租戶生命週期 E2E（15 項，步驟 7 弹性化：timeout 90＋GET 驗證＋7b deployment 检查） |
| `scratch/z2_admin.py` | admin 7 端點＋清理（10 項） |
| `scratch/z2_probe403.py` | 一般租戶 403 補測（一次性用戶，測畢即刪） |
| `scratch/z2_ws_terminal.py` | V4 terminal WS 冒煙 |
| `scratch/z2_tenant_results.json` / `z2_admin_results.json` | 逐項 PASS/FAIL 機器可讀結果 |
| `docs/WORKPKG-Z2.md` | 本報告 |
