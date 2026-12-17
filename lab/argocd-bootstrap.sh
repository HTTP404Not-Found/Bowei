#!/usr/bin/env bash
# =============================================================================
# argocd-bootstrap.sh — Argo CD 安裝 + root-app 套用（任務 1.1）
#
# 使用時機：等集群恢復（節點 Ready、可排程）後手動執行。
# 用法：
#   bash /home/ubuntu/hwyuan/lab/argocd-bootstrap.sh
# 可用環境變數覆寫：
#   KUBECONFIG   預設 /home/ubuntu/hwyuan/lab/kubeconfig.yaml
#   GITOPS_DIR   預設 /home/ubuntu/hwyuan/hwyuan-gitops
#   ARGOCD_NS    預設 argocd
#   ARGOCD_WAIT_SECONDS 等待 pod Ready 上限，預設 300
#
# 注意：本 script 只做安裝與套用，不自動 sync；sync 由 root-app 的
# automated syncPolicy 處理。repoURL 目前是 placeholder（REPLACE_OWNER），
# 套 root-app 前請先確認 hwyuan-gitops/bootstrap/root-app.yaml 內 repoURL
# 已指向實際 repo，否則 Argo CD 會一直顯示 Unknown/failed source。
# =============================================================================
set -euo pipefail

KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
GITOPS_DIR="${GITOPS_DIR:-/home/ubuntu/hwyuan/hwyuan-gitops}"
ARGOCD_NS="${ARGOCD_NS:-argocd}"
ARGOCD_WAIT_SECONDS="${ARGOCD_WAIT_SECONDS:-300}"
export KUBECONFIG

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_APP="${GITOPS_DIR}/bootstrap/root-app.yaml"

log()  { printf '[argocd-bootstrap] %s\n' "$*"; }
die()  { printf '[argocd-bootstrap][ERROR] %s\n' "$*" >&2; exit 1; }

# --- 0. 前置檢查 --------------------------------------------------------------
command -v kubectl >/dev/null 2>&1 || die "kubectl 不存在，請先安裝。"
[[ -f "$KUBECONFIG" ]] || die "KUBECONFIG 不存在：$KUBECONFIG"
[[ -f "$ROOT_APP" ]] || die "root-app.yaml 不存在：$ROOT_APP"

# 集群可連線？
if ! kubectl cluster-info >/dev/null 2>&1; then
  die "無法連線 cluster。請確認節點已恢復、kubeconfig 有效後再執行。"
fi

# 磁碟空間檢查（etcd 對 disk pressure 敏感）
avail_kb=$(df -Pk /var/lib/kubelet /var/lib/etcd 2>/dev/null | awk 'NR==2 {print $4; exit}')
if [[ -n "${avail_kb:-}" ]] && (( avail_kb < 1048576 )); then
  log "WARN：節點可用磁碟 < 1GB，etcd 可能進入 disk pressure。建議先清理。"
fi

# --- 1. 建立 namespace --------------------------------------------------------
log "建立 namespace: $ARGOCD_NS"
kubectl create namespace "$ARGOCD_NS" --dry-run=client -o yaml | kubectl apply -f -

# --- 2. 安裝 Argo CD（official stable manifest）-------------------------------
log "套用 Argo CD stable install.yaml"
kubectl apply -n "$ARGOCD_NS" -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml

# --- 3. 等待核心元件 Ready ----------------------------------------------------
# 任務要求等 3 個核心元件：argocd-server / argocd-repo-server / argocd-application-controller
log "等待 Argo CD 3 個核心 deployment 可用（上限 ${ARGOCD_WAIT_SECONDS}s）..."
kubectl wait --for=condition=available \
  deployment/argocd-server deployment/argocd-repo-server deployment/argocd-application-controller \
  --namespace "$ARGOCD_NS" --timeout="${ARGOCD_WAIT_SECONDS}s" \
  || die "等待逾時。請執行 'kubectl get pods -n $ARGOCD_NS' 檢查哪個 pod 卡住。"
kubectl get pods -n "$ARGOCD_NS"

# --- 4. admin 密碼取得方式 ----------------------------------------------------
cat <<'EOF'
------------------------------------------------------------------
Argo CD admin 初始密碼（hashed，第一次登入用）：

  kubectl -n argocd get secret argocd-initial-admin-secret \
    -o jsonpath='{.data.password}' | base64 -d ; echo

登入：
  argocd login <URL> --username admin --password <上面取得的密碼>
（建議登入後立刻更換密碼，並刪除 initial secret。）
------------------------------------------------------------------
EOF

# --- 5. 套用 root Application -------------------------------------------------
log "套用 root-app：$ROOT_APP"
kubectl apply -n "$ARGOCD_NS" -f "$ROOT_APP"

log "完成。root Application 會自動 sync（repoURL 需為真實位址）。"

# --- 6. 存取方式註明 ----------------------------------------------------------
cat <<'EOF'
------------------------------------------------------------------
Argo CD Web UI 存取：本環境没有 LoadBalancer / Ingress，
請用 port-forward（URL 是 localhost，非公網）：

  kubectl port-forward -n argocd svc/argocd-server 8443:443
  # 然後瀏覽器開啟 https://localhost:8443（憑證是自簽，需接受）
------------------------------------------------------------------
EOF

log "全部完成。"
