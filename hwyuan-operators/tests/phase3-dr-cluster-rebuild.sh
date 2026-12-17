#!/usr/bin/env bash
# =============================================================================
# phase3-dr-cluster-rebuild.sh — 任務 3.8「災難復原演練 1：叢集重建」（腳本 only，未執行）
#
# ⚠️ 本腳本刻意不執行：destroy 並重建叢集屬高風險破壞性操作，需營運者＋使用者
#    雙重確認，且應在可丟棄的演練環境進行（不得對正式租戶環境執行）。
#
# 3.8 DoD（tasks.md）：
#   destroy 叢集層 → 重建 → Argo CD bootstrap → 平台元件全部 Healthy。
#
# 關聯文件：
#   - docs/phase3/dr-drills.md（3.8／3.9 演練設計，含判準與記錄表）
#   - docs/runbooks/control-node-replacement.md
#
# 用法（未來演練時）：
#   DRY_RUN=1 ./phase3-dr-cluster-rebuild.sh   # 只印步驟（預設）
#   DRY_RUN=0 ./phase3-dr-cluster-rebuild.sh   # 實際執行（需輸入確認字串）
#
# 更新紀錄（WORKPKG-LI，2026-12-16，dry-run 驗證）：
#   - TF_DIR 預設改為實際路徑 hwyuan-infra/terraform/lab-cluster（WORKPKG-BQ 差距 4、CC §4.1）。
#   - 租戶可達性測試改用 DNS 端點＋WORKPKG-GG §2.1 權威節點 IP（舊寫死 IP 44.247.27.229／184.35.35.55 已失效，實測 curl 回 000）。
#   - Argo CD bootstrap 步驟補 Lab 實際路徑 lab/argocd-bootstrap.sh（任務 1.1，已存在）；平台元件定義指向 hwyuan-gitops。
#   - 基線新增：etcd 快照 bucket（Lab 實際 hwyuan-lab-artifacts-175827184138/etcd/）、AWS 權威執行個體清單、terraform state 資源數。
#   - 補 Lab 重大限制警告：Lab 現況節點為手動 launch（lab/DEPLOY_STATE.md），不在 terraform 管理內；
#     lab-cluster state 目前僅 2 個 NLB target group 資源。destroy/apply 不等價於 Lab 叢集重建，真演練需可丟棄環境。
#   - 第 5 節點 hwyuan-worker-kvm（手動 launch、非 terraform 管理）重建後不會自動回來，需另行處理。
# =============================================================================
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"
export AWS_PROFILE="${AWS_PROFILE:-hwyuan}"
DRY_RUN="${DRY_RUN:-1}"
# 3.8 屬叢集層（控制節點 ASG＋內部 NLB＋etcd 資料卷，任務 0.20–0.23）；
# 原預設 /home/ubuntu/hwyuan/infra 不存在（WORKPKG-BQ 差距 4、WORKPKG-CC §4.1 修正建議）。
export TF_DIR="${TF_DIR:-/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster}"
# Lab 實際 etcd 快照 bucket（WORKPKG-BQ 差距 1；正式環境 bucket hwyuan-rke2-etcd-snapshots 尚不存在）
export ETCD_SNAPSHOT_BUCKET="${ETCD_SNAPSHOT_BUCKET:-hwyuan-lab-artifacts-175827184138}"
# 租戶可達性端點（DNS 優先，不受 Lab 重建後公網 IP 變動影響；BL-057）
export TENANT_DNS_URLS="${TENANT_DNS_URLS:-https://whoami.apps.hwyuan.uk/ https://console.hwyuan.uk/ https://admin.hwyuan.uk/}"
# 權威節點 IP 快照（WORKPKG-GG §2.1，2026-12-16 15:59 CST aws ec2 describe-instances；實際執行前應重查）
export NODE_IP_SNAPSHOT="${NODE_IP_SNAPSHOT:-16.147.49.51:30080 54.184.57.55:30081}"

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
    read -r -p "確認要 destroy 並重建叢集層？輸入 YES 繼續：" ans
    [ "$ans" = "YES" ] || { echo "已取消。"; exit 1; }
  fi
}

echo "=== Phase 3.8 災難復原演練 1：叢集重建 ==="
echo "前置檢查：租戶期望狀態在 RDS（不在 etcd），因此 destroy 後可從 DB 重建；"
echo "          Argo CD 的 ApplicationSet/GitOps 來源需可重新 bootstrap。"
echo ""

echo "--- 步驟 0：前置記錄（基線） ---"
run "記錄目前平台元件狀態" kubectl get applications -n argocd 2>/dev/null || echo "  （Argo CD 未部署）"
run "記錄目前節點與 kube-system pod" bash -c 'kubectl get nodes -o wide; kubectl -n kube-system get pods -o wide'
run "記錄 Terraform state 位置與資源清單" bash -c 'cd "$TF_DIR" 2>/dev/null && terraform state list | head -50 || echo "  （Terraform 目錄未找到，需手動指定 TF_DIR）"'
run "記錄 etcd 快照 bucket 現況（destroy 前保留基線）" bash -c 'aws s3 ls "s3://$ETCD_SNAPSHOT_BUCKET/etcd/" --recursive --profile "$AWS_PROFILE" 2>/dev/null | tail -5 || echo "  （bucket 不存在或無快照；Lab 實際前綴 etcd/<host>/，見 docs/phase3/dr-drills.md）"'
run "記錄 AWS 權威執行個體清單（BL-057：不以 kubectl EXTERNAL-IP 為準）" bash -c 'aws ec2 describe-instances --region us-west-2 --profile "$AWS_PROFILE" --query "Reservations[].Instances[].[Tags[?Key==\`Name\`].Value[0],State.Name,PrivateIpAddress,PublicIpAddress]" --output text 2>/dev/null || echo "  （AWS 憑證失效，需先 refresh）"'
echo "  ⚠️ Lab 限制（WORKPKG-LI 實查，2026-12-16）：Lab 現況 5 節點為手動 launch（lab/DEPLOY_STATE.md），"
echo "     不在 terraform 管理內；lab-cluster state 僅 2 個 NLB target group 資源。"
echo "     第 5 節點 hwyuan-worker-kvm（i-0eacd984ee9376403）非 terraform 管理，重建後不會自動回來。"
echo "     → 在 Lab 執行 destroy/apply 不等價於「重組運算層」；完整 3.8 演練需可丟棄環境＋營運者＋使用者雙重確認。"
echo "  記錄：destroy 起始時間 → 用於計算重建 RTO。"

echo ""
echo "--- 步驟 1：destroy 叢集層（保留 RDS／S3／IAM 等資料與共用層） ---"
confirm
echo "  ⚠️ 只 destroy 運算／叢集層（EC2、ASG、LB、節點相關資源）；"
echo "     RDS（租戶期望狀態）、S3（etcd 快照、映像）、Secrets Manager（server token）、IAM 一律保留。"
run "Terraform destroy（僅叢集層；正式執行前需以 -target 或 workspace 確認範圍）" \
  bash -c 'cd "$TF_DIR" && terraform destroy -auto-approve'
run "確認 EC2 執行個體已終止" \
  bash -c 'aws ec2 describe-instances --region us-west-2 --profile "$AWS_PROFILE" --filters "Name=instance-state-name,Values=running" --query "Reservations[].Instances[].InstanceId" --output text'

echo ""
echo "--- 步驟 2：重建叢集層 ---"
run "Terraform apply（重建控制節點 ASG＋worker 節點群組）" \
  bash -c 'cd "$TF_DIR" && terraform apply -auto-approve'
run "等待節點 Ready" bash -c 'kubectl wait --for=condition=Ready nodes --all --timeout=600s 2>/dev/null || kubectl get nodes'
run "記錄：控制節點恢復時間（RTO 起算點之一）" date -u +"%Y-%m-%dT%H:%M:%SZ"

echo ""
echo "--- 步驟 3：Argo CD bootstrap ---"
echo "  Lab 路徑（已存在，任務 1.1）：lab/argocd-bootstrap.sh＝安裝 Argo CD＋套用 hwyuan-gitops/bootstrap/root-app.yaml。"
echo "  ⚠️ root-app.yaml 的 repoURL 仍為 placeholder（REPLACE_OWNER），bootstrap 前需先指向實際 Git repo（lab/ARGOCD-BOOTSTRAP.md）。"
echo "  正式環境：控制節點 ready 後，由 bootstrap 程序部署 Argo CD，"
echo "          再以 App-of-Apps/ApplicationSet 指向 Git repo 還原平台元件定義。"
run "Lab：執行 argocd-bootstrap.sh（安裝 Argo CD＋root-app）" \
  bash -c 'bash /home/ubuntu/hwyuan/lab/argocd-bootstrap.sh 2>/dev/null || echo "  （bootstrap 失敗或未執行；正式環境路徑見下方）"'
run "部署 Argo CD（正式環境路徑；Lab 若已由 argocd-bootstrap.sh 完成則記錄）" \
  bash -c 'kubectl create namespace argocd 2>/dev/null; kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml 2>/dev/null || echo "  （bootstrap 方式依 plan 0.2x 實測回填）"'
run "等待 Argo CD server ready" bash -c 'kubectl -n argocd rollout status deploy/argocd-server --timeout=300s 2>/dev/null || echo "  （Argo CD 尚未就緒）"'
run "套用平台元件（App-of-Apps；GitOps 定義在 hwyuan-gitops/）" \
  bash -c 'kubectl apply -f /home/ubuntu/hwyuan/hwyuan-gitops/bootstrap/ 2>/dev/null || kubectl apply -f /home/ubuntu/hwyuan/hwyuan-operators/manifests/ 2>/dev/null || echo "  （需指定正確的平台元件 manifest 路徑）"'

echo ""
echo "--- 步驟 4：驗證平台元件全部 Healthy（DoD） ---"
run "Argo CD Applications 狀態（應全 Healthy/Synced）" \
  kubectl -n argocd get applications
run "平台 namespace pod 狀態" \
  bash -c 'kubectl get pods -A | grep -vE "Running|Completed" || echo "  （全部 pod 正常）"'
run "租戶期望狀態對齊：app-reconciler 重新對齊 Argo Application" \
  bash -c 'kubectl -n argocd get applications | head -20'
run "租戶測試網站可達性（DNS 端點；BL-057 節點位址以 aws ec2 describe-instances 為準）" \
  bash -c 'for u in $TENANT_DNS_URLS; do echo -n "$u → "; curl -sk -o /dev/null -m 8 -w "%{http_code}\n" "$u" || echo FAIL; done'
run "租戶 NodePort 可達性（權威 IP 快照；重建後公網 IP 會變動，需重查）" \
  bash -c 'for u in $NODE_IP_SNAPSHOT; do echo -n "http://$u/ → "; curl -s -o /dev/null -m 6 -w "%{http_code}\n" "http://$u/" || echo FAIL; done'
echo "  判準（詳見 docs/phase3/dr-drills.md）："
echo "    - 全部平台元件 Application = Healthy 且 Synced。"
echo "    - 無 CrashLoopBackOff／Pending 殘留。"
echo "    - 租戶服務可存取；計費與事件自 RDS 連續無缺口。"

echo ""
echo "--- 步驟 5：記錄 RTO 與收尾 ---"
echo "  - 重建 RTO：destroy 完成 → 平台元件全部 Healthy 的時間。"
echo "  - 將實測值回填 docs/phase3/dr-drills.md 的「演練記錄」表。"
run "記錄結束時間" date -u +"%Y-%m-%dT%H:%M:%SZ"

echo ""
echo "完成。請將結果回填 docs/phase3/dr-drills.md。"
