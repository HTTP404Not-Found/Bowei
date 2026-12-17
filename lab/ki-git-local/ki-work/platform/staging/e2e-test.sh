#!/usr/bin/env bash
# =============================================================
# Staging E2E 測試（任務 2.12；WORKPKG-JT 產出，2026-12-16）
# 真走全鏈路：Pod 存活 → Endpoints → exec HTTP → port-forward
#   Service 全路径 HTTP 200 → 跨 namespace DNS/Service 路由
#   → apply -k 幂等性（server dry-run）→ 資源占用
# 用法：
#   export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
#   bash e2e-test.sh            # 在本目錄（platform/staging/）執行
# 結束時以 FAIL 數作為 exit code（0＝全部通過）。
# 约束：只讀＋port-forward＋dry-run，不建立／修改任何資源。
# =============================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PASS=*** FAIL=0
PF_PID=""
cleanup() { [ -n "$PF_PID" ] && kill "$PF_PID" 2>/dev/null; }
trap cleanup EXIT

ok()   { PASS=*** echo "PASS: $1"; }
bad()  { FAIL=$((FAIL+1)); echo "FAIL: $1"; }
skip() { echo "SKIP: $1"; }

# 1. Pod 存活且 Ready（1/1，無 CrashLoop）
READY=$(kubectl -n staging get pods -l app=staging-nginx -o json 2>/dev/null | python3 -c '
import json,sys
d=json.load(sys.stdin)
items=d.get("items",[])
if not items:
    print("NOPAWS"); sys.exit()
p=items[0]
cs=p["status"]["containerStatuses"][0]
rc=cs["restartCount"]
state=list(cs["state"].keys())[0]
print(str(cs["ready"])+"|"+state+"|"+str(rc))' 2>/dev/null)
if [[ "$READY" == True\|running\|* ]]; then
  ok "pod 1/1 Running（ready|state|restarts=$READY）"
else
  bad "pod 狀態異常：$READY"
fi

# 2. Endpoints 指向 Pod IP
EP_ADDRS=$(kubectl -n staging get endpointslice -l kubernetes.io/service-name=staging-nginx -o jsonpath='{.items[*].endpoints[*].addresses[*]}' 2>/dev/null)
if [ -n "$EP_ADDRS" ]; then ok "EndpointSlice 有位址：$EP_ADDRS"; else bad "EndpointSlice 無位址"; fi

# 3. exec HTTP（容器內直接响应）
BODY=$(kubectl -n staging exec deploy/staging-nginx -- wget -qO- --timeout=5 http://localhost/ 2>/dev/null | head -c 200)
if echo "$BODY" | grep -q "Welcome to nginx"; then ok "exec wget 回 nginx 預設頁"; else bad "exec wget 無預期的 nginx 頁面"; fi

# 4. port-forward → Service 全路径真 HTTP（期望 200＋Welcome to nginx）
PORT=18123
kubectl -n staging port-forward svc/staging-nginx ${PORT}:80 >/tmp/staging-e2e-pf.log 2>&1 &
PF_PID=$!
sleep 5
CODE=$(curl -s -o /tmp/staging-e2e.html -w "%{http_code}" --max-time 10 "http://127.0.0.1:${PORT}/" 2>/dev/null)
if [ "$CODE" = "200" ] && grep -q "Welcome to nginx" /tmp/staging-e2e.html 2>/dev/null; then
  ok "port-forward HTTP 200＋nginx 頁面（size=$(stat -c%s /tmp/staging-e2e.html 2>/dev/null)）"
else
  bad "port-forward HTTP 異常：code=$CODE"
fi
kill "$PF_PID" 2>/dev/null; wait "$PF_PID" 2>/dev/null; PF_PID=""

# 5. 跨 namespace DNS＋Service 路由（CoreDNS→ClusterIP→kube-proxy）
#    優先用 argocd-redis（alpine busybox 有 wget）；不存在則 skip。
if kubectl -n argocd get deploy argocd-redis >/dev/null 2>&1; then
  XBODY=$(kubectl -n argocd exec deploy/argocd-redis -c redis -- wget -qO- --timeout=5 http://staging-nginx.staging.svc.cluster.local/ 2>/dev/null | head -c 200)
  if echo "$XBODY" | grep -q "Welcome to nginx"; then
    ok "跨 ns（argocd→staging）DNS＋Service 路由通"
  else
    bad "跨 ns 路由失敗"
  fi
else
  skip "無 argocd-redis，跨 ns 路由未測"
fi

# 6. apply -k 幂等性（server dry-run，全部 unchanged）
DRY=$(kubectl apply -k "$SCRIPT_DIR" --dry-run=server 2>&1)
if echo "$DRY" | grep -q "unchanged" && ! echo "$DRY" | grep -qiE "configured|created"; then
  ok "apply -k server dry-run 全部 unchanged（幂等）"
else
  bad "apply -k dry-run 有變更：$(echo "$DRY" | head -3)"
fi

# 7. 資源占用（確認极小、未挤占）
TOP=$(kubectl -n staging top pods --no-headers 2>/dev/null)
if [ -n "$TOP" ]; then ok "top pods：$(echo "$TOP" | tr '\n' '; ')"; else skip "metrics-server 無資料，top 未測"; fi

echo "----------------------------------------"
echo "E2E 結果：PASS=$PASS ***=$FAIL"
exit "$FAIL"