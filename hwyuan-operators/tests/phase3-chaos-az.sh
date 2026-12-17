#!/usr/bin/env bash
# =============================================================================
# phase3-chaos-az.sh — 任務 3.6「混沌測試：AZ 故障」（腳本 only，未執行）
#
# ⚠️ 本腳本刻意不執行：停止整個可用區的節點屬破壞性操作，且 Lab 為單一 AZ
#    部署（所有節點同在 us-west-2a/2b 單區環境，未做多 AZ 拓撲），無法真實
#    重現「停掉 AZ b 或 c 的全部節點」。本檔僅列出未來正式環境（plan 0.20–
#    0.24：多 AZ、控制節點 ASG＋tag 標記 etcd 資料卷）的演練步驟。
#
# 3.6 DoD（tasks.md）：
#   停掉可用區 b 或 c 的全部節點，入口網站與「無狀態且副本數 ≥ 2」的租戶服務
#   持續可用；可用區 a 故障時依 runbook 在其他可用區從 S3 快照重建控制節點；
#   記錄 EBS 應用與控制節點的 RTO。
#
# 關聯文件：
#   - docs/runbooks/etcd-restore.md（AZ a 故障→他 AZ 從 S3 快照重建控制節點）
#   - docs/runbooks/control-node-replacement.md
#   - docs/phase3/chaos-tests.md（3.5–3.7 混沌測試設計）
#
# 用法（未來演練時）：
#   DRY_RUN=1 ./phase3-chaos-az.sh   # 只印步驟（預設）
#   DRY_RUN=0 ./phase3-chaos-az.sh   # 實際執行（需輸入確認字串）
#   TARGET_AZ=us-west-2b             # 指定要模擬故障的可用區
# =============================================================================
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"
AWS_PROFILE="${AWS_PROFILE:-hwyuan}"
DRY_RUN="${DRY_RUN:-1}"
TARGET_AZ="${TARGET_AZ:-us-west-2b}"   # 【推定】正式環境多 AZ 拓撲時的目標 AZ

CONTROL_INSTANCE="${CONTROL_INSTANCE:-i-089739bd5c907ece9}"  # hwyuan-control（Lab）

# 無狀態且副本數 ≥ 2 的租戶服務（演練前需先以 kubectl 確認實際副本數）
STATELESS_WORKLOADS=(
  "demo-nginx"
  "demo-whoami"
)

run() { # run <描述> <命令...>
  local desc="$1"; shift
  echo "STEP: $desc"
  if [ "$DRY_RUN" = "1" ]; then
    echo "  [DRY_RUN] $*"
  else
    echo "  \$ $*"
    "$@"
  fi
}

confirm() {
  if [ "$DRY_RUN" != "1" ]; then
    read -r -p "確認要模擬可用區 ${TARGET_AZ} 故障（停止該區全部節點）？輸入 YES 繼續：" ans
    [ "$ans" = "YES" ] || { echo "已取消。"; exit 1; }
  fi
}

echo "=== Phase 3.6 混沌測試：AZ 故障（${TARGET_AZ}） ==="
echo "注意：Lab 為單 AZ 部署，本腳本在 Lab 只能做「全部節點故障」的近似演練；"
echo "      真正的 AZ b/c 故障演練需在正式多 AZ 環境執行。"
echo ""

echo "--- 步驟 0：前置記錄（基線） ---"
run "列出 ${TARGET_AZ} 的節點與執行個體" \
  aws ec2 describe-instances --region us-west-2 --profile "$AWS_PROFILE" \
  --filters "Name=placement.availability-zone,Values=${TARGET_AZ}" \
            "Name=instance-state-name,Values=running" \
  --query 'Reservations[].Instances[].InstanceId' --output text
run "基線：入口網站可達性（應回 200）" \
  bash -c 'curl -s -o /dev/null -m 5 -w "%{http_code}\n" https://console.hwyuan.uk/ || echo FAIL'
run "基線：無狀態租戶服務副本數（確認 ≥ 2）" \
  bash -c 'for w in '"${STATELESS_WORKLOADS[*]}"'; do echo -n "$w → "; kubectl -n tenants get deploy "$w" -o jsonpath="{.spec.replicas}" 2>/dev/null; echo; done'
run "基線：租戶網站可達性（各節點 IP 的 NodePort）" \
  bash -c 'for u in http://44.247.27.229:30080/ http://184.35.35.55:30081/; do echo -n "$u → "; curl -s -o /dev/null -m 5 -w "%{http_code}\n" "$u" || echo FAIL; done'
echo "  記錄：AZ 故障起始時間 → 用於計算 RTO。"

echo ""
echo "--- 步驟 1：停止 ${TARGET_AZ} 的全部節點（模擬 AZ 故障） ---"
confirm
run "停止 ${TARGET_AZ} 全部執行個體" \
  bash -c 'aws ec2 describe-instances --region us-west-2 --profile '"$AWS_PROFILE"' --filters "Name=placement.availability-zone,Values='"$TARGET_AZ"'","Name=instance-state-name,Values=running" --query "Reservations[].Instances[].InstanceId" --output text | xargs -r aws ec2 stop-instances --profile '"$AWS_PROFILE"' --instance-ids'
run "等待執行個體停止" \
  bash -c 'aws ec2 describe-instances --region us-west-2 --profile '"$AWS_PROFILE"' --filters "Name=placement.availability-zone,Values='"$TARGET_AZ"'","Name=instance-state-name,Values=stopped" --query "Reservations[].Instances[].InstanceId" --output text | xargs -r aws ec2 wait instance-stopped --profile '"$AWS_PROFILE"' --instance-ids'
echo "  預期：控制面若落在故障 AZ，API 寫入中斷；租戶已排定 pod 不受影響。"

echo ""
echo "--- 步驟 2：驗證 DoD 核心「入口網站與無狀態副本 ≥ 2 服務持續可用」 ---"
run "AZ 故障中：入口網站可達性" \
  bash -c 'curl -s -o /dev/null -m 5 -w "%{http_code}\n" https://console.hwyuan.uk/ || echo FAIL'
run "AZ 故障中：無狀態租戶服務（跨 AZ 副本仍 ≥ 1）" \
  bash -c 'kubectl get pods -A -o wide 2>/dev/null | grep -E "'"${STATELESS_WORKLOADS[0]}"'|'"${STATELESS_WORKLOADS[1]}"'" || echo "  （API 不可達時以節點端 NodePort 驗證）"'
run "AZ 故障中：租戶網站可達性（未受災節點的 NodePort）" \
  bash -c 'for u in http://44.247.27.229:30080/ http://184.35.35.55:30081/; do echo -n "$u → "; curl -s -o /dev/null -m 5 -w "%{http_code}\n" "$u" || echo FAIL; done'
echo "  判準（詳見 docs/phase3/chaos-tests.md）："
echo "    - 入口網站（經 NLB）維持可用；維護頁僅在控制面全滅時出現。"
echo "    - 無狀態且副本 ≥ 2 的服務：剩餘 AZ 副本承接流量，HTTP 200 不中斷。"
echo "    - 有狀態服務（單副本）可能中斷 → 記錄，不判為失敗（3.6 DoD 未要求）。"

echo ""
echo "--- 步驟 3：控制節點重建（可用區 a 故障情境，依 runbook） ---"
echo "  正式環境：控制節點在 ASG，AZ a 故障時："
echo "    a) ASG 在其它 AZ 自動補替；"
echo "    b) 新控制節點挂空 etcd 資料卷 → 從 S3 快照還原："
echo "       rke2 server --cluster-reset --cluster-reset-restore-path=s3://<bucket>/<快照>.snap --token-file=<server-token>"
echo "       （详见 docs/runbooks/etcd-restore.md 步驟 4；避免兩台控制節點並存。）"
echo "  Lab 環境（單 AZ、無 ASG）近似："
run "重新啟動控制節點（Lab 替代）" aws ec2 start-instances --instance-ids "$CONTROL_INSTANCE" --profile "$AWS_PROFILE"
run "等待執行個體運行" aws ec2 wait instance-running --instance-ids "$CONTROL_INSTANCE" --profile "$AWS_PROFILE"
run "驗證控制面恢復" kubectl get nodes -o wide
run "驗證 Argo CD 與租戶對齊" kubectl -n argocd get applications 2>/dev/null || echo "  （Argo CD 未部署或不可達，記錄現況）"

echo ""
echo "--- 步驟 4：記錄 RTO（DoD） ---"
echo "  - EBS 應用 RTO：從「AZ 故障起始」到「租戶服務恢復跨 AZ 可用」的時間。"
echo "  - 控制節點 RTO：從「控制面中斷」到「API 可寫入＋Argo CD Healthy」的時間。"
echo "  - 將實測值回填 docs/phase3/chaos-tests.md 的「實測記錄」表。"
echo "  提醒：停機期間的計費與事件需事後補齊（對照 3.5 DoD）。"

echo ""
echo "--- 步驟 5：恢復 ${TARGET_AZ} 節點並收尾 ---"
confirm
run "啟動 ${TARGET_AZ} 原執行個體（還原現場）" \
  bash -c 'aws ec2 describe-instances --region us-west-2 --profile '"$AWS_PROFILE"' --filters "Name=placement.availability-zone,Values='"$TARGET_AZ"'","Name=instance-state-name,Values=stopped" --query "Reservations[].Instances[].InstanceId" --output text | xargs -r aws ec2 start-instances --profile '"$AWS_PROFILE"' --instance-ids'
run "確認節點回到 Ready" kubectl get nodes -o wide
run "記錄：本輪演練開始／結束時間與各階段耗時" date -u +"%Y-%m-%dT%H:%M:%SZ"

echo ""
echo "完成。請將結果回填 docs/phase3/chaos-tests.md。"
