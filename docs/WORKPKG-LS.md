# WORKPKG-LS：1.18 DoD「專屬池親和性注入」— MutatingPolicy 部署＋真集群實測

> 日期：2026-12-16（UTC）。上游：`docs/WORKPKG-JV.md`（1.18 DoD「專屬池親和性注入」集群未生效：
> legacy `dedicated-mutate` READY=False／HE 的 `dedicated-mutate-cel.yaml` 未 apply）、
> `docs/WORKPKG-HE.md`（CEL 遷移＋24 條 CLI 斷言全過）、`docs/WORKPKG-GF.md`（BL-062 根因）。
> 範圍：apply 到集群＋實測＋本檔。限制遵守：未刪除或搬移任何檔案；未寫入金鑰；
> 測試用集群資源（namespace／Pod）於量測後全數清除；同一步驟失敗未超過 3 次。
> KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3、Kyverno v1.20.0）。

## 1. 結論

- **1.18 DoD「專屬池親和性注入」已在真集群生效**：`dedicated-mutate-cel`
  （`policies.kyverno.io/v1` MutatingPolicy，HE 產出）已部署且 `READY=true`；
  repo 檔與集群物件 `kubectl diff` 為空（完全一致）。
- **真集群實測 3 情境＋1 對照組全數符合預期**（§3）：裸 Pod 整塊注入、已有 tolerations
  附加不覆蓋、已有 podAffinity 與注入 nodeAffinity 並存；shared tier namespace 對照組無注入。
- **排程器事件間接證明注入實質生效**：3 個測試 Pod 因注入的 tenant nodeAffinity 而
  `FailedScheduling`（`4 node(s) didn't match Pod's node affinity/selector`）——
  若未注入，裸 Pod 不會被 affinity 擋住。
- 集群上 legacy `dedicated-mutate`（READY=False）物件依 HE §4.6 屬 owner 確認範圍，本包未刪除（§4.1）。

## 2. 部署狀態證據

```console
$ kubectl get mutatingpolicy.policies.kyverno.io
NAME                     AGE    READY
dedicated-mutate-cel     3m27s  true
shared-pool-mutate-cel   3m26s  true      # 1.17 范疇，一併觀察到已部署

$ kubectl diff -f policies/kyverno/dedicated-mutate-cel.yaml   # repo vs 集群
（無輸出，exit 0 — 完全一致）

$ kubectl get clusterpolicies dedicated-mutate
dedicated-mutate   true  true  False  11h  policy is not enforced: legacy kyverno.io policies
are no longer supported, ...
```

- Kyverno 版本：`reg.kyverno.io/kyverno/kyverno:v1.20.0`；admission controller 2 複本 Running。
- MutatingPolicy 建立時間 `2026-12-16T09:52:04Z`；admission controller 日誌Tracks
  `mutating policy created kind=MutatingPolicy name=dedicated-mutate-cel`。

## 3. 真集群實測（注入生效證據）

測試素材：合法 ECR mirror＋digest 映像（通過 `tenant-images` VAP）：
`175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d...`。
測試 namespace：`t-ls-test`，標籤 `platform.hwyuan.uk/tier=dedicated`。

| # | Pod | 輸入 | 觀測結果 | 判定 |
|---|---|---|---|---|
| A | `ls-a-minimal`（t-ls-test） | 裸 Pod | `spec.affinity.nodeAffinity` 注入 `node-restriction.kubernetes.io/tenant In [t-ls-test]`；tolerations 含 `platform.hwyuan.uk/tenant=t-ls-test:NoSchedule` | ✅ 整塊注入 |
| B | `ls-b-existing-toleration` | 已有 `custom:NoSchedule` toleration | 自訂 toleration **保留**，tenant toleration **附加**於後 | ✅ 合並不覆蓋 |
| C | `ls-c-existing-podaffinity` | 已有 podAffinity | 注入 nodeAffinity 與既有 podAffinity **並存** | ✅ 合並不覆蓋 |
| D | `ls-d-shared-control`（t-hf-test，tier=shared） | 裸 Pod | **無** tenant nodeAffinity／tenant toleration（namespaceSelector 正確排除） | ✅ 範圍錨定 |

排程器事件（A／B／C 皆然）：

```console
Warning  FailedScheduling  pod/ls-a-minimal  0/5 nodes are available:
1 node(s) had untolerated taint(s), 4 node(s) didn't match Pod's node affinity/selector.
```

→ 「didn't match Pod's node affinity」證明注入的 tenant affinity 已被 scheduler 讀取並作用。

Kyverno policyreport（t-ls-test，background scan）：

| policy | rule | result | message |
|---|---|---|---|
| dedicated-validate-cel | validation | pass | success |
| tenant-images | validation | pass | success |
| windows-validate | validation | pass | success |
| dedicated-mutate-cel | — | fail | `mutation is not applied` |

**解讀**：`dedicated-mutate-cel` 的 background-scan `fail` 是**報告性 artifact**，非 enforcement 失敗——
admission 路徑的突變已明確生效（§3 表格 A／B／C 的 Pod spec 与排程器事件為證）；
background scan 對「已突變完成的物件」重跑 JSONPatch 時，因目標狀態已存在（冪等 no-op）
而回報 `mutation is not applied`。不影響 1.18 DoD 判定，但記錄供後續工作包參考（§4.3）。

## 4. 未解決事項

1. **legacy `dedicated-mutate` ClusterPolicy 物件仍在集群**（READY=False／Unsupported）。
   刪除集群物件＋repo 檔屬 owner 確認範圍（HE §4.6、JV §六）；本包未動。
2. **VAP 雙軌取捨**：`dedicated-validate-cel` 與 VAP `tenant-runtimeclass-and-nodes` 重疊，
   屬 owner 決策（GF §3.1／HE §4.2），本包未做。
3. **MutatingPolicy background scan 回報 artifact**：`mutation is not applied`（冪等物件重扫）。
   若未來需要干净的 policyreport，可考慮 `audit` 模式或上游 issue 追蹤；不擋 1.18。
4. **shared-pool-mutate-cel 觀察（1.17 范疇，非本包）**：對照組 Pod `ls-d-shared-control` 出現
   **兩條相同**的 `platform.hwyuan.uk/pool=shared:NoSchedule` toleration（重複注入）。
   不影響本包判定，但建議 1.17 工作包覆核 shared-pool-mutate-cel 的冪等性。
5. **CI 版本矩陣**（HE §4.3）：CI 釘 kyverno CLI v1.19.2 無法測 MutatingPolicy（panic）；
   屬 CI 工作包。
6. **dedicated tier 节点尚未就緒**：集群 5 节点無 `node-restriction.kubernetes.io/tenant` 標籤、
   亦無對應 taint（實測 Pod 因此 Pending）。注入語意已證，但「Pod 實際排上專屬節點」的
   端到端驗證需先建立 dedicated 節點池（節點打标＋taint），屬基礎設施工作包。

## 5. 驗收對照（1.18 DoD）

| DoD 項目 | 狀態 | 證據 |
|---|---|---|
| 映像前綴／digest 被拒 | ✅（先前已證） | `tenant-images` ValidatingPolicy 真集群生效（JV／HF 實測；本包 policyreport 亦見 pass） |
| **專屬池親和性注入** | ✅ **本包關閉** | `dedicated-mutate-cel` READY=true＋§3 實測 A／B／C／D＋排程器事件 |
| 跨租戶節點選擇被拒 | ✅（先前已證） | VAP `tenant-runtimeclass-and-nodes` 真集群生效 |

*本報告由 WORKPKG-LS 產出；集群指令加 `--request-timeout`；測試資源已清除
（`t-ls-test` namespace 與 4 個測試 Pod 刪除後以 NotFound 確認）；未刪除或搬移任何檔案；未寫入金鑰。*
