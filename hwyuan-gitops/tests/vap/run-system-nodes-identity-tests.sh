#!/usr/bin/env bash
# WORKPKG-IP：system-nodes-identity VAP（1.17a system:nodes 防偽造強化）叢集准入測試。
# 用法：bash tests/vap/run-system-nodes-identity-tests.sh   （需要可用 kubectl context）
# 只建立 *-iptest／iptest-* 命名之临时资源，结束时全数清理；不触碰既有政策与工作负载。
#
# 设计 notes（实测踩坑，详见 WORKPKG-IP.md）：
# - CREATE 情境用 `kubectl create --dry-run=server`：`apply` 会先 GET 现有物件，
#   impersonated 节点身分在 GET 阶段就被 Node authorizer 挡（"cannot read ... only its
#   own Node object"），到不了准入层，测不到 VAP。
# - 全部情境皆 --dry-run=server，不持久化任何物件。
# - 本集群（RKE2 v1.37.3）内置防护层会先于／重叠于本 VAP：
#   * Node authorizer：system:node:X 不得修改别台节点（含 CREATE 别台）→ I2 由此层挡；
#   * NodeRestriction admission：system:nodes 不得设置 node-restriction.kubernetes.io/*
#     与 node-role.kubernetes.io/* 标签（CREATE＋UPDATE）→ I4／I5／I7 由此层挡。
#   本 VAP 的对应规则为第二层防护（NodeRestriction 被停用或他集群时仍生效）；
#   I3（非 node 的 system:nodes 身份）只有本 VAP 挡得住，是 VAP 生效的直接证据。
set -euo pipefail
cd "$(dirname "$0")/../.."   # repo root
VAP_DIR=policies/vap
PASS=*** FAIL=0

ok()  { PASS=*** echo "PASS: $1"; }
bad() { FAIL=$((FAIL+1)); echo "FAIL: $1"; }

# 拒绝层归类（记录用；任何一层拒绝都算安全结果达成）
layer_of() { # $1=输出
  if echo "$1" | grep -qF 'system-nodes-identity-iptest'; then echo "VAP(system-nodes-identity)"
  elif echo "$1" | grep -qF 'system-nodes-create-only'; then echo "VAP(system-nodes-create-only／BC)"
  elif echo "$1" | grep -q 'not allowed to set the following labels\|not allowed to modify labels'; then echo "NodeRestriction(内置admission)"
  elif echo "$1" | grep -qF 'not allowed to modify node'; then echo "Node authorizer"
  elif echo "$1" | grep -qF 'Forbidden'; then echo "RBAC/其他Forbidden"
  else echo "unknown"; fi
}

expect_deny() { # $1=描述 $2=输出 $3=选用：输出须含之字串
  local desc="$1" out="$2" want="${3:-}"
  if echo "$out" | grep -qiE 'forbidden|denied|invalid'; then
    if [ -n "$want" ] && ! echo "$out" | grep -qF "$want"; then
      bad "$desc（应含 '$want'，实际: $out）"
    else
      ok "$desc → 拒绝［层: $(layer_of "$out")］"
    fi
  else
    bad "$desc（应被拒，实际放行: $out）"
  fi
}

expect_allow() { # $1=描述 $2=输出 $3=选用：输出须含之字串
  local desc="$1" out="$2" want="${3:-}"
  if echo "$out" | grep -qiE 'error|forbidden|denied|invalid'; then
    bad "$desc（应放行，实际: $out）"
  elif [ -n "$want" ] && ! echo "$out" | grep -qF "$want"; then
    bad "$desc（应含 '$want'，实际: $out）"
  else
    ok "$desc → 放行"
  fi
}

cleanup() {
  kubectl delete validatingadmissionpolicybinding system-nodes-identity-iptest --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete validatingadmissionpolicy system-nodes-identity-iptest --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete clusterrolebinding iptest-nodes-impersonate --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete clusterrole iptest-nodes-role --ignore-not-found >/dev/null 2>&1 || true
}
trap cleanup EXIT

cleanup   # 清除前次执行残留（幂等重跑）
echo "== 准备：-iptest 政策副本＋临时 RBAC（group iptest-nodes：create/update nodes） =="
NODES_BEFORE=$(kubectl get nodes --no-headers | wc -l)
WORKER=$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' --no-headers -o custom-columns=NAME:.metadata.name | head -1)
[ -n "$WORKER" ] || { echo "找不到 worker 节点，结束"; exit 1; }
echo "worker 节点: $WORKER"
WORKER_LABELS=$(kubectl get node "$WORKER" -o jsonpath='{.metadata.labels}' 2>/dev/null || echo '{}')
case "$WORKER_LABELS" in *node-restriction.kubernetes.io/pool*) echo "（$WORKER 带 pool 标签→I8 同时验证 VAP-D「保留既有标签」路径）";; *) echo "（$WORKER 无 pool 标签→I8 仅验证心跳回归）";; esac

python3 - "$VAP_DIR" <<'EOF'
import sys, yaml
vap_dir = sys.argv[1]
docs = list(yaml.safe_load_all(open(f'{vap_dir}/system-nodes-identity.yaml')))
for d in docs:
    d['metadata']['name'] += '-iptest'
    if d['kind'] == 'ValidatingAdmissionPolicyBinding':
        d['spec']['policyName'] += '-iptest'
open('/tmp/iptest-nodes.yaml','w').write(yaml.safe_dump_all(docs))
EOF
kubectl apply -f /tmp/iptest-nodes.yaml >/dev/null
kubectl create clusterrole iptest-nodes-role --verb=create --verb=update --resource=nodes >/dev/null
kubectl create clusterrolebinding iptest-nodes-impersonate --clusterrole=iptest-nodes-role --group=iptest-nodes >/dev/null
sleep 5

NODE_CLEAN='apiVersion: v1
kind: Node
metadata:
  name: iptest-probe-a
spec:
  taints: []'
NODE_OTHER='apiVersion: v1
kind: Node
metadata:
  name: iptest-probe-b
spec:
  taints: []'
NODE_TENANT='apiVersion: v1
kind: Node
metadata:
  name: iptest-probe-a
  labels:
    node-restriction.kubernetes.io/tenant: t-victim
spec:
  taints: []'
NODE_POOL='apiVersion: v1
kind: Node
metadata:
  name: iptest-probe-a
  labels:
    node-restriction.kubernetes.io/pool: dedicated
spec:
  taints: []'

AS_NODE_A="--as=system:node:iptest-probe-a --as-group=system:nodes --as-group=iptest-nodes"

echo "== CREATE 情境 =="
OUT=$(echo "$NODE_OTHER" | kubectl create --dry-run=server -f - 2>&1 || true)
expect_deny "I1 管理员 CREATE Node（回归：防伪造仍生效）" "$OUT" "denied request"

OUT=$(echo "$NODE_OTHER" | kubectl create --dry-run=server -f - $AS_NODE_A 2>&1 || true)
expect_deny "I2 节点身分建立别台节点（名称不符→節點名稱模擬）" "$OUT"
# I2 在本集群由 Node authorizer 先挡（VAP 验证 2 为第二层防护，编译已验证）

OUT=$(echo "$NODE_OTHER" | kubectl create --dry-run=server -f - --as=iptest-human --as-group=system:nodes --as-group=iptest-nodes 2>&1 || true)
expect_deny "I3 非 node 的 system:nodes 身份（人类帐号）建 Node→拒绝" "$OUT" "system-nodes-identity-iptest"

OUT=$(echo "$NODE_TENANT" | kubectl create --dry-run=server -f - $AS_NODE_A 2>&1 || true)
expect_deny "I4 节点注册自带 tenant 标签（CREATE 标签模擬）" "$OUT"

OUT=$(echo "$NODE_POOL" | kubectl create --dry-run=server -f - $AS_NODE_A 2>&1 || true)
expect_deny "I5 节点注册自带 pool 标签（CREATE 标签模擬）" "$OUT"

OUT=$(echo "$NODE_CLEAN" | kubectl create --dry-run=server -f - $AS_NODE_A 2>&1 || true)
expect_allow "I6 节点身分注册自己的干净 Node（合法路径）" "$OUT" "created"

echo "== UPDATE 情境（皆 dry-run，不持久化） =="
OUT=$(kubectl patch node "$WORKER" --type merge \
  -p '{"metadata":{"labels":{"node-restriction.kubernetes.io/tenant":"t-victim"}}}' \
  --dry-run=server --as="system:node:$WORKER" --as-group=system:nodes --as-group=iptest-nodes 2>&1 || true)
expect_deny "I7 节点身分 UPDATE 新增 tenant 标签（UPDATE 标签模擬）" "$OUT"

OUT=$(kubectl patch node "$WORKER" --type merge \
  -p '{"metadata":{"annotations":{"iptest/probe":"1"}}}' \
  --dry-run=server --as="system:node:$WORKER" --as-group=system:nodes --as-group=iptest-nodes 2>&1 || true)
expect_allow "I8 节点身分 UPDATE 加 annotation（心跳样、保留既有标签）" "$OUT" "patched"

OUT=$(kubectl patch node "$WORKER" --type merge \
  -p '{"metadata":{"labels":{"node-restriction.kubernetes.io/tenant":"t-victim"}}}' \
  --dry-run=server 2>&1 || true)
expect_allow "I9 管理员 UPDATE 加 tenant 标签（attestor 流程回归）" "$OUT" "patched"

echo "== 残留检查 =="
NODES_AFTER=$(kubectl get nodes --no-headers | wc -l)
FAKE=$(kubectl get nodes --no-headers | grep -c iptest || true)
if [ "$NODES_BEFORE" = "$NODES_AFTER" ] && [ "$FAKE" = "0" ]; then
  ok "I10 集群节点数不变（$NODES_AFTER）且无 iptest 残留节点"
else
  bad "I10 节点数 $NODES_BEFORE→$NODES_AFTER、iptest 残留节点=$FAKE"
fi

echo
echo "结果：$PASS 通过 / $FAIL 失败"
[ "$FAIL" -eq 0 ] || exit 1