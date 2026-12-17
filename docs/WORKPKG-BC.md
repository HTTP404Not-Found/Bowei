# WORKPKG-BC：VAP tenant-image-source 佔位字修正＋system:nodes 防偽造＋測試重跑

- 日期：2026-12-16（Asia/Taipei）
- 任務來源：WORKPKG-AW 叢集驗收問題 B（`tenant-image-source` 佔位字誤拒）＋ 1.17a system:nodes 防偽造
- 範圍：`hwyuan-gitops/policies/vap/`、`hwyuan-gitops/tests/vap/`（新增）、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、本檔
- 集群：RKE2 server v1.37.3+rke2r1（kubectl context `default`）；kyverno CLI v1.19.2

## 結論

1. **A（佔位字）已修**：`tenant-image-source` VAP 不再寫死 `REPLACE_ACCOUNT` 正則。ECR host 改為參數化
   （ConfigMap `tenant-image-source-params`，固定部署於 `kube-system`），CEL 守衛令「未填／佔位」時放行，
   填入真實 host 後才 enforcement。`parameterNotFoundAction: Allow` 令參數 CM 未部署時也不擋請求。
2. **B（system:nodes 防偽造）已補**：新增 VAP `system-nodes-create-only`——只有 `system:nodes` 群組的
   userInfo 可 CREATE Node 物件；VAP 原生 CEL 即可完成，**不需** matchConditions 降级写法。已套用真叢集，
   kubelet 注册不受影响（节点全 Ready）。
3. **C（測試）全過**：kyverno CLI 六目錄重跑 26/26 passed（結果已写入 KYVERNO-CLI-TESTS.md）；
   VAP 无法用 kyverno CLI 测，新增 `tests/vap/run-vap-tests.sh` 真叢集准入測試 **8/8 通過**。
4. yq 逐檔解析 `policies/vap/*.yaml`（7 檔）全 OK；`kubectl kustomize`（policies/vap、
   platform/validating-admission-policies）均 BUILD OK。

## 修改清單

| 檔案 | 動作 |
|---|---|
| `policies/vap/tenant-image-source.yaml` | 重寫：寫死正則→`paramKind: ConfigMap`＋CEL 守衛＋`paramRef.namespace: kube-system`＋`parameterNotFoundAction: Allow` |
| `policies/vap/tenant-image-source-params.yaml` | 新增：參數 ConfigMap（預設佔位字，admin 填真實 ECR host 即啟用 enforcement） |
| `policies/vap/system-nodes-create-only.yaml` | 新增：防偽造 VAP＋Binding（只攔 `CREATE` on `nodes`，expression：`"system:nodes" in request.userInfo.groups`，failurePolicy: Fail） |
| `policies/vap/kustomization.yaml` | resources 加入上列新檔（共 6 檔） |
| `tests/vap/run-vap-tests.sh`＋`tests/vap/README.md` | 新增：VAP 真叢集准入測試（8 情境）＋踩坑記錄 |
| `KYVERNO-CLI-TESTS.md` | 補「WORKPKG-BC 重跑」章節：26/26＋VAP 驗收結果 |

## 關鍵設計決定

1. **參數化而非改寫死正則**：ECR account/region 是部署期變數，寫死任何值都是另一種佔位字問題。
   CEL 守衛：`ecrHost == '' || ecrHost.contains('REPLACE')` 時放行所有合法前綴（docker-hub、ghcr、
   tenants/<tenant>/ 等＋digest 要求仍生效）；填真實 host 後才比對 ECR 路徑。
2. **`paramRef.namespace: kube-system`（重要踩坑）**：`paramKind: ConfigMap` 为 namespace-scoped；
   binding 未指 namespace 時，API server 以「被评估对象的 namespace」寻找参数→永远找不到→
   静默走 `parameterNotFoundAction`（实测：即使 expression=false 也放行）。参数 CM 固定放
   `kube-system` 並在 binding 明确指定，实测 6 情境全部如预期。
3. **`parameterNotFoundAction` 位置与取值**：本集群（RKE2 v1.37.3）该欄位位于 `spec.paramRef` 内、
   **必填**，支援值 `Deny`／`Allow`（上游部分版本为 `Fail`／`Ignore`）。选 `Allow`：未部署参数时
   fail-open 不挡租户，配合 CEL 守卫达成「未填不挡合法来源」。
4. **CEL map index 不用 `has()`**：`has(params.data['k'])` 编译报错（has() 不支援 map index）；
   直接索引对不存在 key 回传零值 `''`，守衛判断即可。server dry-run 会执行 CEL 编译，可当语法验证器
   （套用前已确认语法可用，符合任务要求）。
5. **system:nodes 只拦 CREATE**：kubelet 对 Node 的 UPDATE／status 心跳不受限；kubelet 凭證本身含
   `system:nodes` 群組，故其 CREATE（节点初次注册）也会通过。实测 impersonate
   `system:node:<name>`＋`system:nodes` 群組可过 VAP（之后被 RBAC node 授权挡下属预期第二层防护）。
6. **failurePolicy: Fail**：expression 仅查群組 membership，CEL 编译风险低；编译失败时挡 CREATE
   比放行伪造 Node 安全。【不確定】上游 API 版本间 parameterNotFoundAction 命名差异未逐一核对。

## 證據

### kyverno CLI 重跑（v1.19.2，2026-12-16）

```
shared-pool-validate => Test Summary: 8 tests passed and 0 tests failed
shared-pool-mutate   => Test Summary: 3 tests passed and 0 tests failed
dedicated-mutate     => Test Summary: 2 tests passed and 0 tests failed
dedicated-validate   => Test Summary: 3 tests passed and 0 tests failed
tenant-images        => Test Summary: 4 tests passed and 0 tests failed
windows-validate     => Test Summary: 6 tests passed and 0 tests failed
```

### VAP 真叢集准入測試（tests/vap/run-vap-tests.sh，8/8）

```
PASS: S1 占位字参数→放行
PASS: S2 真实host+非ECR映像→拒绝
PASS: S3 合法ECR digest→放行
PASS: S4 别人租户路径→拒绝
PASS: S5 自己租户路径→放行
PASS: S6 参数CM删除+Allow→放行
PASS: N1 一般用户建Node→拒绝（VAP message：Node 物件只能由 system:nodes 群組（kubelet）建立；拒绝伪造 Node）
PASS: N2 system:nodes群組通過 VAP（RBAC 第二层挡下属预期）
结果：8 通过 / 0 失败
```

### 静态检查

- `yq` 7/7 档 OK（含 kustomization.yaml）
- `kubectl kustomize policies/vap` → BUILD OK；`kubectl kustomize platform/validating-admission-policies` → BUILD OK
- 修正版已套用真叢集：`kubectl get validatingadmissionpolicy` 含 `tenant-image-source`、`system-nodes-create-only`；
  4 节点全 Ready、`/readyz` ok

### 測試残留清理

bctest 命名之临时政策／binding／ns／ConfigMap 全数删除（脚本 trap cleanup）；正式参数 CM
`tenant-image-source-params`（kube-system）保留佔位值，等 admin 填真实 ECR host。

## 未解決事項

1. 正式参数 CM 仍为佔位值：集群目前对所有 tenant namespace 放行合法来源（设计如此），
   **需 admin 填入真实 ECR host/region 后才启用完整 enforcement**。
2. `policies/kyverno/tenant-images.yaml`（Kyverno 侧镜像政策）与其测试档仍含 `REPLACE_ACCOUNT`
   字样——属 kyverno 测试素材（非 VAP），不在本工作包范围；【不確定】是否需后续工作包处理。
3. system:nodes VAP 仅拦 CREATE；若需连 UPDATE 一并管制（防止他人改写 Node 物件），需另评估
   kubelet 自身 UPDATE 路径后再扩围。
4. VAP 在 repo 内无 kyverno 可执行测试（kyverno CLI 不测 VAP）；`tests/vap/run-vap-tests.sh`
   需真叢集 kubectl context 才能跑，CI 若无法连叢集则需人工执行。
5. 【不確定】`parameterNotFoundAction` 上游 API 版本差异（Fail/Ignore vs Deny/Allow）未逐一核对，
   本集群实测为 Deny/Allow。
