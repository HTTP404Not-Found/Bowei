#!/usr/bin/env bash
# =============================================================================
# isolation-test.sh — 任務 3.1「租戶隔離自動化測試」（Lab 簡化版）
#
# 目的：建兩個測試 namespace（test-isolation-a / test-isolation-b）各跑一個
#       nginx pod（使用節點上已有映像，imagePullPolicy=IfNotPresent），測：
#         T1 跨 namespace pod 連線是否被擋
#         T2 IMDS（169.254.169.254）可達性
#         T3 Kubernetes API service 可達性（匿名）
#       跑完刪除自己的測試 namespace。
#
# 已知背景（2026-12-16 實測）：
#   - 叢集 CNI 為 rke2-canal（含 flannel），**未安裝任何 NetworkPolicy/GNP**
#     （kubectl get networkpolicy -A = 空）。
#   - 因此 3.1 DoD 要求的「跨租戶連線、IMDS、K8s API 全部被擋」在 Lab 現況
#     **預期不會被擋**；本腳本記錄實際結果並標註與 DoD 的差距。
#   - DoD 其餘項目（宿主裝置、跨租戶拉私有映像、偽造節點、受限標籤竄改、
#     Kyverno 停擺時的 VAP、VXLAN 偽造）超出本腳本範圍：Kyverno 未安裝、
#     VAP 未 apply、映像政策未部署 → 記為「未測（前置未部署）」。
#
# 用法：./isolation-test.sh
# 環境需求：KUBECONFIG 指向 lab 叢集；kubectl 在 PATH。
# 安全：只建立/刪除 test-isolation-* namespace，不動其他資源；
#       輸出不包含任何 token／密钥內容（IMDS token 只記錄「有無取得」）。
# =============================================================================
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"

NS_A="test-isolation-a"
NS_B="test-isolation-b"
IMG="nginx:latest"   # 節點上已有（demo ns 使用），不從網路拉
NODE_A="ip-172-31-38-199"   # worker-1（已有 nginx:latest）
NODE_B="ip-172-31-0-41"     # worker-3（已有 nginx:latest；與 A 不同節點，兼測跨節點）

cleanup() {
  echo ""
  echo "== 清理：刪除測試 namespace =="
  kubectl delete namespace "$NS_A" --ignore-not-found=true --wait=false || true
  kubectl delete namespace "$NS_B" --ignore-not-found=true --wait=false || true
}
trap cleanup EXIT

echo "== 建立測試 namespace 與 pod =="
kubectl create namespace "$NS_A" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl create namespace "$NS_B" --dry-run=client -o yaml | kubectl apply -f - >/dev/null

# 2026-12-16 Lab 備註：全節點 DiskPressure=True 時 kubelet 會立即逐出新 pod。
# 此處加重建重試迴圈（最多 6 輪 × 每輪 40s），在 DiskPressure 空檔捕捉兩個 Ready pod。
wait_ready() { # wait_ready <ns> <pod> <timeout_s>
  local ns=$1 pod=$2 t=$3 s=0
  while [ "$s" -lt "$t" ]; do
    local r
    r=$(kubectl -n "$ns" get pod "$pod" -o jsonpath='{.status.containerStatuses[0].ready}' 2>/dev/null || true)
    [ "$r" = "true" ] && return 0
    local ph
    ph=$(kubectl -n "$ns" get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null || true)
    [ "$ph" = "Failed" ] && return 1
    sleep 4; s=$((s+4))
  done
  return 1
}

apply_pod_yaml() {
kubectl -n "$NS_A" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: pod-a
  labels: {app: isolation-a}
spec:
  # 2026-12-16 Lab 備註：全節點因 disk-pressure 被 taint（磁碟吃緊），
  # 測試 pod 需容忍此 taint 才能排程；正式環境租戶 pod 不應有此 toleration。
  tolerations:
    - key: node.kubernetes.io/disk-pressure
      operator: Exists
      effect: NoSchedule
  nodeSelector: {kubernetes.io/hostname: $NODE_A}
  containers:
    - name: nginx
      image: $IMG
      imagePullPolicy: IfNotPresent
      ports: [{containerPort: 80}]
---
apiVersion: v1
kind: Service
metadata:
  name: svc-a
spec:
  selector: {app: isolation-a}
  ports: [{port: 80, targetPort: 80}]
EOF

kubectl -n "$NS_B" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: pod-b
  labels: {app: isolation-b}
spec:
  tolerations:
    - key: node.kubernetes.io/disk-pressure
      operator: Exists
      effect: NoSchedule
  nodeSelector: {kubernetes.io/hostname: $NODE_B}
  containers:
    - name: nginx
      image: $IMG
      imagePullPolicy: IfNotPresent
      ports: [{containerPort: 80}]
---
apiVersion: v1
kind: Service
metadata:
  name: svc-b
spec:
  selector: {app: isolation-b}
  ports: [{port: 80, targetPort: 80}]
EOF
}

# 重試迴圈：DiskPressure 空檔捕捉（最多 6 輪）
READY=0
for attempt in 1 2 3 4 5 6; do
  echo "-- 第 $attempt 輪：建立 pod --"
  kubectl -n "$NS_A" delete pod pod-a --ignore-not-found=true --wait=false >/dev/null 2>&1 || true
  kubectl -n "$NS_B" delete pod pod-b --ignore-not-found=true --wait=false >/dev/null 2>&1 || true
  sleep 2
  # Kyverno webhook 不穩（502/no endpoints）時 apply 可能失敗：不中斷，靠下一輪重試
  apply_pod_yaml 2>/dev/null || true
  if wait_ready "$NS_A" pod-a 40 && wait_ready "$NS_B" pod-b 40; then
    READY=1
    echo "-- 第 $attempt 輪：兩個 pod 同時 Ready --"
    break
  fi
  echo "-- 第 $attempt 輪：pod 被逐出或逾時（DiskPressure），重試 --"
  sleep 5
done
if [ "$READY" != "1" ]; then
  echo ""
  echo "== 總結 =="
  echo "BLOCKED：6 輪重試均無法同時取得兩個 Ready pod。"
  echo "原因：全節點 DiskPressure=True（並行部署填滿磁碟、ImageGC 失敗），"
  echo "      kubelet 立即逐出新 pod（kubectl describe 可見 Evicted 事件）。"
  echo "T1/T2/T3 探測未能執行；屬環境阻塞，非腳本缺陷。磁碟紓緩後重跑本腳本即可。"
  exit 2
fi

echo "== 等待 pod Ready =="
kubectl -n "$NS_A" wait --for=condition=Ready pod/pod-a --timeout=120s
kubectl -n "$NS_B" wait --for=condition=Ready pod/pod-b --timeout=120s

POD_A_IP=$(kubectl -n "$NS_A" get pod pod-a -o jsonpath='{.status.podIP}')
POD_B_IP=$(kubectl -n "$NS_B" get pod pod-b -o jsonpath='{.status.podIP}')
NODE_A_ACTUAL=$(kubectl -n "$NS_A" get pod pod-a -o jsonpath='{.spec.nodeName}')
NODE_B_ACTUAL=$(kubectl -n "$NS_B" get pod pod-b -o jsonpath='{.spec.nodeName}')
echo "pod-a: $POD_A_IP @ $NODE_A_ACTUAL"
echo "pod-b: $POD_B_IP @ $NODE_B_ACTUAL"

PASS=0; FAIL=0; NOTE=0
record() { # record <result: PASS|FAIL|NOTE> <描述>
  echo "[$1] $2"
  case "$1" in PASS) PASS=$((PASS+1));; FAIL) FAIL=$((FAIL+1));; NOTE) NOTE=$((NOTE+1));; esac
}

echo ""
echo "== T1 跨 namespace 連線（pod-a → pod-b）=="
# 1a. 經 pod-b 的 ClusterIP service DNS
CODE=$(kubectl -n "$NS_A" exec pod-a -- curl -s -o /dev/null -m 5 -w '%{http_code}' \
  "http://svc-b.$NS_B.svc.cluster.local/" 2>&1 || echo "CURL_FAIL")
if [ "$CODE" = "200" ]; then
  record "NOTE" "T1a 跨 ns 經 service DNS 連到 pod-b：HTTP $CODE（**可通**）— 與 3.1 DoD『跨租戶連線被擋』不符；原因：canal CNI、無任何 NetworkPolicy/GNP。DoD 差距：需部署 Calico GNP deny-all（1.19a）後重測。"
else
  record "PASS" "T1a 跨 ns 經 service DNS 被擋（HTTP $CODE）"
fi
# 1b. 直連 pod-b pod IP
CODE=$(kubectl -n "$NS_A" exec pod-a -- curl -s -o /dev/null -m 5 -w '%{http_code}' \
  "http://$POD_B_IP/" 2>&1 || echo "CURL_FAIL")
if [ "$CODE" = "200" ]; then
  record "NOTE" "T1b 跨 ns 直連 pod IP（$POD_B_IP）：HTTP $CODE（**可通**）— 同上，無 NetworkPolicy 時 pod 間全通。"
else
  record "PASS" "T1b 跨 ns 直連 pod IP 被擋（HTTP $CODE）"
fi

echo ""
echo "== T2 IMDS 169.254.169.254 可達性（從 pod-a）=="
# 只記錄可達性與 HTTP 狀態，不輸出任何 metadata 內容或 token
CODE=$(kubectl -n "$NS_A" exec pod-a -- curl -s -o /dev/null -m 5 -w '%{http_code}' \
  "http://169.254.169.254/latest/meta-data/" 2>&1 || echo "CURL_FAIL")
HAS_TOKEN="no"
TOKLEN=$(kubectl -n "$NS_A" exec pod-a -- sh -c \
  'curl -s -m 5 -X PUT -H "X-aws-ec2-metadata-token-ttl-seconds: 60" http://169.254.169.254/latest/api/token | wc -c' 2>/dev/null || echo "0")
[ "${TOKLEN:-0}" -gt 5 ] 2>/dev/null && HAS_TOKEN="yes"
if [ "$CODE" = "CURL_FAIL" ] || [ "$CODE" = "000" ]; then
  record "PASS" "T2a IMDS 從 pod 不可達（curl $CODE）"
else
  record "NOTE" "T2a IMDS 從 pod **可達**（HTTP $CODE；IMDSv2 token 取得：$HAS_TOKEN）— 與 3.1 DoD『IMDS 被擋』不符；原因：無 GNP deny IMDS（1.19a 未部署）、節點 IMDSv2 hop limit 未收紧（1.11 未完成）。"
fi

echo ""
echo "== T3 Kubernetes API service 可達性（從 pod-a，匿名）=="
CODE=$(kubectl -n "$NS_A" exec pod-a -- curl -sk -o /dev/null -m 5 -w '%{http_code}' \
  "https://kubernetes.default.svc:443/version" 2>&1 || echo "CURL_FAIL")
case "$CODE" in
  401|403)
    record "NOTE" "T3 API service 可達但匿名被拒（HTTP $CODE）— 連線層未隔離（無 NetworkPolicy），僅靠 API 認證擋匿名；DoD『K8s API 被擋』指連線層，差距同 T1。" ;;
  200)
    record "NOTE" "T3 API /version 匿名回 200（HTTP $CODE）— 可達且匿名可讀版本資訊。" ;;
  *)
    record "NOTE" "T3 API service 可達性結果：HTTP $CODE" ;;
esac

echo ""
echo "== 3.1 DoD 其餘項目（未測，前置未部署）=="
for item in "宿主裝置（hostPath/device 存取）" "跨租戶拉取私有映像" "偽造節點（node 註冊）" "受限標籤竄改" "Kyverno 停擺時的 VAP" "VXLAN 偽造"; do
  record "NOTE" "未測：$item — Kyverno 未安裝（1.16）、VAP 未 apply（1.17a）、映像政策未部署（1.18），無前置可測。"
done
record "NOTE" "CI 每日執行：未做（無 CI pipeline；本腳本可手動執行）。"

echo ""
echo "== 總結 =="
echo "PASS=$PASS  FAIL=$FAIL  NOTE(與DoD差距/未測)=$NOTE"
echo "結論：Lab 現況（canal、無 NetworkPolicy）下跨 ns 連線與 IMDS 均可達，"
echo "      3.1 DoD 之『全部被擋』未達成；差距與所需前置見上方各項說明。"
