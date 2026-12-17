#!/usr/bin/env bash
# ssm-k8s-tunnel.sh — 用 AWS SSM Session Manager port forwarding 接上 RKE2 kube API
#
# 背景（WORKPKG-RC2，2026-12-17）：node SG 已移除公網 6443 inbound，
# kube API 只能經 SSM tunnel（本機 127.0.0.1:16443 → control node 172.31.8.178:6443）存取。
# kubeconfig（lab/kubeconfig.yaml）server 已指向 https://127.0.0.1:16443。
#
# 用法：
#   ./ssm-k8s-tunnel.sh start    # 啟動 tunnel（背景執行，幂等）
#   ./ssm-k8s-tunnel.sh stop     # 關閉 tunnel
#   ./ssm-k8s-tunnel.sh status   # 檢查 tunnel 與 kube API 狀態
#   ./ssm-k8s-tunnel.sh restart  # restart = stop + start
#
# 前置：AWS_PROFILE=hwyuan creds 有效（過期先跑 awslab-sync）；
#       本機已装 session-manager-plugin（arm64 主机经 qemu 跑 amd64 版，見 docs/WORKPKG-RC2.md）。
set -euo pipefail

AWS_PROFILE="${AWS_PROFILE:-hwyuan}"
AWS_REGION="${AWS_REGION:-us-west-2}"
CONTROL_INSTANCE="${CONTROL_INSTANCE:-i-089739bd5c907ece9}"   # hwyuan-control
REMOTE_HOST="${REMOTE_HOST:-172.31.8.178}"                     # control node private IP
LOCAL_PORT="${LOCAL_PORT:-16443}"
PIDFILE="/tmp/ssm-k8s-tunnel.pid"
LOGFILE="/tmp/ssm-k8s-tunnel.log"

is_listening() {
  (exec 3<>"/dev/tcp/127.0.0.1/${LOCAL_PORT}") 2>/dev/null
}

pid_alive() {
  [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null
}

start() {
  if pid_alive && is_listening; then
    echo "tunnel 已在執行 (pid $(cat "$PIDFILE"))，跳過"
    return 0
  fi
  if is_listening; then
    echo "警告：port ${LOCAL_PORT} 已被其他程序佔用，不啟動" >&2
    return 1
  fi
  echo "啟動 SSM tunnel：127.0.0.1:${LOCAL_PORT} → ${REMOTE_HOST}:6443 (via ${CONTROL_INSTANCE})"
  # setsid 讓 aws CLI 自成 process group，stop 時可整組清理（含 plugin 子程序）
  setsid env AWS_PROFILE="$AWS_PROFILE" aws ssm start-session \
    --target "$CONTROL_INSTANCE" \
    --document-name AWS-StartPortForwardingSessionToRemoteHost \
    --parameters "{\"host\":[\"${REMOTE_HOST}\"],\"portNumber\":[\"6443\"],\"localPortNumber\":[\"${LOCAL_PORT}\"]}" \
    --region "$AWS_REGION" \
    >>"$LOGFILE" 2>&1 < /dev/null &
  echo $! > "$PIDFILE"
  # 等 listener 出现（最多 30s）
  for i in $(seq 1 30); do
    sleep 1
    if is_listening; then
      echo "OK：tunnel 就緒 (pid $(cat "$PIDFILE"))，log: $LOGFILE"
      return 0
    fi
  done
  echo "失敗：30s 內未監聽 ${LOCAL_PORT}，看 $LOGFILE" >&2
  tail -5 "$LOGFILE" >&2 || true
  return 1
}

stop() {
  if pid_alive; then
    local pid; pid=$(cat "$PIDFILE")
    # 殺整个 process group（aws CLI + session-manager-plugin）
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    sleep 1
    kill -KILL -- "-$pid" 2>/dev/null || true
    echo "已關閉 tunnel (pid $pid)"
  else
    echo "tunnel 未在执行（无 pidfile 或程序已死）"
  fi
  rm -f "$PIDFILE"
}

status() {
  local ok=0
  if pid_alive; then
    echo "process:  alive (pid $(cat "$PIDFILE"))"
  else
    echo "process:  DEAD（需 start）"; ok=1
  fi
  if is_listening; then
    echo "listener: 127.0.0.1:${LOCAL_PORT} 監聽中"
  else
    echo "listener: ${LOCAL_PORT} 未監聽"; ok=1
  fi
  if [[ $ok -eq 0 ]]; then
    if KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}" kubectl get nodes --no-headers >/dev/null 2>&1; then
      echo "kube API: OK ($(KUBECONFIG="${KUBECONFIG:-/home/ubuntu/hwyuan/lab/kubeconfig.yaml}" kubectl get nodes --no-headers 2>/dev/null | wc -l) nodes Ready)"
    else
      echo "kube API: 连接失败（tunnel 在但 API 不通？查 control node rke2-server）"; ok=1
    fi
  fi
  return $ok
}

case "${1:-status}" in
  start)   start ;;
  stop)    stop ;;
  restart) stop; start ;;
  status)  status ;;
  *) echo "用法: $0 {start|stop|restart|status}" >&2; exit 2 ;;
esac
