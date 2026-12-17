# CONTROL-RECOVERY — 控制節點自動復原：現況勘查、systemd 層查證、健康檢查腳本設計

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC 07:05–07:15 執行勘查）｜工作包 DD 交付
> 控制節點：`i-089739bd5c907ece9`（hwyuan-control，us-west-2c，EIP 44.251.163.29）
> 關聯：`docs/WORKPKG-DD.md`（報告）、`docs/WORKPKG-C.md` §6（0.23 演練計劃）、`docs/WORKPKG-AY.md`（3.5 混沌實測）、`lab/RECOVERY.md`（AB 包開機恢復記錄）、`docs/runbooks/control-node-replacement.md`、`hwyuan-infra/terraform/lab-cluster/`（0.20–0.23 正式化程式碼，未 apply）
> 限制遵守：**未刪除或搬移任何檔案；未停止任何 EC2；只做唯讀探查**；同一步驟失敗 3 次即停手（SSM 已觸及，見 §2）。
> 本檔不含任何金鑰或 token。

## 1. 目的與範圍

0.23「控制節點自動復原驗證」在 Lab 因**無 ASG**（0.22 未 apply）而 BLOCKED。本檔做三件事：

1. 勘查控制節點目前可達性，以及 systemd 層（`rke2-server` 的 `Restart=` 策略與開機自啟）的實際狀態——這是「無 ASG 下仍可做的最大自愈層」。
2. 設計健康檢查腳本 `/usr/local/bin/rke2-health.sh`（含部署方式與驗證計畫；**本包未安裝到任何節點**）。
3. 評估 systemd 層相對 ASG 方案（0.22/0.23 完整 DoD）的差距。

## 2. 現況勘查（2026-12-16 07:05–07:15 UTC，全部實測輸出）

### 2.1 AWS／SSM 通道：不可用

本機 AWS CLI 四個 profile 逐一驗證（≥3 次嘗試後依規則停手）：

| Profile | sts get-caller-identity | SSM 權限 |
|---|---|---|
| `hwyuan`（現行 AWS_PROFILE） | OK（voclabs role，帳號 175827184138） | `ssm:DescribeInstanceInformation`、`ssm:SendCommand` 均 **AccessDeniedException — explicit deny in identity-based policy `voc-cancel-cred`** |
| `lab` | ExpiredToken | ExpiredTokenException |
| `academy` | OK（同一 voclabs role） | 同上 explicit deny |
| `default` | InvalidClientTokenId | UnrecognizedClientException |

```console
$ aws ssm send-command --instance-ids i-089739bd5c907ece9 --document-name AWS-RunShellScript \
    --parameters 'commands=["systemctl is-enabled rke2-server"]' --region us-west-2
An error occurred (AccessDeniedException) ... not authorized to perform: ssm:SendCommand
on resource: arn:aws:ec2:us-west-2:175827184138:instance/i-089739bd5c907ece9
with an explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred
```

### 2.2 執行個體網路層：全部不可達

```console
$ ping -c2 -W2 44.251.163.29            # control EIP
2 packets transmitted, 0 received, 100% packet loss
$ curl -sk -m 10 https://44.251.163.29:6443/healthz   # 超時（無輸出）
$ curl -m 8 http://44.251.163.29:30080/               # 超時（無輸出）
$ curl -m 8 http://34.222.228.228:30081/              # worker-1，超時（無輸出）
$ curl -m 8 http://34.221.146.47:30080/               # worker-3，超時（無輸出）
$ curl -s https://api.ipify.org
140.245.120.154   # 本機出口 IP，與 RECOVERY.md §3 記載的 SG 允許來源一致 → 非來源 IP 問題
$ KUBECONFIG=lab/kubeconfig.yaml kubectl get --raw /readyz   # 超時
$ timeout 12 ssh -i ~/.ssh/labsuser.pem ubuntu@44.251.163.29  # port 22
ssh: connect to host 44.251.163.29 port 22: Connection timed out
```

### 2.3 研判

- 四台節點（control＋workers）公網全部不可達，且出口 IP 與 SG 白名單一致 → **不是 SG 或本機問題，而是執行個體本身未在運行**。
- 對照時間線：WORKPKG-AY 於今日 06:02–06:12 UTC 仍可正常操作（kubectl 4/4 Ready、租戶端口 200）；07:05 UTC 起全部失聯。
- 同期 AWS 憑證被 `voc-cancel-cred` 撤銷（explicit deny）——兩者同時發生。
- **研判【推定】：AWS Academy Lab 工作階段結束，執行個體被停止、憑證被撤銷。** 無法以 AWS API 確認 Instance State（無權限）→【不確定】。
- 結論：**任務步驟 1（SSM 跑 systemctl 檢查）本次無法執行**，改為「倉庫證據＋官方 unit 檔＋間接實測證據」查證（§3），並留下憑證恢復後的待辦指令清單（§3.4）。

## 3. systemd 層查證結果

### 3.1 Unit 檔內容（官方發布，與 Lab 版本完全一致）

Lab 跑的是 `v1.37.3+rke2r1`。從 rancher/rke2 官方倉庫**同一版本 tag** 取 systemd unit：

```console
$ curl -sf 'https://raw.githubusercontent.com/rancher/rke2/v1.37.3%2Brke2r1/bundle/lib/systemd/system/rke2-server.service' \
    | grep -E 'Restart|WantedBy|Type=|ExecStart='
WantedBy=multi-user.target
Type=notify
Restart=always
RestartSec=5s
ExecStart=/usr/local/bin/rke2 server
```

（master 分支完整 unit 另有 `KillMode=process`、`TimeoutStartSec=0`、`ExecStopPost` 清理殘留 containerd/kubelet 进程等，與 release 一致。）

**結論 1：RKE2 官方 unit 預設 `Restart=always`＋`RestartSec=5s`** —— rke2-server 程序崩潰後 systemd 會自動拉起，無需 ASG。Lab 節點以官方腳本安裝（`lab/DEPLOY_STATE.md`、`hwyuan-infra/terraform/lab-cluster/templates/control-userdata.sh.tftpl` L44 均為 `curl -sfL https://get.rke2.io | sh -s - server`），unit 來自官方 tarball（install 腳本 L399–401：把 `lib/systemd/system/rke2-*.service` 搬到位、`daemon-reload`），**除非有人手工加 drop-in 覆蓋，Lab 節點實際 unit 應與上述一致**【不確定：未在節點上跑 `systemctl cat` 直接確認，drop-in 未排除】。

### 3.2 開機自啟（enable）

關鍵事實：**官方 install 腳本不會自動 `systemctl enable`**（`/tmp/rke2-install.sh` 765 行全掃：只有 `daemon-reload`，無 enable 呼叫）。開機自啟取決於安裝過程是否明確執行 `systemctl enable rke2-server.service`：

| 情境 | enable 狀態 | 證據 |
|---|---|---|
| 正式環境（TF 設計） | ✅ 有明確 enable | `templates/control-userdata.sh.tftpl` L45：`systemctl enable rke2-server.service`（未 apply，屬設計） |
| Lab 節點 | 【不確定】 | Lab 實際安裝指令未存檔於倉庫；`grep 'systemctl enable'` 遍歷 `lab/*.md`、`docs/runbooks/*.md` 無記錄 |

**間接證據（支持「Lab 節點開機可自啟」）**：`lab/RECOVERY.md`（AB 包）記載四台 EC2 曾全部 stopped → `start-instances`；啟動後未見任何人工 `systemctl start` 的記錄，API 即恢復可达——首次 kubectl 收到的是 **x509 憑證錯誤**（TLS handshake 由「運行中的 API server」回應），其後 4/4 Ready、85 pods、寫入探測通過。若 rke2-server 未開機自啟，重啟後 API 不可能自動出現在。
**但嚴格來說**：「重開機後服務有起來」已間接驗證；「`is-enabled` 回 `enabled`」（即 enable 符號链接存在、`WantedBy=multi-user.target` 生效）**未經直接確認** → 列入 §3.4 待辦。這正是健康腳本把 `is-enabled` 列為 CRIT 項的原因。

### 3.3 服務級重啟實測數據（既有證據，WORKPKG-AY §3.5）

- `systemctl restart rke2-server` 兩輪：**~24 秒、~26 秒**回到 active（未觸發 60 秒補救 start）。
- 重啟期間 `/readyz` 60 樣本全 OK、3 個租戶 NodePort 零失敗。
- **方法限制（AY 包已記錄）**：rke2-server 重啟不終止 static pod 容器（containerd-shim 存活）→ 该測試驗證的是「服務級重啟＋租戶連續性」，**不構成真正的控制面中斷**；`Restart=always` 對「程序崩潰」的自愈路徑與之相近（都是 systemd 重新拉起），但崩潰場景未被實測過。

### 3.4 待實測指令清單（憑證／Lab 恢復後經 SSM 執行，全部唯讀）

```bash
# 經 SSM RunShellScript 下發到 i-089739bd5c907ece9：
systemctl cat rke2-server                                  # 確認實际 unit＋任何 drop-in 覆蓋
systemctl is-enabled rke2-server                           # 期望：enabled
systemctl is-active rke2-server                            # 期望：active
systemctl show rke2-server -p Restart -p RestartSec -p NRestarts
systemctl list-unit-files 'rke2*'                          # 確認無殘留/異常 unit
ls -la /etc/systemd/system/rke2-server.service.d/ 2>/dev/null   # drop-in 目錄（應不存在或為空）
journalctl -u rke2-server --since '-24h' -p err --no-pager | tail -50
df -h / /var/lib/rancher                                   # DiskPressure 復發監控
```

判讀：`is-enabled` 非 `enabled` → 立即 `systemctl enable rke2-server`（補丁動作，一行）；`Restart` 非 `always` → 查 drop-in 並移除覆蓋。

## 4. 健康檢查腳本設計：`/usr/local/bin/rke2-health.sh`

### 4.1 設計原則

1. **預設唯讀**：不改任何狀態；cron/systemd timer 預設跑唯讀模式。
2. **有限自愈**：`--repair` 旗標才嘗試 `systemctl start`（**僅 start，永不 restart/stop/kill**——避免在 etcd leader election 期間造成破壞）；每 30 分鐘最多 3 次，超限只標 CRIT 等人工介入（防重啟迴圈）。
3. **可觀測**：exit code（0=healthy/1=warn/2=crit）＋ append 日誌＋可選 JSON 輸出；timer/cron/監控系統可據 exit code 告警。
4. **覆蓋本次 Lab 事故根因**：DiskPressure（87%→節點失聯）列為一級檢查項（`/` 與 `/var/lib/rancher` 雙掛載點，80/90% 兩級門檻）。
5. **本機回環檢查**：9345/ping、6443/healthz 走 127.0.0.1，不依賴公網 EIP、SG 或 AWS 憑證——節點失聯公網時檢查仍可在節點上運行。
6. **無密鑰**：不使用 kubeconfig/token；healthz 接受 401（未授權但存活）為正常。

### 4.2 腳本全文（已驗證）

驗證狀態（本包執行）：`bash -n` 語法通過；在本機（無 rke2 環境）功能測試——正確回報 service inactive/enabled=not-found/Restart=no 為 CRIT、crictl 缺失為 WARN、JSON 輸出合法、exit=2；`--repair` 分支實跑（記錄 attempt #1、start 失敗標 CRIT、狀態檔寫入正常）。**未部署到任何 Lab 節點**（任務範圍：只寫設計）。

```bash
#!/usr/bin/env bash
# =============================================================================
# rke2-health.sh — RKE2 控制節點健康檢查（工作包 DD 設計稿 v1.0）
#
# 目的：在控制節點本機週期性檢查 rke2-server 服務層與 API 層健康，
#       異常時發出可觀測訊號（exit code＋日誌），--repair 模式下做「有限、
#       防失控」的自愈（僅 systemctl start，不做任何破壞性動作）。
#
# 用法：
#   rke2-health.sh            # 唯讀檢查（cron/timer 預設）
#   rke2-health.sh --repair   # 檢查＋有限自愈（需人工評估後才啟用）
#   rke2-health.sh --json     # 機器可讀輸出
#
# Exit code：0=healthy、1=warn、2=crit（給 timer/cron/監控系統判讀）
# 部署位置：/usr/local/bin/rke2-health.sh（chmod 755, root）
# 日誌：/var/log/rke2-health.log（append；輪替交給 logrotate）
# =============================================================================
set -u

REPAIR=0
JSON=0
for arg in "$@"; do
  case "$arg" in
    --repair) REPAIR=1 ;;
    --json)   JSON=1 ;;
    *) echo "unknown arg: $arg" >&2; exit 64 ;;
  esac
done

SERVICE="rke2-server"          # worker 節點請改為 rke2-agent
LOG="${RKE2_HEALTH_LOG:-/var/log/rke2-health.log}"
STATE="${RKE2_HEALTH_STATE:-/var/run/rke2-health.repair}"   # 自愈狀態檔（重開機即失效，符合防失控設計）
CRIT_DISK=90
WARN_DISK=80
CRIT_MEM_AVAIL_MB=300
WARN_MEM_AVAIL_MB=600
CRIT_RESTARTS=10                    # systemd NRestarts 累計超過此值視為 crash-loop
MAX_REPAIR_PER_30MIN=3              # 每 30 分鐘最多自愈 3 次，避免重啟迴圈

# crictl：RKE2 自帶二進位不在預設 PATH（RECOVERY.md 實測教訓）
CRICTL="/var/lib/rancher/rke2/bin/crictl"
CRI_SOCKET="--containerd-endpoint=unix:///run/k3s/containerd/containerd.sock"

WARN=0
CRIT=0
declare -a RESULTS=()

log() {  # log <level> <message>
  local level="$1"; shift
  local line
  line="$(date -u '+%Y-%m-%dT%H:%M:%SZ') [${level}] $*"
  (echo "$line" >> "$LOG") 2>/dev/null || true
  RESULTS+=("$line")
  [ "$JSON" -eq 0 ] && echo "$line"
}

pass() { log "OK"   "$1"; }
warn() { log "WARN" "$1"; WARN=$((WARN+1)); }
crit() { log "CRIT" "$1"; CRIT=$((CRIT+1)); }

# --- 1. systemd 服務層 -------------------------------------------------------
active="$(systemctl is-active "$SERVICE" 2>/dev/null || true)"
enabled="$(systemctl is-enabled "$SERVICE" 2>/dev/null || true)"
restart_policy="$(systemctl show "$SERVICE" -p Restart --value 2>/dev/null || echo unknown)"
restart_sec="$(systemctl show "$SERVICE" -p RestartSec --value 2>/dev/null || echo unknown)"
nrestarts="$(systemctl show "$SERVICE" -p NRestarts --value 2>/dev/null || echo 0)"

if [ "$active" = "active" ]; then
  pass "service $SERVICE is active"
else
  crit "service $SERVICE is NOT active (state=$active)"
fi

if [ "$enabled" = "enabled" ]; then
  pass "service $SERVICE enabled at boot"
else
  # 未 enable：重開機後不會自啟 → 開機自愈失效，屬重大風險
  crit "service $SERVICE NOT enabled at boot (state=$enabled)"
fi

if [ "$restart_policy" = "always" ]; then
  pass "Restart=$restart_policy (RestartSec=$restart_sec, NRestarts=$nrestarts)"
else
  warn "Restart=$restart_policy (expected 'always'; RestartSec=$restart_sec)"
fi

if [ "${nrestarts:-0}" -ge "$CRIT_RESTARTS" ] 2>/dev/null; then
  warn "NRestarts=$nrestarts >= $CRIT_RESTARTS — 可能 crash-loop，檢查 journalctl -u $SERVICE"
fi

# --- 2. API／supervisor 層（本機回環，不依賴公網與憑証） ---------------------
ping="$(curl -sk --max-time 5 https://127.0.0.1:9345/ping 2>/dev/null || true)"
if [ "$ping" = "ok" ]; then
  pass "supervisor 9345/ping = ok"
else
  crit "supervisor 9345/ping failed (got '${ping:-<empty>}')"
fi

healthz_code="$(curl -sk --max-time 5 -o /dev/null -w '%{http_code}' https://127.0.0.1:6443/healthz 2>/dev/null)"
healthz_code="${healthz_code:-000}"
if [ "$healthz_code" = "401" ] || [ "$healthz_code" = "200" ]; then
  pass "kube-apiserver 6443/healthz responded (HTTP $healthz_code)"
else
  crit "kube-apiserver 6443/healthz unreachable (HTTP $healthz_code)"
fi

# --- 3. 控制面容器（static pods）---------------------------------------------
if [ -x "$CRICTL" ]; then
  for comp in kube-apiserver etcd scheduler controller-manager; do
    n="$("$CRICTL" $CRI_SOCKET ps 2>/dev/null | grep -c "$comp" || true)"
    if [ "${n:-0}" -ge 1 ]; then
      pass "container $comp running (count=$n)"
    else
      crit "container $comp NOT running"
    fi
  done
else
  warn "crictl not found at $CRICTL — 跳過容器檢查"
fi

# --- 4. 資源層（DiskPressure 是本次 Lab 事故的根因，必須覆蓋） ---------------
for mnt in / /var/lib/rancher; do
  if ! df --output=pcent "$mnt" >/dev/null 2>&1; then
    warn "disk check failed for $mnt（掛載點不存在或 df 錯誤）"
    continue
  fi
  use="$(df --output=pcent "$mnt" 2>/dev/null | tail -1 | tr -dc '0-9')"
  use="${use:-0}"
  if [ "$use" -ge "$CRIT_DISK" ]; then
    crit "disk $mnt at ${use}% (>= ${CRIT_DISK}%)"
  elif [ "$use" -ge "$WARN_DISK" ]; then
    warn "disk $mnt at ${use}% (>= ${WARN_DISK}%)"
  else
    pass "disk $mnt at ${use}%"
  fi
done

mem_avail="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)"
if [ "${mem_avail:-0}" -lt "$CRIT_MEM_AVAIL_MB" ]; then
  crit "MemAvailable ${mem_avail}MB (< ${CRIT_MEM_AVAIL_MB}MB)"
elif [ "${mem_avail:-0}" -lt "$WARN_MEM_AVAIL_MB" ]; then
  warn "MemAvailable ${mem_avail}MB (< ${WARN_MEM_AVAIL_MB}MB)"
else
  pass "MemAvailable ${mem_avail}MB"
fi

# --- 5. 有限自愈（僅 --repair；僅 start，不 restart/stop/kill） --------------
if [ "$REPAIR" -eq 1 ] && [ "$active" != "active" ]; then
  now="$(date +%s)"
  # 讀最近 30 分鐘自愈次數（state 檔格式：<epoch>\n 逐行）
  recent=0
  if [ -f "$STATE" ]; then
    recent="$(awk -v cutoff=$((now-1800)) '$1>=cutoff' "$STATE" 2>/dev/null | wc -l)"
    # 清掉過期記錄
    awk -v cutoff=$((now-1800)) '$1>=cutoff' "$STATE" > "${STATE}.tmp" 2>/dev/null && mv "${STATE}.tmp" "$STATE"
  fi
  if [ "${recent:-0}" -ge "$MAX_REPAIR_PER_30MIN" ]; then
    crit "repair suppressed: ${recent} attempts in last 30min (>= ${MAX_REPAIR_PER_30MIN}) — 需人工介入"
  else
    log "REPAIR" "attempting systemctl start $SERVICE (attempt #$((recent+1)) in 30min)"
    if systemctl start "$SERVICE" 2>/dev/null; then
      echo "$now" >> "$STATE"
      log "REPAIR" "systemctl start issued; 下一輪檢查驗證是否 active"
    else
      crit "systemctl start $SERVICE failed"
    fi
  fi
fi

# --- 6. 彙總 -----------------------------------------------------------------
if [ "$JSON" -eq 1 ]; then
  items=""
  for r in "${RESULTS[@]}"; do
    esc=${r//\"/\\\"}
    items+="${items:+,}\"${esc}\""
  done
  printf '{"ts":"%s","warn":%d,"crit":%d,"results":[%s]}\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$WARN" "$CRIT" "$items"
fi

if [ "$CRIT" -gt 0 ]; then exit 2; fi
if [ "$WARN" -gt 0 ]; then exit 1; fi
exit 0
```

Worker 適配：`SERVICE=rke2-agent`；取消 6443/healthz 檢查（worker 無 apiserver）；容器檢查改列 kube-proxy/coredns 等 agent 端元件。正式環境四種節點都部署，各自對應 SERVICE 名稱。

### 4.3 部署方式（設計，未執行）

**經 SSM 下發**（憑證恢復後；不經公網、不需 SSH）：

```bash
aws ssm send-command --region us-west-2 \
  --instance-ids i-089739bd5c907ece9 \
  --document-name AWS-RunShellScript \
  --parameters 'commands=["cat > /usr/local/bin/rke2-health.sh <<'"'"'EOF'"'"'\n<腳本全文>\nEOF\755"]'  # 實際下發時 chmod 755  separately
```

（實務上以 `aws ssm send-command` 传 heredoc，或先 `aws s3 cp` 腳本到 bucket 再節點上下載；本設計稿不內含任何憑證。）

**systemd timer（每 5 分鐘，優於 cron：開機即排程、失敗可查 `systemctl status`、與 rke2 同層可觀測）**：

```ini
# /etc/systemd/system/rke2-health.service
[Unit]
Description=RKE2 health check (work package DD)

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rke2-health.sh

# /etc/systemd/system/rke2-health.timer
[Unit]
Description=Run rke2-health.sh every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

啟用：`systemctl daemon-reload && systemctl enable --now rke2-health.timer`。

**告警接續（Lab 現況的缺口）**：Lab 無 CloudWatch/監控棧，exit code 只能落在 `/var/log/rke2-health.log` 與 `systemctl --failed`。過渡方案：每日經 SSM 拉一次 `rke2-health.sh --json` 彙總（或人的巡檢）；正式環境：CloudWatch agent metric filter（`crit>0` → alarm → SNS）或既有監控棧（MONITORING.md 路線）。**--repair 模式預設不啟用**，等唯讀模式觀察 ≥1 週、確認無誤報後再評估開啟。

### 4.4 驗證計畫

| 階段 | 內容 | 狀態 |
|---|---|---|
| P0 靜態驗證 | `bash -n` 語法；本機功能測試（無 rke2 環境下應全 CRIT/WARN、exit=2、JSON 合法）；`--repair` 分支dry-run（attempt 計數、狀態檔、start 失敗路徑） | ✅ 本包已完成（§4.2） |
| P1 shellcheck | `shellcheck -S warning`（本機無 shellcheck，未跑）【待補】 | ⬜ |
| P2 部署觀測 | 憑證恢復後 SSM 下發到 control（唯讀模式）；timer 啟用；觀察 24h 日誌：期望全 OK、exit=0；再部署到 3 台 worker（agent 變體） | ⬜ 依賴 Lab 恢復 |
| P3 故障注入（**需營運者＋使用者同意，屬破壞性前緣**） | ① `systemctl stop rke2-server` → 下一輪 timer（≤5min）應標 CRIT；--repair 模式下應自動 start 恢復；② 填充測試檔把 `/` 推到 85% → 應標 WARN；③ 確認 NRestarts 計數與 crash-loop 告警路徑。**不採納**：kill 容器、停 EC2（任務限制） | ⬜ 待批准 |
| P4 指標驗收 | 偵測延遲 ≤ timer 週期（5min）＋執行時間（實測 <2s）；對照 A1 指標「30 分鐘內自動恢復」：服務崩潰場景 RTO 理論值 = RestartSec 5s＋拉起 ~25s（AY 實測 24–26s） | ⬜ |

## 5. ASG 方案差距評估（0.22/0.23 完整 DoD vs 現況）

### 5.1 故障場景覆蓋矩阵

| 故障場景 | systemd 層（Restart=always＋enabled） | Lab 現況（無 ASG） | ASG 方案（0.22 未 apply） |
|---|---|---|---|
| rke2-server 程序崩潰 | ✅ 5s 後自動拉起（RestartSec=5s＋unit Restart=always） | ✅ 同左（unit 為官方預設） | ✅ 同左（節點內機制不變） |
| 重開機後服務自啟 | ✅ 若 enabled（Lab 待直接確認 §3.4） | 【不確定】is-enabled | ✅ userdata 明確 enable（TF 模板） |
| OS 層故障／核心崩潰 | ❌ 依賴開機後 enable | 🟡 手動 EC2 start（RTO=人工響應） | ✅ ASG 健康檢查→補新實例 |
| 執行個體損毀／AZ 故障 | ❌ 完全無自愈 | 🔴 手動重建（無 userdata、無資料卷、worker 寫死私有 IP） | ✅ ASG 補機＋掛回 etcd 資料卷＋--cluster-reset＋NLB 固定位址 |
| 根碟損毀／資料遺失 | ❌ | 🔴 無獨立 etcd 卷、無 S3 快照（0.24 BLOCKED） | 🟡 需 0.24 etcd-s3 配套 |
| 控制節點換 IP 後 worker 重連 | —（私有 IP 隨實例變化） | 🟡 worker 寫死 `https://172.31.8.178:9345`；stop/start 私有 IP 不變→可恢復；**ASG 補新實例則私有 IP 變→worker 斷線，無 NLB 無法自愈** | ✅ 内部 NLB（0.21）固定位址 |
| 磁碟滿（本次 Lab 事故根因） | ❌ 非 systemd 职责 | 🟡 健康腳本可預警（本設計 §4） | 🟡 同左＋0.26 eviction 缓冲 |

### 5.2 差距結論

1. **systemd 層只覆蓋「程序級」故障**：rke2-server 崩潰→5–30 秒自愈（RestartSec=5s＋實測拉起 24–26s），這一層 Lab 已具備（官方 unit 預設），是 0.23 中「無需 ASG 也可做」的部分。
2. **實例級故障在 Lab 無自動復原**：無 ASG→無補替；無 NLB→補替後 worker 也回不來（私有 IP 寫死）；無獨立 etcd 卷→重建即遺失所有物件。Lab 的實例級 RTO＝人工響應時間，**無上限**（本次事故：07:00 失聯，至勘查時仍未恢復，且無任何 AWS 權限可介入）。
3. **A1 成功指標**（`docs/success-metrics-status.md`：「控制節點故障時租戶服務持續可用；30 分鐘內自動恢復」）：租戶持續可用＝**已有間接實測**（AY 3.5：服務重啟期間租戶端口零失敗；project-brief 亦載明 worker 容器不依賴控制面）；「30 分鐘內自動恢復」＝**未達**（實例級無自動路徑）。
4. **補强路徑（按性價比排序）**：
   - ① 零成本：健康腳本＋timer 部署（本設計）＋確認 `is-enabled`＋補 `systemctl enable`（若缺）→ 覆蓋程序級＋開機級。
   - ② 低成本：0.26 eviction/資源保護落地（根碟是本次事故根因）＋0.24 etcd-s3 快照（資料級保底）。
   - ③ 完整方案：apply `hwyuan-infra/terraform/lab-cluster/`（0.20 LT＋etcd 卷、0.21 NLB、0.22 ASG 1/1/1、0.23 attachment＋ELB health check）→ 才可能验證 0.23 完整 DoD；**依賴憑證恢復与 Lab 配額/權限**【不確定：voclabs 是否允许 ASG/NLB/EBS attach，此前 ELBv2 建立權限未實測，見 WORKPKG-C §1】。

## 6. 0.23 DoD 逐項判定（tasks.md：「終止控制節點 → ASG 補新實例 → 掛回同一資料卷 → `--cluster-reset` 後叢集恢復，所有 Kubernetes 物件仍在；工作節點自動重新連上；記錄實際 RTO；停機期間已部署的測試網站仍可存取」）

| DoD 項 | 判定 | 依據 |
|---|---|---|
| 終止控制節點 | 🔴 未做（限制：不得停 EC2；且現況執行個體疑似已全停，無法操作也無法確認） | §2 |
| ASG 補新實例 | 🔴 BLOCKED：Lab 無 ASG（0.22 未 apply）；程式碼已備（WORKPKG-C §4） | §5.1 |
| 掛回同一資料卷 | 🔴 Lab 不適用（無獨立 etcd 卷）；正式環境程式碼已備（0.20 userdata tag 掛載） | §5.1 |
| `--cluster-reset` 後叢集恢復、物件仍在 | 🔴 未驗證【待實測】；流程設計已寫定（architecture.md 圖 8、runbooks/control-node-replacement.md） | WORKPKG-C §6 |
| 工作節點自動重新連上 | 🟡 **部分**：重開機場景已間接验證（RECOVERY.md：stop→start 後 4/4 Ready，worker 寫死私有 IP 不變）；「ASG 補新實例（IP 變）＋NLB 重連」場景 Lab 不可測（無 NLB） | §3.2、§5.1 |
| 記錄實際 RTO | 🟡 **部分**：服務級 RTO 24–26s 已記錄（WORKPKG-AY，注意方法限制：非真控制面中斷）；實例級 RTO 未測 | §3.3 |
| 停機期間測試網站仍可存取 | 🟡 **部分／間接證據**：AY 3.5 服務重啟期間 3 租戶端口零失敗（60 樣本）；真停機場景未測（project-brief 論述 worker 容器不依賴控制面，屬設計推論） | §3.3 |

**總判定：0.23 維持「演練層 BLOCKED」（依賴 0.22 apply＋Lab 恢復），但文件／設計層可標完成**：systemd 層查證（§3）、健康腳本設計＋本地驗證（§4）、ASG 差距評估（§5）、待實測清單（§3.4）均為本包交付。STATUS-MATRIX 0.23 建議從「未開始」更新為「部分（systemd 層查證＋健康腳本設計完成；ASG 演練 BLOCKED）」。

## 7. 未解決事項

1. **Lab 整體失聯＋憑證撤銷**（voc-cancel-cred explicit deny）：§3.4 全部待實測項、P2/P3 驗證、0.23 演練、0.24 etcd-s3 均依賴恢復；執行個體 State【不確定】。
2. Lab 節點 `systemctl is-enabled rke2-server` 直接確認（間接證據已支持開機自啟，見 §3.2）。
3. Lab 節點實際 unit 是否有 drop-in 覆蓋（`systemctl cat` 確認）。
4. shellcheck 未跑（本機無此工具）。
5. `--repair` 模式是否啟用：建議唯讀觀察 ≥1 週後評估（P3 故障注入需 double 確認）。
6. worker 版腳本（rke2-agent 變體）未寫——本包范圍僅控制節點；部署時按 §4.2 末尾適配說明改三處即可。
7. 告警接續在 Lab 無監控棧：過渡方案見 §4.3【不確定：是否有計劃接入 MONITORING.md 路線】。
