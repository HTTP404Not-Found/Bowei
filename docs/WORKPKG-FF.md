# WORKPKG-FF — 0.23 恢復後 SSM 実測：systemctl is-enabled／Restart 設定確認（DD 設計假設驗證）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC 07:43–07:48 執行）
> 基於：`docs/WORKPKG-DD.md`（0.23 design、§3 三路查證、待測清單引用）、`lab/CONTROL-RECOVERY.md` §3.1–§3.4（官方 unit 比對＋待實測指令清單）
> 控制節點：`i-089739bd5c907ece9`（hwyuan-control，us-west-2c，**新公網 IP 16.147.49.51**，私有 IP 172.31.8.178 不變）
> 交付：本檔（新檔）——含 SSM 実測輸出全文
> 限制遵守：**只寫本檔；未刪除或搬移任何檔案；只下发唯讀指令（无任何 start/stop/restart/enable/disable 動作）；同一步驟失敗 3 次即停手（本次零失敗）**。本檔不含任何金鑰或 token。

## 1. 結論（三段）

**結論**：Lab 恢復後，DD 包留下的待測指令清單（CONTROL-RECOVERY.md §3.4）核心兩項經 SSM 実測**全部通過**，DD 的設計假設由「間接證據＋官方 unit 推定」升級為**节点直接確認**：① `systemctl is-enabled rke2-server` → **`enabled`**（開機自啟符號链接存在，DD §3.2 的不確定項解除）；② `systemctl cat rke2-server | grep -E 'Restart|WantedBy'` → **`Restart=always`＋`RestartSec=5s`＋`WantedBy=multi-user.target`**，與官方 `v1.37.3+rke2r1` unit 完全一致，且 `/etc/systemd/system/rke2-server.service.d/` **不存在**（無 drop-in 覆蓋，DD §3.1 的不確定項解除）。控制面現況：執行個體 running、rke2-server active、NRestarts=0（無 crash-loop）。0.23 的 systemd 層查證至此**由部分完成轉為直接確認完成**；剩餘 BLOCKED 項目僅為需破壞性操作的演練層（P3 故障注入、ASG/cluster-reset，維持原判定）。

**證據**：① AWS 憑證已恢復（`aws sts get-caller-identity` OK，voclabs role，帳號 175827184138，DD 勘查時的 `voc-cancel-cred` explicit deny 已解除）；② SSM `describe-instance-information`：control **Online**（Agent 3.3.4793.0，Ubuntu 24.04）；③ 兩條 SSM RunShellScript（command id `e3a99a84-b67a-4c62-b3d0-79aabdf3cecf`、`e6560a5e-072b-42f2-96ef-c6a8485c9d8b`）均 **Success**，完整輸出見 §3；④ `ec2 describe-instances`：State=running、PublicIp=16.147.49.51、LaunchTime=2026-12-16T07:18:19Z、OS 開機 07:18:25 UTC——即 DD 勘查（07:05–07:15）之後約 3 分鐘節點已重新拉起，**本次 is-enabled=enabled＋active 是「恢復後開機自啟」的直接佐證**（若未 enable，重開機後不可能 active）。

**未解決**：本次僅完成唯讀査證；DD 待測清單中的 `journalctl -p err`（近 24h 錯誤日誌）與 `df -h /`（DiskPressure 復發監控）未在本包范围（任務指定两條指令＋还原設定確認）；健康腳本部署（P2）、故障注入（P3，需 double 確認）、0.23 演練（ASG／cluster-reset）、0.24 etcd-s3 仍依原判定 BLOCKED／待批准。另注意：`rke2-agent.service` 在 control 節點為 `disabled`——**屬預期正常**（純 server 節點不跑 agent 服务；worker 節點才應為 enabled，未査 worker，列入未解決事項）。

## 2. 執行時序（全部実測）

| UTC | 動作 | 結果 |
|---|---|---|
| 07:43 | `date -u`；`aws sts get-caller-identity --profile hwyuan` | 2026-12-16 07:43 UTC；OK（voclabs role）→ 憑證已恢復 |
| 07:43 | `aws ssm describe-instance-information`（filter：control） | **Online**；Agent 3.3.4793.0；LastPing 正常 |
| 07:44 | SSM send-command `e3a99a84…`：is-enabled／cat+grep／is-active／show／list-unit-files／drop-in 目录 | 6 秒後 **Success**，輸出見 §3.1 |
| 07:45 | SSM send-command `e6560a5e…`：RestartUSec／FragmentPath／uptime／rke2 --version | **Success**，輸出見 §3.2 |
| 07:45 | `aws ec2 describe-instances`（control） | running；公網 16.147.49.51；私有 172.31.8.178；LaunchTime 07:18:19Z |

## 3. SSM 実測輸出（原文）

### 3.1 主査驗指令（command id `e3a99a84-b67a-4c62-b3d0-79aabdf3cecf`，Status=Success）

下発指令（唯讀）：

```bash
echo ===is-enabled===; systemctl is-enabled rke2-server
echo ===systemctl-cat-grep===; systemctl cat rke2-server | grep -E "Restart|WantedBy"
echo ===is-active===; systemctl is-active rke2-server
echo ===show===; systemctl show rke2-server -p Restart -p RestartSec -p NRestarts
echo ===unit-files===; systemctl list-unit-files "rke2*"
echo ===dropin===; ls -la /etc/systemd/system/rke2-server.service.d/ 2>/dev/null || echo no-dropin-dir
```

実測輸出：

```console
===is-enabled===
enabled
===systemctl-cat-grep===
WantedBy=multi-user.target
Restart=always
RestartSec=5s
===is-active===
active
===show===
Restart=always
NRestarts=0
===unit-files===
UNIT FILE           STATE    PRESET
rke2-agent.service  disabled enabled
rke2-server.service enabled  enabled

2 unit files listed.
===dropin===
no-dropin-dir
```

### 3.2 補充細節（command id `e6560a5e-072b-42f2-96ef-c6a8485c9d8b`，Status=Success）

```console
===RestartUSec===
RestartUSec=5s
===unitpath===
FragmentPath=/usr/local/lib/systemd/system/rke2-server.service
===uptime===
2026-12-16 07:18:25
===rke2-version===
rke2 version v1.37.3+rke2r1 (ae30c8d880495cf26dc844a9091dac7bed1bbf45)
```

### 3.3 EC2 状態（`ec2 describe-instances`）

```console
State=running  PublicIp=16.147.49.51  PrivateIp=172.31.8.178  LaunchTime=2026-12-16T07:18:19Z
```

## 4. 判定：DD 設計假設逐項對照

| DD 假設／不確定項（WORKPKG-DD §3、CONTROL-RECOVERY §3.1–3.2、§3.4） | 本次実測 | 判定 |
|---|---|---|
| Lab 節點 `is-enabled rke2-server` 期望 `enabled`（原【不確定】，僅間接證據） | `enabled` | ✅ **直接確認**；CONTROL-RECOVERY §7 未解決項 2 解除 |
| 實際 unit 與官方 `v1.37.3+rke2r1` 一致：`Restart=always`＋`RestartSec=5s`＋`WantedBy=multi-user.target`（原【不確定：drop-in 未排除】） | cat+grep 三行完全一致；RestartUSec=5s；drop-in 目录不存在；FragmentPath 為官方搬移路徑 `/usr/local/lib/systemd/system/` | ✅ **直接確認**；CONTROL-RECOVERY §7 未解決項 3 解除 |
| 服務現況 active、無 crash-loop | `is-active`→active；`NRestarts=0` | ✅ |
| 恢复後開機自啟有效 | 執行個體 07:18 Launch→07:18:25 OS 開機→07:44 査到 active＋enabled，其間无人工 start 記録 | ✅ 佐證成立（enabled 為符號链接層直接確認，非推定） |
| 節點版本與官方 unit 比對基準一致 | `rke2 version v1.37.3+rke2r1` | ✅ |

**DD 的「無 ASG 下最大自愈層」設計假設（程序崩潰 5s 後自動拉起＋開機自啟）至此全部經节点実測確認，不再含任何【不確定】標記（本两项）。** 无需任何補丁動作（DD §3.4 預備的「若未 enable→一行 `systemctl enable`」不需要執行）。

## 5. 未解決事項與移交

1. **DD 待測清單剩余項**（CONTROL-RECOVERY.md §3.4，本包未跑）：`journalctl -u rke2-server --since '-24h' -p err`、`df -h / /var/lib/rancher`——建議下一包或健康腳本部署後一併覆盖（腳本本身已含 disk 検査）。
2. **健康腳本部署（P2）**：`rke2-health.sh` 唯讀模式 SSM 下發＋`rke2-health.timer` 啟用——設計已備（CONTROL-RECOVERY §4），现在 SSM 通道已恢复，**可执行**；属下一工作包范围。
3. **worker 節點**：`rke2-agent.service` 應在 3 台 worker 為 enabled（control 上 disabled 属正常）；本包未査 worker（任務范围僅 control）。
4. **演練層維持原判定**：P3 故障注入需 double 確認；0.23 ASG／`--cluster-reset` 演練依赖 0.22 TF apply；0.24 etcd-s3 BLOCKED——均非本包可解。
5. 既有待辦沿用 WORKPKG-C §12：控制節點恢复後清理 `demo/whoami-hpa-test`＋`demo/whoami-loadgen`（本包未执行，节点已恢复可操作）。
