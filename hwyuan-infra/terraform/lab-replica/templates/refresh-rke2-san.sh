#!/bin/bash
# 開機時（rke2-server 啟動前）把目前的公網 IP 寫入 RKE2 的 tls-san，避免寫死舊 IP。
# 注意：不可設 node-external-ip——會讓 apiserver 以公網 IP 當 advertise-address，Pod 經 10.43.0.1 連不到 API（2026-12-19 實測）。
# 讀 IMDSv2；取不到就保留既有檔案不動。
set -u
T=$(curl -s -m 5 -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
IP=$(curl -s -m 5 -H "X-aws-ec2-metadata-token: $T" http://169.254.169.254/latest/meta-data/public-ipv4)
mkdir -p /etc/rancher/rke2/config.yaml.d
if [ -n "$IP" ]; then
  printf 'tls-san+:\n  - %s\n' "$IP" > /etc/rancher/rke2/config.yaml.d/10-public-ip.yaml
fi
exit 0
