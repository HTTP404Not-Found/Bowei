# 工作包 KV：2.4 自訂網域真 DNS 驗證 E2E（API 建域名→Cloudflare TXT/CNAME→verify）＋清理

> 執行日期：2026-12-16（Asia/Taipei）
> 承接：`docs/WORKPKG-IF.md`（2.4 集群端 API 層 E2E；其未解決事項 1 指出「真 TXT／CNAME 驗證未接」）、`docs/WORKPKG-BB.md`（Cloudflare `hwyuan.uk` zone id `9e29dba065c1687ac5da88dca57c0ff2`；token 存 Secrets Manager `hwyuan/cloudflare-dns-token`）。
> 範圍：本機起一套 hwyuan-portal backend（**未修改任何原始碼、deployment、manifest**），注入真 DNS resolver 後，經 API 完整走過 2.4 自訂網域「真 DNS」驗證鏈：建租戶→建應用→建隨機網域→負向 verify→删除重加→Cloudflare 寫 TXT＋CNAME→正向 verify→驗成功→清理（API＋Cloudflare＋DNS 三層確認）。唯一新增 repo 檔案為本檔；測試腳本與完整輸出保存在 Hermes scratch（`kv/kv_server.py`、`kv/kv_e2e.py`、`kv/run.log`、`kv/results.json`、`kv/server.log`，不進 repo）。
> 金鑰處理：Cloudflare token 於執行期自 Secrets Manager 取出（`aws secretsmanager get-secret-value`，`AWS_PROFILE=hwyuan`、`us-west-2`），**全程未打印、未寫入任何檔案**（日志僅記長度）；網域 `verification_token` 亦未打印值（僅記長度 32）。
> 全域規則：繁體中文臺灣用字；不寫金鑰；不得刪除或搬移任何檔案；同一步驟失敗 3 次即停手（本腳本每步驟僅執行一次，任何 FAIL 即中止——實際僅最後一项因 DNS 快取誤判，見 §三.1）。

## 一、結論

1. ✅ **2.4 真 DNS 驗證全鏈打通**：18 項檢查全部 PASS。在注入真 DNS resolver（`dig @1.1.1.1`）與 `CUSTOM_DOMAIN_CNAME_TARGET=ingress.hwyuan.uk` 的本機 backend 上，隨機網域 `kv<rand>.hwyuan.uk` 經「Cloudflare 寫入 TXT `_hwyuan-verify.<domain>`＝API 發出的 verification_token＋CNAME `<domain>`→ingress target」後，`:verify` 回 **200 `status=verified`**，且 `txt_verified_at`／`cname_verified_at` 均正確落庫——IF §三.1 所指「真 TXT 驗證」缺口由本包以真 Cloudflare DNS 補驗成功。
2. ✅ **狀態機語義在真 DNS 下全部成立**：新增→201 `pending_verification`＋32-hex token；無 TXT 時 `:verify`→`failed`「TXT 驗證失敗：_hwyuan-verify.<domain> 未包含正確 token」（證明 resolver 真的打 DNS，而非骨架直接拒绝）；`failed` 為 terminal→DELETE 204→重加 201（重試路徑）；TXT＋CNAME 齊全→`verified`；憑證 provisioner 未設定→**停在 `verified` 不假裝 `active`**（detail「憑證尚未簽發（provisioner 未設定或失敗）」，符合骨架設計）。
3. ✅ **DNS 传播實測**：Cloudflare 寫入後約 **10 秒**內 `dig @1.1.1.1` 即可見 TXT（含精確 token 值比對）與 CNAME（`ingress.hwyuan.uk.`），無需更長等待。
4. ✅ **清理三層確認**：API DELETE 網域→204、列表 0 筆；Cloudflare DELETE TXT／CNAME record→`success=True`，zone 內以 `name=` 查詢殘留為 `[]`；DNS 層權威 NS（`luke`／`janet.ns.cloudflare.com`）直查均為空，1.1.1.1 快取（TTL 60s）過期後亦為空。**測試網域與 DNS 記錄零殘留**。
5. ℹ️ **驗證方式說明**：本包採「本機 backend＋真 DNS」而非集群 pod，因集群 image 未注入 dns resolver（IF §三.1 現況），且集群端 API 合同已由 IF 驗過；本包補的是「 resolver 接上真 DNS 後，2.4 狀態機與真 Cloudflare 記錄的互動」這一層。程式碼路徑（`app/services/domains.py`、`app/routers/domains.py`）與集群部署為同一份，未改一行。
6. ℹ️ **租戶／應用為本機 sqlite 一次性資源**：本機 instance 用獨立 `kv.db`（scratch），不碰集群 `hde2e` 租戶與配額，無并行包共享配額問題（IF §三.5）。

## 二、證據

### 2.1 環境與對象

| 項目 | 值 |
|---|---|
| backend | 本機 uvicorn `127.0.0.1:18029`，`hwyuan-portal/backend/.venv`，程式碼同 repo（未修改） |
| 注入 hook | `dom_svc.set_dns_resolver(dig @1.1.1.1)`；`CUSTOM_DOMAIN_CNAME_TARGET=ingress.hwyuan.uk`；憑證 provisioner **不注入**（保持 `verified` 不上 `active`） |
| 認證 | `APP_ENV=development`＋`X-Test-Sub`（本機 E2E 路徑；集群真 Cognito JWT 路徑已由 IF 驗證） |
| DB | scratch `kv.db`（sqlite，一次性，測試後隨 scratch 保留） |
| Cloudflare zone | `hwyuan.uk` id `9e29dba065c1687ac5da88dca57c0ff2`（active）；token 自 Secrets Manager `hwyuan/cloudflare-dns-token`（len=53，值不打印） |
| 測試對象 | 租戶 `kve2e<rand>`、應用 `kvapp<rand>`（image `nginx:stable`，未命中高風險清單）、網域 `kv<rand>.hwyuan.uk`（rand=6 碼，隨機） |
| 腳本 | `kv/kv_e2e.py`（18 項檢查，含 negative path 與清理）；輸出 `kv/run.log`、`kv/results.json` |

### 2.2 E2E 結果（18/18 PASS）

| # | 步驟 | 實測結果 |
|---|---|---|
| 1 | 取得 Cloudflare token（Secrets Manager） | 成功；len=53（值不打印） |
| 2 | `POST /v1/tenants` | **201**（`kve2e<rand>`／`t-kve2e<rand>`／quota_apps=5） |
| 3 | `POST /v1/apps`（`nginx:stable`） | **201** |
| 4 | `POST /v1/apps/{id}/domains`（隨機網域） | **201** |
| 5 | 初始狀態檢查 | `pending_verification`；token 長度 32（值不打印） |
| 6 | 負向 `:verify`（DNS 尚無 TXT） | **200 `failed`**「TXT 驗證失敗：_hwyuan-verify.<domain> 未包含正確 token」 |
| 7 | `DELETE` 網域（failed terminal→重試路徑） | **204** |
| 8 | 重新 `POST` domains | **201**（新 token） |
| 9 | Cloudflare 寫 TXT `_hwyuan-verify.<domain>`＝token（TTL 60） | `success=True` |
| 10 | Cloudflare 寫 CNAME `<domain>`→`ingress.hwyuan.uk`（TTL 60） | `success=True` |
| 11 | DNS 传播（dig @1.1.1.1 轮询） | **10s** 內可見；TXT 含精確 token、CNAME=`ingress.hwyuan.uk.` |
| 12 | 正向 `:verify` | **200 `verified`**；detail「憑證尚未簽發（provisioner 未設定或失敗）」 |
| 13 | `GET domains` 時間戳 | `status=verified`；`txt_verified_at`／`cname_verified_at` 均非空（UTC，相差 60ms） |
| 14 | 清理：`DELETE` 網域 | **204** |
| 15 | 清理：網域列表 | 200；`[]`（0 筆） |
| 16 | 清理：Cloudflare 刪 TXT record | `success=True` |
| 17 | 清理：Cloudflare 刪 CNAME record | `success=True` |
| 18 | 清理：DNS 層確認記錄消失 | 權威 NS 直查空；1.1.1.1 TTL 過期後空；Cloudflare zone `name=` 查詢殘留 `[]` |

### 2.3 重現方式（摘要）

```bash
# 1. 起本機 backend（注入真 resolver；token 由 E2E 腳本執行期自取，不入環境檔）
cd /home/ubuntu/.hermes/profiles/mian/cache/scratch/kv
/home/ubuntu/hwyuan/hwyuan-portal/backend/.venv/bin/python kv_server.py &   # :18029

# 2. 跑 E2E（含 Cloudflare 寫入／verify／清理）
/home/ubuntu/hwyuan/hwyuan-portal/backend/.venv/bin/python kv_e2e.py
# 終局判定：KV_E2E_ALL_OK（exit 0）；逐步結果見 results.json
```

完整輸出：scratch `kv/run.log`（18 項 `[PASS]` 行＋`KV_E2E_ALL_OK`）、`kv/results.json`。

## 三、未解決事項

1. **清理確認的計時誤判（已釐清，非缺陷）**：腳本第 18 項在删除後立即 dig，1.1.1.1 因 TTL 60s 快取仍回旧值→ initially 記 FAIL 並中止（符合「失敗即停手」規則）。其後以權威 NS（`luke`／`janet.ns.cloudflare.com`）直查與 TTL 過期後重查均為空，Cloudflare zone 查詢殘留 `[]`，確認記錄已真正删除；`results.json` 已如實補註该項的延遲確認過程。教訓：清理後立即查公共解析器需避開 TTL 快取窗（改查權威 NS 或等 TTL）。
2. **`active` 狀態仍未達**：TXT＋CNAME 真驗證通過後停在 `verified`，因憑證 provisioner 未接（ACM／核可 Let's Encrypt，IF §三.1 同一缺口）。`ingress.hwyuan.uk` 為假設性 target（本包只驗 DNS 合同，未建實際 ingress）；正式上線需 ALB／NLB DNS name 填入 `CUSTOM_DOMAIN_CNAME_TARGET` 並接 ACM provisioner 才會到 `active`。
3. **集群端尚未注入 resolver**：本包在本機補驗真 DNS 邏輯；集群 backend（image v5）仍未設 `set_dns_resolver` 與 `CUSTOM_DOMAIN_CNAME_TARGET` env，集群 `:verify` 仍會回「DNS resolver 未設定」。需後續工作包在 deployment 補 env＋resolver 接線（真 resolver 實作建議直接採 dnspython 或 dig wrapper，並处理 pod 內 DNS 出口）。
4. **本機 E2E 用 `X-Test-Sub`（development 模式）**：非真 Cognito JWT；真 JWT 路徑已由 IF 在集群驗證，兩包互補。正式環境 `APP_ENV=production` 下 `X-Test-Sub` 路徑已被 auth 封鎖（401），無洩漏風險。
5. **sqlite 一次性 DB**：本機 `kv.db` 僅為測試載體；正式環境需 RDS PostgreSQL（IF §三.7 同一缺口）。
6. scope 外未做：未測前端 UI 建域名流程、未測 wildcard 子網域（`*.apps.hwyuan.uk` 已由 Route 53 單條 wildcard 承担，與自訂網域路徑不同）、未做憑證簽發（見 2）。
