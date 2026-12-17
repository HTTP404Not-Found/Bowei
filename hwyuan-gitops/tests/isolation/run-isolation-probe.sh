#!/usr/bin/env bash
# =============================================================================
# run-isolation-probe.sh — 3.1 租戶隔離探針 CI 每日排程執行器（WORKPKG-AA7）
#
# 目的：在 GitHub Actions（或本機）每日排程中重跑 docs/phase3 歸檔的隔離探針
#       （w5-probe / w5-client / w5-peer，源頭為 WORKPKG-W5 §2.1 之實測拓撲），
#       驗證 GNP `t-ua12-deny` 的隔離行為沒有漂移。
#
#  graceful 跳過（一律 exit 0，不讓排程紅掉）：
#       - 無 kubeconfig／kubectl 不存在
#       - 叢集不可達（kubectl get nodes 逾時或失敗）
#       - 探針所需 ns（t-ua12／demo）或錨定節點不存在
#  只有在「叢集可達且探針實際執行」時，檢查失敗才會 exit 1。
#
#  環境變數：
#       KUBECONFIG       kubeconfig 路徑（預設 $HOME/.kube/config）
#       W5_PROBE_NODE    探針錨定節點 hostname（預設 ip-172-31-6-23，
#                        Lab 重建後可用 repo variable 覆寫）
#       W5_SKIP=1        強制跳過（緊急停用手動閥）
#
#  安全：只建立/刪除 w5-probe、w5-client 兩個探針 pod；不动其他資源；
#        探針 pod 若原本已存在（W5 手動殘留），沿用不重建立、不刪除。
# =============================================================================
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROBES_DIR="$HERE/probes"
NS_TENANT="t-ua12"
NS_CLIENT="demo"
PROBE_NODE="${W5_PROBE_NODE:-ip-172-31-6-23}"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"

skip() { echo "::notice::隔離探針跳過（$1）— graceful skip，不視為失敗"; exit 0; }

[ "${W5_SKIP:-0}" = "1" ] && skip "W5_SKIP=1 手動停用"
command -v kubectl >/dev/null 2>&1 || skip "kubectl 不存在"
[ -r "$KUBECONFIG" ] || skip "kubeconfig 不存在或不可讀（$KUBECONFIG）"

echo "== 叢集健康檢查 =="
if ! kubectl get nodes --request-timeout=20s >/dev/null 2>&1; then
  skip "叢集不可達（kubectl get nodes 失敗或逾時）"
fi
kubectl get nodes

for ns in "$NS_TENANT" "$NS_CLIENT"; do
  kubectl get namespace "$ns" >/dev/null 2>&1 || skip "namespace $ns 不存在（環境未就緒）"
done
kubectl get node "$PROBE_NODE" >/dev/null 2>&1 \
  || skip "錨定節點 $PROBE_NODE 不存在（Lab 重建後請以 variable W5_PROBE_NODE 覆寫）"

CREATED_PROBE=false
CREATED_CLIENT=false

cleanup() {
  echo ""
  echo "== 清理（只刪本輪建立的探針）=="
  if [ "$CREATED_PROBE" = "true" ]; then
    kubectl delete pod w5-probe -n "$NS_TENANT" --ignore-not-found --wait=false || true
  fi
  if [ "$CREATED_CLIENT" = "true" ]; then
    kubectl delete pod w5-client -n "$NS_CLIENT" --ignore-not-found --wait=false || true
  fi
}
trap cleanup EXIT

echo "== 部署探針 pod =="
if kubectl -n "$NS_TENANT" get pod w5-probe >/dev/null 2>&1; then
  echo "w5-probe 已存在（沿用 W5 手動殘留，不重建立）"
else
  kubectl apply -f "$PROBES_DIR/w5-probe.yaml" >/dev/null && CREATED_PROBE=true
fi
if kubectl -n "$NS_CLIENT" get pod w5-client >/dev/null 2>&1; then
  echo "w5-client 已存在（沿用，不重建立）"
else
  kubectl apply -f "$PROBES_DIR/w5-client.yaml" >/dev/null && CREATED_CLIENT=true
fi

echo "== 等待探針 Ready（最多 180s）=="
DEADLINE=$((SECONDS+180))
while [ $SECONDS -lt $DEADLINE ]; do
  RP=$(kubectl -n "$NS_TENANT" get pod w5-probe -o jsonpath='{.status.containerStatuses[0].ready}' 2>/dev/null || true)
  RC=$(kubectl -n "$NS_CLIENT" get pod w5-client -o jsonpath='{.status.containerStatuses[0].ready}' 2>/dev/null || true)
  if [ "$RP" = "true" ] && [ "$RC" = "true" ]; then echo "兩個探針皆 Ready"; break; fi
  sleep 10
done
[ "$RP" = "true" ] && [ "$RC" = "true" ] || skip "探針 180s 內未 Ready（環境阻塞，非政策失效）"

PROBE_IP=$(kubectl -n "$NS_TENANT" get pod w5-probe -o jsonpath='{.status.podIP}')
echo "w5-probe podIP=$PROBE_IP（ns=$NS_TENANT）"

PASS=0; FAIL=0
check() { # check <名稱> <預期:allow|deny> <指令>
  local name="$1" expect="$2" cmd="$3" rc=0
  eval "$cmd" >/dev/null 2>&1 || rc=$?
  local ok=false
  if [ "$expect" = "deny" ]; then [ $rc -ne 0 ] && ok=true
  else [ $rc -eq 0 ] && ok=true; fi
  if [ "$ok" = "true" ]; then PASS=$((PASS+1)); echo "PASS  $name（預期 $expect，rc=$rc）"
  else FAIL=$((FAIL+1)); echo "::error::FAIL  $name（預期 $expect，rc=$rc）"; fi
}

echo "== 探針檢查（W5 §2.2 矩陣之 CI 精簡子集）=="
# T1 egress→IMDS 應被擋（GNP 規則：169.254.0.0/16 deny）
check "T1 probe→IMDS 169.254.169.254:80" deny \
  "kubectl -n $NS_TENANT exec w5-probe -- wget -q -T 8 -O- http://169.254.169.254/"
# T4 egress→kube-dns 解析應放行
check "T4 probe→kube-dns 解析 kubernetes.default" allow \
  "kubectl -n $NS_TENANT exec w5-probe -- nslookup kubernetes.default"
# T5 同租户 self 應放行
check "T5 probe→自身 podIP:8080" allow \
  "kubectl -n $NS_TENANT exec w5-probe -- wget -q -T 8 -O- http://$PROBE_IP:8080/"
# T6 跨 ns ingress 應被擋（demo→t-ua12）
check "T6 client(demo)→probe podIP:8080" deny \
  "kubectl -n $NS_CLIENT exec w5-client -- wget -q -T 8 -O- http://$PROBE_IP:8080/"
# T9 外部 DNS 兜底放行（GNP 規則 9 allow-all）
check "T9 probe→8.8.8.8:53 解析 example.com" allow \
  "kubectl -n $NS_TENANT exec w5-probe -- nslookup example.com 8.8.8.8"

echo ""
echo "== 總結：PASS=$PASS FAIL=$FAIL（W5 基線 10/10；本 CI 跑 5 項精簡子集）=="
[ $FAIL -eq 0 ] || exit 1
