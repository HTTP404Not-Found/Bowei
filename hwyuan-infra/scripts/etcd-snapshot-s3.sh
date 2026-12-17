#!/usr/bin/env bash
# ============================================================
# 0.24 etcd 快照上傳 S3（控制節點執行；RKE2 etcd）
#
# 設計（對應 tasks.md 0.24 DoD）：
#   - 每小時快照出現在 S3、保留 24 份（cron 每小時執行＋S3 lifecycle 或
#     指令輪替修剪，見下方 RETENTION）。
#   - etcd 資料卷每日 EBS 快照：由 AWS Data Lifecycle Manager 或
#     另一支 cron 處理（本腳本聚焦 etcdctl snapshot；EBS 部分見註解）。
#   - server token 跨 Region 複寫：S3  bucket 開啟 Cross-Region Replication
#     （CRR）；本腳本只寫入来源 bucket，CRR 在 Terraform/CLI 另行設定。
#   - 用 S3 快照還原：見 WORKPKG-AA.md「還原演練」段落。
#
# 加密：
#   - 快照檔上傳前以 age（或 gpg）非對稱加密；公鑰经 SSM Parameter 交付，
#     私鑰只存營運者本機（不入库、不写死）。若無 age，退化为 TLS+bucket
#     端加密（SSE-S3/KMS）＋最小權限 IAM。
#
# 保留數：RETENTION=24（每小時一份 → 24 小時窗口）。
#
# cron 範例（控制節點 root，每小時第 5 分鐘）：
#   5 * * * * /usr/local/bin/etcd-snapshot-s3.sh >> /var/log/etcd-snapshot-s3.log 2>&1
#
# 環境變數（或改由 SSM Parameter 注入）：
#   ETCD_DATA_DIR   預設 /var/lib/rancher/rke2/server/db/etcd
#   S3_BUCKET       快照 bucket（例：s3://hwyuan-etcd-snapshots）
#   AGE_RECIPIENT   age 公鑰（age1...）；留空則跳過客戶端加密
#   RETENTION       保留份數，預設 24
#   AWS_REGION      預設 us-west-2
#
# 安全：本腳本不含任何 token／密碼；etcdctl 使用 RKE2 內建憑證路徑。
# ============================================================
set -euo pipefail

ETCD_DATA_DIR="${ETCD_DATA_DIR:-/var/lib/rancher/rke2/server/db/etcd}"
S3_BUCKET="${S3_BUCKET:?S3_BUCKET 未設定（例：s3://hwyuan-etcd-snapshots）}"
AGE_RECIPIENT="${AGE_RECIPIENT:-}"
RETENTION="${RETENTION:-24}"
AWS_REGION="${AWS_REGION:-us-west-2}"

# RKE2 etcd 憑證（control plane 本機路徑；0.20 userdata 挂载）
ETCDCTL="${ETCDCTL:-/var/lib/rancher/rke2/bin/etcdctl}"
export ETCDCTL_API=3
ETCDCTL_ARGS=(
  --endpoints=https://127.0.0.1:2379
  --cacert=/var/lib/rancher/rke2/server/tls/etcd/server-ca.crt
  --cert=/var/lib/rancher/rke2/server/tls/etcd/server-client.crt
  --key=/var/lib/rancher/rke2/server/tls/etcd/server-client.key
)

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
HOSTNAME_SHORT="$(hostname -s)"
WORKDIR="$(mktemp -d /tmp/etcd-snapshot.XXXXXX)"
SNAP_RAW="${WORKDIR}/etcd-snapshot-${HOSTNAME_SHORT}-${TIMESTAMP}.db"
SNAP_ENC="${SNAP_RAW}.age"
trap 'rm -rf "${WORKDIR}"' EXIT

log() { echo "[$(date -u +%FT%TZ)] $*"; }

# ---------- 1. 快照 ----------
log "etcd snapshot save → ${SNAP_RAW}"
"${ETCDCTL}" "${ETCDCTL_ARGS[@]}" snapshot save "${SNAP_RAW}"

# 健康檢查：snapshot status（失敗則不上传，避免坏快照排挤好的）
"${ETCDCTL}" "${ETCDCTL_ARGS[@]}" snapshot status "${SNAP_RAW}" --write-out=table || {
  log "ERROR: snapshot status 檢查失敗，跳過上传"
  exit 1
}

# ---------- 2. 加密 ----------
if [ -n "${AGE_RECIPIENT}" ]; then
  log "age 加密（recipient: ${AGE_RECIPIENT:0:12}...）"
  age --encrypt --recipient "${AGE_RECIPIENT}" --output "${SNAP_ENC}" "${SNAP_RAW}"
  UPLOAD_FILE="${SNAP_ENC}"
else
  log "WARN: AGE_RECIPIENT 未設定，跳過客戶端加密（僅依賴 S3 端加密）"
  UPLOAD_FILE="${SNAP_RAW}"
fi

# ---------- 3. 上傳 S3 ----------
KEY="etcd/${HOSTNAME_SHORT}/${TIMESTAMP}/$(basename "${UPLOAD_FILE}")"
log "aws s3 cp → ${S3_BUCKET}/${KEY}"
aws s3 cp "${UPLOAD_FILE}" "${S3_BUCKET}/${KEY}" --only-show-errors

# ---------- 4. 保留數修剪（RETENTION=24） ----------
# 列出该 host 前缀下的快照，按时间排序，删除超出 RETENTION 的旧份。
log "修剪舊快照（保留 ${RETENTION} 份）"
mapfile -t KEYS < <(
  aws s3api list-objects-v2 --bucket "${S3_BUCKET#s3://}" \
    --prefix "etcd/${HOSTNAME_SHORT}/" \
    --query 'Contents[].[Key,LastModified]' --output text \
    --region "${AWS_REGION}" \
  | sort -k2 | head -n -"${RETENTION}" | awk '{print $1}'
)
for k in "${KEYS[@]:-}"; do
  [ -z "${k}" ] && continue
  log "刪除过期快照：${k}"
  aws s3api delete-object --bucket "${S3_BUCKET#s3://}" --key "${k}" --region "${AWS_REGION}"
done

log "完成：${S3_BUCKET}/${KEY}"

# ============================================================
# 附註（DoD 其余項目，不在本腳本范围）：
# - etcd 資料卷每日 EBS 快照：用 AWS DLM（Lifecycle Policy，target 由
#   tag Role=etcd-data 筛）每日一次、保留 7 天；或在控制節點另一支 cron
#   以 aws ec2 create-snapshot --tag Specification 指定。
# - server token 跨 Region 複寫：快照 bucket 启用 S3 CRR 到远端 Region
#   bucket（Terraform aws_s3_bucket_replication_configuration）。
# - 還原演練：aws s3 cp 取回 → age --decrypt → etcdctl snapshot restore
#   → 指向新资料卷启动单节点 etcd 验证（步骤见 WORKPKG-AA.md）。
# ============================================================
