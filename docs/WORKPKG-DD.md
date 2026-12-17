# WORKPKG-DD — 0.23 控制節點自動復原：systemd 層查證＋健康檢查腳本設計＋ASG 差距評估

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（勘查執行時段 07:05–07:15 UTC）
> 基於：`plan/docs/tasks.md` 0D 段 0.23 DoD、`docs/WORKPKG-C.md`（0.23 BLOCKED 記錄與 §6 演練計劃）、`docs/WORKPKG-AY.md` §3.5（服務重啟實測）、`lab/RECOVERY.md`（AB 包 stop→start 恢復記錄）、`hwyuan-infra/terraform/lab-cluster/`（0.20–0.23 正式化程式碼，未 apply）
> 交付：`lab/CONTROL-RECOVERY.md`（勘查＋腳本全文＋驗證計畫＋差距評估，415 行）、本檔（報告與判定）
> 限制遵守：**未刪除或搬移任何檔案；未停止任何 EC2 執行個體；只做唯讀探查；未觸碰其他子代理資源（OpenCost／etcd 快照／SUC）；未做 teardown；同一步驟失敗 3 次即停手**。本檔與交付檔均不含任何金鑰或 token。

## 1. 結論（三段）

**結論**：0.23 的「無 ASG 下最大自愈層」查證完成——RKE2 官方 unit（與 Lab 同版本 `v1.37.3+rke2r1`）預設 `Restart=always`＋`RestartSec=5s`＋`WantedBy=multi-user.target`，程序崩潰可 5–30 秒自愈（AY 包實測拉起 24–26 秒）；開機自啟有間接證據支持（AB 包全機重啟後 API 自動恢復），但 `systemctl is-enabled` 的**直接確認因 Lab 整體失聯＋憑證撤銷而無法執行**，已留下恢復後 30 秒可跑完的待測清單。健康檢查腳本 `/usr/local/bin/rke2-health.sh` 設計完成並通過本地驗證（語法＋功能＋自愈分支），未部署（任務範圍）。

**證據**：① SSM 四 profile 全數失效（explicit deny `voc-cancel-cred`／ExpiredToken／InvalidClientTokenId，≥3 次嘗試後停手）；② 四台節點公網全不可達（ping 100% loss、6443/30080/30081 超時、SSH 22 timeout），本機出口 IP 140.245.120.154 與 SG 白名單一致→非來源問題，研判 Lab 工作階段結束【推定】；③ 官方 unit 檔自 rancher/rke2 `v1.37.3+rke2r1` tag 取得，關鍵行逐項核對；④ 官方 install 腳本（765 行）確認**不會**自動 enable；⑤ TF 模板 L45 有明確 enable（未 apply）。詳見 CONTROL-RECOVERY.md §2–§3。

**未解決**：Lab 恢復前，`is-enabled`／drop-in 確認、腳本部署與故障注入驗證（P2/P3）、0.23 ASG 演練、0.24 etcd-s3 全部 BLOCKED；0.23 DoD 七項中五項「部分／BLOCKED」（§5），**演練層維持 BLOCKED，文件／設計層可標完成**。

## 2. 執行時序與證據（全部實測）

| UTC | 動作 | 結果 |
|---|---|---|
| 07:05 | `aws sts get-caller-identity`（profile hwyuan） | OK：voclabs role，帳號 175827184138 |
| 07:05 | `aws ssm describe-instance-information`（control） | **AccessDenied — explicit deny `voc-cancel-cred`** |
| 07:05–07:06 | profile lab／academy／default 逐一測試 | ExpiredToken／explicit deny／InvalidClientTokenId → SSM 不可用，依規則停手 |
| 07:06 | `ssh ubuntu@44.251.163.29`、`ssh labsuser@...`（labsuser.pem） | port 22 Connection timed out ×2 |
| 07:07 | `date -u`；`curl api.ipify.org` | 2026-12-16 07:07 UTC；出口 IP 140.245.120.154（與 RECOVERY.md §3 SG 規則一致） |
| 07:08 | ping control EIP；curl 6443/healthz、30080、worker 30081/30080 | 100% packet loss；全部超時 |
| 07:09 | `kubectl get --raw /readyz`、`kubectl get nodes` | 超時 |
| 07:10 | 下載 `get.rke2.io` install 腳本（765 行）並全掃描 | 只有 `daemon-reload`＋unit 搬移（L399–401），**無 `systemctl enable`** |
| 07:11 | GitHub API 取 rancher/rke2 `v1.37.3+rke2r1` tag 的 `bundle/lib/systemd/system/rke2-server.service` | `Restart=always`、`RestartSec=5s`、`Type=notify`、`WantedBy=multi-user.target`、`ExecStart=/usr/local/bin/rke2 server` |
| 07:12–07:15 | 撰寫 `rke2-health.sh`；`bash -n`；本機功能測試（含 `--repair` 分支、JSON 輸出） | 語法通過；無 rke2 環境下正確回報 CRIT/WARN、exit=2、JSON 合法；repair attempt 計數與狀態檔正常 |

## 3. systemd 層發現（0.23 步驟 1 的替代查證）

任務步驟 1 原訂「SSM 在 control 跑 `systemctl cat/is-enabled`」——**本次無法執行**（§2 證據①②）。改以三路證據查證：

1. **unit 內容**：官方 release（同版本 tag）預設 `Restart=always`＋`RestartSec=5s`；Lab 以官方腳本安裝（DEPLOY_STATE.md、TF 模板 L44 均為 `curl -sfL https://get.rke2.io | sh -s - server`）→ 實際 unit 應與官方一致，**drop-in 覆蓋未排除**【不確定，待 `systemctl cat`】。
2. **開機自啟**：官方 install 腳本不自動 enable；Lab 實際安裝指令未存檔；TF 正式模板有明確 `systemctl enable rke2-server.service`（L45，未 apply）。**間接證據**：AB 包四台 EC2 全部 stop→start 後，未見人工 start 記錄，API 即恢復可达（首次 kubectl 收到的是運行中 API server 的 x509 回應），其後 4/4 Ready → 支持「開機可自啟」；但 `is-enabled` 符號链接層級**未經直接確認** → 列入 CONTROL-RECOVERY.md §3.4 待測清單（恢復後經 SSM 一分钟可完成）。
3. **服務級重啟實測**（既有，AY §3.5）：`systemctl restart rke2-server` → 24–26 秒回 active；期間 `/readyz` 60 樣本全 OK、3 租戶端口零失敗。**方法限制**：static pod 容器不被終止→非真控制面中斷；但 `Restart=always` 的自愈路徑（systemd 重新拉起）與之同构，崩潰場景本身未實測過。

## 4. 健康檢查腳本設計摘要（全文見 CONTROL-RECOVERY.md §4.2）

- **定位**：控制節點本機週期性健康檢查；預設唯讀，`--repair` 才做有限自愈（僅 `systemctl start`，每 30 分鐘上限 3 次，防重啟迴圈；永不 restart/stop/kill）。
- **檢查層**：① systemd（is-active／is-enabled／Restart policy／NRestarts crash-loop）② API 本機回環（9345/ping、6443/healthz 接受 401）③ static pod 容器（crictl 用 RKE2 自帶二進位＋正確 socket——AB 包實測教訓）④ 資源（`/`＋`/var/lib/rancher` 雙掛載點 80/90% 兩級門檻——**覆蓋本次 Lab 事故根因 DiskPressure**；MemAvailable）。
- **可觀測**：exit code 0/1/2＋append 日誌＋`--json`；本機回環檢查不依賴公網／SG／AWS 憑證。
- **部署設計**：SSM RunShellScript 下發＋systemd timer（`rke2-health.timer`，OnBootSec=2min／OnUnitActiveSec=5min，優於 cron）；告警接續在 Lab 為缺口（無監控棧），正式環境走 CloudWatch metric filter；`--repair` 預設不啟用。
- **驗證狀態**：P0 靜態＋功能＋repair 分支＝✅ 本包完成；P1 shellcheck＝⬜（本機無工具）；P2 部署觀測、P3 故障注入（**需 double 確認，屬破壞性前緣**）、P4 指標驗收＝⬜ 依賴 Lab 恢復。**未部署到任何節點**（任務範圍：只寫設計）。

## 5. ASG 差距評估與 0.23 DoD 判定（詳表見 CONTROL-RECOVERY.md §5–§6）

**差距一句話**：systemd 層只覆蓋「程序級＋開機級」故障（崩潰 5–30 秒自愈，Lab 已具備）；**實例級故障（損毀／AZ／根碟）在 Lab 完全無自動路徑**——無 ASG 補替、無 NLB 固定位址（worker 寫死 `https://172.31.8.178:9345`，stop/start 私有 IP 不變所以可恢復，但 ASG 補新實例 IP 變→worker 回不來）、無獨立 etcd 卷、無 S3 快照（0.24 BLOCKED）。完整 0.23 演練依賴 apply WORKPKG-C 的 TF（0.20–0.22）＋Lab 恢復；voclabs 是否允許 ASG/NLB/EBS attach【不確定】。

| 0.23 DoD 項 | 判定 |
|---|---|
| 終止控制節點 | 🔴 未做（限制不得停 EC2；現況執行個體疑似已全停，無法操作也無法確認 State） |
| ASG 補新實例 | 🔴 BLOCKED（無 ASG；程式碼已備） |
| 掛回同一資料卷 | 🔴 Lab 不適用（無獨立 etcd 卷；正式碼已備） |
| `--cluster-reset` 後叢集恢復、物件仍在 | 🔴 未驗證【待實測】；流程已寫定（runbooks/control-node-replacement.md） |
| 工作節點自動重新連上 | 🟡 部分（重開機場景間接驗證：4/4 Ready；補新實例場景不可測） |
| 記錄實際 RTO | 🟡 部分（服務級 24–26s 已記錄；實例級未測） |
| 停機期間測試網站仍可存取 | 🟡 部分（服務重啟場景租戶端口零失敗＝間接證據；真停機未測） |

**STATUS-MATRIX 建議**：0.23 由「未開始」更新為「**部分完成（systemd 層查證＋健康腳本設計＋差距評估完成；ASG 演練 BLOCKED 依賴 0.22 apply＋Lab 恢復）**」。A1 成功指標維持「未達」，但補註：租戶持續可用已有間接實測支持；「30 分鐘內自動恢復」僅程序級場景可達（5–30s），實例級無自動路徑。

## 6. 交付檔案

| 檔案 | 內容 |
|---|---|
| `lab/CONTROL-RECOVERY.md`（新檔，415 行） | 現況勘查證據、systemd 查證、待實測指令清單、`rke2-health.sh` 全文＋部署設計＋驗證計畫 P0–P4、故障覆蓋矩阵、DoD 逐項判定、未解決事項 |
| `docs/WORKPKG-DD.md`（本檔） | 報告：結論、時序證據、發現摘要、DoD 判定、移交 |

## 7. 未解決事項與移交

1. **Lab 整體恢復前全部 BLOCKED**：SSM 待測清單（CONTROL-RECOVERY.md §3.4）、腳本部署（P2）、故障注入（P3，需 double 確認）、0.23 演練、0.24 etcd-s3。
2. Lab 節點 `is-enabled`／drop-in 直接確認（恢復後一分鐘內可完成；若未 enable→一行 `systemctl enable rke2-server` 補丁）。
3. shellcheck 未跑（P1，本機無工具）。
4. worker 版腳本（`SERVICE=rke2-agent`、取消 6443 檢查）未寫——本包範圍僅控制節點；適配說明已在 CONTROL-RECOVERY.md §4.2 末尾。
5. 告警接續：Lab 無監控棧，過渡方案（每日 SSM 拉 `--json` 彙總／人工巡檢）與正式方案（CloudWatch→SNS）見 CONTROL-RECOVERY.md §4.3【不確定：MONITORING.md 路線是否接續】。
6. 既有待辦沿用 WORKPKG-C §12：控制節點恢復後清理 `demo/whoami-hpa-test`＋`demo/whoami-loadgen`（本包未執行——節點不可達）。
