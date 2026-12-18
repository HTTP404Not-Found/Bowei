# WORKPKG-QG4 探測報告（唯讀，2026-12-18 22:45 CST）

## 結論
- autostart 後 lab session 憑證已被取消（`voc-cancel-cred` explicit deny），EC2 狀態無法查詢【deny】。
- `console.hwyuan.uk` 回 **000**（連不上，非 502）→ 網站目前不可達。
- kubectl tunnel **不通**（127.0.0.1:16443 connection refused；無程序 listening）→ 節點／pod 狀態無法查。

## 證據
1. `aws --profile hwyuan sts get-caller-identity`：OK（account 175827184138，voclabs role）。
2. `aws ec2 describe-instances`（us-west-2）：**UnauthorizedOperation — explicit deny in identity-based policy `voc-cancel-cred`**（authorization id 979w6jgrc1axzbtipqftmut78）。
3. `curl https://console.hwyuan.uk/` → HTTP code **000**（--max-time 10）。
4. `kubectl get nodes`（KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml）→ `TLS handshake timeout`；pods 查詢 → `dial tcp 127.0.0.1:16443: connection refused`。`ss -ltn` 確認 16443 無 listener，tunnel script 未跑。
5. `creds.json`：fetched_at 22:27:19、expiration 2026-12-19 02:26（us-west-2）—— 新憑證已落地，但 `[hwyuan]` profile 仍被 voc-cancel-cred 拒（推測未 sync 或 session 已再被取消）。【不確定】

## 未解決事項
- EC2 instance 實際狀態：【deny，無法查】。
- 下一步（若授權）：`~/.local/bin/awslab-sync` 同步新憑證 → 重试 describe-instances；`lab/ssm-k8s-tunnel.sh restart` 拉起 tunnel 再查 nodes/pods。本任務為唯讀，未執行。
