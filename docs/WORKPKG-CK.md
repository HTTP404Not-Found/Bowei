# 工作包 CK：任務 2.12 staging 環境（WORKPKG-CK）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 產生日期：2026-12-16。依據：`docs/evaluations/staging-env.md`、`docs/evaluations/phase2-remaining.md`、`plan/docs/tasks.md`（2.12 DoD：同一套 Terraform 以變數產生 staging）。
> 範圍聲明：本包在集群實際建立 1 個 `staging` namespace＋最小部署（nginx，replicas 1），並寫出 kustomize 清單、runbook 與本檔；未修改 `hwyuan-infra` Terraform、未修改既有評估文件、未寫入任何金鑰；未刪除或搬移任何檔案。

## 一、產出檔案

| # | 檔案 | 性質 | 內容 |
|---|---|---|---|
| 1 | `hwyuan-gitops/platform/staging/kustomization.yaml` | 新檔 | staging 清單入口（namespace＋deployment＋service，标签 env=staging） |
| 2 | `hwyuan-gitops/platform/staging/namespace.yaml` | 新檔 | `staging` namespace |
| 3 | `hwyuan-gitops/platform/staging/deployment.yaml` | 新檔 | `staging-nginx`，replicas 1，requests 10m/32Mi，limits 100m/64Mi，含 readiness/liveness probe |
| 4 | `hwyuan-gitops/platform/staging/service.yaml` | 新檔 | ClusterIP 80/TCP |
| 5 | `docs/runbooks/staging-env.md` | 新檔 | staging 建立／驗證／日常操作／销毁 runbook |
| 6 | `docs/WORKPKG-CK.md` | 新檔 | 本檔 |

## 二、實測結果（2026-12-16，KUBECONFIG=lab/kubeconfig.yaml）

1. **集群現況**：4 節點全 Ready（1 控制＋3 工作，v1.37.3+rke2r1）；既有 25 個 namespace 含 argocd、kyverno、traefik 等。
2. **套用清單**：`kubectl apply -k hwyuan-gitops/platform/staging/` 成功建立 namespace／service／deployment。
3. **驗收標準（staging ns 有 Running pod）**：✅
   - Pod `staging-nginx-69b877c45-5fvdc`：**1/1 Running**，RESTARTS=0，节点 ip-172-31-38-199。
   - `kubectl exec ... wget http://localhost/` 回傳 nginx 預設 HTML（服务真实可响应，非僅排程成功）。
   - Deployment 狀態 Available=True，1/1 available。
4. **資源影響**：staging 总 requests 10m CPU／32Mi memory；使用已缓存映像 `nginx:1.27-alpine`，無额外拉取；`kubectl top nodes` 各节点 CPU 10–34%、memory 18–58%，未見挤占。
5. **政策相容性**：查询 4 个 Kyverno ClusterPolicy（shared-pool-validate/mutate、dedicated-validate/mutate）之 `spec.rules[0].match`，均仅匹配 `t-*` namespace＋tier 标签，`staging` ns 不受影响。

## 三、與 DoD 的差距（未解決，移交後續）

| DoD 要求 | 本包狀態 | 說明 |
|---|---|---|
| 同一套 Terraform 以變數產生 staging | ❌ 未做 | 需先检视 `hwyuan-infra` 现有结构是否已参数化（staging-env.md §4 步骤 1）；本包走「第二套小部署」替代路径 |
| staging ns＋最小部署 | ✅ 已做 | 见上节实测 |
| 验证存活 | ✅ 已做 | Running＋HTTP 响应＋资源占用确认 |

## 四、未解决事项

1. Terraform `env` 变数化与 state 隔离（staging-env.md §5.1）【未実測】。
2. Learner Lab 额度是否允许长期维护 staging（当前 staging 极小，影响可忽略；但 Terraform 版本需评估）。
3. staging 域名／DNS 策略【不確定】。
4. 监控告警未接入 staging（缩减或关，待决策）。
5. Argo CD 是否纳管 `platform/staging/`（目前仅 kubectl 直接套用；若走 GitOps 需加 Application，属后续决策）。

## 五、限制遵守声明

- 未删除／搬移任何檔案（仅新增 6 个档案）。
- 未写入任何金钥、密码或权杖。
- 同一步骤失败未超过 3 次（实际 0 次失败）。
- 仅建 1 个 namespace，replicas 1，符合集群资源紧的约束。