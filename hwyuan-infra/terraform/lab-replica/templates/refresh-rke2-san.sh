#!/bin/bash
# 開機時（rke2-server 啟動前）把目前的公網 IP 寫入 RKE2 設定，避免 tls-san／node-external-ip 寫死舊 IP。
# 讀 IMDSv2；取不到就保留既有檔案不動。
set -u
T=$(curl -s -m 5 -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
IP=$(curl -s -m 5 -H "X-aws-ec2-metadata-token: $T" http://169.254.169.254/latest/meta-data/public-ipv4)
mkdir -p /etc/rancher/rke2/config.yaml.d
if [ -n "$IP" ]; then
  printf 'node-external-ip: %s\ntls-san+:\n  - %s\n' "$IP" "$IP" > /etc/rancher/rke2/config.yaml.d/10-public-ip.yaml
fi
exit 0
