#!/usr/bin/env bash
# =============================================================================
# phase3-dr-etcd-restore.sh — 任務 3.9「災難復原演練 2：資料還原」（腳本 only，未執行）
#
# ⚠️ 本腳本刻意不執行：模擬 etcd 資料卷遺失與 cluster-reset 還原屬破壞性操作，
#    且 Lab 無獨立 etcd 資料卷（控制節點為直接啟動的 EC2，資料在執行個體本地），
#    只能在正式環境（plan 0.20–0.24：tag 標記 gp3 資料卷＋etcd-s3 每小時快照）
#    或可丟棄演練環境執行。
#
# 3.9 DoD（tasks.md）：
#   模擬 etcd 資料卷遺失，以跨 Region 複寫的 server token＋S3 快照執行
#   `rke2 server --cluster-reset` 還原；Velero 還原租戶資料；量測實際 RTO／RPO。
#
# 關聯文件：
#   - docs/runbooks/etcd-restore.md（實際操作步驟，本腳本為其自動化骨架）
#   - docs/phase3/dr-drills.md（演練設計、判準與記錄表）
#
# 用法（未來演練時）：
#   DRY_RUN=1 ./phase3-dr-etcd-restore.sh          # 只印步驟（預設）
#   DRY_RUN=0 ./phase3-dr-etcd-restore.sh          # 實際執行（需輸入確認字串）
#   SNAPSHOT_KEY=<快照檔名>                        # 指定 S3 快照（預設取最新）
# =============================================================================
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"
AWS_PROFILE="${AWS_PROFILE:-hwyuan}"
DRY_RUN="${DRY_RUN:-1}"
ETCD_BUCKET="${ETCD_BUCKET:-hwyuan-rke2-etcd-snapshots}"   # 依 docs/runbooks/etcd-restore.md
SERVER_TOKEN_SECRET="${SERVER_TOKEN_SECRET:-<server-token-secret-id>}"  # 占位符；實際 Secret ID 不写入本檔
REGION_BACKUP="${REGION_BACKUP:-us-west-2}"   # 【推定】跨 Region 複寫的目標 Region，以實際為準
SNAPSHOT_KEY="${SNAPSHOT_KEY:-}"
CONTROL_INSTANCE="${CONTROL_INSTANCE:-i-089739bd5c907ece9}"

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
  local what="$1"
  if [ "$DRY_RUN" != "1" ]; then
    read -r -p "確認要${what}？輸入 YES 繼續：" ans
    [ "$ans" = "YES" ] || { echo "已取消。"; exit 1; }
  fi
}

echo "=== Phase 3.9 災難復原演練 2：etcd 資料還原 ==="
echo "⚠️ server token 全程不得印出、不得寫入日誌（runbook 規定）。"
echo "   本腳本只引用 Secrets Manager 的 Secret ID，不讀取其內容到輸出。"
echo ""

echo "--- 步驟 0：前置記錄（基線） ---"
run "記錄 etcd 快照清單（最新幾份）" \
  bash -c 'aws s3 ls "s3://'"$ETCD_BUCKET"'/" --recursive --profile "$AWS_PROFILE" | sort | tail -5'
run "記錄目前 Kubernetes 物件基線（供還原後比對「物件仍在」）" \
  bash -c 'kubectl get nodes; kubectl get deployments -A | head -30'
run "確認 Velero 備份存在（租戶資料還原用）" \
  bash -c 'velero backup get 2>/dev/null || echo "  （Velero 未安裝或無備份；正式環境 Phase 2 應已有）"'
echo "  記錄：資料卷遺失起始時間 → 用於計算 RTO；最新快照時間 → 推算 RPO 上限。"

echo ""
echo "--- 步驟 1：確認 server token 可用（跨 Region 複寫副本） ---"
run "從備份 Region 讀取 server token Secret（只驗證存在性，不印內容）" \
  bash -c 'aws secretsmanager describe-secret --secret-id "$SERVER_TOKEN_SECRET" --region "$REGION_BACKUP" --profile "$AWS_PROFILE" --query "Name" --output text'
echo "  ⚠️ 若跨 Region 副本不存在：還原無法進行，屬演練失敗項，需先修復複寫。"

echo ""
echo "--- 步驟 2：決定還原點（S3 快照） ---"
if [ -z "$SNAPSHOT_KEY" ]; then
  run "自動選最新快照" \
    bash -c 'aws s3 ls "s3://'"$ETCD_BUCKET"'/" --recursive --profile "$AWS_PROFILE" | sort | tail -1 | awk "{print \$NF}"'
  echo "  （也可用 SNAPSHOT_KEY=<檔名> 指定；S3 快照保留 24 份＝最多回溯約 24 小時。）"
fi

echo ""
echo "--- 步驟 3：保留現場（還原前一律先快照） ---"
confirm "對現有 etcd 資料卷做 EBS 快照"
run "建立 EBS 快照（保留現場供事後分析）" \
  bash -c 'aws ec2 describe-volumes --region us-west-2 --profile "$AWS_PROFILE" --filters "Name=tag:hwyuan-etcd,Values=true" "Name=attachment.instance-id,Values='"$CONTROL_INSTANCE"'" --query "Volumes[0].VolumeId" --output text | xargs -r -I{} aws ec2 create-snapshot --volume-id {} --profile "$AWS_PROFILE" --description "phase3-dr-etcd-restore 演練前保留現場"'
echo "  （Lab 無獨立資料卷 tag 時此步可能為空操作；正式環境才有效。）"

echo ""
echo "--- 步驟 4：執行 rke2 server --cluster-reset 還原 ---"
confirm "在控制節點上執行 cluster-reset 還原"
echo "  實際指令（在控制節點上執行，旗標組合以 0.3／runbook 實測為準）："
echo "    rke2 server --cluster-reset \\"
echo "      --cluster-reset-restore-path=s3://${ETCD_BUCKET}/<快照檔名>.snap \\"
echo "      --token-file=/etc/rancher/rke2/server-token"
run "以 SSM Send Command 在控制節點執行 cluster-reset（正式環境路徑）" \
  bash -c 'aws ssm send-command --instance-ids "$CONTROL_INSTANCE" --document-name "AWS-RunShellScript" --profile "$AWS_PROFILE" --parameters commands=["rke2 server --cluster-reset --cluster-reset-restore-path=s3://$ETCD_BUCKET/<快照>.snap --token-file=/etc/rancher/rke2/server-token"] 2>/dev/null || echo "  （Lab 無 SSM 或需手工 SSH 執行；依 runbook 步驟 3）"'
run "等待控制面恢復（節點 Ready）" \
  bash -c 'kubectl wait --for=condition=Ready nodes --all --timeout=600s 2>/dev/null || kubectl get nodes || echo "  （API 尚未恢復）"'
echo "  記錄：cluster-reset 完成時間 → RTO 量測點。"

echo ""
echo "--- 步驟 5：Velero 還原租戶資料 ---"
confirm "以 Velero 還原租戶資料"
run "列出可還原的 Velero 備份" velero backup get
run "執行 restore（名稱依實際備份）" \
  bash -c 'velero restore create phase3-dr-etcd-restore --from-backup <latest-backup-name> 2>/dev/null || echo "  （需指定實際備份名稱）"'
run "確認 restore 完成" bash -c 'velero restore get 2>/dev/null | tail -5'

echo ""
echo "--- 步驟 6：驗證（DoD） ---"
run "Kubernetes 物件仍在：節點與 deployments 與基線比對" \
  bash -c 'kubectl get nodes; kubectl get deployments -A | head -30'
run "etcd 健康（单一成员、无异常）" \
  bash -c 'kubectl -n kube-system exec -n kube-system etcd-"$(hostname -I 2>/dev/null | awk "{print \$1}")" -- etcdctl endpoint status --write-out=table 2>/dev/null || echo "  （etcd pod 名稱需先確認；以實際為準）"'
run "Argo CD 與租戶對齊" kubectl -n argocd get applications 2>/dev/null || echo "  （Argo CD 未部署）"
run "租戶測試網站可達性" \
  bash -c 'for u in http://44.247.27.229:30080/ http://184.35.35.55:30081/; do echo -n "$u → "; curl -s -o /dev/null -m 5 -w "%{http_code}\n" "$u" || echo FAIL; done'
echo "  判準（詳見 docs/phase3/dr-drills.md）："
echo "    - etcd 成员清單只有一台且健康；kubectl 物件與基線一致。"
echo "    - 租戶網站可存取；Velero restore 無錯誤。"

echo ""
echo "--- 步驟 7：量測 RTO／RPO（DoD） ---"
echo "  - RTO：資料卷遺失起始 → 控制面恢復＋租戶服務可用 的總時間。"
echo "  - RPO：還原點快照時間 → 故障起始時間 的差距（即最多遺失的資料量）。"
echo "  - 目標值：RTO ≤ 4h、RPO ≤ 24h（runbook 標 [待確認]，以 project-brief 為準）。"
echo "  - 將實測值回填 docs/phase3/dr-drills.md 的「演練記錄」表。"
run "記錄結束時間" date -u +"%Y-%m-%dT%H:%M:%SZ"

echo ""
echo "完成。請將結果回填 docs/phase3/dr-drills.md。"
