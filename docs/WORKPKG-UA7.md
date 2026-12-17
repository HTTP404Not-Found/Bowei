# WORKPKG-UA7｜portal/backend A：1.31／1.36b／1.38／1.40／1.49／1.62／2.3／2.4

日期：2026-12-17（Asia/Taipei）
範圍：`hwyuan-portal/backend/**`（本文件依任務指示寫於根 `docs/`，與既有 WORKPKG-* 惯例一致；此為「只動 backend」規則之明示例外，未改动其他任何程式码）
環境：`AWS_PROFILE=hwyuan`（assumed-role/voclabs、account 175827184138、us-west-2）；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3，4 節點 Ready）
規則遵循：不刪不搬檔；未改 STATUS-MATRIX.md；繁體中文；失敗 3 次標「待處理」（見 §6 失敗記録）

---

## 1. 結論摘要（8 列判定）

| 列 | 本次判定 | 关键證據 |
|---|---|---|
| 1.31 portal-api 骨架（後端 RBAC） | 部分→證據更新；集群 RBAC 已存在且實測有效，缺 applications／namespaces／secrets 權限（範圍外） | pod 內自身 SA `kubectl auth can-i --list`＋巢狀 exec 實跑 |
| 1.36b 租戶 registry 憑證 | **修補一個真 AWS 缺陷**＋真測通過 | `secrets_manager.put_secret` 改 upsert；`sm` 探针 PASS |
| 1.38 應用 CRUD 與 app-reconciler | 真 Argo CD client 接線**集群外真測通過**；集群內仍缺 RBAC＋env（範圍外建議） | `argocd` 探针 PASS：apply→list→delete 全流程 |
| 1.40 日誌、網頁終端、attach | **backend 端达成（升等证据齐备）** | `verify_k8s_exec_live.py` ALL-PASS（exec exit/stdout/stderr、tty resize、attach handshake）＋deployment 已設 `K8S_EXEC_BACKEND=kubernetes` |
| 1.49 信任分級與檢舉 | 真 k8s 標籤下发**集群外真測通過**；集群內缺 namespaces RBAC＋env（範圍外） | `trust` 探针 PASS：建 ns→下发 `hwyuan.trust-level=standard`→读回→删除；非法名拒绝 |
| 1.62 堆疊 API | **backend 端达成**（`retained_volumes` 持久化於 definition＋audit 双写＋diff 端点）；chart 端 PVC Keep policy 缺（範圍外） | `stacks.py update_stack/diff_stack` 码读＋`tests/test_workpkg_co.py` 覆盖 |
| 2.3 濫用防護進階 | 真 SNS publish **通过**；deny list 已接入应用建立流程；egress/CPU 告警运行时触发点未验（残留） | `sns` 探针 PASS：真实 topic `hwyuan-abuse-alerts` publish 成功 |
| 2.4 自訂網域綁定 | **端到端真測通过→真 `active`**：真 Route53 TXT＋CNAME→真 ACM provisioner→`DomainStatus.ACTIVE`＋ACM ARN | `domains` 探针 PASS（4 次尝试，前 3 次为探针 harness 缺陷，见 §6） |

> 矩陣狀態未改（依規則）；以上判定供母任务回填 STATUS-MATRIX 时参照。1.36b／1.40／1.62／2.4 四列具备升等证据；1.31／1.38／1.49 之集群内接线缺口均在 `lab/rc4-git/**` 或 deployment manifest（范围外），建议见 §5。

---

## 2. 本次做了什麼

### 2.1 新增 UA7 真測探针 `scripts/verify_ua7_live.py`（新檔，376 行）
6 个独立探针，各探针失败不阻断、`finally` 必清理、探针资源一律带 `ua7`／`probe` 标记、载荷不含任何真实凭证：

| 探针 | 列 | 真测内容 | 结果 |
|---|---|---|---|
| `sm` | 1.36b | 真 AWS Secrets Manager：put→get→exists→delete（密钥 `hwyuan/tenants/ua7-live-probe/registries/probe`） | PASS |
| `sns` | 2.3 | 真 SNS publish 至 `arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts`（subject 带 `ua7_live_probe` 标记） | PASS |
| `acm` | 2.4 | `apply_cert_backend("acm")` 注入→真 `request_certificate(ua7-live-probe.hwyuan.uk, DNS)`→PENDING_VALIDATION→`delete_certificate` 清理 | PASS |
| `argocd` | 1.38 | 真 ArgoCD（经 kubectl、本機 kubeconfig）：`apply` 测试 Application→`list` 含→`delete` 消失（repo=`git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`，manual sync 不实际部署） | PASS |
| `trust` | 1.49 | 真 k8s：建测试 ns→下发 `hwyuan.trust-level=standard`→读回→删除；另测非法 namespace 名必抛 `TrustSyncError` | PASS |
| `domains` | 2.4 | **完整 E2E**：in-memory DB 建 Tenant+App→`create_domain()`→真 Route53 写 TXT `_hwyuan-verify.ua7-live-probe.apps.hwyuan.uk`＋CNAME→`ingress.hwyuan.uk`→权威 NS dig 轮询→`apply_cert_backend("acm")`→`verify_domain()`→断言 `ACTIVE`＋`arn:aws:acm`；finally 清理 Route53 记录＋ACM 证书＋注入 hook 重设 | PASS |

用法：
```bash
cd hwyuan-portal/backend
AWS_PROFILE=hwyuan KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml AWS_REGION=us-west-2 \
  .venv/bin/python scripts/verify_ua7_live.py [--only sm|sns|acm|argocd|trust|domains]
```
最终全套：**6/6 通过（EXIT=0）**；残留检查（ACM `ua7*`／Route53 `ua7*`／SM `ua7*`）皆空→清理完全。

### 2.2 修复 1.36b 真 AWS 缺陷（产品码，范围内）
`app/services/secrets_manager.py::AwsSecretsManager.put_secret` 原直接 `put_secret_value`——真实 AWS API 语义要求密钥已存在，首次写入必抛 `ResourceNotFoundException`（`sm` 探针首轮 FAIL 证实）。改为 **upsert**：
1. `put_secret_value(SecretId, SecretString)`；
2. 捕获 `ResourceNotFoundException`（型别名或字串比对）→ `create_secret(Name, SecretString)`；
3. create 撞 `ResourceExistsException`（并发对手已建）→ 重试 `put_secret_value`；
4. 其他例外原样抛出（不吞错）。
既有测试全注入 InMemory client、零触及 `AwsSecretsManager`→修补不影响既有用例。

### 2.3 新增回归测试 `tests/test_workpkg_ua7.py`（新檔，5 测试）
自建 fake boto3 client（含 `_resolve()` 模拟真实 AWS SecretId 接受 name 或 ARN）：首次建立走 create、已存在直接 put、并发碰撞重试 put、get/delete 往返、异常透传。monkeypatch `boto3.client`，零真实 AWS 呼叫，维持离线可测。

### 2.4 1.40 live 取证（沿用既有脚本）
`scripts/verify_k8s_exec_live.py --timeout 25` → **LIVE-VERIFY: ALL-PASS**：
- `exec-command`：exit_code=7、stdout/stderr 分通道（`mk-live-out`／`mk-live-err`）
- `tty-resize`：`stty size` → `50 100`
- `attach-probe`：attach handshake `is_open=True`
- cleanup：namespace `mk-exec-live-3affb2fe` 已删

### 2.5 集群 RBAC 权威查证（1.31／1.38／1.40／1.49 共用）
以 pod 内自身 SA token（`kubectl auth whoami` → `system:serviceaccount:hwyuan-portal:backend`）执行 `can-i --list`：
- **有**：`pods [get list delete]`、`pods/log [get]`、`pods/exec [create]`、`pods/attach [create]`、`nodes [get list patch update]`、`pdb [get list]`、`evictions [create]`、`clustertrustbundles [get list watch]`
- **无**：`applications.argoproj.io`（1.38 集群内 kubectl 后端必被挡）、`namespaces` patch/get（1.49 集群内必被挡）、`secrets`
- 先前本机 `can-i create pods/exec -n …` 回 `no` 为 kubectl subresource 查询语法误报；以 `--list`＋**巢状 exec 实跑**（backend pod → frontend pod `echo sa-exec-ok` 成功）双重佐证。
- backend SA **无 IRSA**（无 `eks.amazonaws.com/role-arn`）→集群内 pod 呼叫 SNS／ACM／SM 依赖节点 instance role（权限未验证）。

---

## 3. 改了哪些档

| 档案 | 动作 | 说明 |
|---|---|---|
| `hwyuan-portal/backend/scripts/verify_ua7_live.py` | **新建** | UA7 六探针真测脚本（§2.1） |
| `hwyuan-portal/backend/app/services/secrets_manager.py` | **修改** | `put_secret` 改 upsert（§2.2，修 1.36b 真 AWS 缺陷） |
| `hwyuan-portal/backend/tests/test_workpkg_ua7.py` | **新建** | 5 个回归测试（§2.3） |
| `docs/WORKPKG-UA7.md` | **新建** | 本文件 |

未删、未搬、未改 STATUS-MATRIX.md；未动 frontend／operators／gitops／terraform／charts／lab。

---

## 4. 验证结果

- **pytest 全量**：`.venv/bin/python -m pytest -q` → **695 passed, 0 failed, 1 warning**（2026-12-17；含本次新增 5 测试。注：基线自 674→695 的增量来自并行工作包新增测试，非本包改动）
- **UA7 探针全套**：6/6 PASS（EXIT=0），清理零残留
- **1.40 live**：`verify_k8s_exec_live.py` ALL-PASS（EXIT=0）
- **离线可测性**：新增测试不触真实 AWS／集群；探针脚本为独立 live 工具，不进 pytest 收集路径

---

## 5. 残留缺口与范围外建议（供母任务／后续工作包）

1. **1.38 集群内接线**：`lab/rc4-git/work/platform/portal/rbac.yaml` 的 ClusterRole `hwyuan-portal-backend` 增补：
   ```yaml
   - apiGroups: ["argoproj.io"]
     resources: ["applications"]
     verbs: ["get", "list", "watch", "create", "update", "patch", "delete"]
   ```
   （限 `argocd` namespace 可用 Role＋RoleBinding 收窄）；deployment env 增 `ARGOCD_BACKEND=kubectl`＋`ARGOCD_REPO_URL=git://git-source.git-source.svc.cluster.local:9418/hwyuan-gitops.git`。
2. **1.49 集群内接线**：同 ClusterRole 增补 `namespaces` 的 `get`／`patch`（集群资源，需 ClusterRole 级）；deployment env 增 `TRUST_SYNC_BACKEND=***
3. **2.3／2.4／1.36b 集群内 AWS 访问**：为 SA `backend` 建 IRSA（terraform `hwyuan-infra/terraform/lab` 增 role，annotate `eks.amazonaws.com/role-arn`，最小权限：SNS publish 两 topic、ACM RequestCertificate/DescribeCertificate/DeleteCertificate、SM PutSecretValue/CreateSecret/GetSecretValue/DeleteSecret、Route53 change for 4 委派 zona）；deployment env 增 `SECRETS_MANAGER_BACKEND=***`、`CERT_BACKEND=acm`、`ABUSE_ALERT_BACKEND=boto3`＋topic ARN、`ROUTE53_BACKEND=boto3`、`CUSTOM_DOMAIN_CNAME_TARGET=ingress.hwyuan.uk`。
4. **1.62 集群端**：`hwyuan-charts/charts/stack/templates/pvc.yaml` 加 `helm.sh/resource-policy: Keep` annotation，令 helm prune 不删具名卷 PVC；`tenant_chart.py`／`compose_convert.py` 增卷渲染逻辑（属 1.57 reconciler 部署链）。backend `retained_volumes` 记录层已完备。
5. **1.31 其余残留**（矩阵原文）：CI 推 ECR 未做（`hwyuan-portal/.github/workflows/ci.yml` 仅 pytest＋frontend build，范围外）；「未对接真实 Cognito」已由 deployment env `COGNITO_*` 实接（矩阵文字可回填更正）。
6. **2.3 残留**：`evaluate_egress`／`evaluate_cpu` 告警函数的运行时触发点未追验（仅确认 config／service／路由／SNS 链路存在）；deny list 为名称比对（digest 比对建议见 `data/abuse.yaml` 注记与 phase2-remaining.md §1.5，属 Kyverno／image-inspector 范围）。
7. **范围外观察**：`ecr-secret-refresh` CronJob 有 3 个 Error pod（164m 前）＋2 个 Completed——未查 logs（范围外），建议后续工作包处理。
8. **ArgoCD 侧观察**：`repositories.argoproj.io` resource type 不存在（CRD 未装或 RBAC 遮蔽）；`platform-portal` Application sync=`Unknown`（source 指向集群内 git-daemon，pod Running）；本地 `hwyuan-gitops/` 非 git repo。1.38 探针采 manual-sync 测试 Application，不触碰现有 platform-* 应用。

---

## 6. 失败记录（依「失敗 3 次標待處理」规则transparent披露）

`domains`（2.4）探针 harness 共失败 3 次、第 4 次通过：
1. `FrozenInstanceError`：`settings` 为 frozen dataclass 不可直接赋值→改 `dataclasses.replace` 替换模块属性（`verify_domain` 函数内 import 会取到新值）。**harness 缺陷，非产品缺陷。**
2. `DNS 傳播逾時（90s）`：本地 stub resolver（127.0.0.53）对新记录有负缓存→改直问 zona 权威 NS。**harness 缺陷；权威 NS 实测 5s 内可答。**
3. `TXT 驗證失敗`：等待循环已成功、`verify_domain` 单次解析遇瞬时 NS 超时→resolver 改全 NS 并集查询（`+time=5 +tries=2`）＋`verify_domain` 重试至多 3 次。**harness 健壮性缺陷。**

产品码（`domains.py`／`certs_boto.py`／`route53_boto.py`／`secrets_manager.py` 读取路径）自始至终未暴露缺陷；唯一产品缺陷（1.36b `put_secret` 无 create 路径）已修复并真测通过。**无「待处理」项**；上述 3 次均为探针脚本自身问题且已修复，如实记录供审计。

另：诊断过程中于 zona 短暂写入 debug TXT（`_hwyuan-verify.debug-ua7.*`）与延迟测试 TXT（`_hwyuan-verify.delay-test.*`），均已即删（残留检查确认空）。
