# WORKPKG-E：hwyuan-gitops 平台元件與 GitOps 主幹（repo 層交付）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16。範圍：僅 `hwyuan-gitops/` 與本檔；未動任何 cluster 資源。

## 結論

- `platform/` 下 8 個原本只有 placeholder 的目錄已補成（另新增 ebs-csi 目錄）**真 manifests**（vendor 上游官方 chart 渲染 or 官方 release manifest），全部 18 個 `platform/*` 目錄 `kubectl kustomize` build 成功、`yq` 全量解析通過（0 fail）。
- **未安裝 Argo CD 到叢集**（任務 1.1 的 cluster 部分）：交付時叢集 4 節點中 2 節點 DiskPressure=True，且工作包結尾 `kubectl get nodes` 直接 API timeout（44.247.27.229:6443 i/o timeout）——符合背景指示「先做 repo 層、不輕易 apply 大負載」。
- 未 push（依先前範圍限制，repo 尚未 push）。

## 逐項任務狀態（WORK-BREAKDOWN-REMAIN.md E 節 14 項）

| # | 任務 | 狀態 | 說明 |
|---|------|------|------|
| 1.1 | Argo CD（3h） | **repo 完／cluster 未裝** | `platform/argocd/install.yaml` = 官方 v2.13.3 `manifests/install.yaml`（59 kinds，含 CRD）。控制節點 placement（nodeSelector/tolerations）與 argocd-cm 設定仍待 helm/patch 補強；root-app 的 `REPLACE_OWNER` placeholder 未回填。實際安裝待叢集健康（DiskPressure 解除）後執行。 |
| 1.2 | ApplicationSet（2h） | **完成（骨架，沿用）** | `bootstrap/applicationset-platform.yaml` git directory generator `platform/*` 已涵蓋新目錄（含新增 `ebs-csi`）；未改動。 |
| 1.3 | EBS CSI（3h） | **manifests 完／未 apply** | 新目錄 `platform/ebs-csi/`：helm template `aws-ebs-csi-driver/aws-ebs-csi-driver` chart **2.70.0**（24 kinds），values：IRSA SA annotation placeholder、replicaCount=2、不自動建 StorageClass（gp3 另建）。 |
| 1.4 | Cluster Autoscaler（4h） | **manifests 完／已 apply＋實測通過（12-17 RC3 補記）** | `platform/cluster-autoscaler/manifests.yaml`：上游 `cluster-autoscaler-autodiscover.yaml` example（v1.35.0 image，6 kinds），已補 `--balance-similar-node-groups`（介面定義 12）、`<YOUR CLUSTER NAME>`→`REPLACE_CLUSTER_NAME`、SA 上 IRSA annotation placeholder。ASG 本体（Lab 可建 autoscaling:CreateAutoScalingGroup）與 apply 未做。**→ 12-17 WORKPKG-RC3 更新：image 已升 v1.37.0；manifests 已 apply 到 lab 集群（Running）；自建測試 ASG＋LT 完成 auto-discovery 與 CA 端到端 scale-up 實測（Pending Pod → CA → SetDesiredCapacity → RunInstances 隨需建機 → SSM Online）；測試資源已清理。详见 `docs/WORKPKG-RC3.md` §三。** |
| 1.5 | Traefik＋公網 NLB（4h） | **manifests 完／NLB 未建** | `platform/traefik/manifests.yaml`：helm template `traefik/traefik` chart **43.3.0**（8 kinds）；values：AWS LB Controller NLB annotations（`aws-load-balancer-type: external`、`nlb-target-type: ip`、`internet-facing`）、control-plane placement、websecure 443。NLB 實際建立與 ACM/SNI 憑證路徑未做（需 cluster＋AWS）。 |
| 1.6 | console ALB＋WAF（3h） | **未做** | 需公網 ALB＋AWS WAF ACL，屬 cluster/AWS 層；本包僅 repo 層，未交付 manifests（無對應 platform 目錄既有骨架，未新增以免超出范围）。 |
| 1.6a | 營運後台登入（3h） | **未做** | 同上，需實際後台部署（Grafana admin 密碼走 external-secrets 注入，已於 kps values 備註不寫死密码）。 |
| 1.6b | 反向代理安全（3h） | **未做** | 需 Traefik middleware（security headers、rate limit 等）實測；未交付。 |
| 1.8 | External Secrets（3h） | **manifests 完／未 apply** | `platform/external-secrets/manifests.yaml`：helm template `eso/external-secrets` chart **2.15.0**（44 kinds，含 CRD）。ClusterSecretStore（AWS Secrets Manager）與 ECRAuthorizationToken generator 範例未另建（待 IRSA role ARN 與 store 政策定案）。 |
| 1.9 | 監控（4h） | **manifests 完／未 apply** | `platform/kube-prometheus-stack/manifests.yaml`：helm template `prometheus-community/kube-prometheus-stack` chart **96.2.2**（127 kinds）；values：控制節點 placement、retention 15d／retentionSize 40GB／PVC 50Gi（皆【推定】待確認）、Grafana enabled 但**不寫任何密碼**（改 ESO 注入，待辦）。SNS 通知（Alertmanager→SNS webhook/lambda）未做。 |
| 1.10 | Loki（3h） | **manifests 完／未 apply** | `platform/loki/manifests.yaml`：helm template `grafana/loki` chart **7.7.0**（Loki 3.6.x，SingleBinary，16 kinds）；values：S3 backend（bucketNames 三項 placeholder 待填）、tsdb schema v13、 scalable 目標副本設 0（chart validate 規則）。日誌收集代理（Promtail 類）「不得排租戶專屬節點」屬租戶層 policy，未在本目錄交付。 |
| 1.16 | Kyverno 安裝（2h） | **manifests 完／未 apply** | `platform/kyverno/manifests.yaml`：helm template `kyverno/kyverno` chart **3.10.0**（app v1.20.0，--include-crds，86 kinds）；values：admission/background controller **replicas=3**、**failurePolicy: Fail**（fail-closed）、控制節點 placement。注意：CLI 測試時用 Kyverno CLI v1.19.2，chart app 為 v1.20.0，版本差異未實測（不確定是否有 policy API 差異）。 |
| 1.51 | descheduler（4h） | **manifests 完／未 apply** | `platform/descheduler/manifests.yaml`：helm template `descheduler/descheduler` chart **0.37.0**（CronJob 模式，5 kinds）；values：ProfileRebalance（DefaultEvictor podProtections＋RemoveDuplicates＋LowNodeUtilization thresholds 60/80，**【推定】待實測**，对应介面定義 14）、excludedNamespaces 含平台命名空間。 |
| 1.2a | 自架 IRSA（4h） | **未做（Lab 不可）** | 依 E 節註記被 IAM 擋死，記「正式環境」。各 vendor manifests 的 IRSA 註解一律留 `# eks.amazonaws.com/role-arn` placeholder，**未寫入任何實際 ARN 或金鑰**。 |

## 驗證輸出

```
$ for d in platform/*/; do kubectl kustomize "$d"; done   # kubectl v1.37.4 / kustomize v5.8.1
OK   argocd (kind 數: 59)
OK   cluster-autoscaler (kind 數: 6)
OK   descheduler (kind 數: 5)
OK   ebs-csi (kind 數: 24)
OK   external-dns (kind 數: 2)
OK   external-secrets (kind 數: 44)
OK   kube-prometheus-stack (kind 數: 127)
OK   kyverno-policies (kind 數: 5)
OK   kyverno (kind 數: 86)
OK   loki (kind 數: 16)
OK   nvidia-device-plugin (kind 數: 7)
OK   opencost (kind 數: 2)
OK   runtimeclasses (kind 數: 2)
OK   system-upgrade-controller (kind 數: 4)
OK   traefik (kind 數: 8)
OK   usage-dashboard (kind 數: 2)
OK   validating-admission-policies (kind 數: 8)
OK   velero (kind 數: 3)
（18/18 OK；nvidia-device-plugin 為既有目錄，一并驗證）

$ find platform -name '*.yaml' | xargs -I{} yq eval 'select(di)' {}   # 全量解析
yq check fail=0
```

## 檔案變更清單（僅 hwyuan-gitops/）

新增 `manifests.yaml`（helm template 渲染）＋ `values.yaml`（chart values 骨架，文件參考、不納入 kustomize resources，與 velero/opencost 慣例一致）：

- `platform/argocd/`：`install.yaml`（官方 v2.13.3，替代 placeholder.yaml）
- `platform/kyverno/`、`platform/descheduler/`、`platform/external-secrets/`、`platform/loki/`、`platform/kube-prometheus-stack/`、`platform/cluster-autoscaler/`、`platform/traefik/`：`manifests.yaml`＋`values.yaml`（cluster-autoscaler 無 values，改自上游 example）
- `platform/ebs-csi/`：**新目錄**（`manifests.yaml`＋`values.yaml`＋`kustomization.yaml`）
- 刪除 8 個已被真 manifests 取代的 `placeholder.yaml`（argocd、kyverno、traefik、loki、external-secrets、kube-prometheus-stack、cluster-autoscaler、descheduler；僅 repo 檔，非 cluster 資源）
- 各目錄 `kustomization.yaml` 更新為指向真 manifests

chart 版本（helm repo 於 2026-12-16 查詢）：kyverno 3.10.0、descheduler 0.37.0、external-secrets 2.15.0、loki 7.7.0、kube-prometheus-stack 96.2.2、traefik 43.3.0、aws-ebs-csi-driver 2.70.0、cluster-autoscaler image v1.35.0、Argo CD v2.13.3（raw release manifest）。

## 還缺什麼（移交下一階段）

1. **cluster apply 全部未做**：交付時 2/4 節點 DiskPressure=True、結尾 API timeout。Cluster 恢復健康後依序：EBS CSI → Kyverno → Argo CD（root-app）→ 監控/Loki → Traefik NLB → CA（先建 ASG）。注意 kyverno webhook 事故教訓（STATUS.md 未解項 7：並行安裝 fail-closed 阻塞，逐套安裝並確認 pod 健康）。
2. Placeholder 回填：`REPLACE_OWNER`（git repoURL）、`REPLACE_CLUSTER_NAME`（CA ASG tag）、S3 bucket（velero/loki）、IRSA role ARN（各 SA）、Grafana admin 密碼（ESO）。
3. 1.6／1.6a／1.6b（ALB＋WAF、後台登入、反向代理安全）未交付：需實際後台與公網資源，屬後續工作包。
4. kube-prometheus-stack retention/storage 數值與 descheduler thresholds 皆【推定】，需依成本與實測調整。
5. Kyverno chart app v1.20.0 與既有 CLI 測試 v1.19.2 的版本差異未實測。
6. 未 push。
