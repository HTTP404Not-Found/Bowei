# Argo CD Bootstrap 使用說明（任務 1.1）

對應腳本：`lab/argocd-bootstrap.sh`（**尚未執行**，等叢集恢復後手動跑）。

## 這個 script 做什麼

1. 前置檢查：kubectl 存在、kubeconfig 存在、cluster 可連線、磁碟空間粗檢。
2. `kubectl create namespace argocd`（idempotent，用 dry-run + apply）。
3. 套用官方 stable manifest：
   `https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml`
4. 等 3 個核心 deployment 變 available：
   `argocd-server`、`argocd-repo-server`、`argocd-application-controller`（上限 300s，可用 `ARGOCD_WAIT_SECONDS` 調整）。
5. 印出 admin 初始密碼取得方式。
6. 套用 `hwyuan-gitops/bootstrap/root-app.yaml`（root Application，含 automated sync）。
7. 印出 Web UI 存取方式（port-forward）。

## 怎麼執行

```bash
# 集群恢復後（節點 Ready、可排程 pod）
bash /home/ubuntu/hwyuan/lab/argocd-bootstrap.sh
```

可覆寫環境變數：

| 變數 | 預設 |
|---|---|
| `KUBECONFIG` | `/home/ubuntu/hwyuan/lab/kubeconfig.yaml` |
| `GITOPS_DIR` | `/home/ubuntu/hwyuan/hwyuan-gitops` |
| `ARGOCD_NS` | `argocd` |
| `ARGOCD_WAIT_SECONDS` | `300` |

## 執行後怎麼登入 / 開啟 UI

```bash
# 1. 取 admin 初始密碼
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d ; echo

# 2. port-forward（本環境無 LoadBalancer/Ingress，URL 是 localhost）
kubectl port-forward -n argocd svc/argocd-server 8443:443

# 3. 瀏覽器開 https://localhost:8443（自簽憑證，需接受），
#    帳號 admin / 密碼同上。登入後建議立即改密碼並刪除 initial secret。

# CLI（如已安裝 argocd）：
argocd login localhost:8443 --username admin --password '<密碼>' --insecure
```

## 注意事項

- **root-app.yaml 的 repoURL 是 placeholder**（`https://github.com/REPLACE_OWNER/hwyuan-gitops.git`）。
  套用前必須先改成實際 repo 位置，否則 root Application 的 source 會失敗，
  後續 platform/policies 都不會展開。這是目前 script 唯一需要人工確認的點。
- **磁碟空間**：etcd 對 disk pressure 敏感（可用空間過低會讓 apiserver 驅逐 pod）。
  script 會在開始前粗檢 `< 1GB` 時給 WARN。執行前建議：
  ```bash
  df -h /var/lib/etcd /var/lib/kubelet
  # 若吃緊，先清 image：crictl rmi --prune 或檢查 containerd 快照
  ```
- **內存**：Argo CD 全套（server/repo-server/controller/redis/dex/notifications）
  大約需要 1.5–2 GB 記憶體；repo-server 在 repo 很大或 manifest 很多時會明顯上升。
  小叢集（如 lab 的單節點）執行前確認：
  ```bash
  free -h
  kubectl describe nodes | grep -A5 'Allocated resources'
  ```
  若記憶體緊張，可先不要套 notifications（stable manifest 內可移除），或調低
  `repo-server` 的 memory limit。
- **stable manifest 是浮動版本**：`/stable/` 指向當前最新 stable tag。若需要鎖定版本，
  把 URL 換成具體版本（例如 `v2.13.x/manifests/install.yaml`）。
- **失敗重跑**：script 是 idempotent 的（create ns 用 dry-run+apply、apply 可重入、
  wait 可重試）。若卡在某一步，看輸出中的 `[argocd-bootstrap][ERROR]` 行，
  用 `kubectl get pods -n argocd` / `kubectl describe` 排查後直接重跑。
- **root-app 的 sync 是 automated**：套上後 Argo CD 會自己 sync `bootstrap/` 目錄
  （含 applicationset-platform、appproject-tenants），不需要手動 sync。

## 验证成功

```bash
kubectl get applications -n argocd          # root 應出現且 Synced/Healthy
kubectl get applicationsets -A              # platform ApplicationSet 展开
kubectl get apps -A                          # 各 tenant app
```
