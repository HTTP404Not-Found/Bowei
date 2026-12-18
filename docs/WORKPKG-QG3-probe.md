# QG3 定位探測（唯讀）：EC2/lab autostart 機制

日期：2026-12-18 22:44 CST

## 結論
- autostart 機制**存在且正常運行中**：`lab_autostart.sh`（while-loop，@reboot cron 啟動，PID 2383189）在到期前自動 `awsacademy start`。
- **今晚已自動開過**：log 顯示 `2026-12-18T14:27:20Z press start (state=stopped) rc=0 :: Lab ready. remaining 3h59m7s`，即 22:27 CST 已把 lab 重新拉起；最後一条 `14:43:50Z running remaining=13358s`，lab 現為 running。
- `awslab-sync` 本身**不會**開 EC2——它只把 `creds.json` 同步到 `~/.aws/credentials [hwyuan]`。開 lab 的是 `awsacademy start`（autostart loop ＋ 每小時 `17 * * * *` cron 雙保險）。
- 【不確定】若使用者指的是「自己的 EC2 instance 被手動 stop 後未自動 restart」：autostart 只負責 Lab session 層級，是否连带拉起 lab 內所有 EC2 取決於 Vocareum lab 定義；若 instance 非 lab 管理範圍，則不在 autostart 範圍內。

## 機制清單
| 機制 | 觸發 | 動作 | 最近執行 |
|---|---|---|---|
| `~/.local/bin/lab_autostart.sh` | @reboot cron（boot 2026-12-14 11:26） | loop：remaining>90s 時 sleep；否則 `awsacademy start` | 2026-12-18T14:27:20Z 成功 start |
| crontab `17 * * * *` | 每小時 :17 | `awsacademy start`（refresh creds） | cron_start.log 尾筆：remaining 8m10s 時 refresh 成功 |
| `~/.local/bin/awslab-sync` | 手動／他呼叫 | 只同步 creds → `[hwyuan]`，**不起 EC2** | — |
| 舊制 `lab_start_every3h.log` | 已停用 | 12-17 後無新記錄（被 autostart loop 取代） | 2026-12-17T16:00Z |

## 證據
- `pgrep -af lab_autostart` → PID 2383189 存在。
- `lab_autostart.log`：首筆 2026-12-17T18:23:14Z、尾筆 2026-12-18T14:43:50Z，244 行，無 >15 分鐘 gap；「press start」成功記錄多次（12-18 06:24Z、10:25Z、14:27Z）。
- `lab_autostart.cron.log` 不存在（@reboot 路徑的 stdout 未產生檔案，loop 自己寫 lab_autostart.log，無妨）。
- systemd user timers 只有 launchpadlib 清理，無 lab 相關 unit。

## 未解決事項
- 使用者宣稱「冇自動開」與 log 矛盾（22:27 CST 已自動開）；需向使用者確認觀察時間點——可能是在 22:25–22:27 到期至重開的空窗期查看。
- 若問題實為「特定 EC2 instance 未回來」，需另一輪查 instance 狀態（非唯讀範圍外，未做）。
