# 3.1a 外部暴露掃描報告（EXPOSURE-SCAN）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

## 2026-12-16 15:35 第二輪重跑（WORKPKG-EE，新 IP）— 詳見 `docs/WORKPKG-EE.md`

節點再次重建（AGE 11h），public IP 全數再變；`exposure-scan.sh` 的 IP 常量已同步更新為：control `16.147.49.51`、worker-1 `54.184.57.55`、worker-2 `34.212.27.127`、worker-3 `44.243.159.68`（上一輪 AX 的 `44.251.163.29` 等作廢）。掃描源出口 IP 仍為 `140.245.120.154`（在 SG 6443/9345 /32 允許清單內）。結果：

```
安全關鍵埠檢查：20 項計入判定，FAIL=0，WARN=0，INFO=8
結果：PASS（以本次掃描觀點）
```

與 AX 輪對照：22/8443 全節點 FILTERED_OR_TIMEOUT（OK）；worker 6443/9345 CLOSED_REFUSED（OK）；control 6443/9345 仅因掃描源在 SG 清單內而 OPEN（INFO，設計允許）；80/443/30080/30081/30090 全節點 OPEN。差異一處：**control 節點 80/443 本輪 OPEN**（AX 輪為 CLOSED_REFUSED，因當時 traefik 被逐出；本輪 traefik 已恢復至全節點含 control）。SG `sg-0a0ded879f15b2787` 實查規則未變。限制同下：6443/9345「真正外部不可達」仍需清單外 IP 複掃。完整輸出存 `hwyuan-operators/tests/logs/exposure-rerun-20261216-152727.txt`。

（以下為 2026-12-16 AX 輪報告，保留作為歷史記錄）

## 2026-12-16 重跑更新（集群恢復後）— 詳見 `docs/WORKPKG-AX.md`

節點重建後 public IP 已變（control `44.251.163.29`、worker-1 `34.222.228.228`、worker-2 `44.248.204.186`、worker-3 `44.247.15.1`；`exposure-scan.sh` 已同步更新）。以新 IP 重跑，結果：

```
安全關鍵埠檢查：20 項計入判定，FAIL=0，WARN=0，INFO=8
結果：PASS（以本次掃描觀點）
```

與上輪對照：上輪 8 個 WARN（30080/30090/80/443 CLOSED_REFUSED，因 pod 被 DiskPressure 逐出）**全部消除**——traefik 與 demo/portal pod 恢復後 80/443/30080/30081/30090 全節點 OPEN。安全關鍵埠（22/8443 FILTERED、worker 6443/9345 REFUSED、控制節點 6443/9345 僅因掃描源在 SG /32 清單內 OPEN）與上輪一致。SG 規則實查無變化。限制同下：6443/9345「真正外部不可達」仍需清單外 IP 複掃。

（以下為首輪報告，保留作為歷史記錄；其中節點 IP 已作廢）

- 執行日期：2026-12-16（CST）
- 執行腳本：`hwyuan-operators/tests/exposure-scan.sh`（本機執行，非外部滲透測試；符合 3.2 禁止事項之邊界：僅 TCP 埠連通性檢查）
- 掃描源出口 IP：`140.245.120.154`（此 IP 在 SG 6443/9345 允許清單內，見下方限制說明）
- 工具：`nc -z -w`（耗時區分 FILTERED_OR_TIMEOUT 與 CLOSED_REFUSED）＋ `aws ec2 describe-security-groups` 實查 SG 規則

## 掃描結果（實測原始輸出）

```
掃描機出口 IP：140.245.120.154；在 SG 6443/9345 允許清單內：yes

IP               節點               埠    實際                 耗時(s) 期望     判定
--------------------------------------------------------------------------------------------------------------
44.247.27.229    hwyuan-control       22     FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
44.247.27.229    hwyuan-control       6443   OPEN                   0.19     SG_ONLY    INFO(掃描源在SG清單)
44.247.27.229    hwyuan-control       9345   OPEN                   0.20     SG_ONLY    INFO(掃描源在SG清單)
44.247.27.229    hwyuan-control       8443   FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
44.247.27.229    hwyuan-control       80     CLOSED_REFUSED         0.19     INFO       INFO
44.247.27.229    hwyuan-control       443    CLOSED_REFUSED         0.19     INFO       INFO
44.247.27.229    hwyuan-control       30080  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
44.247.27.229    hwyuan-control       30081  OPEN                   0.19     OPEN       OK
44.247.27.229    hwyuan-control       30090  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
184.35.35.55     hwyuan-worker-1      22     FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
184.35.35.55     hwyuan-worker-1      6443   CLOSED_REFUSED         0.18     SG_ONLY    OK
184.35.35.55     hwyuan-worker-1      9345   CLOSED_REFUSED         0.18     SG_ONLY    OK
184.35.35.55     hwyuan-worker-1      8443   FILTERED_OR_TIMEOUT    4.02     NOT_OPEN   OK
184.35.35.55     hwyuan-worker-1      80     CLOSED_REFUSED         0.23     INFO       INFO
184.35.35.55     hwyuan-worker-1      443    CLOSED_REFUSED         0.19     INFO       INFO
184.35.35.55     hwyuan-worker-1      30080  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
184.35.35.55     hwyuan-worker-1      30081  OPEN                   0.22     OPEN       OK
184.35.35.55     hwyuan-worker-1      30090  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
44.243.34.0      hwyuan-worker-2      22     FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
44.243.34.0      hwyuan-worker-2      6443   CLOSED_REFUSED         0.20     SG_ONLY    OK
44.243.34.0      hwyuan-worker-2      9345   CLOSED_REFUSED         0.18     SG_ONLY    OK
44.243.34.0      hwyuan-worker-2      8443   FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
44.243.34.0      hwyuan-worker-2      80     CLOSED_REFUSED         0.19     INFO       INFO
44.243.34.0      hwyuan-worker-2      443    CLOSED_REFUSED         0.18     INFO       INFO
44.243.34.0      hwyuan-worker-2      30080  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
44.243.34.0      hwyuan-worker-2      30081  OPEN                   0.18     OPEN       OK
44.243.34.0      hwyuan-worker-2      30090  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
34.221.146.47    hwyuan-worker-3      22     FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
34.221.146.47    hwyuan-worker-3      6443   CLOSED_REFUSED         0.19     SG_ONLY    OK
34.221.146.47    hwyuan-worker-3      9345   CLOSED_REFUSED         0.18     SG_ONLY    OK
34.221.146.47    hwyuan-worker-3      8443   FILTERED_OR_TIMEOUT    4.01     NOT_OPEN   OK
34.221.146.47    hwyuan-worker-3      80     CLOSED_REFUSED         0.18     INFO       INFO
34.221.146.47    hwyuan-worker-3      443    CLOSED_REFUSED         0.18     INFO       INFO
34.221.146.47    hwyuan-worker-3      30080  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
34.221.146.47    hwyuan-worker-3      30081  OPEN                   0.18     OPEN       OK
34.221.146.47    hwyuan-worker-3      30090  CLOSED_REFUSED         0.19     OPEN       WARN(服務不可達)
--------------------------------------------------------------------------------------------------------------
安全關鍵埠檢查（22/8443 必不可達；6443/9345 掃描源不在 SG 清單時必不可達）：20 項計入判定，FAIL=0，WARN=8，INFO=8
結果：PASS（以本次掃描觀點；DoD 之 console/admin/NLB/S3 項目因 1.5、1.6、1.65 未做而不適用；
      6443/9345 之「真正外部不可達」需由清單外 IP 重新掃描確認）
```

## SG 實查依據（`sg-0a0ded879f15b2787`）

| 來源 | 埠 | 說明 |
|---|---|---|
| `0.0.0.0/0` | tcp 80, 443, 30080, 30081, 30090 | 對全網開放（租戶入口） |
| `140.245.120.154/32` | tcp 6443, 9345 | 僅允許掃描機（本機）IP |
| （未開放） | 22, 8443 | 實測 FILTERED_OR_TIMEOUT，符合預期 |

## 判定摘要

1. **22（SSH）**：4 節點全部 FILTERED_OR_TIMEOUT → 外部不可達，符合 DoD。
2. **8443**：4 節點全部 FILTERED_OR_TIMEOUT → 不可達，符合 DoD。
3. **6443/9345**：worker 三節點 CLOSED_REFUSED（SG 拒绝）；控制節點 OPEN 僅因掃描源 IP 在 SG /32 允許清單內（設計允許的維運通道）。**真正「外部不可達」需從清單外 IP（如手機熱點、外部雲端）重掃確認**——本機掃描無法完全證明此點。
4. **80/443**：SG 對全網開放，但本次實測全部 CLOSED_REFUSED。原因：掃描當日 rke2-traefik pod 因 DiskPressure 被逐出（早前首跑時曾 OPEN 並回 404，屬 Traefik 無路由的正常回應）。**這是可用性問題，不是安全暴露問題**。
5. **30081（whoami）**：OPEN（4 節點）→ 符合 NodePort 預期。
6. **30080（nginx demo）/30090（portal frontend）**：本次 CLOSED_REFUSED（WARN）。原因同上：對應 pod 被 DiskPressure 逐出，kube-proxy 無 endpoint 時 NodePort 拒绝連線。**非 SG 問題**；pod 恢復後重跑即可復現 OPEN。

## 與 3.1a DoD 的差距

| DoD 項目 | 狀態 |
|---|---|
| 僅 80/443 對公網開放 | 部分達成（SG 確如此；但 traefik 目前不可用） |
| console/admin 僅 443 | 不適用（任務 1.5/1.65 未做，無 console/admin 服務） |
| 6443/9345 外部連不到 | 掃描源在 SG 清單內，無法由本機完全證明；worker 已證 refused，控制節點需清單外 IP 複測 |
| NLB/ALB 暴露面掃描 | 不適用（Lab 無 NLB/ALB，任務 1.5 未做） |
| S3 網址拒絕外部存取 | 不適用（任務 1.6 未做） |
| SNS 告警接通掃描結果 | 未做（無 SNS topic） |

## 重跑方式

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/tests
./exposure-scan.sh
```

註：本報告為一次性快照；集群狀態（pod 逐出與否）會改變 80/443/30080/30090 的實際結果，重跑時以最新輸出為準。

## 更新（2026-12-16 晚，WORKPKG-MY 對照回填：BH／EG／EO／ID／BR／HP／JK）

> 上方「與 3.1a DoD 的差距」表為 EE 輪（15:35）快照；其後多項已變化（只增不刪）。

1. **console／admin 已存在（表中「不適用」已过時）**：1.5／BN 完成公網 NLB＋`*.apps` 萬用 DNS（whoami.apps HTTPS 200）；1.6／BH 建 console ALB＋WAF＋ACM（targets healthy、HTTP/2 200）；1.6a／EG 將 admin ALB rule 改 `authenticate-cognito`＋forward——**`https://admin.hwyuan.uk` 未登入實測 302 導向 Cognito 登入頁**（DoD「admin 主機未登入時一律被導到登入頁」已有證據；JG-07 複驗 302→Cognito OIDC 通過）；EO 修 node SG 放行 ALB SG 30091 → admin TG 2/4 healthy。
2. **SNS 告警（表中「未做（無 SNS topic）」已过時）**：`hwyuan-platform-alerts`／`hwyuan-abuse-alerts` 兩 topic 已存在，且各有**已確認 SQS 訂閱**＋queue policy（ID 實測端到端投递 ×3 收到完整 payload）。但「**掃描結果→SNS 告警**」串接仍未做（掃描腳本無 SNS 通知步驟）。
3. **排程 workflow**：BR `exposure-scan.yml`（週排程 cron）＋試跑通過（managed runner 出口 IP 不在 SG 允許清單＝可補齊原複掃限制）；HP 另補 `security-admission-test.yml` 並驗證既有兩支——全部位於 `hwyuan-operators/.github/workflows/`，**repo 未 push、GitHub 端未生效** → DoD「每日從 AWS 外部掃描（排程）」仍未結案。
4. **清單外 IP 複掃**：仍待做（本機掃描源出口 IP `140.245.120.154` 在 SG 6443/9345 允許清單內；EE 第二輪 20 項判定 FAIL=0／WARN=0 已記入本檔上方）。
5. **S3 直接存取檢查（tasks v0.10 加入 3.1a DoD）**：未見實測記錄 → 維持未測。
6. **EE 之後的端口狀態變化**：30080／30081／30090 已恢復（MP 18:05–18:12 量測：5 節點×4 NodePort＝20/20 全 HTTP 200；backend v5 `/healthz` 200）。

**判定（WORKPKG-MY）**：3.1a 維持「部分」——掃描本體通過、admin 登入導向有證據、告警 topic／訂閱已建；缺口＝CI 排程未 push、清單外 IP 複掃、S3 直接存取檢查、掃描結果→SNS 告警串接。

## BG6 重掃（2026-12-17 ~14:2x CST，WORKPKG-BG6）：節點重啟新 IP 輪

- **環境事件**：~13:33 CST 5 節點 stop/start，**公網 IP 全數再變**（腳本內兩代硬編碼清單全失效——本輪首次掃描全逾時＝無效結果）。權威 5 IP 以 EC2 實查：control 54.190.12.23、worker-1 54.191.103.83、worker-2 54.69.142.54、worker-3 44.255.2.47、worker-kvm 44.247.107.141；`exposure-scan.sh`／`exposure_probe.sh` NODES 已同步更新並加警示註解（lab 重啟會改 IP，重跑前務必 EC2 實查）。
- **結果**：`exposure-scan.sh` **PASS（FAIL=0、WARN=0、INFO=10，25 項計入判定）**；`exposure_probe.sh`（E 系列）與基線一致（原始輸出 `logs/BG6-exposure-scan-20261217.txt`、`logs/BG6-exposure-probe-20261217.txt`）。22／8443 不可達；**6443 全節點 FILTERED——掃描源亦不可達**（較 UA12 基準更嚴）；9345 control OPEN（掃描源在 SG `/32`、屬設計）workers CLOSED；80／443 OPEN→404（控制節點 traefik 重啟後恢復）；30080／30081／30090 全節點 200。
- **S3 直接存取檢查（MY 殘餘缺口 #5→已閉）**：兩桶匿名 LIST 實測 403；artifacts 桶 PAB 四項全 True。
- **E5／E6／E7 回應標頭複採（UA12 移交→完成）**：E7 已修復（30090 無 `X-Powered-By`／`Server`、安全標頭齊全）；E5 未解（30080 `nginx/1.31.11`＋預設頁）；E6 未解（30081 whoami 回顯內部 IP 10.42.3.175）——E5／E6 續由 3.2／pentest 追蹤。
- **判定（WORKPKG-BG6）**：3.1a 鄰升候選維持；缺口 4→3（S3 已閉）：清單外 IP 複掃（9345）、CI 排程 push（0.7 平台阻塞）、掃描→SNS 串接（未實作）。