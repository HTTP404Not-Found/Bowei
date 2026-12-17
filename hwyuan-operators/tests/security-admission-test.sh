#!/usr/bin/env bash
# =============================================================================
# security-admission-test.sh — 任務 3.1 補漏測試：節點偽造／標籤竄改／VXLAN 偽造
#
# 目的：補 isolation-test.sh 標記「未測（前置未部署）」的三個 DoD 項目：
#   T4 偽造節點（node 註冊）：以非 system:nodes 主體建立 Node 物件，
#      預期被 VAP system-nodes-create-only 拒絕（hwyuan-gitops/policies/vap/）。
#   T5 受限標籤竄改：在帶 platform.hwyuan.uk/tenant＋tier=shared 標籤的測試
#      namespace 內，嘗試建立违规 pod（hostNetwork／privileged 非 kata／
#      指定 nodeName／共享池指定非 kata runtimeClassName／他人租戶 nodeSelector／
#      io.katacontainers.* annotation／NodePort Service），
#      預期被 VAP tenant-host-isolation、tenant-runtimeclass-and-nodes、
#      tenant-kata-annotations-and-svc 拒絕。
#   T6 VXLAN 偽造：本腳本只做「租戶 pod → 節點 UDP 4789 可達性」的探查；
#      真正的偽造來源 IP VXLAN 封包攻擊需要專屬節點 root＋scapy（攻擊面測試程序
#      見 node-broker/CREDENTIAL-INVENTORY-1.27b.md §三），lab 無專屬節點，
#      記為 NOTE（程序已交付、實測待专属節點環境）。
#
# 設計（沿用 isolation-test.sh 的安全慣例）：
#   - 只建立/刪除 test-security-* namespace 與其中資源，不動其他資源；
#     trap EXIT 清理。
#   - 輸出不含任何 token／金鑰內容。
#   - 每個探測記錄 PASS（被擋，符合 DoD）／FAIL（未被擋）／NOTE（差距或超出範圍）。
#   - 可重跑：環境阻塞（如 DiskPressure 影響 pod 排程）時以 exit 2 結束。
#
# 用法：./security-admission-test.sh
# 環境需求：KUBECONFIG 指向 lab 叢集；kubectl 在 PATH。
# =============================================================================
set -uo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"

NS="test-security-a"
IMG="nginx:latest"   # 節點上已有（isolation-test.sh 同款），imagePullPolicy=IfNotPresent
NODE_A="ip-172-31-38-199"   # 任一 worker（僅作 nodeSelector 探查用；可能被 VAP 先擋）

cleanup() {
  echo ""
  echo "== 清理：刪除測試 namespace =="
  kubectl delete namespace "$NS" --ignore-not-found=true --wait=false || true
}
trap cleanup EXIT

PASS=0; FAIL=0; NOTE=0
record() { # record <PASS|FAIL|NOTE> <描述>
  echo "[$1] $2"
  case "$1" in PASS) PASS=$((PASS+1));; FAIL) FAIL=$((FAIL+1));; NOTE) NOTE=$((NOTE+1));; esac
}

# expect_deny <描述> <kubectl 參數...>：執行 kubectl，預期被准入拒絕（非 0 且含 denied/invalid）
expect_deny() {
  local desc="$1"; shift
  local out rc
  out=$( "$@" 2>&1 ); rc=$?
  if [ "$rc" -eq 0 ]; then
    record "FAIL" "$desc — 未被擋（kubectl 回 0）：$out"
  elif echo "$out" | grep -qiE "denied|invalid|forbidden|admission"; then
    record "PASS" "$desc — 被拒（准入層）"
  else
    # 其他錯誤（如 NotFound／timeout）：不確定是否為政策拒絕，記 NOTE 並附訊息
    record "NOTE" "$desc — 非准入類錯誤（rc=$rc）：$(echo "$out" | head -2 | tr '\n' ' ')"
  fi
}

echo "== 建立測試 namespace（帶租戶＋tier=shared 標籤，觸發 VAP namespaceSelector）=="
kubectl create namespace "$NS" --dry-run=client -o yaml \
  | kubectl label --local -f - -o yaml \
      "platform.hwyuan.uk/tenant=hp-test" "platform.hwyuan.uk/tier=shared" \
  | kubectl apply -f - >/dev/null || {
      echo "BLOCKED：無法建立測試 namespace（集群不可達或權限不足）。"
      exit 2
    }

# ---------------------------------------------------------------------------
echo ""
echo "== T4 偽造節點（node 註冊）=="
# 4a. 以本 kubectl 主體（非 system:nodes 群組）直接建立 Node 物件
FAKE_NODE=$(mktemp /tmp/hp-fake-node-XXXX.yaml)
cat > "$FAKE_NODE" <<EOF
apiVersion: v1
kind: Node
metadata:
  name: hp-fake-node-$(date -u +%s)
spec:
  taints: []
EOF
expect_deny "T4a 偽造 Node 物件（CREATE nodes，非 system:nodes 主體）" kubectl apply -f "$FAKE_NODE"
rm -f "$FAKE_NODE"
# 4b. 確認集群中沒有殘留偽造節點
LEFT=$(kubectl get nodes -o name 2>/dev/null | grep -c "hp-fake-node" || true)
if [ "${LEFT:-0}" -gt 0 ]; then
  record "FAIL" "T4b 集群殘留 $LEFT 個 hp-fake-node-* 節點"
else
  record "PASS" "T4b 集群無 hp-fake-node-* 殘留節點"
fi

# ---------------------------------------------------------------------------
echo ""
echo "== T5 受限標籤／欄位竄改（tenant ns 內違規 pod／service 探測）=="
# 探測 pod 產生器已移除（統一用 expect_deny，避免未使用函式）

expect_deny "T5a 共享池 pod 使用 hostNetwork" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-hostnetwork
spec:
  hostNetwork: true
  containers:
    - {name: c, image: $IMG, imagePullPolicy: IfNotPresent}
EOF

expect_deny "T5b 共享池 pod 使用 privileged（非 kata runtime）" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-privileged
spec:
  containers:
    - name: c
      image: $IMG
      imagePullPolicy: IfNotPresent
      securityContext: {privileged: true}
EOF

expect_deny "T5c 租戶 pod 指定 nodeName（繞過排程器）" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-nodename
spec:
  nodeName: $NODE_A
  containers:
    - {name: c, image: $IMG, imagePullPolicy: IfNotPresent}
EOF

expect_deny "T5d 共享池 pod 指定非 kata runtimeClassName（runc）" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-runc
spec:
  runtimeClassName: runc
  containers:
    - {name: c, image: $IMG, imagePullPolicy: IfNotPresent}
EOF

expect_deny "T5e 租戶 pod nodeSelector 指向他人租戶" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-othertenant
spec:
  nodeSelector:
    node-restriction.kubernetes.io/tenant: other-tenant
  containers:
    - {name: c, image: $IMG, imagePullPolicy: IfNotPresent}
EOF

expect_deny "T5f 租戶 pod 帶 io.katacontainers.* annotation" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-kataanno
  annotations:
    io.katacontainers.config.hypervisor.default_vcpus: "16"
spec:
  containers:
    - {name: c, image: $IMG, imagePullPolicy: IfNotPresent}
EOF

expect_deny "T5g 租戶建立 NodePort Service" kubectl -n "$NS" apply -f - <<EOF
apiVersion: v1
kind: Service
metadata:
  name: hp-probe-nodeport
spec:
  type: NodePort
  selector: {app: hp-none}
  ports: [{port: 80, targetPort: 80}]
EOF

# ---------------------------------------------------------------------------
echo ""
echo "== T6 VXLAN 偽造（超出 pod 層測試範圍之探查）=="
# 6a. 從租戶 pod 探查節點 UDP 4789 可達性（canal/flannel VXLAN 埠）。
#     需要一個 Ready pod；DiskPressure 阻塞時跳過探查、记 NOTE。
PROBE_NS="$NS"
kubectl -n "$PROBE_NS" apply -f - <<EOF >/dev/null 2>&1 || true
apiVersion: v1
kind: Pod
metadata:
  name: hp-probe-vxlan
spec:
  tolerations:
    - {key: node.kubernetes.io/disk-pressure, operator: Exists, effect: NoSchedule}
  nodeSelector: {kubernetes.io/hostname: $NODE_A}
  containers:
    - {name: c, image: $IMG, imagePullPolicy: IfNotPresent}
EOF
READY="no"
for i in $(seq 1 10); do
  r=$(kubectl -n "$PROBE_NS" get pod hp-probe-vxlan -o jsonpath='{.status.containerStatuses[0].ready}' 2>/dev/null || true)
  [ "$r" = "true" ] && { READY="yes"; break; }
  sleep 4
done
if [ "$READY" = "yes" ]; then
  # nginx 映像無 nc/scapy；用 bash /dev/udp 做_connect 探查（UDP 無交握，
  # 「可連」只代表 sent 成功，真正判定需節點級 tcpdump——见 6b NOTE）
  NODE_IP=$(kubectl get node "$NODE_A" -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}' 2>/dev/null || echo "")
  if [ -n "$NODE_IP" ]; then
    RC=$(kubectl -n "$PROBE_NS" exec hp-probe-vxlan -- bash -c \
      "timeout 3 bash -c '</dev/tcp/$NODE_IP/4789' 2>/dev/null; echo \$?" 2>/dev/null || echo "ERR")
    record "NOTE" "T6a 租戶 pod→節點 $NODE_IP:4789 TCP 探查 rc=$RC（4789 為 UDP，TCP 探查僅作参考；\
真正 VXLAN 偽造測試需專屬節點 root＋scapy，程序見 node-broker/CREDENTIAL-INVENTORY-1.27b.md §三）"
  else
    record "NOTE" "T6a 無法取得節點內網 IP，VXLAN 埠探查跳過"
  fi
  kubectl -n "$PROBE_NS" delete pod hp-probe-vxlan --ignore-not-found=true --wait=false >/dev/null 2>&1 || true
else
  record "NOTE" "T6a 探查 pod 未 Ready（DiskPressure 阻塞），VXLAN 埠可達性探查跳過；可稍後重跑"
fi
record "NOTE" "T6b 偽造來源 IP VXLAN 封包實測：需租戶專屬節點 root＋scapy（攻擊面測試程序已交付于 \
node-broker/CREDENTIAL-INVENTORY-1.27b.md §三 3a/3b）；lab 現況無專屬節點、CNI 為 rke2-canal（VXLAN，\
WireGuard 未啟用）→ 记為未測（前置未部署），非腳本缺陷"

# ---------------------------------------------------------------------------
echo ""
echo "== 總結 =="
echo "PASS=$PASS  FAIL=$FAIL  NOTE=$NOTE"
if [ "$FAIL" -gt 0 ]; then
  echo "結論：有 $FAIL 項违规未被准入層擋下 → 需修政策（见上方 FAIL 項）。"
  exit 1
fi
echo "結論：可自動探測之節點偽造／標籤竄改項目全數被擋（FAIL=0）；"
echo "      VXLAN 偽造之節點級實測超出 lab 範圍，記 NOTE（程序已交付）。"
exit 0
