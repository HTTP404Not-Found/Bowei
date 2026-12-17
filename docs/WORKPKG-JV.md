# WORKPKG-JV：Kyverno 現況定稿 — 政策 READY 狀態、legacy 殘餘、矩陣建議

> 日期：2026-12-16（Asia/Taipei；集群量測時點 17:25–17:35 CST／09:25–09:35 UTC）
> 範圍：**唯讀**集群盤點＋repo 狀態彙整＋本檔（新檔）。未修改任何集群物件（dry-run 均為 server-side、已確認為非落地）；未刪除或搬移任何檔案；未寫入任何金鑰。
> KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1，5 節點全 Ready）。
> 上游證據鏈：【GF】BL-062 根因診斷→【GW】第九版審核→【HR】1.16 DoD 逐項對照（16:44）→【HS】windows-validate 遷 CEL（16:31）→【HE】4 條 legacy 遷 CEL＋tests（17:34，本包量測時剛落地）→【IP】system-nodes-identity VAP（17:06）→**【JV】本包定稿**。

---

## 一、結論

1. **HE 已完成**：4 條 legacy ClusterPolicy（dedicated-mutate／dedicated-validate／shared-pool-mutate／shared-pool-validate）已在 repo 遷為 CEL 政策（`*-cel.yaml`，`policies.kyverno.io/v1`），24 條 CLI 斷言全過（v1.20.0）、`kubectl kustomize` BUILD OK。**但未 apply 到集群**——HE 明屬 owner 決策範圍。
2. **HR 已完成**（1.16 DoD 逐項對照＋stale PDB 清除）；**HS 已完成**（windows-validate repo 層遷 CEL）。**HR／HS 都不需重做**；剩餘工作不在它們，見 §四。
3. **集群現況（本包實測）**：legacy 4 條仍全部 `READY=False`（reason=Unsupported，v1.20 硬性不執行）；集群上 CEL 政策**僅 `tenant-images`（READY=true）＋0 條 MutatingPolicy**；`windows-validate` 集群 NotFound。**mutation gap 仍未關閉**（`kyverno-resource-mutating-webhook-cfg` 含 0 個 webhook）——這是目前 Kyverno 面唯一的實質 enforcement 缺口，HE 的 CEL MutatingPolicy 是解，但未落地。
4. **矩陣建議**（僅建議，本包不改 STATUS-MATRIX）：
   - **1.16 維持「部分」**（與 ET／GW／HR 裁決一致）：DoD 第 1 項（3 副本釘控制節點）物理不可行（控制節點 CPU requests 98%、剩 25m＜100m/副本），屬 owner 裁決（修訂 DoD 或擴容）；第 2、3 項配置 satisfied、主動測試待 Quiet window。
   - **1.17 維持「完成」**：DoD 原文為「共享池 mutate 與 validate 全部有 Kyverno CLI 測試案例並通過」——CLI 層已達成（legacy v1.19.2 通過＋HE CEL v1.20 通過）；集群 enforcement 缺口另以 BL-062 追蹤，不在 1.17 DoD 字面內。
   - **1.18 建議「完成」→「部分」**：DoD 三項中「專屬池親和性注入」在集群**未生效**（legacy mutate READY=False、HE 的 MutatingPolicy 未 apply）；「映像前綴／digest 被拒」已由 tenant-images 真集群生效（【HF】實測）；「跨租戶節點選擇被拒」由 VAP `tenant-runtimeclass-and-nodes` 真集群生效。matrix 現列備註「真叢集 webhook 驗證未完成」与此一致——但「專屬池親和性注入」是 DoD 明列項目，集群未生效即未達 DoD。若 owner 採「VAP-only、Kyverno 只留 mutation」路線且暫不落地 mutation，1.18 亦應標「部分」＋缺口註記。
   - **1.17a 可升等評估**：【IP】已補 `system-nodes-identity` VAP（F 包残留缺口 #1「system:nodes 防偽造未實作」已解，10/10 真集群實測）；1.17a 残留三缺口中兩缺（tcp-gateway SA 例外、apply -k 報錯）仍在。屬矩陣審核包範圍，本包僅提示。
5. **是否還需 HR／HS**：**不需要**。HR、HS、HE 三份報告均已落地且互不重疊；HE 補上了 HR §四-1（BL-062）與 GF §3.2 所指「需另開工作包」的遷移本体。剩餘缺口全部歸屬：owner 拍板（BL-062 處置、1.16 DoD 修訂）、部署落地包、CI 升級包——見 §四。

---

## 二、證據

### 2.1 集群政策盤點（2026-12-16 17:25–17:31 CST／09:25–09:31 UTC 實測）

**legacy ClusterPolicy（`kyverno.io/v1`）— 4 條全 READY=False**：

```
$ kubectl get clusterpolicies
NAME                   ADMISSION   BACKGROUND   READY   AGE   MESSAGE
dedicated-mutate       true        true         False   11h   policy is not enforced: legacy kyverno.io policies are no longer supported, ...
dedicated-validate     true        true         False   11h   （同上）
shared-pool-mutate     true        true         False   11h   （同上）
shared-pool-validate   true        true         False   11h   （同上）
```

與【GF】§2.1（08:00 UTC）比對：清單、condition、AGE 连续，其間**无人改動集群政策**（HE 亦聲明未改集群）。`windows-validate`：`kubectl get clusterpolicy windows-validate` → **NotFound**（repo 有、從未部署，GF §1.4 確認）。

**CEL 政策（`policies.kyverno.io`）**：

```
$ kubectl get validatingpolicies.policies.kyverno.io
NAME            AGE   READY
tenant-images   11h   true          ← 集群上唯一 READY 的 Kyverno 政策

$ kubectl get mutatingpolicies.policies.kyverno.io
No resources found                     ← mutation 面零政策（HE 的 2 條 MutatingPolicy 未落地）
```

**原生 VAP（不屬 Kyverno 但為現行 enforcement 主體）**：8 條全有 Binding、`validationActions: [Deny]`——`ebs-csi-node`、`safe-upgrades.gateway.networking.k8s.io`、`system-nodes-create-only`、`system-nodes-identity`（【IP】新增，22m AGE）、`tenant-host-isolation`、`tenant-image-source`、`tenant-kata-annotations-and-svc`、`tenant-runtimeclass-and-nodes`。

**webhook 面**：

| 項 | 實測 | 判定 |
|---|---|---|
| `kyverno-resource-mutating-webhook-cfg` | **0 個 webhook**（key 不存在） | mutation gap 仍在（與 HR §2.2 一致） |
| `kyverno-resource-validating-webhook-cfg` | `protect-generation-labels`＋`vpol.validate.kyverno.svc-fail`，failurePolicy 全 **Fail** | tenant-images CEL 執行路徑健康、fail-closed |
| 其餘 Kyverno webhook cfg | 租戶路徑全 Fail；`kyverno-ttl`／`kyverno-verify` 為 Ignore（Kyverno 內部，非政策路徑） | 與 HR §2.2 盤點一致 |

**控制器**：4 個 Deployment 全 v1.20.0（admission×2、background×1、cleanup×1、reports×1，共 5 Pod 全 1/1 Running 於 worker；admission PDB MIN=1 為 HR 清除 stale PDB 後僅存者）。集群 5 節點全 Ready。

### 2.2 Repo 狀態（`hwyuan-gitops/policies/kyverno/`）

| 檔 | apiVersion／kind | 狀態 |
|---|---|---|
| `dedicated-mutate.yaml` 等 legacy 4 檔 | `kyverno.io/v1` ClusterPolicy | 保留（v1.20 不執行；HE 依「不刪檔」限制保留） |
| `dedicated-mutate-cel.yaml`、`shared-pool-mutate-cel.yaml` | `policies.kyverno.io/v1` **MutatingPolicy** | 【HE】新增（17:05），未部署 |
| `dedicated-validate-cel.yaml`、`shared-pool-validate-cel.yaml` | `policies.kyverno.io/v1` **ValidatingPolicy** | 【HE】新增，未部署 |
| `tenant-images.yaml` | `policies.kyverno.io/v1alpha1` ValidatingPolicy | 【GB】真實 ECR 值；**已部署且 READY=true**（【HF】generation 2） |
| `windows-validate.yaml` | `policies.kyverno.io/v1alpha1` ValidatingPolicy | 【HS】遷移完成；**未部署**（集群 NotFound） |
| `kustomization.yaml` | — | 【HE】增列 4 個 `-cel`（17:25）；legacy 條目保留 |

⚠️ **注意**：kustomization 現在同時含 legacy 4＋CEL 5 條目——未来若走 `apply -k` 整目錄，會同時重建 legacy READY=False 物件（狀態噪音，GF §3.6 已预警）。部署包應只 apply CEL 檔或先清理 legacy 條目（清理屬 owner 核准後動作，HE §4.6）。

### 2.3 本包實測驗證（唯讀）

**server-side dry-run（非落地，已用 `kubectl get` 確認零持久化）**：

```
$ kubectl apply --dry-run=server -f policies/kyverno/{dedicated-mutate,dedicated-validate,shared-pool-mutate,shared-pool-validate}-cel.yaml
mutatingpolicy.policies.kyverno.io/dedicated-mutate-cel   created (server dry run)   ✅
validatingpolicy.policies.kyverno.io/dedicated-validate-cel created (server dry run) ✅
mutatingpolicy.policies.kyverno.io/shared-pool-mutate-cel created (server dry run)   ✅
validatingpolicy.policies.kyverno.io/shared-pool-validate-cel created (server dry run) ✅
$ kubectl apply --dry-run=server -f windows-validate.yaml
validatingpolicy.policies.kyverno.io/windows-validate created (server dry run)       ✅
```

→ **HE 4 檔＋HS 1 檔全數可被集群 API server 與 Kyverno v1.20 接受**，落地技術障礙為零；剩純 owner 拍板＋部署流程。

**`kubectl kustomize policies/kyverno` → BUILD OK**（10 資源）。

**CLI 測試矩陣（本包重跑，11 個測試目錄）**：

| 測試目錄 | CLI v1.19.2（CI 釘版） | CLI v1.20.0（HE scratch） |
|---|---|---|
| dedicated-mutate／dedicated-validate／shared-pool-mutate／shared-pool-validate（legacy 4 套） | ✅ 2＋3＋3＋8 全過 | ❌ 無法載入（v1.20 拒 legacy 型） |
| dedicated-validate-cel | ✅ 5/5 | ✅ 5/5 |
| shared-pool-validate-cel | ✅ 12/12 | ✅ 12/12 |
| dedicated-mutate-cel／shared-pool-mutate-cel | ❌ **panic**（v1.19.2 不支援 MutatingPolicy 測試） | ✅ 3/3、4/4 |
| windows-validate（CEL） | ✅ 7/7 | ✅ 7/7 |
| tenant-images／tenant-images-configured | ✅ 9/9、5/5 | ✅ 9/9、5/5 |

→ 與 HE §3 記錄一致（本包獨立重跑確認）。**結論：不存在單一亮版 CLI 可跑全部目錄**——CI 升級 v1.20 時必須排除 legacy 4 目錄（或過渡期雙版本並跑），HE §4.3 已列为 CI 工作包事項。

### 2.4 上游報告時效確認

| 報告 | 落地時間 | 本包判定 |
|---|---|---|
| WORKPKG-GF | 16:04 | 根因診斷仍為權威；其 §3.2「遷移需另開工作包」已由 HE 補上 |
| WORKPKG-HR | 16:44 | 1.16 DoD 對照仍有效；§四-1（BL-062 待拍板）由 HE 部分推進（repo 層完成、部署待拍板） |
| WORKPKG-HS | 16:31 | windows-validate repo 遷移有效；部署仍未做（本包確認集群 NotFound） |
| WORKPKG-HE | **17:34**（本包量測期間剛落地） | 4 條 legacy 遷移完成；未部署；§4 未解決事項與本包 §四一致 |
| WORKPKG-IP | 17:06 | system-nodes-identity VAP 已上集群（本包實測 8 條 VAP 含之） |

---

## 三、legacy 残余盤點（定稿表）

| 資產 | repo | 集群 | READY | 處置建議 |
|---|---|---|---|---|
| dedicated-mutate（legacy） | 保留 | 存在 | **False**（Unsupported） | owner 確認後刪除集群物件＋repo 檔（HE §4.6） |
| dedicated-validate（legacy） | 保留 | 存在 | **False** | 同上；CEL 版已備（dry-run ✅） |
| shared-pool-mutate（legacy） | 保留 | 存在 | **False** | 同上；CEL MutatingPolicy 已備——**落地即關閉 mutation gap** |
| shared-pool-validate（legacy） | 保留 | 存在 | **False** | 同上；CEL 版已備 |
| windows-validate（2.17） | CEL 版（HS） | **NotFound** | — | 部署包一併 apply（dry-run ✅）；或確認 Windows 准入非现阶段需求後正式退役 |
| tenant-images | CEL（v1alpha1） | 存在 | **True** | 維持；apiVersion 可後續統一 v1（HE §4.4） |
| 4×`*-cel.yaml`＋tests | 新增 | **未部署** | — | owner 拍板→部署（先 Audit/dry-run 觀察再 Deny） |
| VAP 8 條 | — | 部署、全 Deny | — | 與 CEL validate 雙軌重疊处置屬 owner（HE §4.2） |

---

## 四、未解決事項（移交）

1. **BL-062 最終拍板（owner）**：三選一——(a) 落地 HE 的 4 條 CEL（mutation gap 關閉，validate 與 VAP 雙軌並存）；(b) VAP-only 路線：validation 留 VAP、只落地 2 條 MutatingPolicy、退役 2 條 validate CEL；(c) 全退役＋僅 VAP（mutation 缺口永久接受，不建議——1.18 DoD「專屬池親和性注入」會落空）。GF §3.1 建議 (b)。
2. **部署落地包（拍板後）**：apply 选定 CEL 政策（建議先 `validationActions: [Audit]` 或 dry-run 觀察窗）；同步清理集群 legacy 4 物件（READY=False 噪音）；windows-validate 一併决定。
3. **1.16 DoD 第 1 項裁決（owner）**：修訂 DoD 接受「admission 2＋background 1 worker 分佈」（零工成本，集群／repo 已一致）或擴容控制節點後恢復釘選（HR §四-2）。
4. **CI 升級包**：kyverno CLI v1.19.2→v1.20.0、排除 legacy 測試目錄（或過渡雙版本）、同步 `KYVERNO-CLI-TESTS.md`／`docs/CI.md`／`docs/INSTALL.md`／README 釘版敘述（HE §4.3、GF §3.6）。
5. **fail-closed 主動測試＋控制節點停機測試**：仍需 Quiet window（HR §四-3／-4 程序已记录；平行 agent 活躍時不可執行）。
6. **apiVersion 統一**：`v1alpha1`（tenant-images、windows-validate）→ `v1`（HE 4 檔），非阻塞。
7. **tcp-gateway SA NodePort 例外**：legacy 即未實現、HE 維持相同行為；1.17a 残留缺口，屬後續工作包。
8. **Argo CD 0 Application**：GitOps 管線未接入，上述任何集群落地皆為手動 apply；接入屬其他工作包（HR §四-5）。

---

*本報告由 WORKPKG-JV 產出；所有集群指令加 `--request-timeout=20s`（dry-run 30s）；dry-run 後以 `kubectl get` 確認零持久化；未寫入任何金鑰；未刪除或搬移任何檔案；同一步驟失敗未超過 3 次。*