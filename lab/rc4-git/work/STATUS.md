# hwyuan-gitops 狀態（任務 1.1、1.2、1.17、1.17a、1.18、1.20）

> 本 repo 為 Argo CD GitOps 骨架＋准入政策 YAML。尚未 push；repo 本身尚未 apply 到 cluster（VAP CEL 已於 lab 集群单独 apply 驗證，見 `VAP-FIX.md`）。
> 計畫來源：`~/.hermes/profiles/mian/cache/scratch/hwyuan-plan/hwyuan-cloud-plan-v0.11/docs/`（tasks.md、architecture.md）。

## 逐條 DoD 與狀態

### 1.1 安裝 Argo CD 與 root app
- DoD：Argo CD 跑在控制節點；`bootstrap/root-app.yaml` 是唯一手動 apply 的檔案；之後 Argo CD 管理自己。
- 狀態：**骨架完成**。`bootstrap/root-app.yaml` 已建立（唯一手動 apply 檔），source 指向 `bootstrap/` 目錄使 Argo CD 管理自己（含 ApplicationSet 與 AppProject）。
- 未完成：~~實際安裝 Argo CD 到控制節點~~ → **已安裝**（WORKPKG-AU 交付；DW 2026-12-16 集群實測：`argocd` ns 7 個 pod 全 1/1 Running）。仍待補強：「跑在控制節點」的 placement（nodeSelector/tolerations）；root app 之 repoURL 仍為 placeholder（`REPLACE_OWNER`），尚未 hand over 給 Argo CD 管理自己。

### 1.2 platform ApplicationSet
- DoD：`platform/*` 每個子目錄自動成為一個 Application。
- 狀態：**完成（骨架）**。`bootstrap/applicationset-platform.yaml` 用 git directory generator（`path: platform/*`）；`platform/` 下 **26 個子目錄**（DW 2026-12-16 實測；本檔原記 15 個，其後 Phase 2／AU 等包新增 alb-controller、ebs-csi、efs-csi、kata-deploy、metrics-server、nvidia-device-plugin、runtimeclasses、staging、test-app、traefik-admin、traefik-security 等）：argocd、traefik、kyverno、kyverno-policies、validating-admission-policies、external-secrets、kube-prometheus-stack、loki、cluster-autoscaler、descheduler、velero、system-upgrade-controller、external-dns、usage-dashboard、opencost、alb-controller、ebs-csi、efs-csi、kata-deploy、metrics-server、nvidia-device-plugin、runtimeclasses、staging、test-app、traefik-admin、traefik-security。每個子目錄有 kustomization.yaml，`kubectl kustomize` 全數可 build。
- 註記：平台元件本身（helm release、values）以 placeholder manifest 佔位，任務本身不要求能真的 sync。
- Phase 2 新增目錄（velero、system-upgrade-controller、external-dns、usage-dashboard、opencost）為骨架交付，詳見 `STATUS-PHASE2.md`（2.1／2.2／2.4／2.5）與 `STATUS-PHASE2-OP.md`（1.44 OpenCost）。

### 1.17 Kyverno 政策：共享池
- DoD：〈介面定義 10〉共享池 mutate 與 validate 全部有 Kyverno CLI 測試案例並通過。
- 狀態：**完成**。政策 YAML＋Kyverno CLI 測試案例皆已完成並通過。
  - `policies/kyverno/shared-pool-mutate.yaml`：runtimeClassName=kata、nodeSelector pool=shared、toleration（〈介面定義 10〉第 1 列 mutate）。
  - `policies/kyverno/shared-pool-validate.yaml`：runtimeClassName 必須 kata、nodeSelector 受控、禁 nodeName、禁 hostNetwork/hostPID/hostIPC/hostPath/hostPort、禁 NodePort/LoadBalancer Service。
  - 映像規則在 `policies/kyverno/tenant-images.yaml`（1.17／1.18 共用）。
  - CLI 測試：legacy 版（Kyverno CLI v1.19.2）shared-pool-validate 8/8、shared-pool-mutate 3/3、tenant-images 4/4 全數通過；**CEL 遷移版（WORKPKG-HE，CLI v1.20.0 現行口徑）shared-pool-validate-cel 12/12、shared-pool-mutate-cel 4/4 全數通過**（見 `KYVERNO-CLI-TESTS.md`「v1.20 對齊」節，2026-12-16 WORKPKG-LV 對齊）。legacy 測試目錄 v1.20 無法載入、自 v1.20 排除。
- 未完成：tcp-gateway ServiceAccount 的 NodePort/LB 例外機制未定案（見未解決事項）。

### 1.17a ValidatingAdmissionPolicy
- DoD：〈介面定義 10〉標示 VAP 的規則全部實作（映像來源與 digest、runtimeClassName、節點選擇、host namespaces、hostPort、privileged、Kata annotation、Service 類型）；Kyverno 縮到 0 副本時違規 Pod 仍被拒絕。
- 狀態：**8 條規則的 VAP YAML 完成**（`policies/vap/`，各附 Binding，failurePolicy: Fail，validationActions: [Deny]）：
  - `tenant-image-source.yaml`：映像來源＋digest（直接採用 architecture.md〈介面定義 10〉的官方範例，ECR 前綴換成 placeholder）。
  - `tenant-runtimeclass-and-nodes.yaml`：runtimeClassName 依 tier、節點選擇限自己租戶、禁 nodeName。
  - `tenant-host-isolation.yaml`：共享池 hostNetwork/hostPID/hostIPC/hostPath/hostPort、privileged 限 kata 或專屬節點。
  - `tenant-kata-annotations-and-svc.yaml`：禁 `io.katacontainers.*` annotation、禁 NodePort/LoadBalancer Service。
  - 〈介面定義 10〉另有一列「`system:nodes` 群組不得自行設定 node-role 標籤」標示為 VAP-only 且 `[待實測]`——**未實作**（不適用 namespaceSelector 的租戶政策模型，需 cluster-scoped policy binding 到 nodes 資源；留待實作）。
- **CEL 已修正並經真叢集實測（2026-12-16，見 `VAP-FIX.md`）**：3 個 CEL 編譯失敗的 VAP（tenant-host-isolation、tenant-image-source、tenant-kata-annotations-and-svc）已修正——`flatMap`→`exists`＋`has(c.ports)` 守衛、正則 `\.`→`[.]`、三元 false 分支 `{}`→`[]`。`kubectl apply` 成功（RKE2 v1.37.3+rke2r1），4 條 tenant-* VAP 全在位、無編譯錯誤；實機拒絕測試（ns t-vapfix）6 項全數符合預期：hostNetwork、hostPort、Kata annotation、NodePort Service、無 digest 映像皆被對應政策拒絕，合法 Pod 通過。`docs/WORKPKG-IW.md`（2026-12-16）再補 tenant ns 實測：CREATE 帶 `io.katacontainers.config.hypervisor.vsock` 被拒、UPDATE annotate 被拒、對照組放行；Kata 4.x 前綴疑點排除（官方文件確認仍用 `io.katacontainers.config.*`）。
- **1.13c① `enable_annotations` 白名單註記（WORKPKG-LM，2026-12-16）**：1.13c DoD 另一半「Kata 設定 `enable_annotations` 只留必要項目」屬 Kata `configuration.toml` 層，依賴 1.12／WORKPKG-D 落地，**尚未執行**（IW 未解事項 1）。源碼查證（`docs/WORKPKG-AV.md`）：runtime-rs 的 `enable_annotations` 僅能開 `enable_iommu`／`kernel_params`／`kernel_verity_params`／`default_vcpus`／`default_memory`，**無法**用 annotation 覆蓋 hypervisor 設定——落地白名單時應以此為上限，並一併補 runtime-rs 實際消費 annotation 的執行層複核（IW 未解事項）。
- 未完成：「Kyverno 縮到 0 副本仍被拒」需 cluster 驗證（VAP 已 apply 在位，但未做該情境測試）。

### 1.18 Kyverno 政策：映像與專屬池
- DoD：非允許前綴或沒有 digest 的映像被拒；專屬池親和性注入；跨租戶的節點選擇被拒。
- 狀態：**完成（2026-12-16）**。
  - `policies/kyverno/tenant-images.yaml`：所有 `t-*` namespace 的 Pod，映像必須符合允許的 ECR 快取前綴（docker-hub|ghcr|quay|ecr-public|k8s|gitlab|azurecr|chainguard|mirror-public|platform-helpers）或 `tenants/<自己>/`，且以 `@sha256:<64hex>` 參照（含 initContainers，存在時才檢查）。**已改寫為 `policies.kyverno.io/v1alpha1` ValidatingPolicy（CEL）**，以 `matches()` 正則驗證（原 kyverno.io/v1 版本有 3 個 bug：非法 `context[0].default`、不存在的 `request.namespaceObject`、pattern 不支援 regex；修正紀錄見 `KYVERNO-CLI-TESTS.md`）。
  - `policies/kyverno/dedicated-mutate.yaml`：tier=dedicated 注入 tenant nodeAffinity 與 toleration；tenant 值改以 `request.object.metadata.namespace` 取得。
  - `policies/kyverno/dedicated-validate.yaml`：nodeSelector 只能指向自己租戶、禁 nodeName；同上 tenant 取值改法。
  - CLI 測試：legacy 版（Kyverno CLI v1.19.2）dedicated-mutate 2/2、dedicated-validate 3/3、tenant-images 4/4 全數通過；**CEL 遷移版（WORKPKG-HE，CLI v1.20.0 現行口徑）dedicated-mutate-cel 3/3、dedicated-validate-cel 5/5、tenant-images 9/9 全數通過**（見 `KYVERNO-CLI-TESTS.md`「v1.20 對齊」節，2026-12-16 WORKPKG-LV 對齊）。legacy 測試目錄 v1.20 無法載入、自 v1.20 排除。
- 未完成：真叢集（webhook）驗證；CEL 型政策僅經 CLI 實測。

### 1.20 Argo CD AppProject `tenants`
- DoD：sourceRepos 只限 ECR charts；destinations 只限 `t-*`；cluster-scoped 資源禁止；namespace 資源白名單。
- 狀態：**完成（骨架）**。`bootstrap/appproject-tenants.yaml`：sourceRepos 限 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com/charts/*`（placeholder）、destinations 限 `t-*`、clusterResourceWhitelist 空、namespaceResourceWhitelist 明列、附 tenant-deployer role。

## 檔案清單
```
bootstrap/root-app.yaml                  # 1.1 唯一手動 apply
bootstrap/applicationset-platform.yaml   # 1.2
bootstrap/appproject-tenants.yaml        # 1.20
platform/<26 個子目錄>/                  # 1.2（kustomization.yaml + placeholder；Phase 2 新增 velero、system-upgrade-controller、external-dns、usage-dashboard、opencost；DW 2026-12-16 實測 26 個）
policies/kyverno/                        # 1.17、1.18（4 個 legacy ClusterPolicy＋6 個 CEL 政策檔（4 條 `*-cel.yaml`＋tenant-images＋windows-validate）＋kustomization＋tests/（11 目錄 52 檔））
policies/vap/                            # 1.17a（4 組 VAP+Binding + kustomization；CEL 已修正，見 VAP-FIX.md）
```

## 相關狀態文件
- `STATUS-PHASE2.md`：Phase 2 platform manifests（2.1 velero、2.2 system-upgrade-controller、2.4 external-dns、2.5 usage-dashboard）骨架狀態與驗證記錄。
- `STATUS-PHASE2-OP.md`：1.44 OpenCost（platform/opencost）交付狀態。
- `VAP-FIX.md`：VAP CEL 編譯錯誤修正報告（含真叢集 apply 與拒絕測試記錄）。
- `KYVERNO-CLI-TESTS.md`：Kyverno CLI 測試案例與修正後結果（v1.19.2 歷史紀錄 20/20；**v1.20.0 現行口徑 45/45，見「v1.20 對齊」節**）。
- `VERIFY.md`：全 repo YAML 解析與 kustomize build 驗證記錄。

## 未解決事項
1. repoURL 佔位符（`REPLACE_OWNER`、`REPLACE_ACCOUNT`、`REPLACE_REGION`）待實際 repo/ECR 值回填。
2. ~~Kyverno CLI 測試案例（1.17 DoD 要求）未建立~~ → 已建立並全數通過（2026-12-16，見 `KYVERNO-CLI-TESTS.md`；歷史口徑 CLI v1.19.2，現行口徑 **v1.20.0**，WORKPKG-LV 已對齊）。
3. tcp-gateway ServiceAccount 的 NodePort/LoadBalancer 例外：Kyverno 與 VAP 皆難以在准入層按 SA 排除；規劃改由 chart 產生層／AppProject 處理或後續補細部政策（不確定）。
4. 〈介面定義 10〉的 `system:nodes` node-role 防偽造 VAP（標 [待實測]）未實作。
5. ~~Kyverno `request.namespaceObject` 變數、pattern regex 變數插入~~ → 已 CLI 實測並修正（2026-12-16）：kyverno.io/v1 無 `request.namespaceObject`（改 `request.object.metadata.namespace`）；v1 pattern 不支援 regex（tenant-images 改 CEL ValidatingPolicy）。五個測試目錄 20/20 通過（v1.19.2 歷史口徑）。**v1.20 對齊（WORKPKG-LV）**：legacy 4 政策已遷 CEL（WORKPKG-HE），v1.20.0 跑 7 目錄 45/45 全過；legacy 4 測試目錄自 v1.20 排除。**CI workflow 升級已完成（WORKPKG-LO，2026-12-16）**：`validate.yml` 雙版本並行（`kyverno` job v1.20.0 跑 7 目錄＋`kyverno-legacy` job v1.19.2 跑 legacy 4 目錄，合計 61/61）；`docs/CI.md`／`docs/INSTALL.md` 已同步。
6. ~~VAP CEL expression 仍需真叢集實測~~ → 已修正並經真叢集實測（2026-12-16，見 `VAP-FIX.md`）。仍保留：`lab/VAP-TEST.md` 修法 1 的表達式缺 `has(c.ports)` 守衛，建議同步更新。
7. Kyverno 集群內 webhook 事故（記錄於 `docs/結案報告-v2-2026-12-16.md` 事故表）：並行安裝期間 `mutate/validate.kyverno.svc-fail` 出現 no endpoints／502，admission fail-closed 阻塞 pod 建立；屬並行部署暫時狀態，腳本已改為 apply 失敗不中斷、靠下一輪重試。教訓：展示或寫入類操作前先確認 Kyverno pod 健康（見 `docs/demo-guide.md`）。
8. 未 push、未 apply（依範圍限制；VAP 已於 lab 集群 apply 驗證，但 repo 本身未 push）。
