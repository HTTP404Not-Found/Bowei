# WORKPKG-FL — BL-003：SUC versions-configmap 回填 v1.37.3 驗證與確認

> 執行：2026-12-16（WORKPKG-FL）。
> 範圍：`hwyuan-gitops/platform/system-upgrade-controller/` ＋ 本檔；未刪除或搬移任何檔案；本機目錄非 git repo，未 commit/push。
> 本檔未寫入任何金鑰、密碼或權杖。

---

## 一、結論

1. **BL-003 之回填已到位**：`versions-configmap.yaml` 之 `RKE2_VERSION` 已為 **`v1.37.3+rke2r1`**（檔案 mtime 2026-12-16 06:58），與 Lab 叢集實際版本一致；FL 包以集群實測複驗通過，**無需再改檔**。
2. 版本鎖三處一致性已驗證：`versions-configmap.yaml`、`plan-server.yaml`（spec.version＋INSTALL_RKE2_VERSION）、`plan-agent.yaml`（同）均為 `v1.37.3+rke2r1`。
3. `kubectl kustomize`（kustomize v5.8.1）build **OK**，輸出 **14 個資源**（Namespace、CRD、SA、2 Role、2 ClusterRole、3 Binding、2 ConfigMap、Deployment、2 Plan），與 WORKPKG-DW §三 之計數一致。
4. 集群端 `system-upgrade` ns 之 `rke2-version-lock` ConfigMap 已套用 `v1.37.3+rke2r1`（last-applied-configuration 核對一致）。
5. 驗收三項全數達成：versions-configmap 有 v1.37.3 ✅；kustomize build OK ✅；WORKPKG-FL.md（本檔）✅。

## 二、證據（FL 實地量測，2026-12-16）

- `kubectl get nodes -o wide` → 4 節點全 Ready，VERSION 全為 **v1.37.3+rke2r1**（3 agent＋1 control-plane/etcd）；`kubectl version` Server Version v1.37.3+rke2r1。
- `versions-configmap.yaml` L12：`RKE2_VERSION: "v1.37.3+rke2r1"`，註記「對齊 Lab 叢集實際版本（2026-12-16 `kubectl get nodes` 驗證；原【推定】v1.30.5）」。
- `plan-server.yaml` L21／L28、`plan-agent.yaml` L22／L27：版本鎖均為 `v1.37.3+rke2r1`。
- `kubectl kustomize platform/system-upgrade-controller` → exit 0、14 個 kind（含 2 Plan，其 version 欄位均為 v1.37.3+rke2r1）。
- `kubectl get configmap rke2-version-lock -n system-upgrade -o yaml` → data.RKE2_VERSION = `v1.37.3+rke2r1`（集群已套用，非僅 repo 層）。
- 全目錄 grep 舊版本字串（`1.30`／`v1.2x`）→ 僅 `manifests.yaml` L851 `SYSTEM_UPGRADE_JOB_KUBECTL_IMAGE: rancher/kubectl:v1.30.3`（見未解決事項 2）與 versions-configmap 註記中之歷史對照文字，無殘留舊 RKE2 版本鎖。

## 三、未解決事項

1. **集群 Plan 尚未建立**：`kubectl get plans -n system-upgrade` 回傳空表頭（0 筆）——repo 端 2 個 Plan 已交付但未套用至集群（ConfigMap 已套用）。屬 Argo CD sync／部署時序問題，不在本包範圍；建議整合包確認 applicationset 是否已 sync 該 Application。
2. **`manifests.yaml` 內 `rancher/kubectl:v1.30.3`**：此為上游官方 SUC release manifest v0.14.2 自帶之 upgrade job kubectl 映像（`SYSTEM_UPGRADE_JOB_KUBECTL_IMAGE`），非 RKE2 版本鎖；為保持與上游 release 一致未改動。SUC 升級 kubectl 映像屬上游維護事項，如需跟隨集群版本升级，應等上游 release 或另行評估。
3. **STATUS-PHASE2.md L29 敘述落後**：該檔仍記「版本號 v1.30.5+rke2r1 為【推定】範例值……留待整合包／實作包更新」，而 versions-configmap 實際已回填 v1.37.3。STATUS-PHASE2.md 不在本包範圍檔單（範圍僅 SUC 目錄＋WORKPKG-FL.md），未修改→建議整合包將該句更新為「已回填（WORKPKG-FL 驗證）」。
4. **CI 逐 minor 檢查與 AMI 同步**（STATUS-PHASE2.md 所記缺口）仍屬 CI pipeline 範疇，未實作，不在本包範圍。
