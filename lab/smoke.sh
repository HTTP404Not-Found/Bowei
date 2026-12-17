#!/usr/bin/env bash
# smoke.sh — 一鍵唯讀健康檢查：4 節點 × 4 NodePort + kubectl 狀態
set -u

export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"

NODES=(44.247.27.229 184.35.35.55 44.243.34.0 34.221.146.47)
PORTS=(30080 30081 30082 30090)
CURL_TIMEOUT=10

FAIL=0
TOTAL=0

echo "=== HTTP 檢查（4 節點 × 4 埠）==="
for node in "${NODES[@]}"; do
  for port in "${PORTS[@]}"; do
    TOTAL=$((TOTAL+1))
    code=$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout "$CURL_TIMEOUT" --max-time "$((CURL_TIMEOUT*2))" "http://$node:$port/" 2>/dev/null)
    if [[ "$code" =~ ^[23] ]]; then
      echo "OK   $node:$port (HTTP $code)"
    else
      echo "FAIL $node:$port (HTTP ${code:-no-response})"
      FAIL=$((FAIL+1))
    fi
  done
done

echo
echo "=== kubectl get nodes ==="
if ! kubectl get nodes; then
  echo "FAIL kubectl get nodes"
  FAIL=$((FAIL+1))
fi

echo
echo "=== Running pods ==="
if pods=$(kubectl get pods -A 2>/dev/null | awk '$4=="Running" {c++} END {print c+0}'); then
  echo "Running pods: $pods"
  if [[ "$pods" -eq 0 ]]; then
    echo "FAIL 無 Running pods"
    FAIL=$((FAIL+1))
  fi
else
  echo "FAIL kubectl get pods"
  FAIL=$((FAIL+1))
fi

echo
echo "=== Summary ==="
echo "HTTP 檢查: $TOTAL 項；整體 FAIL: $FAIL 項"
if [[ "$FAIL" -eq 0 ]]; then
  echo "RESULT: ALL OK"
  exit 0
else
  echo "RESULT: $FAIL 項 FAIL"
  exit 1
fi
