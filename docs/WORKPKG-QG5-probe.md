# WORKPKG-QG5 定位探针（唯讀，2026-12-18 14:47 UTC+8 前後）

## 結論
EC2 已開但 console 仍 5xx：前端 ELB 後面沒有健康後端。EC2 查詢被 explicitly deny（憑證被撤銷），tunnel 未執行，kubectl 無路可達。

## 證據
1. AWS：`sts get-caller-identity` 成功（account 175827184138，voclabs assumed-role）；但 `ec2 describe-instances` 回 UnauthorizedOperation — explicitly deny by policy `voc-cancel-cred`（identity-based policy）。【不確定】是否因 Lab 憑證已作廢導致 EC2 不可查／資源狀態未知。
2. HTTP：`curl https://console.hwyuan.uk/` 本體回 000（逾時/無回應）；`curl -sI` 回 `HTTP/2 504`、`server: awselb/2.0`。ELB 存活但上游無健康目標 → 與使用者看到 502 同屬「無健康後端」症狀。
3. Tunnel/API：`ss -ltn | grep 16443` 無輸出；`pgrep -af ssm-k8s-tunnel` 無行程；`kubectl get nodes`（KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml）回 connection refused（127.0.0.1:16443）。無法查 nodes / `hwyuan-portal` pods。
4. 注意：shell cwd `/home/ubuntu/hwyuan/hwyuan-portal/backend` 已不存在（terminal 警告）。

## 未解決事項
- 【不確定】EC2 instance 實際狀態（State/PrivateIp）：被 voc-cancel-cred deny，無法直查。
- 需先重建/修復 SSM tunnel 才能看 nodes 與 portal pods。
- ELB target group 健康檢查狀態（需 AWS 主控台或另一組憑證確認）。
