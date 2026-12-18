# VAP 叢集測試（WORKPKG-BC 新增）

本目录的測試針對 **ValidatingAdmissionPolicy**（kyverno CLI 無法測 VAP，見
`KYVERNO-CLI-TESTS.md`）。測試方式：在叢集建立 `-bctest` 後綴的临时政策副本＋
临时 namespace，用 `kubectl apply --dry-run=server` 驗證准入行為，測完全數清理。

> 【注意】需要可用叢集（kubectl context 指向目標 cluster）。測試只建立自己
> 命名的 `-bctest` 資源，不触碰既有政策與工作負載。

## 執行

```bash
bash tests/vap/run-vap-tests.sh
```

## 測試情境

### tenant-image-source（含 WORKPKG-BC 修正验证）

| # | 情境 | 预期 |
|---|------|------|
| S1 | 参数 ConfigMap 为占位字（REPLACE_ACCOUNT...） | 放行（守衛：未填时不挡合法来源） |
| S2 | 参数填真实 ECR host + 非 ECR digest 映像（docker.io/...） | 拒绝 |
| S3 | 参数填真实 host + 合法 ECR 前缀 digest | 放行 |
| S4 | 参数填真实 host + 别人租户路径（tenants/<other>/） | 拒绝 |
| S5 | 参数填真实 host + 自己租户路径 digest（label username 慣例） | 放行 |
| S5b | 【DF1／DD1】自己租户路径 digest（namespace 物件名慣例＝build 實際落點 tenants/t-<id>/） | 放行 |
| S5c | 【DF1／DD1】别人租户的 t- 前缀路径（放宽不得造成跨租户） | 拒绝 |
| S6 | 参数 ConfigMap 删除 + parameterNotFoundAction: Allow | 放行 |

### system-nodes-create-only（1.17a 防伪造）

| # | 情境 | 预期 |
|---|------|------|
| N1 | 一般用户（admin）CREATE Node | 拒绝（VAP message：Node 物件只能由 system:nodes 群組建立） |
| N2 | impersonate `system:node:<name>` + `system:nodes` 群組 | 通过 VAP（可能被 RBAC node 授权挡下，属预期第二层防护） |

## 背景知識（踩過的坑）

1. `paramKind: ConfigMap` 为 namespace-scoped：binding 的 `paramRef` 未指
   `namespace` 时，API server 以「被评估对象的 namespace」寻找参数 → 找不到
   → 走 `parameterNotFoundAction`。因此参数 ConfigMap 固定部署在 `kube-system`，
   binding 明确指 `namespace: kube-system`。
2. 本集群（RKE2 v1.37.3）`paramRef.parameterNotFoundAction` 为必填，支援值
   `Deny`／`Allow`（上游部分版本为 `Fail`／`Ignore`）。
3. CEL `has()` 不支持 map index；map index 对不存在的 key 回传零值（`''`），
   故守卫用 `params.data['ecr-registry-host']` 直接取值即可。
4. server dry-run 会执行完整准入链（含 VAP CEL 编译与评估），可作准入行为测试；
   CEL 编译错误会在 dry-run 阶段就报错。

---

# WORKPKG-IP 新增：system-nodes-identity（1.17a 防偽造強化）

測試腳本：`tests/vap/run-system-nodes-identity-tests.sh`（冪等可重跑；trap 全數清理
`*-iptest`／`iptest-*` 臨時資源：VAP＋Binding＋ClusterRole＋ClusterRoleBinding）。

## 執行

```bash
bash tests/vap/run-system-nodes-identity-tests.sh
```

## 測試情境（10 項，2026-12-16 實測 10/10 通過）

| # | 情境 | 預期 | 實測攔截層 |
|---|------|------|------|
| I1 | 管理員 CREATE Node（回歸） | 拒绝 | VAP（system-nodes-identity） |
| I2 | 节点身分建立别台节点（名称不符） | 拒绝 | Node authorizer（VAP 验证 2 为第二层） |
| I3 | 非 node 的 system:nodes 身份（人类帐号）建 Node | 拒绝 | **VAP（system-nodes-identity）——本政策独有防护** |
| I4 | 节点注册自带 tenant 标签（CREATE） | 拒绝 | NodeRestriction（VAP 验证 3 为第二层） |
| I5 | 节点注册自带 pool 标签（CREATE） | 拒绝 | NodeRestriction（VAP 验证 3 为第二层） |
| I6 | 节点身分注册自己的干净 Node（合法路径） | 放行 | — |
| I7 | 节点身分 UPDATE 新增 tenant 标签 | 拒绝 | NodeRestriction（VAP 验证 4 为第二层） |
| I8 | 节点身分 UPDATE 加 annotation（心跳样、保留既有 pool 标签） | 放行 | —（同时验证 VAP「保留既有标签」路径） |
| I9 | 管理员 UPDATE 加 tenant 标签（attestor 流程回归） | 放行 | — |
| I10 | 残留检查：节点数不变、无 iptest 节点 | 通过 | — |

## 設計 notes（WORKPKG-IP 踩坑）

1. **CREATE 情境必须用 `kubectl create --dry-run=server`，不可用 `apply`**：`apply` 会先
   GET 现有物件，impersonated 节点身分在 GET 阶段就被 Node authorizer 挡（"cannot read
   ... only its own Node object"），到不了准入层、测不到 VAP。
2. **分层防护现况**：本集群 Node authorizer（禁跨节点修改）与 NodeRestriction（禁
   system:nodes 设置 `node-restriction.kubernetes.io/*`、`node-role.kubernetes.io/*` 标签）
   先于／重叠于 VAP；I2／I4／I5／I7 由内置层挡下属预期，VAP 对应规则为第二层防护
   （NodeRestriction 停用或他集群时仍生效）。**I3 是唯一只有本 VAP 挡得住的情境**
   （人类帐号在 system:nodes 群組＋有 RBAC 时，内置层与 BC 群組检查都放行）。
3. 脚本会输出每项的「拦截层」归类，便于判断 VAP 是否被内置层遮蔽。
4. 全部情境 `--dry-run=server`，不持久化任何物件；测后 trap 清理、I10 验证无残留。
