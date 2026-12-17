# Runbook：Staging 環境（任務 2.12）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——RESTARTS 現況註記、簡體字回掃；前版 v1.1 由工作包 JT 加入 E2E 再驗結果與自查腳本，v1.0 工作包 CK 產出）
> 關聯：`docs/evaluations/staging-env.md`（設計評估）、`docs/evaluations/phase2-remaining.md`、`hwyuan-gitops/platform/staging/`（清單）。

## 1. 目的與範圍

在 Lab 集群（現況 5 節點：1 控制＋4 工作，含新節點 `hwyuan-worker-kvm`；節點位址以 `aws ec2 describe-instances` 為準，見 `docs/WORKPKG-GG.md` §2.1）建立**單一** `staging` namespace，以最小資源承載一個 nginx 部署，供 Phase 2 功能（Windows、EFS、排程等）在正式部署前先行驗證。

**裁剪原則**（依 `staging-env.md` §2）：
- 只建 1 個 namespace（`staging`），不掛公网域名、不對外服務。
- replicas 固定 1；requests cpu 10m／memory 32Mi；limits cpu 100m／memory 64Mi。
- 使用集群已缓存的映像 `nginx:1.27-alpine`，避免额外拉取。
- 計費／標籤：namespace 與工作負載均带 `platform.hwyuan.uk/env=staging` 標籤，便於成本歸集。

## 2. 建立（已執行，2026-12-16）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl apply -k hwyuan-gitops/platform/staging/
```

清單位置：`hwyuan-gitops/platform/staging/`（kustomization＋namespace＋deployment＋service）。

## 3. 驗證

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# 3.1 Pod 存活且 Ready
kubectl -n staging get pods          # 期望 1/1 Running（WORKPKG-JJ 註記 2026-12-16：現況 RESTARTS=1，屬一次性重啟，見下文 §3.1）
# 3.2 服务可响应
kubectl -n staging exec deploy/staging-nginx -- wget -qO- http://localhost/ | head -3
# 3.3 资源占用（确认未挤占生产工作负载）
kubectl -n staging top pods
kubectl top nodes
```

**2026-12-16 實測結果**：
- Pod `staging-nginx-*` 1/1 Running（節點 ip-172-31-38-199），RESTARTS=0。
- `wget http://localhost/` 回傳 nginx 預設頁面（HTTP 200）。
- Service `staging-nginx` ClusterIP 80/TCP 已建立。

### 3.1 E2E 再驗（WORKPKG-JT，2026-12-16 17:14–17:19 CST）

自查腳本：`hwyuan-gitops/platform/staging/e2e-test.sh`（唯讀＋port-forward＋dry-run，不修改資源；exit code＝FAIL 數）。

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
bash hwyuan-gitops/platform/staging/e2e-test.sh   # 期望 PASS=7 FAIL=0、EXIT=0
```

**再驗結果（7/7 PASS，2026-12-16）**：

| # | 檢查 | 結果 |
|---|---|---|
| 1 | Pod 1/1 Running | ✅（ready=True、state=running、restarts=1，見下） |
| 2 | EndpointSlice 有位址 | ✅ 10.42.4.2 |
| 3 | 容器內 `wget localhost` | ✅ nginx 預設頁 |
| 4 | port-forward→Service 真 HTTP | ✅ HTTP 200、615 bytes、含 "Welcome to nginx" |
| 5 | 跨 ns DNS＋Service 路由（argocd-redis→`staging-nginx.staging.svc.cluster.local`） | ✅ HTTP 200；nginx access log 記下來源 10.42.3.238（User-Agent Wget） |
| 6 | `kubectl apply -k --dry-run=server` 幂等 | ✅ namespace/service/deployment 全部 unchanged |
| 7 | 資源占用 | ✅ CPU 1–2m、memory 6Mi（遠低於 requests 10m/32Mi 之監控基準） |

**唯一 restart  investigation**：Pod 曾於 2026-12-16T07:19:40Z 重啟一次（exit 255、reason Unknown）。查全集群同一時段（07:18:47–07:19:40Z）共有 **83 個容器**以相同 exit 255/Unknown 重啟，橫跨 kube-system、argocd、kyverno、monitoring、logging 等所有 namespace 與多個節點——屬**集群級事件**（節點 Ready lastTransition 為 2026-12-15T19:40:48Z，節點未重開；指向 container runtime／kubelet 層），**非 staging 自身問題**。staging pod 其後自動恢復，至再驗時已連續 Ready ＞2 小時、probe 正常（access log 每 4–5 秒一筆 kube-probe 200）。

**其他再驗確認**：
- 標籤：ns 與 deployment 均带 `platform.hwyuan.uk/env=staging`、`app.kubernetes.io/part-of=hwyuan-staging`。✅
- Kyverno：4 個 ClusterPolicy 的 namespaceSelector 均未匹配 `staging`（scan 確認）。✅
- 集群現況已為 5 節點（新節點 `hwyuan-worker-kvm`／ip-172-31-6-23 加入，Ready）。staging pod 仍在 ip-172-31-38-199，未受新節點影響。
- 節點資源（2026-12-16 17:16 CST）：CPU 6–76%、memory 18–71%，staging 占用可忽略。

## 4. 日常操作

| 操作 | 指令 |
|---|---|
| 查看狀態 | `kubectl -n staging get pods,svc,deploy` |
| **E2E 自查（推荐，7 項全鏈路）** | `bash hwyuan-gitops/platform/staging/e2e-test.sh` |
| 查看日誌 | `kubectl -n staging logs deploy/staging-nginx` |
| 更新映像 | 改 `platform/staging/deployment.yaml` 的 image 後重新 `kubectl apply -k` |
| 缩容至零（省资源） | `kubectl -n staging scale deploy/staging-nginx --replicas=0` |
| 整体销毁 | `kubectl delete -k hwyuan-gitops/platform/staging/` |

## 5. 注意事項

1. **集群资源紧**：staging 总 requests 約 10m CPU／32Mi，任何扩张（加 replicas、加大 resources、加 sidecar）须先 `kubectl top nodes` 確認餘量。
2. **不建第二個 ns**：任務限制只建 1 個 staging namespace；需要第二套部署時以同 ns 內不同 deployment 呈現。
3. **Kyverno 政策不影響**：既有 `shared-pool-*`／`dedicated-*` ClusterPolicy 仅匹配 `t-*` namespace，`staging` ns 不受注入／驗證影響（已查 spec.rules.match 确认）。
4. **未做项**：Terraform 變數化（`staging-env.md` §4 步骤 1）仍需檢視 `hwyuan-infra` 現有結構後實作；本包仅落地集群端最小 staging，屬「第二套小部署」路徑。
5. 未寫入任何金鑰、密碼或權杖。

## 6. 未驗證事項

- staging 域名／DNS 策略（是否挂 `staging.hwyuan.uk`）【不確定，待决策】。
- 监控／告警在 staging 的裁剪程度（目前完全未接入告警链）。
- Terraform `env` 變數化的實際可行性【未實測，見 staging-env.md §5】。