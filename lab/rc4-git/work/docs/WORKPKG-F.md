# 工作包 F：准入政策與租戶層（hwyuan-gitops）

- 日期：2026-12-16
- 對應：`docs/WORK-BREAKDOWN-REMAIN.md`〈F〉節——任務 1.17a VAP（4h）、1.18 Kyverno 映像與專屬池政策（3h）、1.20 AppProject tenants（2h）
- 範圍：僅 `policies/` 與本文件；未改任何政策檔（現況已收斂，見下）

## 任務狀態總表

| 任務 | 狀態 | 摘要 |
|---|---|---|
| 1.17a VAP | ✅ 已 apply＋真叢集實測 | 4 條 tenant-* VAP 全在位；實機拒絕測試 6 項通過（`VAP-FIX.md`）。残留缺口見下 |
| 1.18 Kyverno（dedicated-*、shared-*、tenant-images） | ✅ CLI 全通過＋已部署 | 修正 A／B／C 已套用（經使用者授權）；20/20 tests passed；政策已在集群（含 CEL ValidatingPolicy READY=true） |
| 1.20 AppProject tenants | ⚠️ 檔存在、未驗證 | `bootstrap/appproject-tenants.yaml` 就緒；ECR 佔位符未回填；lab 集群無 ArgoCD 可驗 |

## ① 1.17a VAP 實際狀態（已確認）

**集群實況（RKE2 v1.37.3+rke2r1，2026-12-16 以 `kubectl get` 確認）：**

- ValidatingAdmissionPolicy：`tenant-host-isolation`（4 validations）、`tenant-image-source`（1）、`tenant-kata-annotations-and-svc`（2）、`tenant-runtimeclass-and-nodes`（4）——全在位、無編譯錯誤，且各有對應 binding（原孤兒 binding 已指向真實政策）。
- 實測紀錄見 `VAP-FIX.md`：apply 成功＋ns `t-vapfix` 拒絕測試 6 項全數符合預期（hostNetwork、hostPort、Kata annotation、NodePort Service、無 digest 映像皆被對應政策拒；合法 Pod 通過）。

**`has(c.ports)` 建議已對到原檔（確認完成）：**

- `VAP-FIX.md` §1 的建議（`VAP-TEST.md` 修法 1 缺 `has(c.ports)` 守衛）已落入原檔 `policies/vap/tenant-host-isolation.yaml`：
  ```cel
  object.spec.containers.exists(c,
    has(c.ports) && c.ports.exists(p, has(p.hostPort) && p.hostPort > 0))
  ```
- 即「原檔已修過」屬實，**本次无需再改政策檔**。`lab/VAP-TEST.md` 在可寫範圍外，其修法 1 的同步更新留待 lab 維護者（已在 VAP-FIX.md 未解事項 #3 記錄）。

**1.17a 残留缺口：**

1. `system:nodes` 節點偽造防偽造一條未實作（WORK-BREAKDOWN 原有標記；現 4 條 VAP 均無此規則）。
2. tcp-gateway ServiceAccount 的 NodePort/LB 例外未解（VAP 無法依 `request.userInfo` 排除特定 SA；原檔註解已標記）。
3. `kubectl apply -f policies/vap/` 整目錄仍会对 `kustomization.yaml` 報錯——gitops 端須用 `kubectl apply -k` 或列檔（VAP-FIX.md 未解事項 #1）。

## ② tenant chart ↔ policies 接口整理

租戶層資源由 `hwyuan-charts/charts/tenant`（任務 1.19）產出；政策端依賴以下介面：

| 接口 | tenant chart 端 | 政策端依賴 | 一致性 |
|---|---|---|---|
| namespace 名稱 | `t-<tenant>`（`_helpers.tpl` `tenant.name`，可用 `name` 覆寫） | 所有政策以 `t-*` 過濾（kyverno `namespaces: ["t-*"]`；tenant-images CEL `startsWith('t-')`） | ✅（覆寫 `name` 為任意值時會落出 `t-*` 過濾範圍——約定不可覆寫成非 t-* 值） |
| 租戶標籤 | `platform.hwyuan.uk/tenant: <tenant>`（`tenant.labels`） | VAP `matchConstraints.namespaceSelector` 以 `platform.hwyuan.uk/tenant Exists` 錨定；GlobalNetworkPolicy 以同標籤選 ns | ✅ |
| **tier 標籤** | **chart 未產出 `platform.hwyuan.uk/tier`** | `dedicated-mutate`／`dedicated-validate` 以 `namespaceSelector: tier=dedicated` 錨定；VAP tier 變數讀 `labels['platform.hwyuan.uk/tier']`（shared 規則 depend 此值） | ⚠️ **缺口**：tier 标签须由外部（portal-api 或部署流程）注入，chart 本身不產；未注入時 tier 變數為空字串，shared/dedicated 規則均不觸發（VAP 側安全地不動作，但 dedicated 隔離形同未启用） |
| PSA | `pod-security.kubernetes.io/enforce: privileged`（實際把關交給 Kyverno＋VAP） | 政策端即 sole enforcement | ✅ 設計一致 |
| 映像來源 | generic-app（1.24）／租戶映像推送至 ECR | `tenant-images`：允許前綴＝平台快取 mirror 10 種 repo 或 `tenants/<自己>/`，且必須 `@sha256:` 64-hex digest；`tenant-image-source` VAP 同语义 | ✅ 接口定義一致；ECR 帳號／區域為佔位符（見 ③） |
| runtimeClass | chart 不設定 | shared 池：必須 `kata`（VAP 拒其他值；Kyverno mutate 補注入）；dedicated：不得自行指定 | ✅ |
| 節點選擇 | chart 不設定 | `dedicated-mutate` 注入 `node-restriction.kubernetes.io/tenant=<租戶>` 親和性＋toleration；VAP 拒跨租戶 nodeSelector 與 `nodeName` | ✅ |
| 網路 | chart 產 NetworkPolicy＋Calico GlobalNetworkPolicy（IMDS／SMTP 封鎖） | 政策層不重覆管網路（VAP 只管 hostNetwork/hostPort 等隔離面） | ✅ 分工明確 |
| ResourceQuota/LimitRange | chart 產出（數值由 portal-api 注入，1.53） | 政策不管配額 | ✅ |

**接口層唯一實質缺口：`platform.hwyuan.uk/tier` 標籤的來源未在 repo 內定義**（tenant chart 不產、無文件指明誰打）。建議：在 tenant chart `tenant.labels` 加 `platform.hwyuan.uk/tier`（值由 values 传入、portal-api 注入），或至少文件明確定義注入方。此屬 hwyuan-charts 範圍，超出本工作包可寫路徑，僅記錄。

## ③ 1.20 AppProject tenants 狀態

- `bootstrap/appproject-tenants.yaml` 就緒：sourceRepos 限 ECR charts、destinations 限 `t-*`、`clusterResourceWhitelist: []`、namespace 資源白名單 10 種、`tenant-deployer` role 最小權限。
- **缺口 1**：`REPLACE_ACCOUNT`／`REPLACE_REGION` 佔位符未回填（待 Terraform 產出 ECR 後回填；需與 `tenant-images` CEL 正则内的同組佔位符一致回填）。
- **缺口 2**：lab 集群未安裝 ArgoCD（無 `argoproj.io` CRD），無法在集群驗證 AppProject 行為；DoD 項目标記「待 ArgoCD 部署後實測」。

## 驗收

- 本文件存在：`docs/WORKPKG-F.md` ✅
- yq 驗所有政策檔：見下方「yq 驗證結果」段（本次交付執行通過）。
- Kyverno CLI 重跑（本次交付實測）：5 個測試目錄 **20 passed / 0 failed**（dedicated-mutate 2、dedicated-validate 3、shared-pool-mutate 3、shared-pool-validate 8、tenant-images 4）。

## yq 驗證結果

```
yq 逐檔解析 policies/ 全部 37 個 YAML（kyverno 32＋vap 5，含 tests/ 與 json/）：全數 OK、0 FAIL（2026-12-16 交付時實測）。
```
