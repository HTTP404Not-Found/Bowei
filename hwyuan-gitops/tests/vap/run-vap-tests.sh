#!/usr/bin/env bash
# WORKPKG-BC：tenant-image-source VAP 修正＋system-nodes 防伪造的叢集准入測試。
# 用法：bash tests/vap/run-vap-tests.sh   （需要可用 kubectl context）
# 只建立 *-bctest 命名之临时资源，结束时全数清理；不触碰既有政策/工作负载。
set -euo pipefail
cd "$(dirname "$0")/../.."   # repo root
VAP_DIR=policies/vap
PASS=*** FAIL=0

ok()   { PASS=*** echo "PASS: $1"; }
bad()  { FAIL=$((FAIL+1)); echo "FAIL: $1"; }
check_contains() { # $1=描述 $2=期望字串 $3=实际输出
  if echo "$3" | grep -qF "$2"; then ok "$1"; else bad "$1 (期望含 '$2'，实际: $3)"; fi
}
check_not_contains() {
  if echo "$3" | grep -qF "$2"; then bad "$1 (不应含 '$2'，实际: $3)"; else ok "$1"; fi
}

cleanup() {
  kubectl delete validatingadmissionpolicybinding tenant-image-source-bctest --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete validatingadmissionpolicy tenant-image-source-bctest --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete validatingadmissionpolicybinding system-nodes-create-only-bctest --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete validatingadmissionpolicy system-nodes-create-only-bctest --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete configmap tenant-image-source-params-bctest -n kube-system --ignore-not-found >/dev/null 2>&1 || true
  kubectl delete ns bc-vap-test --ignore-not-found >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "== 准备：临时 ns＋bctest 政策副本 =="
kubectl create ns bc-vap-test >/dev/null
# 【DF1】只带专用 vap-bctest label（不帶 tenant label）：生产 tenant-image-source 已
# enforcement（WORKPKG-LB），若测试 ns 带 tenant label 会被生产政策先拒绝。-bctest 副本的
# selector/tenant 变量已改读 platform.hwyuan.uk/vap-bctest（见上方 python 改写）。
kubectl label ns bc-vap-test platform.hwyuan.uk/vap-bctest=bc-test platform.hwyuan.uk/tier=shared --overwrite >/dev/null

python3 - "$VAP_DIR" <<'EOF'
import sys, yaml
vap_dir = sys.argv[1]
docs = list(yaml.safe_load_all(open(f'{vap_dir}/tenant-image-source.yaml')))
for d in docs:
    d['metadata']['name'] += '-bctest'
    if d['kind'] == 'ValidatingAdmissionPolicyBinding':
        d['spec']['policyName'] += '-bctest'
        d['spec']['paramRef']['name'] += '-bctest'
    if d['kind'] == 'ValidatingAdmissionPolicy':
        # 【DF1 2026-12-18】隔离：生产 tenant-image-source 已 enforcement（WORKPKG-LB 填真实
        # ECR host），其 namespaceSelector＝tenant label Exists。测试 ns 若带 tenant label 会先
        # 被生产政策拒绝（S1–S6 全灭）。-bctest 副本改用专用 label 作 selector＋tenant 变量源，
        # 测试 ns 只带专用 label → 生产政策不匹配，语义不变（tenant＝label 值、tenantNs＝ns 名）。
        sel = d['spec']['matchConstraints']['namespaceSelector']['matchExpressions'][0]
        assert sel['key'] == 'platform.hwyuan.uk/tenant', sel
        sel['key'] = 'platform.hwyuan.uk/vap-bctest'
        for v in d['spec']['variables']:
            if v['name'] == 'tenant':
                v['expression'] = v['expression'].replace(
                    'platform.hwyuan.uk/tenant', 'platform.hwyuan.uk/vap-bctest')
open('/tmp/bctest-imgsrc.yaml','w').write(yaml.safe_dump_all(docs))
cm = yaml.safe_load(open(f'{vap_dir}/tenant-image-source-params.yaml'))
cm['metadata']['name'] += '-bctest'
open('/tmp/bctest-imgparams.yaml','w').write(yaml.safe_dump(cm))
docs2 = list(yaml.safe_load_all(open(f'{vap_dir}/system-nodes-create-only.yaml')))
for d in docs2:
    d['metadata']['name'] += '-bctest'
    if d['kind'] == 'ValidatingAdmissionPolicyBinding':
        d['spec']['policyName'] += '-bctest'
open('/tmp/bctest-nodes.yaml','w').write(yaml.safe_dump_all(docs2))
EOF

kubectl apply -f /tmp/bctest-imgparams.yaml >/dev/null
kubectl apply -f /tmp/bctest-imgsrc.yaml >/dev/null
kubectl apply -f /tmp/bctest-nodes.yaml >/dev/null
sleep 5

mkpod() { # $1=name $2=image → 输出 pod yaml
cat <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: $1
  namespace: bc-vap-test
spec:
  runtimeClassName: kata
  containers:
    - name: c
      image: $2
EOF
}

echo "== tenant-image-source 情境 =="
# 【DF1】S1 不再依賴 git 檔的佔位字（WORKPKG-LB 已回填真實 host）：自行 patch 成佔位字。
kubectl patch configmap tenant-image-source-params-bctest -n kube-system --type merge \
  -p '{"data":{"ecr-registry-host":"REPLACE_ME_ECR_HOST"}}' >/dev/null
sleep 6
OUT=$(mkpod img-s1 'docker.io/library/nginx:1.27' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_not_contains "S1 占位字参数→放行" "denied request" "$OUT"

kubectl patch configmap tenant-image-source-params-bctest -n kube-system --type merge \
  -p '{"data":{"ecr-registry-host":"123456789012.dkr.ecr.ap-northeast-1.amazonaws.com"}}' >/dev/null
sleep 6
OUT=$(mkpod img-s2 'docker.io/library/nginx:1.27' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_contains "S2 真实host+非ECR映像→拒绝" "tenant-image-source-bctest" "$OUT"

OUT=$(mkpod img-s3 '123456789012.dkr.ecr.ap-northeast-1.amazonaws.com/docker-hub/nginx@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_not_contains "S3 合法ECR digest→放行" "denied request" "$OUT"

OUT=$(mkpod img-s4 '123456789012.dkr.ecr.ap-northeast-1.amazonaws.com/tenants/t-other/app@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_contains "S4 别人租户路径→拒绝" "tenant-image-source-bctest" "$OUT"

OUT=$(mkpod img-s5 '123456789012.dkr.ecr.ap-northeast-1.amazonaws.com/tenants/bc-test/app@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_not_contains "S5 自己租户路径（label username）→放行" "denied request" "$OUT"

# 【DF1／DD1 回归】build 推送实际落点＝tenants/<namespace 物件名>/（＝t-<username>）。
# 测试 ns 物件名＝bc-vap-test → tenants/bc-vap-test/ 必须放行（原 VAP 只认 label，会拒）。
OUT=$(mkpod img-s5b '123456789012.dkr.ecr.ap-northeast-1.amazonaws.com/tenants/bc-vap-test/app@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_not_contains "S5b 自己租户路径（namespace 物件名，DD1 build 落点）→放行" "denied request" "$OUT"

# 【DF1／DD1 回归】别人 namespace 物件名的 t- 路径仍须拒绝（放宽不得造成跨租户）。
OUT=$(mkpod img-s5c '123456789012.dkr.ecr.ap-northeast-1.amazonaws.com/tenants/t-bc-test/app@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_contains "S5c 别人租户 t- 路径→拒绝" "tenant-image-source-bctest" "$OUT"

kubectl delete configmap tenant-image-source-params-bctest -n kube-system >/dev/null
sleep 6
OUT=$(mkpod img-s6 'docker.io/library/nginx:1.27' | kubectl apply --dry-run=server -f - 2>&1 || true)
check_not_contains "S6 参数CM删除+Allow→放行" "denied request" "$OUT"

echo "== system-nodes 防伪造情境 =="
NODE_YAML='apiVersion: v1
kind: Node
metadata:
  name: bc-fake-node
spec:
  taints: []'
OUT=$(echo "$NODE_YAML" | kubectl apply --dry-run=server -f - 2>&1 || true)
# 注意：正式版 system-nodes-create-only 若已套用叢集，也会挡下（名称无 -bctest 后缀），两者都算通过
check_contains "N1 一般用户建Node→拒绝" "system-nodes-create-only" "$OUT"

OUT=$(echo "$NODE_YAML" | kubectl apply --dry-run=server --as=system:node:bc-test-node --as-group=system:nodes -f - 2>&1 || true)
# N2 若被 RBAC node 授权挡下（cannot read ... only its own Node object）属预期：VAP 已放行
if echo "$OUT" | grep -q 'system-nodes-create-only-bctest'; then bad "N2 system:nodes 群組被 VAP 挡（不应发生）"; else ok "N2 system:nodes群組通過 VAP（RBAC 第二层挡下属预期）"; fi

echo
echo "结果：$PASS 通过 / $FAIL 失败"
[ "$FAIL" -eq 0 ] || exit 1
