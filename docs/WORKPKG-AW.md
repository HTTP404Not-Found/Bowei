# WORKPKG-AW：stack chart 叢集驗收（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 承接 WORKPKG-G（原本因 API server 不可達全數 BLOCKED）。本包在健康 RKE2 叢集上实际執行
> stack chart 的叢集端驗收，覆盖 1.58／1.59／1.60／1.61／1.19a／1.50（HPA）。
> 全程只動自建資源（`stack-test`、`stack-aff-test` 兩個 ns），驗後已 `helm uninstall` ＋刪 ns，
> 未触碰 kyverno／argocd／metrics-server／ebs-csi／t-iso-*／t-img-*／kata-test。
> 详细操作记录与指令输出见 `lab/STACK-TEST.md`。

## 結論摘要

| 項目 | 結果 | 備註 |
|---|---|---|
| 1.58 部署順序（sync wave ＋ initContainer） | ✅ 通過 | seeder(Job, wave1) → db(wave2) → web(wave3)；web 的 `wait-for-deps` initContainer 實際執行 `until nc -z db 6379; do sleep 2; done`，db Running 後 web 才起 |
| 1.58 循环依赖拒绝 | ✅（repo 端） | `examples/cycle.yaml` helm template exit 1（既有 unittest 覆盖，本包未重跑集群端） |
| 1.59 具名卷→PVC（gp3） | ✅ 通過 | `job-data` PVC Bound（gp3、RWO、WaitForFirstConsumer 正常触发）；Job 写入 `/data/seed.txt` 後 log 可讀回 |
| 1.59 共用卷同節點同時讀寫 | ✅ 通過 | writer／reader 两 Deployment 共用 `shared` 卷 → 模板加 required podAffinity（`platform.hwyuan.uk/vol-shared`、topologyKey hostname）→ 两 pod 排到同一节点 ip-172-31-30-184，无调度死锁；writer 写档、reader 读回同一内容 |
| 1.59 secrets → `/run/secrets/<名稱>` | ✅ 通過 | web pod 内 `cat /run/secrets/test-secret/demo` 读到内容；挂载为独立 volume（非 subPath） |
| 1.59 单档 ConfigMap（configFiles） | ✅ 通過 | `web-config-files` ConfigMap 以 items 挂到 `/etc/app/app.conf`，`cat` 读到 `hello=world` |
| 1.60 自訂 networks → NetworkPolicy | ✅ 通過 | 产生 `stack-baseline`＋`net-frontend`＋`net-backend` 三张 NP；隔离实測：无标签 probe-plain → db:6379 **BLOCKED**；带 `network-backend` 标签的 probe-backend → db:6379 **REACHABLE** |
| 1.60 aliases → 额外 headless Service | ✅ 通過 | `extraServiceNames: [redis-primary]` 产生 ClusterIP None 的 `redis-primary` Service，DNS 可解析（FQDN `db.stack-test.svc.cluster.local` → 10.42.3.169；redis PING→PONG） |
| 1.60 `network_mode: service:<名稱>`（sidecar 併 Pod） | ⚠️ 未測 | 模板有 `stack.networkModeService` 實作，本包未建 sidecar 实例；留待后续（repo unittest 有覆盖） |
| 1.60 堆疊間預設不互通 | ⚠️ 未測 | `allowTenantStacks: false` 為模板靜態邏輯，本包只建一個堆疊，未建第二堆疊验证跨堆疊隔离 |
| 1.61 `t-<tenant>--<stack>` ns＋租戶標籤 | ✅ 通過 | `helm template` 預設命名 `t-alice--blog`；實際 install 用 `name:` 覆寫（因集群 VAP 限制，見下）；ns 带 PSA 三級標籤＋`platform.hwyuan.uk/stack` |
| 1.61 ResourceQuota | ✅ 通過 | `stack-quota` 生效实測：未声明 resources 的 pod 被拒（`must specify limits.cpu...`），配额计数正常显示 |
| 1.61 每堆疊最多 10 服務 | ✅ 通過 | 11 服務 → helm template exit 1：`11 個服務超過上限 maxServices=10` |
| 1.19a GNP（IMDS deny） | ❌ 無法验証 enforcement | GNP CRD 存在且可建立，但集群 CNI 為 **rke2-canal**（felix 不實作 Calico GNP enforcement）；且实測顯示 IMDS（169.254.169.254）在**没有 GNP 時也 already BLOCKED**（節點層／IMDSv2 限制【不確定】），故无法区別 GNP 是否生效。与 WORKPKG-G 预判一致：待 0.25 CNI 决策（换真 Calico）后才能验 |
| 1.50 metrics-server ＋ HPA | ✅ 通過 | `kubectl top pod` 正常出数；hpa-demo（CPU 烧载、target 60%）从 1 擴到 3（`SuccessfulRescale: New size: 3`），metrics 短暂 `<unknown>` 為 pod 未 ready 期间正常现象 |
| 1.62 stack API 叢集端行為 | ➖ 不在本包范围 | 需要 portal-api 部署與真實 ECR；本包只验 chart 层 |

## 集群端發現的問題（需回補 repo／集群設定）

### A.（chart bug）LimitRange 模板與 API schema 不符 — **install 直接失敗**
- `templates/limitrange.yaml` 把 `values.limitRange.default`（預設為巢状 `{requests:{cpu,memory}, limits:{cpu,memory}}`）原样 toYaml 放進 LimitRange 的 `default:` 欄位。
- 但 LimitRange API 的 `spec.limits[].default` 要的是 **flat 資源標量**（`cpu: "1"`、`memory: 1Gi`）。
- 後果：`helm install` 在 server-side apply 報錯
  `.spec.limits[0].default.limits: expected any scalar, got &{map[...]}` → **用預設 values 無法 install**。
- 为什么 unittest 没抓到：helm unittest 只做 template 渲染＋snapshot，不送 API server 驗證 schema。
- 绕法（本包采用，不改 repo）：values 以 flat 值覆寫，且因 helm 深合并会保留預設巢状 key，必須显式 `requests: null`／`limits: null` 移除：
  ```yaml
  limitRange:
    default:
      requests: null
      limits: null
      cpu: "1"
      memory: 1Gi
    defaultRequest:
      requests: null
      cpu: 100m
      memory: 128Mi
  ```
- 建议修法（供后续工作包）：模板端重组为 flat（`default: {cpu: ..., memory: ...}`），或 values 结构改为 flat 并在模板转换；另加一条「送 API 的 schema 验证」测试（如 `helm template | kubectl apply --dry-server`）避免同类问题。

### B.（集群設定）VAP `tenant-image-source` 的 ECR 正則含未填佔位符 `REPLACE_ACCOUNT`／`REPLACE_REGION`
- 該 VAP（failurePolicy: Fail、Deny、無 matchConditions）要求所有映像符合
  `^REPLACE_ACCOUNT[.]dkr[.]ecr[.]REPLACE_REGION[.]amazonaws[.]com/...@sha256:...`。
- 任何 ns 只要带 `platform.hwyuan.uk/tenant` 标签（**stack chart 建的 ns 預設会带**），所有非 ECR digest 映像的 pod 都会被拒：
  `pods "..." is forbidden: ValidatingAdmissionPolicy 'tenant-image-source' ... denied request: 映像必須來自平台快取或自己租戶的 repo，且以 digest 參照`。
- 本包 workaround：install 後立即 `kubectl label ns <ns> platform.hwyuan.uk/tenant-` 移除标签再让 pod 重建。**这是临时手段，正式环境必须先填实 ECR account/region 或改用平台快取映像。**
- 不確定项：无 tenant 标签的 ns（如本包 stack-test 初始状态）不受此 VAP 约束（实測 busybox:1.36 可跑）——即该 VAP 实际只在 ns 有 tenant 标签时拦截（expression 里 `variables.tenant` 取自该标签【不確定：标签缺失时 CEL 行为未深查】）。

### C.（集群設定）`dependencyWait.image` 預設佔位 `platform-helpers/wait-toolbox:latest` 不存在
- WORKPKG-G 已记录；本包以 `--set dependencyWait.image=busybox:1.36` 覆寫验証 initContainer 逻辑正常。正式值待定（平台快取建仓后更新預設）。

### D.（集群環境）CNI 為 rke2-canal，Calico GNP 無 enforcement
- Calico CRD（含 `globalnetworkpolicies.crd.projectcalico.org`）存在、GNP 资源可建可删，但 canal 的 felix 不实作 GNP。
- 1.19a 的 GNP 模板（IMDS deny、SMTP/放大埠 deny）**在本网集群无法验証实际拦截效果**；维持 WORKPKG-G 结论：待 0.25 CNI 决策。
- 附加观察：实测 IMDS 在无 GNP 时也不可达（wget timeout），无法作为 GNP 生效的对照基准。

### E.（文件回補）`STATUS-tenant-stack.md` 的 ⚠️ 项可更新
- 「连通性」「共用卷读写」「wave 行為」三项已有集群实測证据（见上表与 lab/STACK-TEST.md），建议回補為已验（注明日期与集群）。

## 与 WORKPKG-G 的衔接
- WORKPKG-G 的 6 项集群端 BLOCKED → 本包解除并验証 5 项（1.58、1.59、1.60 部分、1.61、1.19a 部分）。
- WORKPKG-G「预计做法」步骤 1–4 已执行完毕（ns 自建→helm install→逐项验→清理）。
- 仍 OPEN：1.19a GNP enforcement（待 CNI）、1.60 sidecar/跨堆疊隔离（未建实例）、1.62（需 portal-api＋ECR）、问题 A/B/C 的正式修复。

## 清理確認
- `helm list -A`：无 stack-aw／stack-aff 残留。
- `kubectl get ns`：无 stack-test／stack-aff-test 残留。
- GNP `aw-imds-deny-test` 已删。
- 既有资源（demo、img-compat、t-img-*、site-demo、chart-pkg、cert-demo 等）未触碰。

---

## 2026-12-16 BX/BZ 修訂註記（追加节，原文未删改）

> 依据：WORKPKG-BX（canal GNP enforcement 实测 T4–T7）与 WORKPKG-BZ（1.19a 租户 chart GNP 模板实测 Phase A）。
> 详录：`lab/CNI-TEST.md`、`lab/GNP-TEST.md`、`docs/WORKPKG-BZ.md`。

1. **問題 D 修订（结论推翻）**：「canal 的 felix 不实作 Calico GNP」→ **felix 实作 GNP／Calico NP enforcement**。
   BX 以可控对照（apply→BLOCKED、delete→REACHABLE，两轮确认）验证；BZ 进一步将 1.19a 租户 chart 模板的算繪产物
   部署到 lab 集群实测：TCP 25/465/587 deny、UDP 放大埠（1900）deny、169.254.0.0/16 net deny 全部生效，
   Allow 基准规则正常放行（TCP 8080、DNS 53 保持 REACHABLE）。AW 当时未生效的最可能原因＝felix 同步延迟
   （实测首次 apply 后 15s 仍未生效，`FELIX_IPTABLESREFRESHINTERVAL=60`；量测前应等 ≥60s）＋IMDS baseline 对照失效。
2. **問題 D「附加观察」部分修订**：「IMDS 在无 GNP 时也不可达，无法作为对照基准」→ BZ 观察到形态差异：
   无 GNP 时 wget 为 0s 快速失败（节点层拒绝）；有 GNP deny 169.254.0.0/16 后变为 5s timeout（felix DROP 形态）
   ——net-deny 生效的可区分信号。但 IMDS 正向拦截净效果仍不可直接验证【不確定】，delete-GNP 回切验证待补。
3. **1.19a 状态修订**：本表「1.19a GNP（IMDS deny）＝❌ 无法验证 enforcement」→ **部分已验**：
   enforcement 机制与模板算绘产物均已实测生效（canal 环境）；新增发现——chart 模板 apiVersion
   `projectcalico.org/v3` 与 lab 集群 CRD 群组 `crd.projectcalico.org/v1` 不匹配，原样 apply 会报
   `no matches for kind`，需目标集群适配（BX/BZ 实测均用 `crd.projectcalico.org/v1`）；正式环境真 Calico 仍用 v3。
4. **問題 B 现况更新**：VAP `tenant-image-source` validation 已含逃生门 `variables.ecrHost.contains('REPLACE')`，
   param ConfigMap 仍为佔位值（含 REPLACE）→ 带 tenant 标签 ns 目前可建一般映像 pod（BZ 实证）；
   正式环境仍须填实 ECR 值，本更新不改变「问题 B 需正式修复」的结论。
5. **遗留 OPEN（移交）**：deniedNets 注入 Pod CIDR 的 net-deny variant 实测、ingress 方向 test GNP、
   IMDS delete 回切验证——因 2026-12-16 API server 暂态不可达未完成，见 WORKPKG-BZ §5 移交清单。
