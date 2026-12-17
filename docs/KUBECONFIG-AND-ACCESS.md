# KUBECONFIG-AND-ACCESS — kubeconfig 取得/更新、SSM 用法、SG 規則變更

> 〔WORKPKG-RC2 註記（2026-12-17）〕**公網 6443 已關閉**：node SG（`sg-0a0ded879f15b2787`）唯一的 6443 inbound（原已縮至本機出口 IP `140.245.120.154/32`，非 0.0.0.0/0）已整條移除。kubectl 一律改經 **SSM Session Manager port forwarding**：本機 `127.0.0.1:16443` → control node `172.31.8.178:6443`。`lab/kubeconfig.yaml` 的 server 已改為 `https://127.0.0.1:16443`（`tls-server-name` 維持 `172.31.8.178`）。**使用前先跑 `lab/ssm-k8s-tunnel.sh start`**。細目與實測證據見 `docs/WORKPKG-RC2.md`。

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-MH 修正註記（2026-12-16）〕本文件原 10 處 SSM／EC2 指令之 `learner-lab` profile 已全數改為 `hwyuan`——`learner-lab` 不存在於 `~/.aws/config`（實測報錯 `The config profile (learner-lab) could not be found`，WORKPKG-JJ 2026-12-16）；Lab（account 175827184138、us-west-2）應使用 `hwyuan` profile。明細見 `docs/WORKPKG-MH.md`。

> 適用環境：hwyuan RKE2 5-node lab cluster（AWS Learner Lab，us-west-2）。
> 資源 ID 與節點清單見 `lab/DEPLOY_STATE.md`；本檔只講「怎麼連、怎麼修」，不含任何金鑰內容。

## 1. kubeconfig 取得 / 更新

kubeconfig 本機路徑：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（chmod 600，含 client token，勿外流、勿 commit）。

### 1.1 節點上的原始檔案

- Control node（hwyuan-control, i-089739bd5c907ece9）：`/etc/rancher/rke2/rke2.yaml`
  - 內含 `server: https://127.0.0.1:6443`，只能在節點本機用。
- RKE2 同時提供便捷指令（在 control node 上，經 SSM session 進入）：
  ```bash
  export KUBECONFIG=/etc/rancher/rke2/rke2.yaml
  export PATH=/var/lib/rancher/rke2/bin:$PATH
  kubectl get nodes
  ```

### 1.2 本機存取版本（RC2 起：SSM tunnel，不走公網）

`kubeconfig.yaml` 现行关键栏位：

```yaml
clusters:
- cluster:
    server: https://127.0.0.1:16443      # SSM tunnel 本機端點
    tls-server-name: 172.31.8.178        # 憑證 SAN 含此 private IP，比對用
```

- 為什麼是這樣：公網 6443 已封（SG 無任何 6443 inbound）；SSM tunnel 走 SSM agent 的** outbound 443**，不需要任何 inbound 規則，本機憑證比對靠 `tls-server-name: 172.31.8.178`（control node 憑證 SAN 含 `IP Address:172.31.8.178`）。
- 旧版備份：`lab/kubeconfig.yaml.bak-public6443-20261217`（server 為公網 IP）。**僅供還原欄位參考**——公網 6443 已被 SG 擋死，旧配置現在也連不上。
- 丛集重建後重取 kubeconfig 並改欄位（經 SSM，見 §2.3）：
  ```bash
  # 1. SSM RunCommand 取回 rke2.yaml（base64）
  aws ssm send-command --instance-ids i-089739bd5c907ece9 \
    --document-name "AWS-RunShellScript" \
    --parameters 'commands=["base64 -w0 /etc/rancher/rke2/rke2.yaml"]' \
    --region us-west-2 --profile hwyuan
  # 2. get-command-invocation 取出 base64 解碼後，改兩個欄位：
  #    server: https://127.0.0.1:16443
  #    tls-server-name: 172.31.8.178
  # 3. chmod 600
  ```

### 1.3 使用方式

```bash
# 步骤 1：启动 SSM tunnel（必做；幂等，已启动会跳过）
/home/ubuntu/hwyuan/lab/ssm-k8s-tunnel.sh start

# 步骤 2：使用
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get nodes -o wide
kubectl -n argocd get applications

# 用完可关 tunnel（不影响丛集本身）
/home/ubuntu/hwyuan/lab/ssm-k8s-tunnel.sh stop
```

多檔合併（例如同時有 lab 與 production）：`export KUBECONFIG=~/.kube/lab.yaml:~/.kube/prod.yaml`，並用 `kubectl config get-contexts` 確認 current-context，避免打錯叢集。

## 2. SSM 進節點（不需 SSH key）

所有 EC2 都掛 `LabInstanceProfile`（含 `AmazonSSMManagedInstanceCore`），SSM Agent 已 Online（2026-12-17 實測 5/5 Online，agent 3.3.4793.0）。Learner Lab 沒有 SSH key，管理節點一律走 SSM。

### 2.1 下指令（Send Command）

```bash
# 單檔多行 script
aws ssm send-command \
  --instance-ids i-089739bd5c907ece9 \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["hostname","df -h /"]' \
  --region us-west-2 \
  --profile hwyuan

# 取回結果
aws ssm get-command-invocation \
  --command-id <command-id> \
  --instance-id i-089739bd5c907ece9 \
  --region us-west-2 --profile hwyuan \
  --query '[Status,StandardOutputContent,StandardErrorContent]'
```

### 2.2 互動式 Session Manager

```bash
# 需要 Session Manager 權限；`hwyuan` profile 已含（WORKPKG-RC2 2026-12-17 實測 port-forward session 可用）
aws ssm start-session --target i-089739bd5c907ece9 --region us-west-2 --profile hwyuan
```

進去後就是 ubuntu 使用者，可直接 `sudo -i`。

### 2.3 常用 maintenance 指令（實測過）

```bash
# 取 kubeconfig（base64 回傳避免斷行問題）
aws ssm send-command --instance-ids i-089739bd5c907ece9 \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["base64 -w0 /etc/rancher/rke2/rke2.yaml"]' \
  --region us-west-2 --profile hwyuan
# 本機端：aws ssm get-command-invocation ... | base64 -d > kubeconfig.yaml

# 清 containerd 镜像（DiskPressure 時用，5 台都要跑）
commands=["crictl rmi --prune"]
```

注意：文件名是 `AWS-RunShellScript`（**不是** AWS-RunShellCommand，打錯會報 Document does not exist）。

### 2.4 Port forwarding 到 kube API（RC2 新增，kubectl 唯一路徑）

```bash
# 手動指令（建議改用包装脚本，見下）
aws ssm start-session --target i-089739bd5c907ece9 \
  --document-name AWS-StartPortForwardingSessionToRemoteHost \
  --parameters '{"host":["172.31.8.178"],"portNumber":["6443"],"localPortNumber":["16443"]}' \
  --region us-west-2 --profile hwyuan
```

**包装脚本（推荐）**：`lab/ssm-k8s-tunnel.sh`

```bash
lab/ssm-k8s-tunnel.sh start    # 背景启动 + pidfile（/tmp/ssm-k8s-tunnel.pid）+ 等 listener
lab/ssm-k8s-tunnel.sh status   # process/listener/kube API 三項檢查
lab/ssm-k8s-tunnel.sh stop     # 关闭（杀整个 process group）
lab/ssm-k8s-tunnel.sh restart
```

前置條件（本機，2026-12-17 已装好）：
- `session-manager-plugin`：本機為 arm64，官方僅供 amd64 版；已加裝 amd64 glibc（`/usr/lib/x86_64-linux-gnu/`）经 `qemu-x86_64`（binfmt）执行，安装细节见 `docs/WORKPKG-RC2.md` §4。
- AWS creds 有效：過期先 `awslab-sync`（Learner Lab creds 约 3–4 小时过期）。

Tunnel 生命周期：
- 启动后常驻背景；SSM session 断线（如 Lab 到期、网络中断）后需 `restart`。
- Lab creds 过期不影响已建立的 tunnel，但**重建 tunnel 需要新 creds**（先 `awslab-sync`）。

## 3. SG 規則變更

SG：`sg-0a0ded879f15b2787`（hwyuan-lab-sg）。

### 3.1 現行 ingress（RC2 後，2026-12-17 實測）

| 通訊埠 | 來源 | 用途 |
|---|---|---|
| 全部流量 | same-SG（sg-0a0ded879f15b2787） | 節點互通（RKE2/Canal/etcd） |
| tcp 80/443/30080/30081/30082/30090 | 0.0.0.0/0 | 對外服務（NodePort/HTTP） |
| tcp 30091/30879 | NLB SG（sg-07589cb0e4e7ee14b、sg-0d7c2b4c59efd967d） | NLB → traefik |
| tcp 9345 | 本機 IP `140.245.120.154/32` | RKE2 supervisor API（僅限本機，RC2 保留未動） |
| ~~tcp 6443~~ | **已移除（RC2）** | kubectl 改走 SSM tunnel（§2.4） |

变更前的完整规则快照：`lab/sg-0a0ded879f15b2787-backup-20261217-003750.json`。

### 3.2 公網 6443 已關閉——勿重開

- 现状：SG 无任何 6443 inbound；从任何公網位置 `curl https://<control-public-ip>:6443` 都会 timeout（**这是预期行为，不是故障**）。
- 控制平面管理一律走：SSM tunnel（§2.4）或 SSM session/RunCommand（§2.1–2.3）。
- **紧急回滚**（仅当 SSM 整体不可用、且必须临时直连时；用完立刻移除）：
  ```bash
  MY_IP=$(curl -s https://checkip.amazonaws.com)
  aws ec2 authorize-security-group-ingress \
    --group-id sg-0a0ded879f15b2787 \
    --protocol tcp --port 6443 --cidr ${MY_IP}/32 \
    --region us-west-2 --profile hwyuan
  # 同时把 kubeconfig server 改回 https://<control-public-ip>:6443
  # （参考备份 lab/kubeconfig.yaml.bak-public6443-20261217 的写法）
  # 验证后撤销：
  aws ec2 revoke-security-group-ingress \
    --group-id sg-0a0ded879f15b2787 \
    --protocol tcp --port 6443 --cidr ${MY_IP}/32 \
    --region us-west-2 --profile hwyuan
  ```

### 3.3 新增 NodePort（如 30091）

```bash
aws ec2 authorize-security-group-ingress \
  --group-id sg-0a0ded879f15b2787 \
  --protocol tcp --port 30091 --cidr 0.0.0.0/0 \
  --region us-west-2 --profile hwyuan
```

Learner Lab 對 SG 規則數有上限，不要隨手開 0.0.0.0/0 全埠；對外服務只開必要 port。

## 4. 常見錯誤排障

### 4.1 `error: You must be logged in to the server (Unauthorized)` / HTTP 401

原因：token 过期、kubeconfig 不是目前 cluster 的、或拿錯節點的 kubeconfig。

```bash
kubectl config view --minify | grep server     # 應为 https://127.0.0.1:16443
kubectl config current-context
```

解法：
1. 到 control node 重取 `/etc/rancher/rke2/rke2.yaml`（§2.3），重做 §1.2 的欄位替換。
2. 若是 server 重灌過（Learner Lab 到期重建），舊 token 全部失效，必須用新 kubeconfig。
3. 檢查本機沒有殘留舊的 `~/.kube/config` 蓋掉 KUBECONFIG：`echo $KUBECONFIG` 確認變數有設定。

### 4.2 `The connection to the server 127.0.0.1:16443 was refused` / tunnel 不通

RC2 起最常見原因是 **tunnel 没开**，依序檢查：

```bash
# 1. tunnel 状态
lab/ssm-k8s-tunnel.sh status
lab/ssm-k8s-tunnel.sh start        # 没开就启动；log 在 /tmp/ssm-k8s-tunnel.log

# 2. creds 是否过期（重建 tunnel 需要）
awslab-sync && lab/ssm-k8s-tunnel.sh restart

# 3. API server 活著嗎？（經 SSM 上 control node 看，不依賴 tunnel）
aws ssm send-command --instance-ids i-089739bd5c907ece9 \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["systemctl status rke2-server --no-pager | head -5","crictl ps | grep kube-apiserver"]' \
  --region us-west-2 --profile hwyuan
```

- 注意：對公網 IP 的 6443 `curl` timeout 是**預期**（SG 已無 6443 inbound），不要因此誤判故障、更不要順手重開公網 6443。
- rke2-server 掛了 → SSM 上看 `journalctl -u rke2-server -n 50`，常見是磁碟滿（見 `lab/APPLY_STATE.md` 第 4 節 DiskPressure 案例）。

### 4.3 `x509: certificate is valid for ... not 127.0.0.1`

確認 kubeconfig 有 `tls-server-name: 172.31.8.178`（control node 憑證 SAN 含 `IP Address:172.31.8.178` 與 `DNS:localhost` 等）。**不要**用 `--insecure-skip-tls-verify` 長期绕过。

### 4.4 SSM `InvokeDefaultFailed` / 超时 / port-forward 起不来

- 确认执行体是 Running 且 SSM Agent Online：`aws ssm describe-instance-information --region us-west-2 --profile hwyuan`。
- `session-manager-plugin` 是否正常：`session-manager-plugin --version`（应输出 1.2.896.0；本机经 qemu 执行 amd64 版）。
- Learner Lab session 过期后资源会被回收，所有 ID 失效，需重新开 lab 并重建（参考 `lab/DEPLOY_STATE.md` 资源 ID 表）。

## 5. 快速检查清单（连不上时照序打）

1. `echo $KUBECONFIG` → 指向正确档案？
2. `lab/ssm-k8s-tunnel.sh status` → tunnel alive + listener + kube API 三项全绿？
3. `kubectl get nodes` → 5 台 Ready？
4. 都对还连不上 → SSM RunCommand 上 control 看 `systemctl status rke2-server`（§4.2 步骤 3）。
5. 401 → 重取 kubeconfig（token 过期/重建过，§1.2）。
