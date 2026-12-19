# Lab 控制（Hermes API + 介紹頁卡片）

介紹頁（S3）上的「Lab 控制」卡片 → HTTPS → `lab-api.hwyuan.uk`（Cloudflare Tunnel）→ Hermes 上的 `lab_api.py`。
S3 頁面本身不能執行任何東西，只是瀏覽器端 JS 去呼叫 Hermes 的 API；所有 AWS／Academy 憑證都只留在 Hermes。

## 功能
| 按鈕 | API | 動作 |
|---|---|---|
| 啟動全部服務 | `POST /start` | 呼叫 `LAB_START_CMD`（預設 `lab_recover.sh`，即復原計畫 R1–R7：refresh 憑證、開 Lab、開 6 台 EC2、重接通道），flock 防重複、10 分鐘冷卻、暫停中或已用額度 ≥ `LAB_BUDGET_CAP` 時拒絕 |
| 暫停 Lab | `POST /pause` | 建立 `/tmp/lab_pause` 旗標並關閉 running 的 `hwyuan-*` EC2。**這不是 End Lab**：Lab session 仍會計時，只是 EC2 不再計費 |
| 恢復 | `POST /resume` | 移除旗標（不自動開機，要再按啟動） |
| — | `GET /status` | Lab 狀態、剩餘秒數、已用額度、EC2 狀態（頁面每 60 秒更新，剩餘時間在瀏覽器端倒數） |

## 部署（Hermes）
```
sudo mkdir -p /opt/lab-api && sudo cp hermes/lab_api.py /opt/lab-api/
sudo cp hermes/lab-api.env.example /etc/lab-api.env && sudo chmod 600 /etc/lab-api.env   # 改 LAB_API_TOKEN
sudo cp hermes/lab-api.service /etc/systemd/system/ && sudo systemctl enable --now lab-api
curl -s localhost:8787/health
```
1. **Cloudflare Tunnel**：`cloudflared tunnel route dns <tunnel> lab-api.hwyuan.uk`，ingress 指到 `http://127.0.0.1:8787`。Hermes 不用開任何對外埠。
2. **自動開機要尊重暫停旗標**：在 `lab_autostart.sh` 與 cron 的 `awsacademy start` 前加一行 `[ -e /tmp/lab_pause ] && exit 0`，否則暫停後會被自動開回來。
3. 頁面上輸入的「存取密碼」就是 `LAB_API_TOKEN`，只存在該分頁的 sessionStorage，關閉分頁即清除。建議再在 Cloudflare Access 把 `lab-api.hwyuan.uk` 加一層登入（可選）。
4. 若介紹頁加了 CSP（Cloudflare Transform Rule），`script-src` 要有 `'self'`，`connect-src` 要有 `https://lab-api.hwyuan.uk`。

## 已知限制（沒有證實的部分）
- **餘額欄位**：`awsacademy status --json` 有沒有餘額欄位未證實。程式會寬鬆比對 `spent/used/cost/limit/budget/remaining/balance` 類欄位；找不到就顯示「未提供」，也不會用額度上限擋開機。先在 Hermes 跑 `awsacademy status --json` 看實際欄位，必要時用 `LAB_BUDGET_FILE` 備援。
- 剩餘時間用 `lab.remaining_seconds`（來自復原計畫對 status 的描述）。
- `lab_recover.sh` 本身另案，這裡不含。

## 測試
```
python3 -I lab-control/tests/test_lab_api.py          # API：驗證、CORS、啟動一次、暫停／恢復（假的 awsacademy/aws）
cd lab-control/tests && NODE_PATH=$(npm root -g) node e2e.js   # Playwright：真的在瀏覽器點按鈕
```
