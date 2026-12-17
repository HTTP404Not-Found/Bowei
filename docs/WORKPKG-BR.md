# 工作包 BR：3.1／3.1a 排程化 — CI workflow（cron）＋可重跑腳本＋試跑

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）
- 執行環境：lab host（instance-20260610-1214），RKE2 4 節點全 Ready（`v1.37.3+rke2r1`）
- 範圍：只新增 `hwyuan-operators/.github/workflows/`（2 支新 workflow）、`hwyuan-operators/tests/`（1 支新腳本＋logs/）、本檔；未改 policies／charts／backend，未刪除或搬移任何檔案
- 安全：所有輸出不含任何金鑰／token 內容；kubeconfig 只留本機路徑，未寫入 repo 或 workflow

## 結論摘要

| 項 | 結果 |
|---|---|
| 3.1 隔離測試排程化 | **完成**：`.github/workflows/isolation-test.yml`（每日 cron，self-hosted runner 限定，已註明託管 runner 不帶 kubeconfig 故無意義）＋本機 cron 包裹腳本（二選一） |
| 3.1a 暴露掃描排程化 | **完成**：`.github/workflows/exposure-scan.yml`（每日 cron，託管 runner 即可執行，不需 kubeconfig） |
| 可重跑腳本 | **完成**：`tests/run-isolation-exposure-daily.sh`（flock 防重入、每輪独立 log、限時、SKIP 機制） |
| Workflow 可解析 | **已驗證**：兩支 YAML 均以 `yaml.safe_load` 解析成功（schedule＋workflow_dispatch trigger 正確） |
| 本機試跑 | **已跑**：`exposure-scan exit=0`（FAIL=0、WARN=0、INFO=8，結果 PASS）；`isolation-test exit=0`（第 1 輪即取得兩 Ready pod，T1/T2/T3 完成實測，PASS=0 FAIL=0 NOTE=11，namespace 自動清理） |

## 交付物

### 1. `.github/workflows/isolation-test.yml`（新檔）
- `schedule: cron "30 16 * * *"`（每日 00:30 Asia/Taipei）＋ `workflow_dispatch`
- `runs-on: [self-hosted, linux]`：**明確註明** GitHub 託管 runner 不帶 kubeconfig、也連不到 lab 集群端點，在託管 runner 上跑沒有意義；只有在本機注册 self-hosted runner 後排程才有效（未注册時 job 會 pending，屬預期）。
- Preflight step：檢查 kubectl 與 kubeconfig 存在，失敗時給出明確錯誤訊息。
- 執行 `tests/isolation-test.sh`，`timeout 1200` 限時，log 存 runner 本機 /tmp（不上傳 artifact，避免敏感輸出外洩）。

### 2. `.github/workflows/exposure-scan.yml`（新檔）
- `schedule: cron "0 17 * * *"`（每日 01:00 Asia/Taipei）＋ `workflow_dispatch`
- `runs-on: ubuntu-latest`：腳本只做 TCP 連通檢查，不需 kubeconfig。
- 附加價值（已寫入檔頭註解）：託管 runner 出口 IP 不在 SG 6443/9345 允許清單（140.245.120.154/32）內，正好補上 `exposure-scan.sh` 註明的「真正外部不可達需清單外 IP 複掃」限制。

### 3. `tests/run-isolation-exposure-daily.sh`（新檔，本機 cron 替代方案）
- 依序跑 exposure-scan（限時 600s）→ isolation-test（限時 1200s），兩項結果各自判定、不互相中斷。
- `flock` 檔鎖防重入；每輪寫独立 log 至 `tests/logs/daily-<UTC-ts>.log`（可重跑、不覆蓋）。
- kubectl/kubeconfig 不可用時 isolation 段記 SKIP（exit 127）而非失敗。
- isolation-test exit=2（DiskPressure 等環境阻塞）時只記錄、提示稍後重跑。
- crontab 行（写在腳本檔頭註解，**未實際安裝**，避免與 Actions 排程雙重執行）：
  `30 0 * * * /home/ubuntu/hwyuan/hwyuan-operators/tests/run-isolation-exposure-daily.sh >> .../tests/logs/cron.log 2>&1`

## 試跑證據（2026-12-16 06:36 UTC，本機實際執行）

- 完整 log：`hwyuan-operators/tests/logs/daily-20261216-063610.log`；包裹腳本 exit=0
- **3.1a exposure-scan**：出口 IP 140.245.120.154（在 SG 清單內）。4 節點 × 9 埠：
  - 22／8443 全節點 FILTERED_OR_TIMEOUT（外部不可達，OK）
  - worker 6443/9345 CLOSED_REFUSED（OK）；control 6443/9345 OPEN → INFO（掃描源在 SG /32 清單，設計允許）
  - 80/443/30080/30081/30090 全節點 OPEN
  - 判定：20 項計入，**FAIL=0、WARN=0、INFO=8 → PASS**（與 WORKPKG-AX 重跑結果一致）
- **3.1 isolation-test**：第 1 輪即成功（pod-a 10.42.4.218 @ ip-172-31-38-199、pod-b 10.42.1.200 @ ip-172-31-0-41）：
  - T1a/T1b 跨 ns HTTP 200 可通 → NOTE（無 NetworkPolicy，DoD 差距待 1.19a Calico GNP）
  - T2a IMDS HTTP 401 可達、IMDSv2 token 可取得 → NOTE
  - T3 K8s API 匿名 HTTP 401 → NOTE（連線層可通、認證擋匿名）
  - 總結 PASS=0 FAIL=0 NOTE=11；`test-isolation-a/b` namespace 已自動刪除
  - 注：腳本內「Kyverno 未安裝／VAP 未 apply」之 NOTE 文案為脚本既存描述；本轮集群实际状态見 WORKPKG-AX（VAP 已在准入層拒绝测试 PASS），文案与实态的落差属既存脚本文字问题，不在本工作包修改范围

## 未解決事項（待處理）

1. **self-hosted runner 未注册**：`isolation-test.yml` 的 `runs-on: [self-hosted, linux]` 需在本機注册 GitHub Actions runner 後才会实际排程執行；未注册前该 workflow 的 cron 触发会保持 pending。替代方案：直接用脚本文档中的 crontab 行（本包未安装，避免双重排程）。
2. **`.gitignore` 未含 `tests/logs/`**：范围限制未修改 `.gitignore`；commit 前建议自行加入 `tests/logs/`（log 不含敏感内容，但避免入库）。
3. **crontab 未实际安装**：脚本只提供 crontab 行；是否采用本机 cron 或 GitHub Actions 二选一，待决策。
4. **3.1 DoD 差距不变**：排程化只解决「每日自动执行」；跨 ns 连线／IMDS／K8s API「全部被挡」仍待 1.19a（Calico GNP deny-all）部署后由本排程自动复测。
5. **6443/9345 真正外部观点**：本机扫描源在 SG 清单内；托管 runner workflow（exposure-scan.yml）执行后可补上此观点，但需 repo 实际推上 GitHub 后才会触发。
