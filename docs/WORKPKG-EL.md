# WORKPKG-EL：文件同步修正 — RKE2-FINAL-DECISION §7 參數名＋taint 註記

> 日期：2026-12-16（UTC+8）｜依據：`docs/WORKPKG-CF.md`（0.26 kubelet 參數実套之发现）、`docs/RKE2-FINAL-DECISION.md` §7
> 限制遵守：未刪除／搬移任何檔案；只改 `docs/RKE2-FINAL-DECISION.md`＋新增本檔；同一步驟失敗未達 3 次；不含任何金鑰內容。

## 結論

✅ **已完成**：`docs/RKE2-FINAL-DECISION.md` §7 兩处無效參數名已修正，並加註 control-plane taint 現況（実測 `spec.taints` 空、taint 尚未施加）；本檔（WORKPKG-EL.md）為交付產出。未触碰任何系統設定（純文件工作）。

## 做了什么

1. 讀取 `WORKPKG-CF.md`，確認 CF 実測發現的兩处定案文件錯誤與 taint 現況。
2. 讀取 `RKE2-FINAL-DECISION.md` §7，定位 yaml block 內問題行（原 87–90 行）。
3. 修正 §7 `kubelet-arg`／`node-taint` block（详见下節對照表），並移除不成立的「# RKE2 預設已有，確認即可」行内註解。
4. 在 §7 yaml block 後新增「EL 修正註」引註块：记录兩处修正原因＋taint 現況（含尚未施加、施加前無强制之警示）。
5. 驗證：`grep` 確認 §7 yaml block 已無舊參數名；舊名僅存於修正註的「原稿」引用（刻意保留供對照）。

## 修正對照

| # | 位置 | 原稿 | 修正後 | 根因（CF 実測） |
|---|------|------|--------|----------------|
| 1 | §7 `eviction-hard` | `node-filesystem.available<1Gi` | `nodefs.available<1Gi` | 無效 eviction signal；kubelet crash loop：`unsupported eviction signal node-filesystem.available` |
| 2 | §7 kubelet-arg | `pod-pids-limit=4096` | `pod-max-pids=4096` | 非有效 kubelet flag（`kubelet --help` 確認）；照套會使 kubelet 無法啟動 |
| 3 | §7 `node-taint` 註解 | 「RKE2 預設已有，確認即可」 | 刪除行内註解；改列於「EL 修正註」#3 | 実測控制節點 `spec.taints` 為空，RKE2 不像 kubeadm 自動加 taint |

修正後 §7 實際內容（yaml block）：

```yaml
kubelet-arg:
  - "system-reserved=cpu=200m,memory=500Mi,ephemeral-storage=1Gi"
  - "kube-reserved=cpu=200m,memory=500Mi"
  - "eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi"
  - "pod-max-pids=4096"
node-taint:
  - "node-role.kubernetes.io/control-plane=true:NoSchedule"
```

## 証拠

- 修正前 grep：`node-filesystem.available`（87 行）、`pod-pids-limit`（88 行）、`# RKE2 預設已有，確認即可`（90 行）。
- 修正後 grep：§7 yaml block 僅含 `nodefs.available<1Gi`（87 行）、`pod-max-pids=4096`（88 行）；`node-filesystem.available`／`pod-pids-limit` 字樣僅存於「EL 修正註」第 1、2 點的「原稿」引用（94–95 行，刻意保留）。
- 修正後全檔行數：98（原 93；新增 5 行引註、yaml block 內 −1 行註解）。
- CF 側原始證據见 `docs/WORKPKG-CF.md`（kubelet cmdline、SSM Command IDs、crash 根因）。

## 未解決事項／後續建議

1. **taint 尚未實際施加**：定案 §7 的 `node-taint` 在 Lab 控制節點上未生效（`spec.taints` 空）。施加 NoSchedule 前需先评估對無 toleration 的 DaemonSet／既有排程（含 metrics-server）的影响 → 建議另開工作包（CF §发现 #2 已提示）。
2. **§6 的「控制平面節點加 taint（0.26）」描述**：本包範囲僅 §7，未改 §6；待 taint 工作包定案後一併更新 §6 現況。
3. **CF 副作用（metrics-server replica Pending）**：属排程資源問題，非本包文件工作范围，見 WORKPKG-CF §发现 #4。