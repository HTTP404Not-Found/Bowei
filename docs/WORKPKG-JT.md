# WORKPKG-JT：任務 2.12 staging 再驗（E2E＋runbook 更新）＋matrix 更新

> 日期：2026-12-16（Asia/Taipei；量測時點 17:14–17:19 CST／09:14–09:19 UTC）
> 執行者：工作包 JT sub-agent
> 範圍：可改 staging ns（本包實際為**唯讀＋port-forward＋dry-run**，未修改任何集群資源）；修改 `docs/runbooks/staging-env.md`（升 v1.1）、`STATUS-MATRIX.md`（2.12 列）、新增 `hwyuan-gitops/platform/staging/e2e-test.sh` 與本檔。未刪除或搬移任何檔案；未寫入任何金鑰。
> 來源：`docs/WORKPKG-CK.md`（2.12 首建）、`docs/evaluations/staging-env.md`、`docs/evaluations/phase2-remaining.md`、`plan/docs/tasks.md` 2.12 DoD。KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。

## 結論

1. **2.12 staging 再驗通過**：CK 建立的 `staging` ns＋`staging-nginx`（nginx:1.27-alpine，replicas 1）仍正常運作（ns AGE 138m→140m，Pod 1/1 Running）。E2E 自查腳本 `hwyuan-gitops/platform/staging/e2e-test.sh` **7/7 PASS、exit 0**，涵蓋 Pod 存活、EndpointSlice、容器內 HTTP、port-forward→Service 真 HTTP 200、**跨 namespace DNS＋Service 路由**、`apply -k` 幂等性、資源占用。
2. **唯一異常（Pod 曾重啟 1 次）查出根因屬集群級事件，非 staging 自身問題**：Pod 於 2026-12-16T07:19:40Z 重啟（exit 255、reason Unknown）；同分鐘全集群共 **83 個容器**以相同 exit 255/Unknown 重啟，橫跨 kube-system／argocd／kyverno／monitoring／logging 等所有 namespace 與多個節點；節點 Ready lastTransition 為 2026-12-15T19:40:48Z（节点未重開），指向 container runtime／kubelet 層事件。staging pod 其後自動恢復，再驗時已連續 Ready＞2 小時、kube-probe 每 4–5 秒 200。
3. **交付**：E2E 腳本（可重複執行、唯讀、exit code＝FAIL 數）＋runbook v1.1（§3.1 再驗章節）＋matrix 2.12 列更新。2.12 維持「部分」：DoD 之「同一套 Terraform 以變數產生 staging」仍未做（CK 已標记偏差，本包無權限范围外改动 `hwyuan-infra`）。

## 一、產出／修改檔案

| # | 檔案 | 性質 | 內容 |
|---|---|---|---|
| 1 | `hwyuan-gitops/platform/staging/e2e-test.sh` | 新檔 | 7 項 E2E 自查腳本（唯讀＋port-forward＋server dry-run；trap 清理 port-forward；exit code＝FAIL 數） |
| 2 | `docs/runbooks/staging-env.md` | 修改（v1.0→v1.1） | 新增 §3.1 E2E 再驗結果；§1 節點數更新為 5 節點；§4 日常操作表加入 E2E 自查列 |
| 3 | `STATUS-MATRIX.md` | 修改 | 2.12 列尾加【WORKPKG-JT】再驗註記（狀態維持「部分」） |
| 4 | `docs/WORKPKG-JT.md` | 新檔 | 本檔 |

## 二、E2E 實測證據（2026-12-16 17:14–17:19 CST）

### 2.1 腳本結果（`bash e2e-test.sh` → `PASS=7 ***=0`、`EXIT=0`）

| # | 檢查 | 實測 |
|---|---|---|
| 1 | Pod 存活 | `staging-nginx-69b877c45-5fvdc` ready=True、state=running、restarts=1（節點 ip-172-31-38-199） |
| 2 | EndpointSlice | 位址 10.42.4.2（service selector 正确指向 pod） |
| 3 | 容器內 HTTP | `kubectl exec … wget http://localhost/` 回 "Welcome to nginx!" 預設頁 |
| 4 | Service 全路径真 HTTP | `port-forward svc/staging-nginx 18123:80` → `curl` 回 **HTTP 200、615 bytes**、含 "Welcome to nginx" |
| 5 | 跨 ns DNS＋Service 路由 | 自 `argocd` ns 的 `argocd-redis` pod `wget http://staging-nginx.staging.svc.cluster.local/` 回 nginx 頁；**nginx access log 同步記下來源 `10.42.3.238`（redis pod IP）、User-Agent Wget、200** —— CoreDNS→ClusterIP→kube-proxy 全鏈路證實 |
| 6 | 幂等性 | `kubectl apply -k platform/staging/ --dry-run=server`：namespace／service／deployment 全部 `unchanged` |
| 7 | 資源占用 | `top pods`：CPU 1–2m、memory 6Mi（requests 10m/32Mi 以下、limits 100m/64Mi 以內） |

### 2.2 其他再驗確認

- **標籤**：ns 带 `platform.hwyuan.uk/env=staging`、`app.kubernetes.io/part-of=hwyuan-staging`；deployment 同。✅
- **Kyverno**：掃描 4 個 ClusterPolicy 之 `spec.rules[].match.namespaceSelector`，無任何政策匹配 `staging`（與 CK 結論一致）。✅
- **Deployment conditions**：Available=True（"Deployment has minimum availability."）、Progressing=True（ReplicaSet 已 progress）。✅
- **集群變化**：節點已增為 **5 台**（新節點 `hwyuan-worker-kvm`／ip-172-31-6-23，Ready，AGE 80m）；staging pod 未被重排，仍在 ip-172-31-38-199。節點資源 CPU 6–76%、memory 18–71%，staging 占用可忽略。
- **readiness/liveness probe 實際作用中**：access log 每 4–5 秒一筆 `kube-probe/1.37` 200。

### 2.3 重啟根因調查（staging-nginx restarts=1）

- `lastState.terminated`：exit 255、reason Unknown、finishedAt `2026-12-16T07:19:40Z`（startedAt 06:55:42Z，即建立後約 24 分鐘）。
- 全集群掃描 `lastState.terminated.finishedAt ∈ 07:18–07:19Z`：**83 個容器**、exit 全為 255/Unknown，分兩個時間簇（07:18:47Z、07:19:39–40Z），遍及各 namespace（kube-system、argocd、kyverno、monitoring、logging、opencost、demo、img-compat、site-demo、test-app、chart-pkg、external-secrets、staging）。
- 節點 `ip-172-31-38-199` Ready lastTransitionTime＝2026-12-15T19:40:48Z，**節點本身未重開**；該节点上無其他 restarts>0 的 pod（除 staging 外皆為 DaemonSet 短視窗事件）。
- 判定：**集群級 container runtime／kubelet 層事件**（如 containerd 重启），非 staging 組態或映像問題；staging 自動恢復、其後無再重啟。事件發生時之 pod events 已过 TTL（`Events: <none>`），無法 further 追根；如需確切根因需节点层日誌（journalctl），超出本包范围。

## 三、未解決事項

1. **Terraform `env` 变數化**（2.12 DoD 第一項）：仍未做；需先检视 `hwyuan-infra` 是否已参数化（`staging-env.md` §4 步骤 1）。本包范围不含 `hwyuan-infra` 改动。【未実測】
2. **07:18–07:19Z 集群級重啟事件的确切根因**：建議平台包以节点 `journalctl -u containerd / kubelet` 追；若復發需開 incident。【未追根】
3. staging 域名／DNS 策略、监控告警裁剪、Argo CD 是否纳管 `platform/staging/`：承 CK 未解决事项，仍待决策。【不確定】
4. 本机残留一个**他包**的 port-forward 进程（pid 3096332，`kubectl port-forward -n traefik svc/traefik 18080:80`，占 127.0.0.1:18080）：非本包资产，未動；E2E 腳本已改用 18123 避開。若属遺留调试进程，可由 owner 决定终止。
5. E2E 腳本第 5 項依赖 `argocd-redis` 存在；若未來 argocd 移除，該項會 SKIP（不 FAIL），届时需换其他带 wget 的 pod 当探针。

## 四、限制遵守声明

- 未刪除／搬移任何檔案（仅新增 2 檔：e2e-test.sh、本檔；修改 2 檔：runbook、matrix，皆為內容更新）。
- 未写入任何金钥、密码或权杖。
- 同一步骤失败未超过 3 次（集群操作 0 次失败；脚本开发期间 2 次修正属本机脚本迭代，未触及集群变更）。
- 集群操作皆為唯讀或 dry-run；staging ns 资源未被修改（replicas、image、resources 均维持 CK 状态）。
- 全程繁體中文報告；節點位址引用以 `aws ec2 describe-instances`／WORKPKG-GG §2.1 為準（BL-057 註記遵守）。