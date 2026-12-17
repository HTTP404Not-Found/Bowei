# WORKPKG-IP：1.17a system:nodes 防偽造 VAP 実作（身分綁定＋标签防伪造）＋tests

- 日期：2026-12-16（Asia/Taipei）
- 任務來源：`STATUS-MATRIX.md` 1.17a 列「system:nodes 防偽造 VAP 未實作」（WORKPKG-F 残留缺口 #1）。
  前置：WORKPKG-BC 已實作基礎版 `system-nodes-create-only`（仅查 system:nodes 群組 membership）；
  本包實作**強化版** `system-nodes-identity`，補「非 node 的 system:nodes 身份」與「節點标签模擬」兩個面向。
- 範圍：`hwyuan-gitops/policies/vap/`、`hwyuan-gitops/tests/vap/`、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`、本檔。
- 集群：RKE2 server v1.37.3+rke2r1（kubectl context `default`，5 節點全 Ready）。

## 結論

1. **VAP 已實作並套用真叢集**：新增 `policies/vap/system-nodes-identity.yaml`（VAP＋Binding，
   CREATE＋UPDATE on core/v1 `nodes` 主資源，failurePolicy: Fail），4 條 validations：
   - **V1（CREATE）**：建立者必須為節點身分（username 前綴 `system:node:`）且屬 `system:nodes`
     群組 → **拒绝「非 node 的 system:nodes 身份」**（如被管理員手動加入該群組的人類帳號）。
   - **V2（CREATE）**：`username == 'system:node:' + metadata.name` → 節點只能注册自己，
     **拒绝節點名稱模擬**。
   - **V3（CREATE）**：system:nodes 主體不得自行標記平台管理标签
     `node-restriction.kubernetes.io/tenant`／`pool`（由 attestor／broker 於注册後以管理員凭證標記，
     見 `docs/runbooks/attestor-reject-node.md`）→ **拒绝注册阶段标签模擬**。
   - **V4（UPDATE）**：system:nodes 主體不得「新增」tenant／pool 标签（與 oldObject 比對；
     保留既有标签不算新增）→ **拒绝 UPDATE 标签模擬**；kubelet 心跳（保留既有标签或不带标签）
     與管理員／attestor 的 UPDATE 皆不受影響。
2. **tests 已交付並全過**：新增 `tests/vap/run-system-nodes-identity-tests.sh`（真叢集准入測試，
   10 情境，冪等可重跑、trap 全數清理）——**10/10 通過**（2026-12-16 實測，見證據段）。
3. **VAP 生效直接證據**：人類帐号＋`system:nodes` 群組（RBAC 放行）CREATE Node 被
   `system-nodes-identity` 拒绝，錯誤訊息含本政策名称與 V1 message。此情境 BC 群組检查版
   （只查群組）與內建層（Node authorizer／NodeRestriction 只節點身分）都挡不住——V1 是独有防护。
4. **集群零影響**：套用後 5 節點全 Ready、kubelet lease 续约正常（renewTime 距检测时刻 5 秒）、
   `/readyz` ok；iptest 臨時資源零残留。
5. **分層防护實況（重要）**：本集群內建層先於／重叠於本 VAP——Node authorizer 挡跨節點修改
   （I2）、NodeRestriction 挡 system:nodes 设置 `node-restriction.kubernetes.io/*` 与
   `node-role.kubernetes.io/*` 标签（I4／I5／I7）。V2／V3／V4 的 DENY 路徑為第二層防护
   （NodeRestriction 停用或他集群時由 VAP 承接）；V1 與「V4 保留路径」已在本集群直接實測生效。

## 修改清單

| 檔案 | 動作 |
|---|---|
| `policies/vap/system-nodes-identity.yaml` | **新增**：VAP＋Binding（7 variables、4 validations；只列 `nodes` 主資源，不含 `nodes/*` 子資源——kubelet 狀態心跳路徑完全不经过本政策） |
| `policies/vap/kustomization.yaml` | resources 加入新檔（共 7 檔） |
| `tests/vap/run-system-nodes-identity-tests.sh` | **新增**：真叢集准入測試 10 情境（chmod +x、bash -n 通過） |
| `tests/vap/README.md` | 追加「WORKPKG-IP」節：情境表＋踩坑 notes |
| `KYVERNO-CLI-TESTS.md` | 追加「VAP 相关验收（WORKPKG-IP）」節 |
| `docs/WORKPKG-IP.md` | 本檔 |

未刪除或搬移任何檔案；`system-nodes-create-only`（BC）原檔保留（见未解決事項 #4）。

## 關鍵設計決定

1. **身分綁定而非仅群組检查**：kubelet 凭證 CN 为 `system:node:<nodeName>`、O 含 `system:nodes`；
   只查群組的话，任何被加進该群組的主體都能建 Node。V1 加 `system:node:` 前綴要求、V2 加
   名稱綁定（只能注册自己），堵死「群組內非節點身分」与「持某節點凭證注册他台節點」。
2. **UPDATE 标签规则用 oldObject「新增」比對**：kubelet 心跳若保留既有标签（含 attestor 已标的
   tenant／pool）→ 不算新增、放行（I8 實測：worker 带 `pool=shared`，节点身分 UPDATE 加
   annotation 通过）；若 kubelet 更新行为为「抹除标签」→ 新物件无标签、亦放行。两种行为皆安全。
   管理員／attestor（非 system:nodes 群組）不受 V4 限制（I9 實測：管理員加 tenant 标签放行）。
3. **标签范围限 tenant／pool**：此二为平台隔离契约标签（dedicated-mutate／validate 与
   nodeSelector 隔离依赖 `node-restriction.kubernetes.io/tenant`）。`node-role.kubernetes.io/*`
   等未纳入（NodeRestriction 已实测覆盖；扩围需先确认 RKE2 server 节点 control-plane 标签的
   合法标记路径，避免误挡注册——见未解決事項 #2）。
4. **子資源排除**：resourceRules 只列 `nodes`（非 `nodes/*`），kubelet 的 nodes/status 路徑
   不经过本政策，心跳零风险。
5. **failurePolicy: Fail**：expressions 仅字串前缀比较与 map key 存在性检查，编译风险低；
   编译失败时挡住比放行伪造 Node 安全。CEL 以 server dry-run／apply 验证后才上。
6. **踩坑（CEL）**：VAP variables 内受审物件是顶层 `object`，**不是** `request.object`——
   第一次 apply 报 `undefined field 'object'`，修正后编译通过（typeChecking 干净）。
7. **踩坑（測試方法）**：CREATE 情境必须用 `kubectl create --dry-run=server`，不可用 `apply`
   ——`apply` 先 GET 现有物件，impersonated 节点身分在 GET 阶段就被 Node authorizer 挡，
   到不了准入层（BC 的 N2「RBAC 第二层挡下」实为同一现象）。

## 證據

### 静态检查（2026-12-16 交付时实测）

- `yq` 解析 `policies/vap/system-nodes-identity.yaml` OK。
- `kubectl kustomize policies/vap`（7 档）→ BUILD OK（12 个 VAP 文件）。
- `bash -n tests/vap/run-system-nodes-identity-tests.sh` → SYNTAX OK。

### 真集群准入測試（tests/vap/run-system-nodes-identity-tests.sh，10/10）

```
PASS: I1 管理员 CREATE Node（回归：防伪造仍生效） → 拒绝［层: VAP(system-nodes-identity)］
PASS: I2 节点身分建立别台节点（名称不符→節點名稱模擬） → 拒绝［层: Node authorizer］
PASS: I3 非 node 的 system:nodes 身份（人类帐号）建 Node→拒绝 → 拒绝［层: VAP(system-nodes-identity)］
PASS: I4 节点注册自带 tenant 标签（CREATE 标签模擬） → 拒绝［层: NodeRestriction(内置admission)］
PASS: I5 节点注册自带 pool 标签（CREATE 标签模擬） → 拒绝［层: NodeRestriction(内置admission)］
PASS: I6 节点身分注册自己的干净 Node（合法路径） → 放行
PASS: I7 节点身分 UPDATE 新增 tenant 标签（UPDATE 标签模擬） → 拒绝［层: NodeRestriction(内置admission)］
PASS: I8 节点身分 UPDATE 加 annotation（心跳样、保留既有标签） → 放行
PASS: I9 管理员 UPDATE 加 tenant 标签（attestor 流程回归） → 放行
PASS: I10 集群节点数不变（5）且无 iptest 残留节点
结果：*** 通过 / 0 失败
```

### 实政策套用验证（正式名，非 -iptest 副本）

- `kubectl apply -f policies/vap/system-nodes-identity.yaml` → VAP＋Binding created；
  `status.typeChecking = {}`（CEL 编译通过）。
- 生效证明：`kubectl create --dry-run=server`（`--as=iptest-human --as-group=system:nodes
  --as-group=system:masters`，RBAC 放行）→
  `ValidatingAdmissionPolicy 'system-nodes-identity' with binding 'system-nodes-identity' denied request: 建立 Node 的身分必須為節點身分（system:node:<name>）且屬 system:nodes 群組；拒绝非 node 的 system:nodes 身份偽造 Node`。
- 集群健康：5 节点全 Ready；`kube-node-lease` renewTime 距检测时刻 5 秒（kubelet 心跳正常）；
  `/readyz` ok。
- 残留：`iptest` 相关 VAP／Binding／ClusterRole／Binding／节点＝0 项（脚本 trap 清理＋I10 验证）。

## 未解決事項

1. **V2／V3／V4 的 DENY 路径在本集群无法独立触发**（Node authorizer／NodeRestriction 先挡，
   I2／I4／I5／I7 实测拦截层为内置层）：VAP 规则编译已验证、逻辑经 review，且 I1／I3 证明政策
   在准入链中生效、I8 证明「保留路径」生效；若未来停用 NodeRestriction 或部署于无内建防护的集群，
   VAP 即承接（脚本的拦截层归类会显示 VAP 层）。
2. **`node-role.kubernetes.io/*` 标签伪造未纳入本 VAP**：NodeRestriction 已实测挡下
   （probe：节点身分设 `node-role.kubernetes.io/control-plane` 被拒）；扩围前需先确认 RKE2
   server 节点 control-plane／etcd 标签的合法标记路径（何种身分设置），避免误挡节点注册。
3. **kyverno CLI 无法测 VAP**（同 WORKPKG-BC 注）：`run-system-nodes-identity-tests.sh` 需真集群
   kubectl context；CI 无集群时须人工执行（`run-isolation-exposure-daily.sh` 的排程整合属 WORKPKG-HP 范围）。
4. **与 `system-nodes-create-only`（BC）重叠**：本政策 V1 已涵盖并更严（加前缀＋名称绑定）；
   旧政策依「不得删除」规则保留，两者皆 Deny 无冲突；退役评估留待维护者另案决定。
5. **正式参数无、但建议矩阵更新**：`STATUS-MATRIX.md` 1.17a 列可由整合者补记
   「system:nodes 防偽造强化版 `system-nodes-identity` 已套真集群、准入测试 10/10 通过
   （WORKPKG-IP）」；本工作包未动矩阵档（超出范围）。
6. 【不確定】kubelet 对 Node 的 UPDATE 实态（保留标签 vs 重建物件）未逐版本核对；V4 设计对
   两种行为皆安全（决定 #2），但若未来 kubelet 行为变更引入「带旧标签重写」之外的路径，需复验。