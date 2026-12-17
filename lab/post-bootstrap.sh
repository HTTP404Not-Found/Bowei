#!/usr/bin/env bash
# post-bootstrap.sh — 在 RKE2 4 節點叢集 Ready 後，一鍵部署 demo（nginx + whoami）。
# 用法：bash /home/ubuntu/hwyuan/lab/post-bootstrap.sh
# 前提：kubeconfig.yaml 已存在（由建叢集流程產生於 /home/ubuntu/hwyuan/lab/kubeconfig.yaml）。
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MANIFEST_DIR="${SCRIPT_DIR}/k8s"

echo "== [1/5] 節點狀態 =="
kubectl get nodes -o wide

echo
echo "== [2/5] 部署 manifests =="
kubectl apply -f "${MANIFEST_DIR}/"

echo
echo "== [3/5] 等待 rollout 完成 =="
kubectl -n demo rollout status deployment/nginx --timeout=180s
kubectl -n demo rollout status deployment/whoami --timeout=180s

echo
echo "== [4/5] demo namespace 狀態 =="
kubectl -n demo get pods -o wide
kubectl -n demo get svc

echo
echo "== [5/5] NodePort 連線性檢查（每個節點的 public IP）=="
NODE_IPS=(
  "44.247.27.229"  # hwyuan-control
  "184.35.35.55"   # hwyuan-worker-1
  "44.243.34.0"    # hwyuan-worker-2
  "34.221.146.47"  # hwyuan-worker-3
)

fail=0
for ip in "${NODE_IPS[@]}"; do
  for port in 30080 30081; do
    url="http://${ip}:${port}"
    if curl -fsS --max-time 10 "${url}/" >/dev/null 2>&1; then
      echo "OK   ${url}"
    else
      echo "FAIL ${url}"
      fail=1
    fi
  done
done

if [ "${fail}" -ne 0 ]; then
  echo
  echo "警告：部分 NodePort 檢查失敗。"
  echo "注意：目前 SG 僅放行 tcp 80/443/30080（见 DEPLOY_STATE.md），30081 對外 curl 會被擋。"
  echo "如需對外驗 30081，請先為 sg-0a0ded879f15b2787 加入 ingress tcp 30081。"
  exit 1
fi

echo
echo "全部檢查通過。"
