# WORKPKG-RC2：安全底線 2 — 關閉公網 6443、kube API 改經 SSM tunnel 存取

> 日期：2026-12-17（Asia/Taipei，執行時點 00:29–00:50 CST）
> 執行者：RC2 sub-agent
> 範圍：驗證 SSM 可用性 → 移除 node SG 的 6443 inbound → kubeconfig 改用 SSM tunnel → 更新 `docs/KUBECONFIG-AND-ACCESS.md`、新增 `lab/ssm-k8s-tunnel.sh`、本檔。未動 `STATUS-MATRIX.md`；未動 NLB 相關規則（30091/30879/80/443/30080-30082/30090）；未寫入任何金鑰或憑證內容。
> 來源：owner 授權「關閉公網 6443」但絕不可把自己鎖死；環境 KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、AWS_PROFILE=`hwyuan`（ExpiredToken 時先 `awslab-sync`）。

## 結論

1. **SSM 驗證全數通過（先驗後改，零鎖死風險）**：
   - ① 5/5 EC2 的 SSM Agent **Online**（agent 3.3.4793.0，Ubuntu）；`LabRole` 挂載 `AmazonSSMManagedInstanceCore`。
   - ② `ssm send-command`（AWS-RunShellScript）到 control node `i-089739bd5c907ece9` 實測 Success，並確認 `kube-apiserver` listen 於 `*:6443`。
   - ③ `AWS-StartPortForwardingSessionToRemoteHost`（127.0.0.1:16443 → 172.31.8.178:6443）實測 6 秒內建立 listener；`kubectl get nodes` 經 tunnel 回 **5 nodes 全 Ready**、`/readyz` 通過。VocLabPolicy 未擋 StartSession／port-forward。
2. **公網 6443 已關閉**：移除 `sg-0a0ded879f15b2787` 的 6443 inbound。
   - **與任務敘述的差異（誠實記錄）**：任務假設存在 `0.0.0.0/0` 的 6443 規則；實測該規則**早已被縮至 `140.245.120.154/32`**（本機 Oracle Cloud 出口 IP，经 `curl ifconfig.me` 確認），且是 SG 上**唯一**的 6443 規則。為達成「關閉公網 6443」目標，已將這條 /32 規則整條移除（rule id `sgr-09fc5ed4fd511ed3d`）。移除後 SG 上無任何 6443 inbound。
   - 移除後實測：公網 `curl https://34.209.25.114:6443/healthz` **timeout（RC 28，10s）**＝已封死；同时 SSM tunnel **不受影響**（SSM 走 agent outbound 443，與 6443 inbound 無關），`kubectl get nodes` 仍 5/5 Ready。
3. **kubeconfig 已改用 SSM tunnel 路徑**：`lab/kubeconfig.yaml` 的 `server` 由 `https://34.209.25.114:6443` 改為 `https://127.0.0.1:16443`，`tls-server-name` 維持 `172.31.8.178`（control node 憑證 SAN 含 `IP Address:172.31.8.178`，實測憑證比對通過）。旧版備份於 `lab/kubeconfig.yaml.bak-public6443-20261217`（僅供欄位參考；公網已封，旧配置現在連不上）。
4. **新增 tunnel 管理脚本** `lab/ssm-k8s-tunnel.sh`（start/stop/restart/status，幂等、pidfile、日誌 `/tmp/ssm-k8s-tunnel.log`）。實測完整循環：start→status 全綠→stop→status 正確報 DEAD→restart→kubectl 5/5 Ready。
5. **文件已更新**：`docs/KUBECONFIG-AND-ACCESS.md` 全文改寫為 SSM tunnel 做法（§1.2 新欄位說明、§2.4 port-forward、§3.1 新規則表、§3.2「勿重開公網 6443」＋緊急回滚、§4 排障改以 tunnel 為中心、§5 檢查清单）。

## 證據

1. **SSM 注册狀態**（2026-12-17 00:31 CST，`aws ssm describe-instance-information --region us-west-2 --profile hwyuan`）：5 台全部 `PingStatus=Online`、`AgentVersion=3.3.4793.0`：
   | Instance | Name | Private IP |
   |---|---|---|
   | i-089739bd5c907ece9 | hwyuan-control | 172.31.8.178 |
   | i-0be8fe69d3ce5fab2 | hwyuan-worker-1 | 172.31.38.199 |
   | i-09ea8faaf36422b4e | hwyuan-worker-2 | 172.31.30.184 |
   | i-0e7dea754142475b3 | hwyuan-worker-3 | 172.31.0.41 |
   | i-0eacd984ee9376403 | hwyuan-worker-kvm | 172.31.6.23 |
2. **RunCommand 實測**：command id `653d25a3-3818-45a3-bf1c-38d1ff22512f` → Status `Success`，stdout 含 `ip-172-31-8-178`、`SSM-OK`、`kube-apiserver(pid=1462)` listen `*:6443`。
3. **SG 变更前后对比**：
   - 变更前快照：`lab/sg-0a0ded879f15b2787-backup-20261217-003750.json`（含 6443 ← `140.245.120.154/32`）。
   - `revoke-security-group-ingress --protocol tcp --port 6443 --cidr 140.245.120.154/32` → `Return: true`、`RevokedSecurityGroupRules: [sgr-09fc5ed4fd511ed3d]`。
   - 变更后 `describe-security-groups`：無任何 6443 規則；其余規則（same-SG 全流量、80/443/30080/30081/30082/30090 ← 0.0.0.0/0、30091/30879 ← NLB SG、9345 ← 140.245.120.154/32）逐条核對**未变动**。
   - 5 台節點均只挂 `sg-0a0ded879f15b2787` 一条 SG（`describe-instances` 实測），无其他 SG 残留 6443 放行。
4. **封鎖與连通性验证**（变更后，00:40 CST）：
   - 公網 6443：`curl -sk --connect-timeout 10 https://34.209.25.114:6443/healthz` → RC 28（timeout），耗时 10.0s＝SG 層封死。
   - SSM tunnel：`kubectl get nodes` → 5 台全 Ready（ip-172-31-0-41/30.184/38.199/6.23/8.178）；`kubectl get --raw='/readyz?verbose'` → `readyz check passed`。
   - NLB：30090 TG（HTTP）4/4 healthy。30091/30879 TG 各有 2 台 unhealthy（`Target.FailedHealthChecks`）——**與本变更无关的既有現象**：traefik 為 2 pod Deployment，只跑在 172.31.6.23 與 172.31.38.199（恰為該兩 TG 的 healthy 节点），且相关 pod 於变更前 22 分钟曾重启；30091/30879 的 SG 規則本包未動，同节点在 30090 TG 全健康证明网络路径無阻。
5. **tunnel 脚本验证**：`ssm-k8s-tunnel.sh start`（pid 3958450）→ `status` 三项全绿（process alive／listener 16443／kube API 5 nodes Ready）→ `stop` → `status` 正确报 DEAD（rc=1）→ `restart`（pid 3959586）→ 正式 kubeconfig `kubectl get nodes` 5/5 Ready。
6. **本機 session-manager-plugin 安装**（前置条件，详见 §4）：`session-manager-plugin --version` → `1.2.896.0`。

## 变更清单（档案）

| 档案 | 动作 |
|---|---|
| `lab/kubeconfig.yaml` | 修改：server → `https://127.0.0.1:16443`（tls-server-name 不变） |
| `lab/kubeconfig.yaml.bak-public6443-20261217` | 新增：变更前备份（chmod 600） |
| `lab/ssm-k8s-tunnel.sh` | 新增：tunnel 管理脚本（start/stop/restart/status） |
| `lab/sg-0a0ded879f15b2787-backup-20261217-003750.json` | 新增：SG 变更前规则快照 |
| `docs/KUBECONFIG-AND-ACCESS.md` | 改写：SSM tunnel 做法（含 RC2 檔首註記） |
| `docs/WORKPKG-RC2.md` | 新增：本檔 |
| AWS：`sg-0a0ded879f15b2787` | 移除 6443 inbound（`140.245.120.154/32`，sgr-09fc5ed4fd511ed3d） |
| AWS：本機 IAM（無改动） | 僅使用既有 `hwyuan` profile 呼叫 SSM/EC2 API |

未动：`STATUS-MATRIX.md`、NLB 及其 SG 規則、9345 規則、叢集內任何資源。

## 回滚方式（如需）

1. **恢复公網 6443 直连**（仅紧急、用完即撤）：见 `docs/KUBECONFIG-AND-ACCESS.md` §3.2 的 `authorize-security-group-ingress` 指令＋把 kubeconfig server 改回公網 IP（参考备份档写法）。
2. **tunnel 故障**：`awslab-sync && lab/ssm-k8s-tunnel.sh restart`；仍不行则 `lab/ssm-k8s-tunnel.sh status` 看三项哪项红，log 在 `/tmp/ssm-k8s-tunnel.log`。
3. **SG 规则完整还原**：以 `lab/sg-0a0ded879f15b2787-backup-20261217-003750.json` 为准重新 authorize（注意不要重复加回 6443，除非有意恢复旧状）。

## 未解決事項 / 残留风险

1. **9345（RKE2 supervisor API）仍对 `140.245.120.154/32` 开放**：不在本包授权范围（任务只指示 6443），保留；若后续要彻底收敛，可评估一并移除（节点间 9345 走 same-SG 规则，不受影响）。
2. **Learner Lab creds 约 3–4 小时过期**：已建立的 tunnel 不受影响，但过期后重建 tunnel 需先 `awslab-sync`（脚本不自动跑 sync，避免掩盖 creds 问题）。Lab 到期重建后 control node instance ID／IP 会变，脚本内 `CONTROL_INSTANCE`／`REMOTE_HOST` 需同步更新（可用环境变量覆盖）。
3. **本機為 arm64、session-manager-plugin 官方僅 amd64**：採 qemu-x86_64（binfmt 已注册）＋自 amd64 ubuntu:24.04 image 提取的 glibc（置於 `/usr/lib/x86_64-linux-gnu/`、`/usr/lib64/`，並修复 `/lib64/ld-linux-x86-64.so.2` 符号链接）执行。tunnel 用途下性能足够；若未来要跑高频 plugin 操作可考虑改由 x86_64 跳板机承担。安装细节：plugin 本体在 `/usr/local/sessionmanagerplugin/`，`/usr/local/bin/session-manager-plugin` 为 symlink。
4. **依赖 tunnel 的自动化**：本機上任何使用 `lab/kubeconfig.yaml` 的脚本／cron 现在都要求 tunnel 在跑；如需无人值守，可考虑 systemd user service 常驻（本包未做，避免开机自动建 session 的权限与凭据生命周期问题）。
5. **NLB 30091/30879 的 2 台 unhealthy target 为既有现象**（traefik 仅 2 pod、未以 DaemonSet 覆盖 4 worker），与本包无关，建议另行处理（如扩 traefik replica 或调整 NLB target 注册）。
