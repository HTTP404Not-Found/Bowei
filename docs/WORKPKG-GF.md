# WORKPKG-GF — BL-062：Kyverno legacy ClusterPolicy 全部 READY=False 排查

> 日期：2026-12-16（UTC 07:55–08:05｜CST 15:55–16:05）
> 叢集：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1）
> 範圍：唯讀排查（kubectl／logs／kyverno CLI 測試／server-side dry-run PoC）＋本檔（新檔）
> 限制遵守：**只寫本檔；未刪除或搬移任何檔案；未修改任何叢集物件（PoC 僅 server-side dry-run，已確認為非落地）；同一步驟失敗 3 次即停手（本次各步驟皆第一次即成功，零失敗）；本檔不含任何金鑰。**
> 參考：`docs/BACKLOG.md`（BL-062）、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、`docs/WORKPKG-BW.md`、`docs/WORKPKG-CD.md`、`docs/WORKPKG-BC.md`、`docs/WORKPKG-EK.md`、`docs/kyverno-lab-notes.md`

## 1. 結論

1. **清單與 condition（4 個 legacy ClusterPolicy，全部 READY=False）**：`dedicated-mutate`、`dedicated-validate`、`shared-pool-mutate`、`shared-pool-validate` 的 Ready condition 皆為 `status=False`、`reason=Unsupported`、訊息 `policy is not enforced: legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io (see https://kyverno.io/docs/guides/migration-to-cel/)`（lastTransitionTime `2026-12-16T05:13:58Z`）。**不是** CRD 缺失、**不是** policy schema 驗證失敗、**不是** controller 掛掉或 webhook 打不出去。
2. **根因：Kyverno 執行版本 v1.20.0（chart 3.10.0）已移除 legacy `kyverno.io/*` 政策型別的執行支援，採「硬性拒絕執行、僅改寫 status」策略**。叢集實際運行 image 為 `reg.kyverno.io/kyverno/kyverno:v1.20.0`；`clusterpolicies.kyverno.io` CRD 仍在且 served（v1 storage、v2beta1），但 `deprecated=true`；Helm chart 渲染出的 RBAC 註解明寫 *kyverno-init replaces the stale Ready condition on legacy ClusterPolicy/Policy objects (see cmd/kyverno-init/legacy_status.go). Status only: spec stays read-only*。控制器日誌只有 deprecation warning，沒有其他錯誤。同時間 `tenant-images`（已改寫為 `policies.kyverno.io/v1alpha1` ValidatingPolicy）為 **READY=true**，證明叢集端 CEL 型政策可正常運作。
3. **實際生效面（重點）**：validation 面大多數規則已由 4 個租戶 ValidatingAdmissionPolicy（VAP，清單共 7 個：`tenant-runtimeclass-and-nodes`、`tenant-host-isolation`、`tenant-kata-annotations-and-svc`、`tenant-image-source`）實際以 `Deny` 執行；**但 mutation 面完全沒有任何替代機制**——`shared-pool-mutate`（注入 `runtimeClassName: kata`、nodeSelector `pool=shared`、toleration）與 `dedicated-mutate`（注入 tenant nodeAffinity、toleration）在 v1.20 完全不會執行，`t-*` namespace 的 Pod 目前不會被注入這些欄位。另有少數 validation 規則（`shared-pool-validate` 的 `node-selector-controlled`、`windows-validate` 全部）沒有 VAP 對應。
4. **`windows-validate`（任務 2.17）**：在 repo `policies/kyverno/kustomization.yaml` 內，但叢集 `kubectl get clusterpolicy windows-validate` → **NotFound**（從未建立）；它同屬 `kyverno.io/v1` 型，即使補 apply 也會 READY=False。
5. **處置：本包不改叢集**。legacy 型別在 v1.20 沒有任何開關可重新啟用；要「修」只能把 4 條政策改寫為 `policies.kyverno.io` 的 ValidatingPolicy／MutatingPolicy（或正式退役、把規則收斂到 VAP）。這會改變實際 enforcement 語意、且涉及 repo 政策檔改寫（超出本包「只寫 WORKPKG-GF.md」範圍），而 BL-062 狀態為「待 owner 拍板」——故本包交付**已驗證的診斷＋遷移建議＋PoC**（2 個代表政策的 CEL 版本已通過叢集 server-side dry-run 驗證，未落地），供後續工作包直接沿用。

## 2. 證據

### 2.1 叢集清單與 condition（2026-12-16 08:00 UTC 實測）

```console
$ kubectl get clusterpolicies
Warning: kyverno.io/v1 ClusterPolicy is deprecated and will be removed in a future release; migrate to ValidatingPolicy, MutatingPolicy, GeneratingPolicy or ImageValidatingPolicy (policies.kyverno.io), see https://kyverno.io/docs/guides/migration-to-cel/
NAME                   ADMISSION   BACKGROUND   READY   AGE   MESSAGE
dedicated-mutate       true        true         False   9h    policy is not enforced: legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io (see https://kyverno.io/docs/guides/migration-to-cel/)
dedicated-validate     true        true         False   9h    policy is not enforced: legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io (see https://kyverno.io/docs/guides/migration-to-cel/)
shared-pool-mutate     true        true         False   9h    policy is not enforced: legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io (see https://kyverno.io/docs/guides/migration-to-cel/)
shared-pool-validate   true        true         False   9h    policy is not enforced: legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io (see https://kyverno.io/docs/guides/migration-to-cel/)
```

condition 原始細節：

| 政策 | Ready | reason | generation | rules 數 | validationFailureAction | created | lastTransitionTime |
|---|---|---|---|---|---|---|---|
| dedicated-mutate | False | Unsupported | 1 | 1 | Audit（預設） | 2026-12-15T22:09:30Z | 2026-12-16T05:13:58Z |
| dedicated-validate | False | Unsupported | 1 | 2 | Enforce | 2026-12-15T22:09:31Z | 2026-12-16T05:13:58Z |
| shared-pool-mutate | False | Unsupported | 1 | 1 | Audit（預設） | 2026-12-15T22:09:31Z | 2026-12-16T05:13:58Z |
| shared-pool-validate | False | Unsupported | 1 | 7 | Enforce | 2026-12-15T22:09:31Z | 2026-12-16T05:13:58Z |

（四條 policies 均只有一個 condition：`Ready`；無其他 validation error condition。政策物件建立於 22:09Z、Ready 轉為 Unsupported 於 05:13Z，皆早於本次排查。）

### 2.2 根因佐證：v1.20 移除 legacy 執行（非 CRD／非驗證失敗）

| 查核點 | 實測 | 判定 |
|---|---|---|
| Kyverno 版本 | `kubectl -n kyverno get deploy kyverno-admission-controller -o jsonpath=...` → image `reg.kyverno.io/kyverno/kyverno:v1.20.0`；label `helm.sh/chart=kyverno-3.10.0`（`kyvernopre`、background、cleanup 亦皆 v1.20.0） | ✅ controller 正常、版本為 v1.20 |
| controller 狀態 | `kubectl -n kyverno get pods`：admission-controller ×2、background ×1、cleanup ×1、reports ×1 全 `1/1 Running`；4 個 Deployment READY 2/2、1/1、1/1、1/1 | ✅ 非 controller 故障 |
| CRD 是否存在 | `clusterpolicies.kyverno.io`：versions `v1`（served、storage）、`v2beta1`（served），兩者 `deprecated=true`（deprecationWarning 同上） | ✅ CRD 完好、非 CRD 缺失（排除 "no matches for kind"） |
| 政策 schema 驗證 | 4 條政策皆 generation=1、無 ValidationError condition；物件可正常讀寫（warning 僅為 deprecated 提示） | ✅ 非 validation failure |
| 控制器行為 | `platform/kyverno/manifests.yaml` RBAC 註解：`kyverno-init replaces the stale Ready condition on legacy ClusterPolicy/Policy objects (see cmd/kyverno-init/legacy_status.go). Status only: spec stays read-only.`；同檔含 `templates/hooks/pre-install-check-legacy-policies.yaml`（chart 3.10.0 的 pre-install/pre-upgrade legacy 政策檢查 hook） | ✅ chart 設計上「不執行、僅把 Ready 標為 False」 |
| 控制器 log | `kubectl -n kyverno logs deploy/kyverno-admission-controller` 只有週期性 deprecation warning（`kyverno.io/v1 ClusterPolicy is deprecated ... migrate to ValidatingPolicy...`），無其他錯誤 | ✅ 無隱藏錯誤 |
| CEL 政策可運行 | `validatingpolicy.policies.kyverno.io/tenant-images`：READY `true`（repo 為 `policies.kyverno.io/v1alpha1`，叢集以 `policies.kyverno.io/v1` 讀出；建立 2026-12-15T22:09:32Z） | ✅ 叢集 `policies.kyverno.io` 路徑正常 |
| 部署方式 | `kubectl -n kyverno get secret` 無 helm release secret（僅 TLS secrets）；Deployment 帶 `kubectl.kubernetes.io/last-applied-configuration` → 以 kustomize apply helm template 輸出（`platform/kyverno/kustomization.yaml` 僅 namespace+manifests），**helm hooks 不會執行**，故 pre-install legacy 檢查沒有擋下安裝 | ℹ️ 解釋為何 v1.20 能帶著 legacy 政策安裝 |
| 外部佐證 | Kyverno 1.20 公告（Nirmata 2026-11-12）：*Kyverno 1.20 makes CEL policy types the only engine and removes ClusterPolicy*；GitHub issue #16302：1.20 仍保留 legacy CRD served，但 *engine/admission/CLI paths return a hard error in 1.20* 遇到 legacy 型別 | ✅ 與叢集訊息一致 |

### 2.3 目前真正生效的准入政策（VAP／ValidatingPolicy）

`kubectl get validatingadmissionpolicies`：`ebs-csi-node`、`safe-upgrades.gateway.networking.k8s.io`、`system-nodes-create-only`、`tenant-host-isolation`、`tenant-image-source`、`tenant-kata-annotations-and-svc`、`tenant-runtimeclass-and-nodes`（後四者為租戶政策，皆有對應 ValidatingAdmissionPolicyBinding，`validationActions: [Deny]`、`failurePolicy: Fail`）。
Kyverno 側僅 `tenant-images` ValidatingPolicy（READY=true）在跑；Kyverno admission webhook（`kyverno-resource-validating-webhook-cfg` 的 `vpol.validate.kyverno.svc-fail`）仍註冊於 pods/workloads（排除 kube-system、kyverno），表示 webhook 路徑健康。

**legacy 規則 → 現行覆蓋對照（影響評估）**：

| legacy 規則 | 內容 | 現行 VAP／ValidatingPolicy 覆蓋 | 缺口判定 |
|---|---|---|---|
| `shared-pool-mutate`／mutate-shared-pool | 注入 runtimeClassName=kata、nodeSelector pool=shared、toleration | **無**（VAP 無 mutation 能力） | ⚠️ **缺口** |
| `dedicated-mutate`／inject-tenant-affinity | 注入 tenant nodeAffinity、toleration | **無** | ⚠️ **缺口** |
| `shared-pool-validate`／runtime-class-must-be-kata | 有值時必須=kata | `tenant-runtimeclass-and-nodes` 第 1 條（tier=shared 且 runtimeClassName≠kata 拒） | ✅ 等效 |
| `shared-pool-validate`／node-selector-controlled | nodeSelector 必須含 pool=shared | **無**（VAP 只查 dedicated 的 tenant label） | ⚠️ 缺口（輕微；需 mutation 配套才有意義） |
| `shared-pool-validate`／deny-nodename | 禁 nodeName | `tenant-runtimeclass-and-nodes` 第 4 條 | ✅ 等效 |
| `shared-pool-validate`／deny-host-namespaces | 共享池禁 hostNetwork/PID/IPC | `tenant-host-isolation` 第 1 條 | ✅ 等效 |
| `shared-pool-validate`／deny-hostpath | 共享池禁 hostPath | `tenant-host-isolation` 第 2 條 | ✅ 等效 |
| `shared-pool-validate`／deny-hostport | 共享池禁 hostPort | `tenant-host-isolation` 第 3 條（正確讀 `containers[].ports[].hostPort`） | ✅ VAP 較佳（legacy 規則本身有 bug，見 §3 第 5 點） |
| `shared-pool-validate`／deny-nodeport-loadbalancer | 租戶禁 NodePort/LB Service | `tenant-kata-annotations-and-svc` 第 2 條 | ✅ 等效 |
| `dedicated-validate`／node-selector-own-tenant-only | nodeSelector tenant 值＝自己租戶 | `tenant-runtimeclass-and-nodes` 第 3 條（有該 key 時須等於自己） | ✅ 大致等效（VAP 允許無 tenant key 的 nodeSelector） |
| `dedicated-validate`／deny-nodename | 禁 nodeName | `tenant-runtimeclass-and-nodes` 第 4 條 | ✅ 等效 |
| `tenant-images`（已遷 CEL） | 映像來源與 digest | 本身即 ValidatingPolicy（READY=true）＋ `tenant-image-source` VAP | ✅ 已覆蓋 |
| `windows-validate`（2.17） | Windows 容器准入 | **無**（政策不在叢集） | ⚠️ **缺口** |

補充：`kubectl get ns t-fb-test --show-labels` → `platform.hwyuan.uk/tier=shared`、`platform.hwyuan.uk/tenant=fb-test`；`kubectl get pods -n t-fb-test` → **0 個 Pod**。目前沒有任何租戶 Pod 在跑，故以上缺口目前無立即 blast radius，但下一個租戶 Pod 建立時就會踩到「無 mutation」的事實。

### 2.4 Repo 狀態與 kyverno CLI 測試（唯讀重跑，CLI v1.19.2）

- `hwyuan-gitops/policies/kyverno/`：`kustomization.yaml` 列 6 個資源——`dedicated-mutate.yaml`、`dedicated-validate.yaml`、`shared-pool-mutate.yaml`、`shared-pool-validate.yaml`（以上皆 `apiVersion: kyverno.io/v1` ClusterPolicy）、`tenant-images.yaml`（`policies.kyverno.io/v1alpha1` ValidatingPolicy）、`windows-validate.yaml`（`kyverno.io/v1`）。`platform/kyverno-policies/kustomization.yaml` 直接引用 `../../policies/kyverno`。
- `kyverno test tests/*`（CLI `~/.local/bin/kyverno` **v1.19.2**）：7 個目錄 **31 tests passed / 0 failed**（dedicated-mutate 2、dedicated-validate 3、shared-pool-mutate 3、shared-pool-validate 8、tenant-images 4、tenant-images-configured 5、windows-validate 6）。即：**政策在 v1.19.2 CLI 語意下全數通過，但叢集 v1.20 不執行 legacy 型別**——這就是 BW／CD 觀察到 READY=False 而測試卻全綠的原因。
- `KYVERNO-CLI-TESTS.md` 第 8 行已記載：v1.20 實測報錯 `Kyverno v1.20 removed execution of legacy kyverno.io policy types`，故 CLI 固定 1.19.2；`docs/CI.md`、`docs/INSTALL.md` 同步註明此限制。

### 2.5 遷移可行性 PoC（server-side dry-run，未落地）

於 scratch 目錄（`~/.hermes/profiles/mian/cache/scratch/gf-poc/`，非 repo）試寫 2 個代表政策的 `policies.kyverno.io/v1` CEL 等價版本，僅執行 `kubectl apply --dry-run=server`：

| PoC 檔 | 對應 legacy 政策 | 做法 | dry-run 結果 |
|---|---|---|---|
| `dedicated-validate-vpol.yaml` | dedicated-validate（2 rules） | `ValidatingPolicy`：`matchConstraints.namespaceSelector.matchLabels.platform.hwyuan.uk/tier=dedicated`＋`resourceRules` pods CREATE/UPDATE；`variables.tenant=request.object.metadata.namespace`；2 條 CEL 驗證 | `validatingpolicy.policies.kyverno.io/gf-poc-dedicated-validate created (server dry run)` ✅ |
| `dedicated-mutate-mpol.yaml` | dedicated-mutate（1 rule） | `MutatingPolicy`：同 matchConstraints；`mutations[].patchType: JSONPatch`＋`jsonPatch.expression` 以 `Object.spec{...}` 建 nodeAffinity | `mutatingpolicy.policies.kyverno.io/gf-poc-dedicated-mutate created (server dry run)` ✅ |

驗證後以 `kubectl get validatingpolicy.policies.kyverno.io gf-poc-dedicated-validate` 與 `kubectl get mutatingpolicy.policies.kyverno.io gf-poc-dedicated-mutate` 確認皆 `NotFound`（**未落地、叢集零變更**）。這證明：① `policies.kyverno.io/v1` 的 ValidatingPolicy／MutatingPolicy 在此叢集可通過叢集 API server schema 與 Kyverno policy 驗證；② legacy 的 `pattern`／`patchStrategicMerge` 需改寫為 CEL（驗證用 expression、突變用 JSONPatch 或 ApplyConfiguration），並非換 apiVersion 就能直譯。

## 3. 未解決事項與建議

1. **BL-062 待 owner 拍板（本包不代決）**：建議方向為「**VAP 作為 validation 主體；Kyverno 只保留 mutation 的 CEL 政策**」。理由：VAP 已實際以 Deny 執行且覆蓋多數 validation 規則；Kyverno 若再把 validation 四條全遷 CEL，會形成兩套重複規則、語意漂移與維護成本。若 owner 偏好「全 Kyverno CEL」，亦可將上表 validation 規則如法遷成 ValidatingPolicy（但需接受與 VAP 並存的雙軌）。
2. **實際遷移需另開工作包**（本包範圍僅允許寫 `docs/WORKPKG-GF.md`，未動 repo 政策檔）。建議步驟：
   - 將 `dedicated-mutate.yaml`、`shared-pool-mutate.yaml` 改寫為 `policies.kyverno.io/v1` `MutatingPolicy`（JSONPatch/ApplyConfiguration；**合併**既有 affinity／nodeSelector／tolerations，不可覆蓋租戶既有設定——PoC 為求簡化僅驗證 schema，正式版需寫保留邏輯並補 kyverno CLI v1.20 測試）；
   - 將 `dedicated-validate.yaml`、`shared-pool-validate.yaml` 二擇一：退役（由 VAP 承接）或改寫為 ValidatingPolicy（`matchConstraints.namespaceSelector` 可直接表達 tier 過濾；`validationActions: [Deny]`）；
   - 同步更新 `policies/kyverno/tests/`（CEL 測試格式不同，`kyverno` CLI 需改用 **v1.20** 才能執行 CEL 型別；現行 v1.19.2 測試語意不再適用）；
   - apply 後驗證 `kubectl get clusterpolicies`（應為空或移除 legacy 物件）與 `kubectl get validatingpolicies,mutatingpolicies.policies.kyverno.io` 的 `READY=True`；建議先以 `--dry-run=server` 及暫時 `validationActions: [Audit]` 觀察後再切 Deny。
3. **mutation 缺口未關（最高優先）**：目前 `t-*`（shared/dedicated）Pod 不會被注入 `runtimeClassName: kata`、pool nodeSelector、toleration、tenant affinity；VAP 的 `tenant-runtimeclass-and-nodes` 只在「已設 runtimeClassName 且不是 kata」時才擋，未設則放行 → 共享池 Pod 可在非 kata runtime 起跑。現時 `t-fb-test` 無 Pod（無立即影響），但這是 DoD 1.17／1.18 的實質缺口，建議 owner 先就這兩個 `mutating` 政策拍板。
4. **`windows-validate`（2.17）**：repo 有、叢集 NotFound、且為 legacy 型 → 若 Windows 准入是必要 DoD，需一併遷 CEL＋部署（無 VAP 替代）。另 `shared-pool-validate` 的 `node-selector-controlled` 無 VAP 對應，若採 VAP-only 路線需在 `tenant-runtimeclass-and-nodes` 或新 VAP 補一條，或確認 mutation 已強制 nodeSelector 後接受。
5. **legacy 規則本身有 bug，不可原樣直譯**：`shared-pool-validate.yaml` 第 142 行 `deny-hostport` 讀 `request.object.spec.containers[].securityContext.hostPorts`——Pod v1 API 無此欄位（hostPort 在 `containers[].ports[].hostPort`），該規則即使執行也永不觸發；VAP 版（`tenant-host-isolation` 註解）已改正。遷移時應以 VAP 的 CEL 寫法為基準，而非逐條翻譯 legacy YAML。
6. **文件／CI 同步**：CI 仍固定 kyverno CLI v1.19.2（因 repo 政策為 legacy）；遷移完成後應升 v1.20 並更新 `KYVERNO-CLI-TESTS.md`、`docs/CI.md`、`docs/INSTALL.md`、`hwyuan-gitops/README.md`。另 `platform/kyverno-policies/kustomization.yaml` 目前仍指向含 legacy 檔的目錄，下次 kustomize apply 只會再產生 READY=False 物件（無實害，但會持續製造狀態噪音），建議決策後一併清理 4 個 legacy ClusterPolicy 物件。