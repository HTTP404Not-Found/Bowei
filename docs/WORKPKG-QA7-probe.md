# QA7 定位報告（唯讀探測）2026-12-18 10:50 UTC

## 結論
「等待節點資源：CPU 不足」出自 kube-scheduler 的 FailedScheduling event，portal 直接轉譯顯示。
Pending 者是租戶 app **n8n**（tenant 9d7f21a0…，deployment `c8818350d02170d02680--n8n`）。
該 pod 於 10:44:53 建立後持續 Pending 約 5 分鐘，**10:50:06 已自動排上 ip-172-31-10-44 並 Running**（DB status 10:50:36 轉 RUNNING）。問題已自行解除，無需处置。

## 證據
- Pending pod：`c8818350d02170d02680--n8n-58c7468444-psxxc`，requests cpu 100m（QD1 降額生效）＋kata runtimeClass overhead 100m＝合計 200m；nodeSelector 要求 kvm＋pool=shared（僅 10-44／5-33／6-23 三節點符合）。
- FailedScheduling event 原文：`0/6 nodes are available: 1 node(s) had untolerated taint(s), 2 node(s) didn't match Pod's node affinity/selector, 3 Insufficient cpu`（10:44–10:50 反復出現）。
- 各節點 CPU requests（allocatable 均 2 核）：10-44 1635m(81%)、5-33 1540m(77%)、6-23 1415m(70%)、0-41 1270m、38-199 1040m、8-178 1570m/1600m(98%)。空閒 365–585m ＞ 200m 需求，**節點資源本身足夠**。
- 延遲約 5 分鐘才排入：kube-scheduler 当日已重啟 16 次，10:32 啟動時大量 RBAC `forbidden` 錯誤（system:kube-scheduler 無法 list pods/nodes，其後 auth can-i 為 yes）【不確定：確切根因，可能為 scheduler 快取／重啟窗口】。
- DB（backend pod /data/app.db）：n8n app run_options.cpu_request_millicores=100、cpu_millicores=500；最新 stacks：my-stack running（10:12），先前兩筆 error。
- 另有 Kyverno `PolicyViolation: shared-pool-mutate-cel/ fail: mutation is not applied` warning（不影響排程）。

## 未解決事項
- `my-stack-db-0` 仍 CrashLoopBackOff（15 次重啟）——與 CPU 無關，屬 stack db 本身問題，需另案查 logs。
- kube-scheduler 頻繁重啟＋啟動期 RBAC forbidden，建議檢查其 ClusterRoleBinding。
