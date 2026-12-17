# WORKPKG-DH — 最終 URL 健康總表

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16。產出：`docs/FINAL-URLS.md`（新檔）。範圍：只寫这两檔，未刪除／搬移任何檔案。

## 目標

把所有對外端點（console／admin／whoami.apps／NodePort 30080・30081・30082・30090 × 4 節點／NLB／ALB）逐一 curl，記錄 status 並彙整成表。

## 執行步驟

1. 自 `lab/RECOVERY.md` 取 4 節點最新公網 IP（control 44.251.163.29、worker-1 34.222.228.228、worker-2 44.248.204.186、worker-3 44.247.15.1）；自 `docs/WORKPKG-BN.md` 取 NLB DNS／IP；自 `docs/WORKPKG-BH.md` 取 ALB DNS。
2. `dig +short` 驗證三个網域 DNS（console／admin → ALB CNAME；whoami.apps → NLB A）。
3. 23 個端點逐一 `curl -sk`（connect-timeout 5～10、max-time 8～25），失敗者再以 TCP `/dev/tcp`（4s）二次確認。
4. 出口連通性對照組：`https://example.com` → 200，排除量測端網路問題。
5. 環境診斷：`aws ec2 describe-instances`、`kubectl get nodes`、openssl 憑證檢查。

## 結果摘要（詳表見 FINAL-URLS.md）

| 端點 | 結果 |
|---|---|
| console.hwyuan.uk（/、/api/） | 502／504 — ALB 活、後端無健康目標 |
| admin.hwyuan.uk | 403 — ALB fixed-response 佔位，如設計 |
| whoami.apps.hwyuan.uk（http＋https） | TCP 逾時 — NLB 不可達 |
| NodePort 30080/81/82/90 × 4 節點（16 組） | 全部 TCP FILTERED |
| ALB DNS 直連 | 504 |
| NLB DNS 直連 | TCP 逾時 |
| console.hwyuan.uk TLS | 憑證有效（CN=console.hwyuan.uk，至 2027-07-02） |

**結論：除 ALB 本體外，整體對外服務已離線。** 關鍵證據：Lab 帳號 `ec2:DescribeInstances` 被 `voc-cancel-cred` policy 显式拒绝（凭證撤銷）、kube-apiserver 6443 FILTERED、`kubectl` 無回應 —— 研判 Learner Lab 已重置或過期，節點與 NLB 資源已消失，ALB 為殘留存活資源。

## 驗收對照

- ✅ ≥10 個 URL 有量測結果：23 個端點全數記錄（HTTP status 5 筆：502／504×3／403；其餘為 TCP FILTERED／逾時，已附二次探測證據）。
- ✅ `docs/WORKPKG-DH.md`（本檔）。
- ✅ 繁體中文；未寫入任何金鑰；未刪除／搬移檔案；無步驟失敗超過 3 次（逾時為量測結果，非指令失敗）。

## 未解決事項（移交）

1. **Lab 憑證遭撤銷**：`voc-cancel-cred` explicit deny，無法用 AWS CLI 確認instances／NLB 是否仍存在或已重置；需新 Lab session 憑證。
2. **節點 IP 可能已變**：若 Lab 重置，4 個公網 IP 與 `lab/RECOVERY.md` 記錄失效，重測前需先取得新 IP。
3. **ALB 殘留資源**：`hwyuan-console-alb` 仍计费中但後端 502/504；是否保留待使用者決定（本包未動任何資源）。
4. **重建後需重跑本表**：FINAL-URLS.md 的量測脚本逻辑（curl＋/dev/tcp）可直接重跑回填。
