# WORKPKG-JR：2.2 SUC Plan `drain` 型別修正（boolean → object）＋ validate

- 日期：2026-12-16
- 依據：WORKPKG-EQ 實測發現——SUC Plan 的 `spec.drain` 以 boolean `true` 交付時被 API server 拒絕（同版 Plan 也會 cordon+drain 的问题源頭即在此型別錯誤）
- 範圍：`platform/system-upgrade-controller/plan-server.yaml`、`plan-agent.yaml`、本文件；**未刪除、未搬移任何檔案**
- 驗證工具：`kubectl kustomize`（Kustomize v5.x，client-side）、`jsonschema`（對 CRD openAPIV3Schema）、`kubectl apply --dry-run=server`（`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，client v1.37.4 / server v1.37.3+rke2r1）

## 結論

1. **型別錯誤確認**：SUC Plan CRD（`manifests.yaml`，官方 release manifest v0.14.2）的 `spec.drain` 定義為 **object**（DrainSpec：`deleteEmptydirData`／`deleteLocalData`／`disableEviction`／`force`／`gracePeriod`／`ignoreDaemonSets`／`podSelector` 等），`spec.cordon` 才是 boolean。原 repo 兩個 Plan 都寫 `drain: true`，API server 直接拒收。
2. **修正完成**：`plan-server.yaml` 與 `plan-agent.yaml` 的 `drain: true` 皆改為 DrainSpec object，選項對齊 SUC 官方文件常用預設：
   - `deleteEmptydirData: true`（升級前 emptyDir 資料可棄）
   - `deleteLocalData: true`（RKE2 節點無 hostPath 工作负载，放寬 local volume 驱逐）
   - `disableEviction: false`（走正常 eviction API，尊重 PDB）
   - `force: true`（可驱逐无 controller 管理的 bare pod）
   - `ignoreDaemonSets: true`（DaemonSet Pod 不 drain；升级本身会带新 DaemonSet）
3. **validate 通過**：kustomize build 14 資源 OK；兩個 Plan 對 CRD schema jsonschema 驗證 VALID；lab 集群 server dry-run 兩個 Plan 皆 `created (server dry run)`。
4. **負面控制成立**：把修正前的 `drain: true` 送 server dry-run，重現 EQ 的错误：`spec.drain: Invalid value: "boolean": spec.drain in body must be of type object: "boolean"`——证明修正针对的正是该拒绝原因。

## 變更清單

| 檔案 | 動作 | 內容 |
|---|---|---|
| `platform/system-upgrade-controller/plan-server.yaml` | 修改 | `drain: true` → DrainSpec object（5 個选项＋修正說明註解） |
| `platform/system-upgrade-controller/plan-agent.yaml` | 修改 | 同上（选项与 server 一致） |
| `docs/WORKPKG-JR.md` | 新增 | 本文件 |

`kustomization.yaml`、`manifests.yaml`、`namespace.yaml`、`versions-configmap.yaml`、`values.yaml` 未動。

## 驗證證據（2026-12-16）

| # | 驗證 | 結果 |
|---|---|---|
| V1 | `kubectl kustomize platform/system-upgrade-controller` | ✅ exit 0，14 resources（Namespace、ConfigMap×2、CRD、Deployment、SA×2、ClusterRole×2、ClusterRoleBinding×2、Role、RoleBinding、Plan×2） |
| V2 | 兩個 Plan 對 CRD `openAPIV3Schema` 跑 `jsonschema.Draft7Validator` | ✅ `rke2-server` VALID、`rke2-agent` VALID（0 errors） |
| V3 | `kubectl apply --dry-run=server`（修正後兩 Plan，lab 集群） | ✅ `plan.upgrade.cattle.io/rke2-server created (server dry run)`、`rke2-agent` 同 |
| V4 | 負面控制：旧版 `drain: true` server dry-run | ✅ 被拒，訊息 `spec.drain in body must be of type object: "boolean"`（與 EQ 實測一致） |

Dry-run 為 server-side 但 **不落地**：集群未實際建立或修改任何 Plan。

## 未解決事項

1. **集群實際 apply 與升級演練**：本工作包只到 server dry-run；真正 `kubectl apply` 與第一次 cordon+drain 升級流程需依 2.2 DoD 另行執行（涉及節點疏散，需排維護窗）。
2. **`ignoreDaemonSets: true` 的取捨**：DaemonSet Pod 不 drain 是 SUC 官方預設（升级器自带新 DaemonSet）；若 lab 有對 drain 敏感的 DaemonSet（如 storage agent），apply 前应逐一审視。
3. **prepare 脚本仍為【推定】**：`curl -sfL https://get.rke2.io | sh -` 沿用原註記，未對實際文件複核；升级演練前需确认。
4. **EQ 提到的「同版 Plan 也會 cordon+drain」行为**：本次只修 drain 型別；同版（version 與節點現況相同）Plan 的 cordon/drain 觸發条件属 SUC 控制器行為，需在升级演練時观察確認，不在本工作包範圍。