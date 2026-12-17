# WORKPKG-IW：1.13c Kata annotation 鎖定 VAP apply＋實測拒

- 日期：2026-12-16
- 依據：status matrix 1.13c（repo `hwyuan-gitops`，DoD：帶 `io.katacontainers.*` annotation 的 Pod 被准入政策拒絕）
- 工具：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，client v1.37.4 / server v1.37.3+rke2r1
- 範圍：`policies/vap/tenant-kata-annotations-and-svc.yaml` apply＋集群實測；**未修改、未刪除、未搬移任何 repo 檔案**

## 結論

1. **VAP `tenant-kata-annotations-and-svc` 已由 repo 重新 apply 到集群**（policy `configured`、binding `unchanged`；先前已有同政策在集群，本次確保與 repo 版本一致）。
2. **實測拒絕成立**：tenant namespace 內建 Pod 帶 `io.katacontainers.*` annotation 被拒（CREATE 與 UPDATE 路徑皆拒）；無此類 annotation 的 Pod 正常建立；非 tenant namespace 不受影響。1.13c DoD 的「准入政策拒絕」部分**達成**。
3. CEL 類型檢查有一筆 **warning（非 error）**，見下文「CEL 類型檢查警告」；實測不影響行為。
4. Kata 4.x annotation 前綴疑點（WORKPKG-D 遺留）：經官方文件核對，**Kata 4.x（含 runtime-rs）仍以 `io.katacontainers.config.*` 為 annotation 方案**，VAP 前綴無需改；執行層複核留待 1.12 Kata sandbox 實際落地。
5. 1.13c DoD 另一半「Kata 設定 `enable_annotations` 只留必要項目」屬 Kata configuration.toml 層，依赖 1.12／WORKPKG-D，**本工作包未做**。

## 變更清單

| 对象 | 动作 | 结果 |
|---|---|---|
| `validatingadmissionpolicy/tenant-kata-annotations-and-svc` | `kubectl apply`（server dry-run 確認後實際 apply） | `configured`（與先前集群版本有微小差异，已對齊 repo） |
| `validatingadmissionpolicybinding/tenant-kata-annotations-and-svc` | 同上 | `unchanged`（Deny、無 paramRef） |
| repo 檔案 | 無 | 未動 |

集群環境佐證：`kata-deploy` DaemonSet image `quay.io/kata-containers/kata-deploy:4.4.0`；RuntimeClass `kata`／`kata-qemu-runtime-rs`（handler `kata-qemu-runtime-rs`）在位。

## 實測證據（2026-12-16）

測試 namespace `iw-vap-test`（label `platform.hwyuan.uk/tenant=iw-test`），測後已清除（pod、ns 皆 delete，無殘留）。

| # | 測試 | 結果 | 输出（節錄） |
|---|---|---|---|
| T1 | tenant ns 建 Pod 帶 `io.katacontainers.config.hypervisor.vsock: "true"`（CREATE） | ✅ 拒 | `ValidatingAdmissionPolicy 'tenant-kata-annotations-and-svc' with binding '...' denied request: Pod 不得帶 io.katacontainers.* annotation（由平台管控 Kata 設定）` |
| T2 | tenant ns 建 Pod 僅帶 `example.com/tenant-note`（對照組） | ✅ 放行 | `pod/iw-kata-good created`，且 Running |
| T3 | tenant ns 建 `type: NodePort` Service | ✅ 拒 | `denied request: 租戶不得建立 NodePort 或 LoadBalancer Service（tcp-gateway 例外另行處理）` |
| T4 | 對 T2 已建 Pod `kubectl annotate` 加 `io.katacontainers.*`（UPDATE 路徑） | ✅ 拒 | 同 T1 拒絕對訊息；pod 原 annotation 未被污染 |
| T5 | **非 tenant ns**（default）建同樣 kata annotation Pod | ✅ 放行 | `pod/iw-kata-nontenant created` → namespaceSelector _scope 正確，平台 ns 不受影響 |

## CEL 類型檢查警告

`status.typeChecking.expressionWarnings` 有一筆：`spec.validations[1]`（Service 規則）中 `object.spec.type` 對 `Kind=Pod` 静态檢查報 `undefined field 'type'`。

- 原因：resourceRules 同時匹配 `pods`＋`services`，類型檢查對每個 Kind 静态檢查；Pod schema 無 `spec.type`。
- 運行時安全：表達式以 `has(object.spec.type) &&` 守衛，Pod 上 `has()` 回傳 false 短路，不會产生 CEL error；`object.kind == 'Service'` 前置條件亦確保只对 Service 生效。
- 實測佐證：T2（普通 Pod）放行、T1/T4（Pod）僅因 kata annotation 被拒、T3（NodePort Service）被拒——四種路徑行為全部正確，警告不影響准入結果。
- 若要消除警告，可把 Service 規則拆成独立 VAP（resourceRules 只留 `services`）；属可選清理，本工作包未動。

## 未解決事項

1. **`enable_annotations` 白名單**（1.13c DoD 另一半）：需在 Kata `configuration.toml` 設定只留必要 annotation，依赖 1.12（WORKPKG-D）落地後一併處理。
2. **Kata 4.x 前綴執行層複核**：官方文件（kata-containers main 分支 `how-to-set-sandbox-config-kata.md`）確認 4.x 仍用 `io.katacontainers.config.*` 前綴，静态疑點已排除；但「runtime-rs 實際消費這些 annotation」的驗證需等 1.12 能建真 Kata sandbox 後補測。
3. **tcp-gateway ServiceAccount 例外**（NodePort/LB 全拒）：1.17a 既有未解決項，VAP 無法依 `request.userInfo` 排除特定 SA，仍待 chart 層或 matchConditions 方案實測。
4. **matrix 1.13c 狀態建議**：「CEL 未實測、未 apply」已過時；建议更新為「VAP 已 apply 並實測拒（WORKPKG-IW，2026-12-16）；剩 enable_annotations 白名單＋runtime-rs 執行層複核随 1.12」。矩阵檔由上层統一更新，本工作包未改。