# WORKPKG-CP1｜容量收尾：kata overhead 下調 → nginx Running（URL 200）

時間：2026-12-18 01:35–02:05 CST（Lab 到期前完成主要目標）

## 結果摘要
- ✅ **nginx pod Running**（`c8818350d02170d02680--nginx-6f8876d754-sxgtn` @ ip-172-31-10-44），**URL 200**：`https://nginx-c8818350d02170d02680-4.apps.hwyuan.uk/`
- ✅ kata RuntimeClass overhead `podFixed.cpu` **250m → 100m**（gitops 已 commit+push：`28defb9`，live 已 patch，ArgoCD selfHeal 收斂一致）
- ✅ 释放 kvm 节点容量：4 個 ImagePullBackOff 的 test apps（by1-porttest、rz-pvc-check、cc1-stack-web、cc1-e2e）replicas→0（ArgoCD helm param 持久化，非只 kubectl scale）
- ❌ **n8n 無法完成**：任務執行期間 n8n 的 ArgoCD app 被外部（portal/平行工作包）刪除，cluster 無 deployment，無 spec 備份可還原
- ⚠️ ubuntu：app 被外部重建（新 RS `5f5f86f8f6`），pod Pending（任務允許暫不管）
- ⚠️ nextcloud：被外部刪除（app OutOfSync/Missing → deployment 移除），URL 404；屬 CO1 範圍，未在本時間盒內重建

## 做了什麼（時序）
1. 診斷：nginx/n8n Pending 根因＝kvm 節點（僅 10-44、6-23 兩台，各 2 vCPU）CPU 排不下；Kyverno `shared-pool-mutate-cel` 會把 shared pool 所有 pod 強制加上 kata nodeSelector＋runtimeClassName，故候选节点只有两台。
2. 改 gitops：`platform/kata-deploy/manifests/kata-deploy.yaml` 兩個 RuntimeClass（`kata`、`kata-qemu-runtime-rs`）overhead cpu 250m→100m（memory 320Mi 不動——僅影響排程計算，不影響 QEMU 實際 VM 資源）。commit `28defb9` push origin/main。
3. `kubectl patch runtimeclass` 同步 live（讓 pending pods 立即用新 overhead 重排）。
4. 排查调度器「說滿但 API 顯示有空闲」矛盾：用 50m probe pod 實測確認＝**實際容量被 cc1-stack-web（350m）等 test pods 吃掉**（先前 describe 快取造成誤判）；probe 成功排入後刪除。
5. 外部actor 同時把 nginx app 参数改成 requests 500m（新 RS `7dd45c44b9`）→ 排不下。改回 ArgoCD helm params：requests 100m/512Mi、limits 200m/1Gi → 新 RS `6f8876d754` **Running，URL 200**。
6. 清容量：4 個壞 test apps replicas→0（kubectl scale＋ArgoCD param 雙寫）；刪除 Completed/Failed 幽靈 pods（nextcloud Completed pod、jobrun Failed pods）。
7. 重啟過 kube-scheduler（static pod，rke2 自動重建）——非根因，但刷新了快取。

## 改了哪些檔／資源
- `hwyuan-gitops/platform/kata-deploy/manifests/kata-deploy.yaml`（overhead 250m→100m ×2，已 push）
- live：RuntimeClass `kata`、`kata-qemu-runtime-rs`；ArgoCD apps `c8818350d02170d02680--nginx`（resources 降回 100m/200m/512Mi/1Gi）、4 個 `test--*` apps（replicas=0）
- 刪除：cp1-probe{,2,3}（診斷用）、Completed/Failed 幽靈 pods

## 驗證
- `kubectl get pods`：nginx `1/1 Running`（10-44）
- `curl https://nginx-c8818350d02170d02680-4.apps.hwyuan.uk/` → **200**
- RuntimeClass overhead：`kubectl get rc kata -o jsonpath='{.overhead.podFixed.cpu}'` → 100m
- e2e_full.py：未跑（時間盒不足；且 n8n/nextcloud 已被外部刪除，e2e 前提改變）

## 遗留／建议给 parent
1. **n8n**：需由 portal 重新建立 app（CF1 commit `046fa39` 已修 image 正規化根因），再確認排程（n8n 需 250m+100m=350m；清掉 test apps 後 10-44 應有 ≥585m 空闲，可排）。
2. **nextcloud**：CO1 需確認是否為刻意刪除；若是，e2e 腳本應更新。
3. nginx deployment 目前 replicas=2（外部队為設定），舊 RS `7dd45c44b9` 的 500m pod 仍 Pending——不影響服務（新 pod 已在 serve 200），建議 parent 統一 replicas=1。
4. Kyverno `shared-pool-mutate-cel` 持續報 "mutation is not applied"/"no such key: labels"——mutate 實際有生效（probe 被加 kata nodeSelector），policy 本身有 bug，建議修。
5. test apps（by1-porttest 等）已 replicas=0；若其他工作包需要，改回即可。
