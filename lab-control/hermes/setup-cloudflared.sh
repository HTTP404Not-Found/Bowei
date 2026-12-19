#!/usr/bin/env bash
# 在 Hermes 上把 lab-api（127.0.0.1:8787）接到 Cloudflare Tunnel，網址 lab-api.hwyuan.uk。
# 需要互動的只有一步：`cloudflared tunnel login` 會給一個網址，請用瀏覽器登入 Cloudflare 並選 hwyuan.uk。
# 用法： bash setup-cloudflared.sh            （不加參數：只印出會做的事，不動任何東西）
#        bash setup-cloudflared.sh --apply
set -euo pipefail
HOST=${LAB_API_HOST:-lab-api.hwyuan.uk}; NAME=${LAB_TUNNEL_NAME:-lab-api}; PORT=${LAB_PORT:-8787}
run(){ if [ "${APPLY:-0}" = 1 ]; then echo "+ $*"; "$@"; else echo "(dry-run) $*"; fi; }
[ "${1:-}" = "--apply" ] && APPLY=1

command -v cloudflared >/dev/null || {
  echo "找不到 cloudflared。請依官方說明安裝：https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
  [ "${APPLY:-0}" = 1 ] && exit 1; }

run cloudflared tunnel login                       # 互動：瀏覽器授權，產生 ~/.cloudflared/cert.pem
run cloudflared tunnel create "$NAME"              # 產生 ~/.cloudflared/<UUID>.json
if [ "${APPLY:-0}" = 1 ]; then
  UUID=$(cloudflared tunnel list -o json | python3 -c "import sys,json;print([t['id'] for t in json.load(sys.stdin) if t['name']=='$NAME'][0])")
  sudo mkdir -p /etc/cloudflared
  sudo cp "$HOME/.cloudflared/$UUID.json" /etc/cloudflared/
  sudo tee /etc/cloudflared/config.yml >/dev/null <<EOF
tunnel: $UUID
credentials-file: /etc/cloudflared/$UUID.json
ingress:
  - hostname: $HOST
    service: http://127.0.0.1:$PORT
  - service: http_status:404
EOF
else
  echo "(dry-run) 寫入 /etc/cloudflared/config.yml：hostname=$HOST → http://127.0.0.1:$PORT，其餘回 404"
fi
run cloudflared tunnel route dns "$NAME" "$HOST"    # 在 Cloudflare 建立 CNAME（只動 $HOST 這一筆）
run sudo cloudflared service install                # 以 systemd 常駐，讀 /etc/cloudflared/config.yml
echo; echo "完成後測試： curl -s https://$HOST/health   （應回 {\"ok\": true}）"
