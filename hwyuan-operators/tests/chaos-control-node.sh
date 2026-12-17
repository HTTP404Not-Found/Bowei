#!/usr/bin/env bash
# =============================================================================
# chaos-control-node.sh — 任務 3.5「混沌測試：控制節點」（腳本 only，未執行）
#
# ⚠️ 本腳本刻意不執行：終止控制節點屬於破壞性操作，且使用者限制「不能停
#    nodes」。本檔僅列出模擬步驟供未來演練（需營運者＋使用者double確認）。
#
# 3.5 DoD（tasks.md）：
#   終止控制節點，租戶網站與 TCP 服務持續可用；入口網站顯示維護頁；
#   控制節點在目標 RTO 內自動恢復，期間累積的計費與事件補齊。
#
# Lab 現況與正式環境的差異（影響步驟設計）：
#   - Lab：控制節點是「直接啟動的 EC2」（i-089739bd5c907ece9），**沒有 ASG**、
#     沒有獨立 etcd 資料卷、worker 的 server 位址寫死 https://172-31-8-178:9345。
#   - 正式（plan 0.20–0.24）：控制節點在 ASG（1/1/1）＋tag 標記的 gp3 etcd 資料卷，
#     user-data 自動判斷「有資料→cluster-reset／空卷→S3 快照還原」。
#   - 因此 Lab 只能模擬「停機→手工重啟＋cluster-reset」，無法驗證 ASG 自動補替。
#
# 用法（未來演練時）：
#   DRY_RUN=1 ./chaos-control-node.sh   # 只印步驟（預設）
#   DRY_RUN=0 ./chaos-control-node.sh   # 實際執行（需輸入確認字串）
# =============================================================================
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"
DRY_RUN="${DRY_RUN:-1}"

CONTROL_INSTANCE="i-089739bd5c907ece9"          # hwyuan-control（Lab 實際 ID）
CONTROL_PRIVATE_IP="172.31.8.178"
TENANT_URLS=(
  "http://44.247.27.229:30080/"   # demo nginx（NodePort，各節點 IP 都可達）
  "http://184.35.35.55:30081/"    # demo whoami
  "http://34.221.146.47:30090/"   # portal frontend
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
    read -r -p "確認要終止控制節點？输入 YES 继续：" ans
    [ "$ans" = "YES" ] || { echo "已取消。"; exit 1; }
  fi
}

echo "=== Phase 3.5 混沌測試：控制節點終止與恢復 ==="
echo ""

echo "--- 步驟 0：前置記錄（基線） ---"
run "記錄当前節點状態" kubectl get nodes -o wide
run "記錄控制節點上 platform pods" kubectl -n kube-system get pods -o wide
run "基線：租戶網站可達性" bash -c "for u in ${TENANT_URLS[*]}; do echo -n \"\$u → \"; curl -s -o /dev/null -m 5 -w '%{http_code}\n' \"\$u\" || echo FAIL; done"
run "記錄 etcd 成員（若可）" kubectl -n kube-system exec -n kube-system etcd-ip-172-31-8-178 -- etcdctl endpoint status --write-out=table 2>/dev/null || echo "  （etcd pod 名稱需先確認；Lab 為單一成員）"

echo ""
echo "--- 步驟 1：終止控制節點執行個體（模擬故障） ---"
confirm
run "終止 EC2 執行個體" aws ec2 stop-instances --instance-ids "$CONTROL_INSTANCE" --profile hwyuan
run "等待執行個體停止" aws ec2 wait instance-stopped --instance-ids "$CONTROL_INSTANCE" --profile hwyuan
echo "  預期：工作節點上的租戶服務（kubelet 快取連線、已排定 pod）不受影響；"
echo "        API 寫入（部署/擴縮）中斷；kubectl 對控制面 IP 的連線中斷。"

echo ""
echo "--- 步驟 2：停機期間驗證「租戶網站與 TCP 服務持續可用」（DoD 核心） ---"
run "停機中：租戶網站可達性（應全部 200）" bash -c "for u in ${TENANT_URLS[*]}; do echo -n \"\$u → \"; curl -s -o /dev/null -m 5 -w '%{http_code}\n' \"\$u\" || echo FAIL; done"
run "停機中：確認 API 不可用（預期失败）" bash -c "kubectl get nodes 2>&1 | head -3 || true"
run "停機中：工作節點狀態（kubelet 應仍 Running，NotReady 或維持快取）" kubectl get nodes 2>&1 || echo "  （API 不可達，預期）"
echo "  記錄：停機開始時間 → 用於計算 RTO。"
echo "  注意：入口網站維護頁（DoD）需 1.6/1.5 部署後才能測；Lab 無 → 記為未驗證。"

echo ""
echo "--- 步驟 3：等待新執行個體／恢復控制節點 ---"
echo "  正式環境：ASG 自動補替（0.22/0.23），新執行個體經 user-data 自動判斷："
echo "    a) etcd 資料卷有資料 → rke2 server --cluster-reset（重設為單一成員）"
echo "    b) 空卷＋SSM 旗標 → 從 S3 快照 --cluster-reset-restore-path 还原（见 etcd-restore.md）"
echo "    c) 空卷無旗標 → 建立新集群"
echo "  Lab 環境（無 ASG、無獨立資料卷）模擬："
run "重新啟動原執行個體（Lab 替代：無 ASG 自動補替）" aws ec2 start-instances --instance-ids "$CONTROL_INSTANCE" --profile hwyuan
run "等待執行個體运行" aws ec2 wait instance-running --instance-ids "$CONTROL_INSTANCE" --profile hwyuan
echo "  若執行個體上 rke2 資料毀損（正式環境才可能），手工執行："
echo "    # /var/lib/rancher/rke2/server/db/etcd 有資料時："
echo "    rke2 server --cluster-reset"
echo "    # 仅從 S3 快照还原時（见 docs/runbooks/etcd-restore.md）："
echo "    rke2 server --cluster-reset --cluster-reset-restore-path=<快照路徑>"
run "等待 rke2-server 就緒（SSM 或本機）" bash -c "echo 'aws ssm start-session --target $CONTROL_INSTANCE 後 journalctl -u rke2-server -f'"

echo ""
echo "--- 步驟 4：確認恢復與租戶網站仍可達 ---"
run "節點全部 Ready" kubectl get nodes
run "kube-system pods 恢復" kubectl -n kube-system get pods | grep -v Running || echo "  全部 Running"
run "租戶網站可達性（應全部 200）" bash -c "for u in ${TENANT_URLS[*]}; do echo -n \"\$u → \"; curl -s -o /dev/null -m 5 -w '%{http_code}\n' \"\$u\" || echo FAIL; done"
run "API 寫入恢復（建立刪除測試 configmap）" bash -c "kubectl create ns chaos-3-5-test 2>/dev/null; kubectl delete ns chaos-3-5-test 2>/dev/null; echo OK"
echo "  記錄：恢復完成時間 − 步驟1開始時間 = 實際 RTO；與目標 RTO（30 分鐘，"
echo "        project-brief 第 306 行【目標值待確認】）比较。"

echo ""
echo "--- 步驟 5：計費和事件補齊（DoD） ---"
echo "  billing-worker：停機期間的事件應經 queue 重試補齊（1.45 真實 OpenCost"
echo "  client 未做 → Lab 只能驗證 worker 重啟後不丟佇列；標記為部分驗證）。"
echo "  Argo CD／監控：恢復後確認 platform 元件重新 sync（1.1 未安裝 → 未驗證）。"

echo ""
echo "--- 步驟 6：清理與報告 ---"
run "刪除本測試留下的 namespace" kubectl delete ns chaos-3-5-test --ignore-not-found=true
echo "  回填：實際 RTO、租戶服務中斷時間（預期 0）、計費補齊結果 → STATUS-MATRIX 3.5。"

echo ""
echo "=== 完成（DRY_RUN=$DRY_RUN）==="
