# lab-DEMO.md — RKE2 叢集部署後的 Demo（nginx + whoami）

更新時間：2026-12-16

## 交付檔案

| 檔案 | 內容 |
|---|---|
| `k8s/00-namespace.yaml` | Namespace `demo` |
| `k8s/10-nginx.yaml` | Deployment `nginx` 3 副本（image `nginx:latest`，port 80）+ Service `nginx` NodePort **30080** |
| `k8s/20-whoami.yaml` | Deployment `whoami` 2 副本（image `traefik/whoami:latest`，port 80）+ Service `whoami` NodePort **30081** |
| `post-bootstrap.sh` | 一鍵部署 + 驗證腳本 |

## 使用方式

前提：4 節點 RKE2 叢集已 Ready（見 `DEPLOY_STATE.md`），且 kubeconfig 已放在 `/home/ubuntu/hwyuan/lab/kubeconfig.yaml`。

```bash
bash /home/ubuntu/hwyuan/lab/post-bootstrap.sh
```

腳本流程（`set -euo pipefail`，任何步驟失敗即非零退出）：

1. `export KUBECONFIG=${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}`
2. `kubectl get nodes -o wide`
3. `kubectl apply -f k8s/`
4. `kubectl -n demo rollout status deployment/nginx --timeout=180s`、同 whoami
5. `kubectl -n demo get pods -o wide`、`kubectl -n demo get svc`
6. 對 4 個節點 public IP 的 `:30080` 與 `:30081` 逐一 `curl -fsS`，全部通過印 `OK`，否则印 `FAIL` 並以 exit 1 結束

也可以手動分步執行：

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl apply -f /home/ubuntu/hwyuan/lab/k8s/
kubectl -n demo get pods,svc -o wide
curl http://<任一 public IP>:30080/   # nginx
curl http://<任一 public IP>:30081/   # whoami（Hostname/Address）
```

## 驗證結果（實際輸出，2026-12-16）

尚未 apply 到真叢集（叢集仍在建置中）；以下為本次交付前的靜態驗證實際輸出。

### YAML 驗證（python3 yaml.safe_load_all）

```
$ python3 -c "import yaml,glob; [print('OK',f,[d['kind'] for d in yaml.safe_load_all(open(f)) if d]) for f in sorted(glob.glob('/home/ubuntu/hwyuan/lab/k8s/*.yaml'))]"
OK /home/ubuntu/hwyuan/lab/k8s/00-namespace.yaml ['Namespace']
OK /home/ubuntu/hwyuan/lab/k8s/10-nginx.yaml ['Deployment', 'Service']
OK /home/ubuntu/hwyuan/lab/k8s/20-whoami.yaml ['Deployment', 'Service']
```

### Shell 語法驗證

```
$ bash -n /home/ubuntu/hwyuan/lab/post-bootstrap.sh
（無輸出，exit code 0）
```

shellcheck 未安裝，改用 `bash -n`。腳本已 `chmod +x`。

## 注意事項

- **SG 尚未放行 30081**：`DEPLOY_STATE.md` 記載 SG ingress 僅開 tcp 80/443/30080（0.0.0.0/0）與本機 IP 的 6443/9345。對外 curl `:30081`（whoami）會被安全群組擋下，`post-bootstrap.sh` 會因此 FAIL。如需對外驗 30081，請先為 `sg-0a0ded879f15b2787` 加 ingress tcp 30081（此操作屬建叢集子代理/使用者範圍，本任务未執行）。
- 叢集內部（同節點或 pod 網路）存取 30081 不受 SG 限制；`kubectl` 與叢集內部的驗證仍可行。
- 節點 public IP 硬編碼在 `post-bootstrap.sh` 的 `NODE_IPS` 陣列（来自 DEPLOY_STATE.md 2026-12-16 版本）；若叢集重建導致 IP 變動，需同步更新該陣列。
