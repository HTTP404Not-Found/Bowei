# Kyverno Lab 事故記錄：DiskPressure → webhook fail-closed → 叢集寫入卡死

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16（事件發生與修復當日均在同一天）
- 叢集：RKE2 `v1.37.3+rke2r1`，4 節點（1 control-plane + 3 worker），Ubuntu 24.04.5
- 文件性質：事件回顧（postmortem）＋日後重建建議。本文件僅記錄，不做任何操作。
- 相關文件：`lab/CLUSTER-STATUS.md`（事件期間快照）、`lab/IMG-COMPAT.md`（webhook 封鎖的第一手觀察）、`lab/APPLY_STATE.md`（磁碟根因）、`lab/VAP-TEST.md`（政策測試，未受本次事故影響）。

## 1. 事件時間線

> 註：RECOVERY.md 不存在；以下時間線由 CLUSTER-STATUS.md、IMG-COMPAT.md、APPLY_STATE.md 的觀測記錄與修復過程交叉整理，時間為當日大致順序，非精確秒級。

| 階段 | 事件 | 依據 |
|---|---|---|
| ① 磁碟壓力累積 | Lab 節點根碟僅約 7.2GB（`capacityBytes 7203201024`，另一記錄 6.8G），多個平行 workload 同時寫入，可用量在 130MB–1.7GB 間劇烈波動；kubelet `evictionHard: nodefs/imagefs.available 5%` 持續觸發驅逐 | APPLY_STATE.md、IMG-COMPAT.md |
| ② DiskPressure 擴散 | 4 節點中 3 節點（含 control-plane ip-172-31-8-178）DiskPressure=True；大量 pod 被 kubelet 驅逐，Evicted 殘骸在 06:35–06:38 三分鐘內從 887 成長到 1270 | CLUSTER-STATUS.md |
| ③ Kyverno pods 被 Evicted | Kyverno 以 3 副本部署在這樣的小磁碟節點上，controller pod 全數進入 Completed / ContainerStatusUnknown / Pending——没有任何一個 Ready | IMG-COMPAT.md 未解決事項 1 |
| ④ Webhook 失去 endpoints | `mutate.kyverno.svc-fail` 與 `validate.kyverno.svc-fail`（failurePolicy=Fail 的 fallback webhook）背後的 Service 已無 endpoints；webhook 本身仍在 admission 路徑上 | IMG-COMPAT.md |
| ⑤ 全叢集寫入封鎖（fail-closed） | 所有 create/patch/delete 操作回傳 **InternalError**：無法清理 Evicted 殘骸、無法刪 namespace、無法 scale-up deployment、rke2-traefik 全 Evicted 使 NodePort 入口失效（curl 全 000） | IMG-COMPAT.md、CLUSTER-STATUS.md |
| ⑥ 修復：拆 webhook | 刪除造成封鎖的 validating/mutating webhookconfiguration（先解除 admission 卡死，恢復 API 可寫入） | 修復記錄 |
| ⑦ 修復：清 Kyverno | 刪除 `kyverno` namespace，移除殘留的 webhook 定義與控制器物件 | 修復記錄 |
| ⑧ 修復：清 Evicted 殘骸 | 批次刪除各 namespace（img-compat 653+、site-demo 175、hwyuan-portal 等）的 Evicted/ContainerStatusUnknown pod 殘骸 | 修復記錄 |
| ⑨ 修復：源頭治本 | 透過 SSM 清理節點磁碟（apt cache、舊映像檔、日誌），把 DiskPressure 壓下來；worker 3 台 DiskPressure 解除（control-plane 一度仍 87%，因 pod 均排程於 worker 而不影響服務） | APPLY_STATE.md |
| ⑩ 驗證 | 06:38 快照：4 節點 Ready，控制平面與 CNI/DNS 正常，demo namespace 恢復 Running；快照期間未見任何 Kyverno pod（已不在集群中） | CLUSTER-STATUS.md |

## 2. 根因（Root Cause）

直接根因是一條失敗連鎖：

1. **資源層**：Lab 節點根碟只有 ~7GB，不足以應付 Kyverno 3 副本（含 admission controller 的映像檔、日誌、tmp）＋其他平行 workload 同時寫入。
2. **排程層**：DiskPressure 觸發 kubelet 驅逐，Kyverno pods 全數被 Evicted/unknown，webhook Service 失去 endpoints。
3. **Admission 層（致命一擊）**：Kyverno 安裝時建立了 failurePolicy=Fail 的 validating/mutating webhook。Fail 語意是「webhook 叫不動就拒絕請求」——controller 死光但 webhook 註冊還在時，整個 API server 的寫入路徑被 fail-closed 鎖死。
4. **結果**：连「清理 Evicted pod」這個最原始的救援操作本身也是一個寫入操作，也被 webhook 擋回 InternalError——形成死鎖：要靠清理來救援，但清理被卡住。

關鍵教訓：**fail-closed webhook 在 controller 掛掉時，等於把整個 cluster 的寫入權繳出去**。Kyverno 的 `svc-fail` fallback webhook 設計上就是為了這個情境，但若安裝時沒有把 failurePolicy 設成 Ignore（或沒有 readiness 保護），它就變成單點故障放大器。

## 3. 教訓

1. **7GB 根碟不適合跑 Kyverno 3 副本**。Kyverno admission controller 加上其映像檔、快取、日誌，在 DiskPressure 敏感的節點上是高風險負載；3 副本只是放大問題，不是緩解。
2. ** failurePolicy 是開關，不是細節**。在任何小規格/實驗叢集，webhook 的 failurePolicy 必須顯式選擇：Fail（安全但可能鎖死自己）或 Ignore（可用但政策失效）。預設值不該被無視。
3. **先證後裝**：安裝任何 admission webhook 前，先確認目標節點磁碟水位（`df -h` / `kubectl describe node | grep -A5 Conditions`）有足夠餘裕，且 webhook 有健康 endpoints。
4. **救援路径要预先想**：fail-closed 死鎖下，`kubectl delete` 也救不了自己；唯一出口是繞過 admission（直接刪 webhookconfiguration 物件，必要時用 `--validate=false` 或離線手段）。这条 Runbook 應該在安裝前就寫好。
5. **單副本即可满足 Lab 需求**：Lab 環境沒有 HA 需求，`replicas=1` ＋ 反親和省略，能大幅降低磁碟與資源壓力。

## 4. 日後重建建議（依順序）

### 4a. 前置（安裝前必做）
1. 先擴充或清理磁碟：節點根碟建議 ≥ 20GB 空餘；或至少先用 SSM 清 apt cache／舊映像檔，確認 `kubectl describe node` 無 DiskPressure=True。
2. 確認無其他大負載正在寫入（img-compat 類壓測先停）。

### 4b. 安裝選項（三選一，按風險由低到高）
1. **只裝一個 controller**：`--set replicaCount=1`，resources 設小requests（如 cpu 100m / mem 256Mi），不跑 HA。Lab 最推薦。
2. **failurePolicy=Ignore**：安裝時（或安裝後立即）把 validating/mutating webhook 的 failurePolicy 改為 Ignore——controller 死時不鎖叢集，代價是政策暫時失效。適合「先求可用」的 Lab。
3. **先增加證據再裝**：若一定要 Fail（-production 式安全語意），先確認節點有 ≥ 2GB 空餘、pod 有 eviction 保護（priorityClass）、並準備好 4.4 的救援 Runbook。

### 4c. 安裝後驗證（每步都要看到實際輸出）
```bash
kubectl -n kyverno get pods -o wide            # 全部 Running/Ready，非 Evicted
kubectl get --raw '/readyz?verbose' | tail     # apiserver 自身健康
kubectl create -f /dev/null --dry-run=server   # 或用一個 harmless 測試 pod 確認寫入未被 webhook 擋
kubectl get validatingwebhookconfigurations,mutatingwebhookconfigurations -o yaml | grep -B2 failurePolicy
```

### 4d. 救援 Runbook（死鎖時的出口，照順序）
```bash
# 1. 先看有哪些 webhook、哪個沒有 endpoints
kubectl get validatingwebhookconfigurations,mutatingwebhookconfigurations
kubectl -n <webhook-ns> get endpoints

# 2. 直接刪除封鎖的 webhookconfiguration（這是绕過 admission 的物件層級刪除）
kubectl delete validatingwebhookconfiguration <name>
kubectl delete mutatingwebhookconfiguration <name>

# 3. 寫入恢復後，删 kyverno namespace、清 Evicted 殘骸
kubectl delete ns kyverno
kubectl get pods -A | grep -E 'Evicted|ContainerStatusUnknown' | awk '{print $1, $2}' | xargs -n2 kubectl delete pod -n

# 4. 源頭：SSM 清磁碟（apt clean、journal vacuum、清舊映像檔）
```

### 4e. 長期防範
1. 把 `kubectl describe node | grep DiskPressure` 與 Evicted pod 計數加入 Lab 的定時健康檢查。
2. 所有 admission webhook（Kyverno、VAP 之外的第三方）一律記錄 failurePolicy 與救援方式到 docs/runbooks。
3. Kyverno 政策測試优先用 `kyverno CLI`（本 Lab 已驗證 20 passed/0 failed 的路徑），少直接在 clusters 上跑 controller。

## 5. 未解決／跟進事項

1. control-plane 節點（ip-172-31-8-178）快照時 DiskPressure 曾為 True（87% 使用率），需確認 SSM 清理後已解除，或排程擴根碟。
2. Kyverno 若要在本 Lab 重建，建議走 4b 选项 1＋2 组合（單副本＋Ignore），並在重建前把 4c 驗證步骤自動化。
3. `rke2-snapshot-controller` 在快照時不健康（ContainerStatusUnknown + Pending），與磁碟事件可能相關，重建 Kyverno 前應一併檢查。
4. RECOVERY.md 不存在；若后续有精確的修復指令歷史（含時間戳），应補寫成独立 runbook 並在本文件链接。
