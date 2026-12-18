# WORKPKG-QG2 定位報告（唯讀探測，2026-12-18 22:28–22:31 CST）

## 量測結果
| 探測項 | 結果 |
|---|---|
| `curl https://console.hwyuan.uk/` | **504**（server: awselb/2.0；ALB 活著、後端 target 不通；首次探測偶見 502） |
| `curl https://cloud.hwyuan.uk/` | **TCP 連線逾時**（NLB 三個 IP 54.188.250.23／54.149.126.20／32.184.216.21 全部 connect timeout） |
| `kubectl get nodes` | TLS handshake timeout（server: https://127.0.0.1:16443） |
| SSM tunnel process | 存活：PID 4030565，21:23 啟動，target i-089739bd5c907ece9 → 172.31.8.178:6443 → local 16443 |
| tunnel 資料路徑 | **死**：local 16443 可 accept TCP，但 `curl -k https://127.0.0.1:16443/healthz` code=000、12s 逾時 |
| pods / backend logs | 無法取得（kubectl 不通） |
| AWS creds | STS OK（voclabs role、acct 175827184138）；creds.json 过期 2026-12-19T02:26+08:00，**未過期** |
| `ec2:DescribeInstances`／`ssm:DescribeInstanceInformation` | 均被 `voc-cancel-cred` policy explicit deny → **無法由外部確認 EC2 instance 狀態** |

## 根因研判
- 504/502 是 ALB/NLB 連不到後端（traefik/NodePort 所在的節點）；cloud 的 NLB 連 TCP 都不通，指向**後端節點整體不可達**，而非單一 pod 問題。
- SSM tunnel 程序在、本地端口通、但資料路徑斷 → control-plane 節點（172.31.8.178）疑似 stopped 或 SSM agent 離線；tunnel 是 21:23 新啟的，非程序過老。
- 【不確定】instance 是 stopped 還是 agent 掛：policy deny 擋住 DescribeInstances，無法外部驗證。

## 建議（未執行，需 owner 授權）
1. 在 AWS Console（Lab IDE）確認 i-089739bd5c907ece9 等節點狀態；若 stopped → start-instances。
2. 節點起来後重啟 SSM port-forwarding session（舊 session 資料路徑已死）。
3. 再跑 `kubectl -n hwyuan-portal get pods` 確認 backend/frontend 是否需要 redeploy。

> 本報告全程唯讀：無 start/stop、無重啟 tunnel、無任何狀態變更。