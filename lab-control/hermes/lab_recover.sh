#!/usr/bin/env bash
# Lab 復原：refresh 憑證 → 同步 → 開機（hwyuan-* 全部）→ 等 SSM → 重接 kubectl 通道 → 驗證 nodes Ready。
# 會開 EC2（花錢）。只在使用者按「啟動」或明確執行時才跑。暫停旗標存在時什麼都不做。
# 用法： lab_recover.sh [--if-needed]    （--if-needed：全部健康就直接結束）
# 所有外部指令都可用環境變數替換，方便測試。
set -u
ACAD=${LAB_AWSACADEMY:-awsacademy}
SYNC=${LAB_SYNC:-awslab-sync}
AWS=${LAB_AWS:-aws}
TUNNEL=${LAB_TUNNEL:-$HOME/hwyuan/lab/ssm-k8s-tunnel.sh}
KUBECTL=${LAB_KUBECTL:-kubectl}
export KUBECONFIG=${LAB_KUBECONFIG:-$HOME/hwyuan/lab/kubeconfig.yaml}
export AWS_PROFILE=${AWS_PROFILE:-hwyuan}
FILTER=${LAB_NAME_FILTER:-hwyuan-*}
CONTROL_NAME=${LAB_CONTROL_NAME:-hwyuan-control}
PAUSE=${LAB_PAUSE_FLAG:-/tmp/lab_pause}
STATE=${LAB_RECOVER_STATE:-$HOME/.local/state/awsacademy/recover.state}
LOG=${LAB_RECOVER_LOG:-$HOME/.local/state/awsacademy/lab_recover.log}
POLL=${LAB_POLL:-5}
T_RUN=${LAB_T_RUNNING:-240}; T_SSM=${LAB_T_SSM:-180}; T_KUBE=${LAB_T_KUBE:-180}; TRIES=${LAB_TRIES:-3}
mkdir -p "$(dirname "$STATE")" "$(dirname "$LOG")"
log(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$LOG"; }
t0=$(date +%s); declare -A DUR

# 單獨執行時自己加鎖（由 lab_api 以 flock 呼叫時不需要）
if [ -z "${LAB_RECOVER_LOCKED:-}" ]; then
  exec 9>"${LAB_RUN_LOCK:-/tmp/lab_recover_run.lock}"; flock -n 9 || { log "另一個復原程序在跑，結束"; exit 0; }
fi
if [ -e "$PAUSE" ]; then log "暫停旗標存在（$PAUSE），不動作"; exit 0; fi

stopped_ids(){ $AWS ec2 describe-instances --filters "Name=tag:Name,Values=$FILTER" "Name=instance-state-name,Values=stopped" \
  --query 'Reservations[].Instances[].InstanceId' --output text; }
tunnel_ok(){ "$TUNNEL" status >/dev/null 2>&1; }
nodes_ok(){ local o; o=$($KUBECTL get nodes --no-headers 2>/dev/null) || return 1; [ -n "$o" ] && ! echo "$o" | awk '$2!="Ready"{bad=1}END{exit !bad}'; }

if [ "${1:-}" = "--if-needed" ]; then
  s=$(stopped_ids 2>/dev/null || echo unknown)
  if [ -z "$s" ] && tunnel_ok && nodes_ok; then log "一切健康，略過"; exit 0; fi
fi

step(){ local n=$1; shift; local s=$(date +%s); log "[$n] 開始"; if "$@"; then DUR[$n]=$(( $(date +%s)-s )); log "[$n] OK（${DUR[$n]}s）"; else log "[$n] 失敗"; return 1; fi; }
fail(){ log "復原失敗於 $1"; printf '{"ok":false,"failed_step":"%s","ts":"%s"}\n' "$1" "$(date -u +%FT%TZ)" > "$STATE"; exit 1; }

r1(){ $ACAD start >/dev/null 2>&1; }      # refresh，拿新 STS 憑證（也會在 stopped 時開 Lab）
r2(){ $SYNC >/dev/null 2>&1; }

# 陷阱：Lab 剛重開時 STS 看似有效，但 EC2 API 仍被 explicit deny；refresh 一次再試就通。
ids=""; ok=0
for i in $(seq 1 "$TRIES"); do
  step R1-refresh r1 || true
  step R2-sync r2 || true
  if ids=$(stopped_ids 2>/dev/null); then ok=1; break; fi
  log "EC2 查詢失敗（第 $i 次），refresh 後重試"; sleep "$POLL"
done
[ "$ok" = 1 ] || fail R3-describe

r3(){
  if [ -n "$ids" ]; then $AWS ec2 start-instances --instance-ids $ids >/dev/null || return 1; fi
  local end=$(( $(date +%s)+T_RUN ))
  while [ "$(date +%s)" -lt "$end" ]; do
    local left; left=$($AWS ec2 describe-instances --filters "Name=tag:Name,Values=$FILTER" "Name=instance-state-name,Values=stopped,pending,stopping" \
      --query 'Reservations[].Instances[].InstanceId' --output text 2>/dev/null)
    [ -z "$left" ] && return 0; sleep "$POLL"
  done; return 1; }
step R3-ec2-start r3 || fail R3-ec2-start

r4(){
  local id; id=$($AWS ec2 describe-instances --filters "Name=tag:Name,Values=$CONTROL_NAME" "Name=instance-state-name,Values=running" \
    --query 'Reservations[].Instances[].InstanceId' --output text 2>/dev/null | awk '{print $1}')
  [ -n "$id" ] || return 1
  local end=$(( $(date +%s)+T_SSM ))
  while [ "$(date +%s)" -lt "$end" ]; do
    [ "$($AWS ssm describe-instance-information --filters "Key=InstanceIds,Values=$id" --query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null)" = Online ] && return 0
    sleep "$POLL"
  done; return 1; }
step R4-ssm-online r4 || fail R4-ssm-online

# 注意：tunnel 會用 setsid 起常駐的 aws ssm start-session，必須關掉從 flock 繼承來的 fd 3（API 的 lock）
# 與 fd 9（本腳本的 run lock），否則那個程序一輩子持有 lock → /status recovering 永遠 true、/start 永遠 409。
r5(){ tunnel_ok && return 0; "$TUNNEL" restart >/dev/null 2>&1 3>&- 9>&-; sleep 2; tunnel_ok; }
step R5-tunnel r5 || fail R5-tunnel

r6(){ local end=$(( $(date +%s)+T_KUBE )); while [ "$(date +%s)" -lt "$end" ]; do nodes_ok && return 0; sleep "$POLL"; done; return 1; }
step R6-kube-ready r6 || fail R6-kube-ready

total=$(( $(date +%s)-t0 ))
printf '{"ok":true,"ts":"%s","total_seconds":%d,"steps":{' "$(date -u +%FT%TZ)" "$total" > "$STATE"
sep=""; for k in "${!DUR[@]}"; do printf '%s"%s":%d' "$sep" "$k" "${DUR[$k]}" >> "$STATE"; sep=","; done; echo '}}' >> "$STATE"
log "復原完成，共 ${total}s"
