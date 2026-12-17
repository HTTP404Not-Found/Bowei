#!/usr/bin/env bash
# =============================================================================
# run-isolation-exposure-daily.sh — 3.1／3.1a 每日排程包裹腳本（可重跑）
#
# 用途：在本機（lab host）依序跑：
#   1) tests/exposure-scan.sh   （3.1a，不需 kubeconfig；本機在 SG 6443/9345 清單內，
#                                該兩埠 OPEN 屬 INFO 而非 FAIL）
#   2) tests/isolation-test.sh  （3.1，需要 KUBECONFIG 指向 lab 集群；
#                                只建立/刪除 test-isolation-a/b namespace，自動清理）
#   3) tests/security-admission-test.sh（3.1 補漏：節點偽造／標籤竄改／VXLAN 探查，
#                                只建立/刪除 test-security-a namespace，自動清理）
#
# 設計：
#   - 可重跑：每次執行產生独立 log 檔（tests/logs/daily-<UTC timestamp>.log），
#     不覆蓋舊檔；集群 DiskPressure 等環境阻塞時 isolation-test.sh 以 exit 2 結束，
#     本腳本記錄但不中斷（兩項結果各自判定）。
#   - 防重入：flock 檔鎖（/tmp/hwyuan-isolation-exposure.lock），重疊觸發直接跳過。
#   - 限時：exposure 600s、isolation 1200s（timeout 指令）。
#   - 輸出不含任何金鑰/token 內容（沿用兩個子腳本的安全設計）。
#
# crontab 行（本機每日 00:30 CST；如已用 GitHub Actions self-hosted runner，
#   二选一即可，避免雙重執行）：
#   30 0 * * * /home/ubuntu/hwyuan/hwyuan-operators/tests/run-isolation-exposure-daily.sh >> /home/ubuntu/hwyuan/hwyuan-operators/tests/logs/cron.log 2>&1
#
# 用法：./run-isolation-exposure-daily.sh
# 環境：KUBECONFIG 預設 /home/ubuntu/hwyuan/lab/kubeconfig.yaml（可用環境變數覆寫）
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}"
PATH="$HOME/.local/bin:$PATH"
LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"
TS="$(date -u +%Y%m%d-%H%M%S)"
RUN_LOG="$LOG_DIR/daily-$TS.log"
LOCK="/tmp/hwyuan-isolation-exposure.lock"

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "已有一輪 daily 執行中（lock: $LOCK），本次跳過。" >> "$RUN_LOG"
  exit 0
fi

{
  echo "===== daily run @ $(date -u '+%Y-%m-%d %H:%M:%S UTC') ====="
  echo "host: $(hostname)；KUBECONFIG=$KUBECONFIG"

  RC_EXP=0; RC_ISO=0; RC_SEC=0

  echo ""
  echo "----- [1/3] 3.1a exposure-scan.sh（限時 600s）-----"
  timeout 600 "$SCRIPT_DIR/exposure-scan.sh" 5
  RC_EXP=$?
  echo "[exposure-scan] exit=$RC_EXP"

  echo ""
  echo "----- [2/3] 3.1 isolation-test.sh（限時 1200s）-----"
  if ! command -v kubectl >/dev/null 2>&1 || [ ! -f "$KUBECONFIG" ]; then
    echo "[isolation-test] SKIP：kubectl 或 kubeconfig 不可用（$KUBECONFIG）。"
    RC_ISO=127
  else
    timeout 1200 "$SCRIPT_DIR/isolation-test.sh"
    RC_ISO=$?
    echo "[isolation-test] exit=$RC_ISO（2=環境阻塞如 DiskPressure，可稍後重跑）"
  fi

  echo ""
  echo "----- [3/3] 3.1 security-admission-test.sh（限時 600s；節點偽造／標籤竄改／VXLAN）-----"
  if ! command -v kubectl >/dev/null 2>&1 || [ ! -f "$KUBECONFIG" ]; then
    echo "[security-admission-test] SKIP：kubectl 或 kubeconfig 不可用（$KUBECONFIG）。"
    RC_SEC=127
  else
    timeout 600 "$SCRIPT_DIR/security-admission-test.sh"
    RC_SEC=$?
    echo "[security-admission-test] exit=$RC_SEC"
  fi

  echo ""
  echo "===== 總結 ====="
  echo "exposure-scan exit=$RC_EXP；isolation-test exit=$RC_ISO；security-admission-test exit=$RC_SEC"
  echo "log: $RUN_LOG"
} 2>&1 | tee -a "$RUN_LOG"

exit 0
