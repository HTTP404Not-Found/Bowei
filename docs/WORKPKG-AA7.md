# 工作包 AA7｜3.1 CI 每日排程 workflow（2026-12-17）

> 任務：補齊 W5 遗留「3.1 探針實測 10/10 通過，但 CI 每日排程未建」→ 新增 GitHub Actions 每日排程 workflow，重跑 docs/phase3 歸檔隔離探針；無叢集時 graceful 跳過。
> 範圍：只新增 `hwyuan-gitops/.github/workflows/isolation-daily.yml`、`hwyuan-gitops/tests/isolation/`（執行器＋探針複本）與本檔。**未改 STATUS-MATRIX.md**、未改既有 workflow、未呼叫 kubectl／未連任何叢集（本機無 kubeconfig，正好驗證 graceful 路徑）。
> 全域規則：繁體中文；不寫金鑰（kubeconfig 僅經 GitHub secret 注入，repo 內無任何凭据）。

## 一、做了什麼

1. **新增 workflow `hwyuan-gitops/.github/workflows/isolation-daily.yml`**
   - `schedule: cron "30 18 * * *"`（每日 18:30 UTC＝臺北 02:30 離峰）＋ `workflow_dispatch` 手動触发。
   - `permissions: contents: read`、`concurrency` 防止重疊跑、`timeout-minutes: 15`。
   - kubeconfig 經 repository secret `KUBECONFIG_B64`（base64）注入暫存檔，job 結束 `if: always()` 清除；**secret 未設定時不報錯**，由執行器偵測後 graceful 跳過。
   - 探針錨定節點经 repo variable `W5_PROBE_NODE` 可覆寫（Lab 重建後 IP 變動不需改 workflow，对应 W5 §3 節點重建事件）。

2. **新增執行器 `hwyuan-gitops/tests/isolation/run-isolation-probe.sh`**
   - 部署 `w5-probe`（t-ua12）＋ `w5-client`（demo）探針 pod，等待 Ready（180s 上限），跑 W5 §2.2 矩陣的 **CI 精簡子集 5 項**：T1 IMDS deny、T4 kube-dns allow、T5 同租户 allow、T6 跨 ns ingress deny、T9 外部 DNS 兜底 allow。
   - **graceful 跳過（一律 exit 0）**：kubectl 不存在／kubeconfig 不可讀／`W5_SKIP=1` 手動閥／叢集 `get nodes` 失敗或逾時／所需 ns 或錨定節點不存在／探針 180s 未 Ready（環境阻塞，非政策失效）。
   - 只有「叢集可達且探針實際執行」時，任一檢查 FAIL 才 exit 1（讓排程變紅＝隔離漂移警報）。
   - 安全：只建立/刪除自己的兩個探針 pod；若 W5 手動殘留 pod 已存在則沿用不重建立、不刪除；`trap cleanup EXIT` 保證清理；輸出無任何凭据。
   - 設計註記（对应 W5 §4.1「排程需以 Deployment/Job 承載」）：本版沿用探針原始 pod 形式＋存在性檢查，因 descheduler 回收裸 pod 時本排程會偵測到並重建；若 Lab descheduler 頻率過高導致每日探針频繁未 Ready，后续可升级为 Job 承載（已在腳本註解标记）。

3. **探針 YAML 歸檔複本**：`docs/phase3/w5-probe.yaml`、`w5-client.yaml`、`w5-peer.yaml` 複製到 `hwyuan-gitops/tests/isolation/probes/`（W5 §2.1 已標明「供 CI 排程重用」；workflow 只 checkout gitops repo，故需repo 內複本）。原檔不动，两處同步以 gitops 側为准。

## 二、改了哪些檔

| 檔案 | 動作 |
|---|---|
| `hwyuan-gitops/.github/workflows/isolation-daily.yml` | **新增**（每日排程 workflow） |
| `hwyuan-gitops/tests/isolation/run-isolation-probe.sh` | **新增**（執行器，chmod +x） |
| `hwyuan-gitops/tests/isolation/probes/w5-probe.yaml` | **新增**（自 docs/phase3 複本） |
| `hwyuan-gitops/tests/isolation/probes/w5-client.yaml` | **新增**（自 docs/phase3 複本） |
| `hwyuan-gitops/tests/isolation/probes/w5-peer.yaml` | **新增**（自 docs/phase3 複本，預留同租户對照） |
| `docs/WORKPKG-AA7.md` | **新增**（本檔） |

未改：STATUS-MATRIX.md、docs/phase3/ 原檔、既有 validate.yml、任何集群資源。

## 三、驗證結果

| 項目 | 方式 | 結果 |
|---|---|---|
| workflow YAML 驗証 | `yaml.safe_load` | ✅ OK（name=isolation-daily、jobs=[isolation-probe]、cron 解析正常） |
| 探針 YAML ×3 | `yaml.safe_load` | ✅ 全 OK |
| 執行器語法 | `bash -n` | ✅ OK |
| graceful：kubeconfig 不存在 | `KUBECONFIG=/nonexistent` 實跑 | ✅ exit 0＋`::notice::` 跳過訊息 |
| graceful：手動閥 | `W5_SKIP=1` 實跑 | ✅ exit 0 |
| 本機無叢集實況 | 預設 `~/.kube/config` 不存在路徑 | ✅ 走 kubeconfig-skip 分支 |

**未驗證（環境限制，如實標記）**：真實叢集上的探針執行路徑（部署 pod→5 項檢查→清理）本機無 kubeconfig 無法實跑；該路徑需 GitHub Actions 設定 secret `KUBECONFIG_B64` 後以 `workflow_dispatch` 首跑驗證。此為「排程已建、待接入凭据」狀態，與 W5 §4.1「需仓库 CI 設定權限」一致。

## 四、待辦（超出本包範圍）

1. **仓库設定**：於 GitHub repo 加入 secret `KUBECONFIG_B64`（lab 叢集 kubeconfig base64）＋可選 variable `W5_PROBE_NODE`；push 後用 `workflow_dispatch` 首跑確認探針路徑。
2. GNP `t-ua12-deny` 若未部署（UA12 備註：1.19a deny-all GNP 尚未部署到全部 ns），T1/T6 會 FAIL — 此為**正確行為**（排程目的即偵測漂移），但首跑前应確認 t-ua12 的 GNP 仍在。
3. descheduler 回收裸 pod 频繁時，升級探針為 Job/Deployment 承載（W5 §4.1 原建議）。
