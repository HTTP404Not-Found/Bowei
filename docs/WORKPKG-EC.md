# WORKPKG-EC — 恢復後重跑最終 URL 健康表（更新 FINAL-URLS.md）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（臺北時間，量測 15:20–15:28 CST）
執行者：子代理（工作包 EC）
前置：WORKPKG-DH（離線量測）、WORKPKG-DQ（Lab 重建＋kubeconfig/tls-san 更新）

## 結論

**驗收达成**：`docs/FINAL-URLS.md` 已更新為恢复後量測結果；23 個 URL／端點全數有 status（5 個網域端點＋16 個 NodePort＋2 個 LB 直連），全部健康或如設計回應；無任何端點处于離線状态。

## 做什麼

1. **前置確認**：`kubectl get nodes` → 4 節點全 Ready（kubeconfig `lab/kubeconfig.yaml` 指向新 IP 16.147.49.51:6443），确认 Lab 已恢復后才開始量測。
2. **DNS 解析**：console／admin（同一 ALB CNAME）、whoami.apps（NLB A 記錄）解析正常。
3. **HTTPS／HTTP 端點（5 個）**：curl 量測 `https://console.hwyuan.uk/`（200）、`/api/`（308→404，路由層行為）、`https://admin.hwyuan.uk/`（302→Cognito OAuth，如 WORKPKG-BH 設計）、`https://whoami.apps.hwyuan.uk/`（200）、`http://whoami.apps.hwyuan.uk/`（301→HTTPS）。
4. **NodePort（16 組）**：4 新公網 IP（16.147.49.51／54.184.57.55／34.212.27.127／44.243.159.68）× 4 連接埠（30080／30081／30082／30090）curl → 全 200。
5. **LB 直連（2 個）**：ALB DNS 直連 200；NLB DNS 直連 404（TCP 通、無 Host 匹配之預期回應，經網域名稱為 200）。
6. **輔助診斷**：TLS 憑證（CN=console.hwyuan.uk，notAfter 2027-07-02）、:6443 TCP OPEN、Cognito 端點 200、Pod 狀態抽查。
7. **報告**：更新 `docs/FINAL-URLS.md`（保留 DH 離線量測為歷史紀錄節）＋本檔。

## 證據摘要

| 端點 | 结果 |
|---|---|
| https://console.hwyuan.uk/ | 200 |
| https://console.hwyuan.uk/api/ | 308（follow 後 /api 本體 404，路由層） |
| https://admin.hwyuan.uk/ | 302 → Cognito OAuth（Cognito 端點 200） |
| https://whoami.apps.hwyuan.uk/ | 200 |
| http://whoami.apps.hwyuan.uk/ | 301 → HTTPS |
| 4 IP × 4 NodePort（16 組） | 全 200 |
| ALB DNS 直連 | 200 |
| NLB DNS 直連 | 404（可達；經網域名稱 200） |
| control :6443 | TCP OPEN |
| kubectl get nodes | 4/4 Ready |

- TLS：console 憑證有效至 2027-07-02。
- 量測時間 15:20–15:28 CST，晚於 DH 離線量測（15:05–15:12）與 DQ 重建驗收。

## 未解決事項／觀察

- `https://console.hwyuan.uk/api/` 308 導向 `/api` 後本體回 404、`/healthz` 亦 404：属應用層路由問題（非 ALB／端點故障），不在本包範圍；如需 `/api` 實際服務，另開工作包处理。
- NLB DNS 直連回 404 属無 SNI/Host 匹配之預期行為；真實流量经 whoami.apps.hwyuan.uk 存取為 200，无需处理。
- demo namespace 殘留舊 ReplicaSet `nginx-585c5579f6` 之 Completed Pod（12 個）與一個 Terminating 的 `whoami-loadgen` Pod；不影響 NodePort 服务，可后续清理。
- 未刪除或搬移任何檔案（FINAL-URLS.md 為原地更新，離線量測保留为歷史紀錄節）；同一步驟失敗未达 3 次。
