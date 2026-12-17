# WORKPKG-CE1：網頁終端「有連線、有 echo、沒輸出」修復（通用）

日期：2026-12-17（Asia/Taipei）
狀態：**已修復、已部署、驗收通過**
範圍：app 詳情頁終端 WS 對**所有租戶、所有 app 通用**生效（非單一 app 客制）；production 無任何 mock／simulated 分支（使用者明確要求：「不要用模擬終端，我要真實和容器可以溝通的命令台」）。

---

## 1. 症狀

終端 panel 顯示「已連線到 c8818350d02170d02680--nextcloud-58997bdf7-k6jx2」與 `#` 提示；輸入 `help`、`ls` 只有指令在行上 echo（且重複出現），没有任何輸出。

## 2. 根因（四項，皆為通用性問題）

### 根因 A（主因）：前端 stdin 幀缺 `\r` — 容器 PTY 認為指令未完成

- CA1 UI rewrite 的 `page.tsx sendTerminal` 送 `{"type":"stdin","data":"help"}` — **没有 carriage return**。
- 後端 `streams.py` 將 data 原樣寫入容器 PTY（kubelet exec，subprotocol `v4.channel.k8s.io`）；PTY 收到 `\r` 才執行指令 → 指令永遠停在輸入緩衝 → 只有 echo、没有輸出。
- **協定本身没有錯位**：後端接受三種 stdin 幀（raw text、`{"type":"stdin","data":…}`、`{"data":…}`），三種都通；問題只在缺 CR。
- 實測對照（探測腳本，公網 WS）：`echo CE1NOEOL`（無 CR）→ 只有 echo；`help\r`、`ls\r\n`、`{"data":"echo CE1D\r"}` → 全部真實執行。
- 佐證：使用者截圖「help 重複」＝前端本地 echo 一行 `{kind:'cmd'}` ＋ PTY 回顯輸入行，兩行重疊。

### 根因 B：前端有 mock／simulated 分支（違反 production 要求）

- `Console.tsx` 有 `simulated` prop＋「目前為模擬終端：指令只会回顯，不会在容器内執行」橫幅。
- `page.tsx` 的 `termSimulated` 狀態：hello 的 `exec !== 'kubernetes'` 時切 simulated 模式＋本地回顯。

### 根因 C：後端 production 會 silent fallback 到 mock echo

- 旧版 `streams.py` terminal handler：真實 k8s exec `open_session` 失敗 → **silent fallback 到 mock echo**（原 @291-299）。

### 根因 D（渲染缺陷）：PTY 輸出以純文字渲染、未剝 ANSI

- 容器 `ls` 等指令輸出含顏色控制序列（CSI SGR）；CA1 rewrite 直接渲染 `{l.text}` → 畫面出現 `[1;34m` 類亂碼。

## 3. 修復（通用）

| 檔案 | 變更 |
|---|---|
| frontend `app/apps/[id]/page.tsx` | `sendTerminal` 改送 `` `${termInput}\r` ``（Enter＝CR，符合 PTY 語義）；移除本地 `{kind:'cmd'}` 回顯（回顯交給 PTY，消除重複行）；hello 只認 `exec==='kubernetes'`，否则显示「後端未提供真實容器終端，已停止。」進 error 狀態；移除 `termSimulated` |
| frontend `components/Console.tsx` | 移除 `simulated` prop 與模擬橫幅；新增 `stripAnsi()`（剝 CSI／OSC 序列與孤立 ESC 字元）套用於渲染 |
| backend `app/routers/streams.py` | 移除 mock fallback：真實 exec 開啟失敗 → 送 `{"type":"error","detail":"無法開啟真實容器終端：<例外>"}` 後 close，audit 記 `{"mock": false, "error": …}`；mock echo 僅保留給 `APP_ENV != "production"` 開發環境；production＋mock backend → error 幀（detail 含 production）＋close（fail-closed） |
| backend tests | `test_workpkg_nz.py`／`test_workpkg_v4.py` terminal 測試改寫；新增 `test_terminal_production_rejects_mock_backend`（monkeypatch `_authorize`＋`APP_ENV=production` 閘門） |

## 4. 驗證（全部通過）

1. **單元測試**：backend pytest `test_workpkg_nz/v4/streams` → **76 passed**；frontend `npx tsc --noEmit` exit 0。
2. **建置／部署**：
   - frontend：`scripts/build-frontend.sh ce1-20261217` → 後加 `ce1r2-20261217@sha256:03c2956e…`（含 stripAnsi）；`kubectl set image deploy/frontend` rollout 成功。build-arg 驗證：`/login` 页「尚未設定 Cognito」計數 **0**；chunk `690-c93be8f6432520c5.js` 含真實 clientId `43imsqu445q9202lagpnidgnu1`。
   - backend：gitops commit `d78467f`（image `ce1-20261217@sha256:cbfb6271…`）→ ArgoCD `platform-portal` SYNCED；其後 CI1 包以同樹重建（`d1c490e`，`ci1-20261217@sha256:11a41c89…`，含本包 streams.py 變更 — 樹內 grep 確認 fail-closed 字串在）且為目前線上（pod `backend-55c664b97-j2k9z`）。
3. **公網終端 WS 實測**（`wss://console.hwyuan.uk/v1/apps/<id>/terminal`，app rz-pvc-check）：
   - hello → `{'type':'hello','exec':'kubernetes','pod':'rz-pvc-check-c48974b6b-tvg7c'}`（真實後端，非 mock）
   - `help\r` → busybox `Built-in commands: …` 真實輸出
   - `ls\r\n`、`{"type":"stdin","data":"ls\r\n"}`、`{"data":…}` → 真實目錄
   - `hostname\r` → `rz-pvc-check-c48974b6b-tvg7c`（＝pod name ✓）
   - `ls /\r` → `bin etc lib proc sys usr dev home lib64 root tmp var`（真實目錄 ✓）
   - 無 CR 對照組 `echo CE1NOEOL` → 只有 echo（重現根因 A，證明修復點正確）
4. **瀏覽器實測**（測試 token 注入 sessionStorage → app 頁 → 日誌與終端 → 連線 → ce1r2 bundle）：
   - 顯示「已連線到 rz-pvc-check-c48974b6b-tvg7c（**真實容器 shell**）」＋ `/ #` 提示；**无模擬橫幅**
   - 打 `hostname`＋Enter → `rz-pvc-check-c48974b6b-tvg7c` ✓
   - 打 `ls /`＋Enter → 真實目錄 ✓
   - 打 `cat /etc/os-release`＋Enter → `cat: can't open '/etc/os-release': No such file or directory`（該镜像确实无此档案；終端忠實反映容器回應，见 §5.1）
   - 打 `ls`＋Enter → 真實目錄且**畫面无 ESC 字元**（stripAnsi 生效，无 `[1;34m` 亂碼）
5. **production 無 mock 驗證（fail-closed）**：
   - 新建 app `ce1-acceptance`（pod Pending、exec 开不了）→ 終端 WS 收到 `{"type":"error","detail":"無法開啟真實容器終端：PodNotFoundError: …"}` 後 close，**没有 mock echo** ✓
   - 單元測試 `test_terminal_production_rejects_mock_backend`：production＋mock backend → error 幀＋close ✓
   - 前端 bundle 无 simulated 分支（grep 0 命中；瀏覽器无橫幅）✓

## 5. 遗留與注意

1. **os-release 真內容未在 Debian 镜像上经终端 WS 實測（偏差聲明）**：集群唯一的 kata 節點（ip-172-31-0-41，符合租戶 app nodeSelector affinity）CPU 已 99%（1990m/2），新 Debian app 的 pod 恒 Pending（FailedScheduling：Insufficient cpu；API schema CPU 下限 50m > 節點剩餘 10m）。替代證據：使用者租戶的 nextcloud pod（`…--nextcloud-58997bdf7-k6jx2`）以 `kubectl exec`（**與終端 WS 同一 kubelet exec 通道 v4.channel.k8s.io**）實測 `/etc/os-release` ＝ **Debian GNU/Linux 13 (trixie)** 真內容；使用者在自己的 nextcloud app 開終端打 `cat /etc/os-release` 即会显示真内容。
2. ANSI 處理為「剝除」而非「解譯」（ls 无顏色）；如需彩色需引入 xterm.js（超出本包範圍）。
3. `rz-pvc-check`／`by1-porttest` 的 app status 欄位显示 error（pod 实际 Running、終端可用）— status 與 pod 狀態不一致，屬其他包範圍，本包未动。
4. 測試用 app `ce1-acceptance` 已删除（DELETE 204），避免占用配額與製造 Pending pod。
5. 根因 A／D 的回歸源為 CA1 UI rewrite（`Console.tsx`、`page.tsx` 終端部分為該包新增／改寫）；BR1 的 WS 路由（IngressRoute 直達 backend）與協定層修复 unaffected、仍生效。

## 6. 涉及檔案清單

- `hwyuan-portal/frontend/app/apps/[id]/page.tsx`（sendTerminal 補 `\r`、hello 閘門、移除 termSimulated／本地回顯）
- `hwyuan-portal/frontend/components/Console.tsx`（移除 simulated、新增 stripAnsi）
- `hwyuan-portal/backend/app/routers/streams.py`（移除 mock fallback、fail-closed）
- `hwyuan-portal/backend/tests/test_workpkg_nz.py`、`test_workpkg_v4.py`
- `hwyuan-gitops/platform/portal/backend.yaml`（digest，commit `d78467f`）
- `docs/WORKPKG-CE1.md`（本檔）
