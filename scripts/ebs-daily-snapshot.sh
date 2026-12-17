#!/usr/bin/env bash
# ebs-daily-snapshot.sh — WORKPKG-MO：etcd 根卷每日 EBS 快照（DLM 替代方案）
#
# 背景：0.24 DoD「etcd 資料卷每日 EBS 快照」。原規劃用 AWS DLM，但 voclabs 角色
# 無 dlm:CreateLifecyclePolicy 權限（實測 AccessDenied，見 docs/WORKPKG-MO.md），
# 故改用本機 cron＋ec2:CreateSnapshot（實測可用）。
#
# 目標卷：控制節點 i-089739bd5c907ece9 的根卷 vol-0c296ee4c6f3224c4
#   （LQ 盤點：節點無獨立 etcd 資料卷，etcd DB 在根卷 /var/lib/rancher/rke2/server/db）。
#
# 保留策略：僅刪除「本脚本建立（tag workpkg=mo-ebs-daily）」且超過 RETAIN_DAYS 的快照。
# 安全邊界：不刪除任何未 tagging 的快照、不刪除或搬移任何檔案、不含任何金鑰。
#
# 用法：cron 每日執行；或手動 bash ebs-daily-snapshot.sh
set -euo pipefail

AWS_PROFILE="${AWS_PROFILE:-hwyuan}"
AWS_REGION="${AWS_REGION:-us-west-2}"
VOLUME_ID="vol-0c296ee4c6f3224c4"
TAG_KEY="workpkg"
TAG_VALUE="mo-ebs-daily"
RETAIN_DAYS=7
LOG_TAG="[ebs-daily-snapshot]"

log() { echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') $LOG_TAG $*"; }

# 1. 確認卷存在且attached
STATE=$(aws ec2 describe-volumes --volume-ids "$VOLUME_ID" \
  --profile "$AWS_PROFILE" --region "$AWS_REGION" \
  --query 'Volumes[0].State' --output text 2>/dev/null || echo "NotFound")
if [ "$STATE" != "in-use" ]; then
  log "ERROR volume $VOLUME_ID state=$STATE — 跳過快照"
  exit 1
fi

# 2. 建立快照（含 tag，供保留策略辨識）
SNAP_ID=$(aws ec2 create-snapshot --volume-id "$VOLUME_ID" \
  --description "WORKPKG-MO daily etcd root volume snapshot" \
  --tag-specifications "ResourceType=snapshot,Tags=[{Key=$TAG_KEY,Value=$TAG_VALUE}]" \
  --profile "$AWS_PROFILE" --region "$AWS_REGION" \
  --query 'SnapshotId' --output text)
log "created $SNAP_ID"

# 3. 等待 completed
aws ec2 wait snapshot-completed --snapshot-ids "$SNAP_ID" \
  --profile "$AWS_PROFILE" --region "$AWS_REGION"
log "$SNAP_ID completed"

# 4. 保留策略（預設關閉）：只在 RETENTION_PRUNE=1 時，清「本腳本 tag 的、超過 RETAIN_DAYS 天」的快照。
#    依任務限制「不得刪除任何檔案／資源」，預設不刪除；要啟用修剪請明確設 RETENTION_PRUNE=1。
if [ "${RETENTION_PRUNE:-0}" = "1" ]; then
  CUTOFF=$(date -u -d "-${RETAIN_DAYS} days" +'%Y-%m-%dT%H:%M:%SZ' 2>/dev/null \
    || date -u -v-${RETAIN_DAYS}d +'%Y-%m-%dT%H:%M:%SZ')
  OLD=$(aws ec2 describe-snapshots --owner-ids self \
    --filters "Name=tag-key,Values=$TAG_KEY" "Name=tag-value,Values=$TAG_VALUE" \
    --profile "$AWS_PROFILE" --region "$AWS_REGION" \
    --query "Snapshots[?StartTime<'$CUTOFF'].SnapshotId" --output text || true)
  for s in $OLD; do
    aws ec2 delete-snapshot --snapshot-id "$s" --profile "$AWS_PROFILE" --region "$AWS_REGION"
    log "retention: deleted $s (older than ${RETAIN_DAYS}d)"
  done
else
  log "retention prune skipped (set RETENTION_PRUNE=1 to enable)"
fi
log "done"