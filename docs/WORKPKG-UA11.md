# WORKPKG-UA11｜hwyuan-site 1.67 自動部署（2026-12-17）

範圍：`hwyuan-site/**`＋本檔。規則：不刪不搬檔、不改 STATUS-MATRIX.md、繁體中文。Lab 已於 2026-12-16 19:26 中斷，本輪純本機、未碰真實 AWS／GitHub。

## 一、做了什麼

1. **讀取基準**：STATUS-MATRIX.md 1.67 列（第 156 列「部分」）、`hwyuan-site/STATUS.md` 1.67 節、`plan/docs/tasks.md` 1.67 DoD。殘缺確認：GitHub Actions 自動部署屬對外動作（push、OIDC 角色、Variables、Actions 紀錄）；OIDC 文件（AO 輪）與 moto 排練（AO／OE 輪）已有、workflow 就緒。
2. **workflow 補強**（`deploy.yml`，check job 四 step 零更動）：
   - workflow 層新增 `concurrency`（group `site-deploy`、`cancel-in-progress: false`）：同一時間只跑一個 deploy，避免兩次 push 的 `s3 sync --delete` 互相踩踏。
   - 最後 step「清除 CloudFront 快取」→「清除 CloudFront 快取**並等待完成**」：以 `--query 'Invalidation.Id' --output text` 捕捉失效 ID 後接 `aws cloudfront wait invalidation-completed`；時限內未完成則 deploy job 非零 exit——Actions 部署紀錄如實呈現「舊快取是否真的清掉」，而非建立失效即報成功。
3. **act 容器級重放整個 workflow**（新做法；前幾輪只做 host 層重放）：安裝 act v0.2.99（arm64）、拉 `catthehacker/ubuntu:act-latest`（與 GitHub runner 同源映像）；repo 副本 git init（置 scratch，不改原目錄）；以 `--eventpath` 注入 push／pull_request 事件：
   - push → check job 四 step 全綠（baseline 與修正版各跑一次）。
   - pull_request → deploy job 被 `if` 條件正確跳過（PR 只檢查、不部署）。
4. **deploy job moto 重放**（修正版指令原樣）：自修正版 deploy.yml 抽取三個 run step，vars 以模擬值取代、`AWS_ENDPOINT_URL` 指向 moto 5.2.7＋假 credentials：29/29 檔上傳、`--delete` 移除 stale 檔、HTML `max-age=300`＋`text/html; charset=utf-8`、資產 `max-age=604800`、invalidation `HR1OD9P6IN7CX` `Completed`（含新 wait step 實際通過）。演練後 moto server 已關閉、無殘留 bucket。
5. **文件更新**（全部插入式、不刪舊文）：README（部署節＋本機模擬節）、STATUS.md（1.67 UA11 註記＋總結條目）、VERIFY.md（第 10 節）。
6. **缺口寫清楚**（見四）：1.67 維持「部分」。

## 二、改了哪些檔

| 檔案 | 變更 |
|---|---|
| `hwyuan-site/.github/workflows/deploy.yml` | ＋concurrency 塊；最後 step 改名＋捕捉失效 ID＋wait 指令（check job 零更動、快取參數 604800／300 不變） |
| `hwyuan-site/README.md` | 「部署」節補失效等待與 concurrency 說明；「本機模擬步驟」節末補 UA11 段（act 重放＋moto 重放結果） |
| `hwyuan-site/STATUS.md` | 1.67 節補 UA11 輪註記；總結補 UA11 條目 |
| `hwyuan-site/VERIFY.md` | 新增第 10 節（UA11 驗證紀錄） |
| `docs/WORKPKG-UA11.md` | 本檔（新增） |

未動：`site/`、`diagrams/`、`terraform/`、`tools/`、`lab/`、`STATUS-MATRIX.md`、任何真實 AWS／GitHub 資源。演練產物（repo 副本、抽取 step、事件檔、腳本）全在 `~/.hermes/profiles/mian/cache/scratch/ua11/`（repo 外）。

## 三、是否通過驗證

| 驗證 | 結果 |
|---|---|
| deploy.yml `yaml.safe_load` | ✅ jobs＝check／deploy、concurrency 存在、deploy 5 steps |
| act push → check job（baseline＋修正版） | ✅ 4/4 step 全綠、`🏁 Job succeeded`（兩次） |
| act pull_request → deploy job | ✅ 正確跳過（`if` 條件為假；PR 只跑檢查） |
| moto：step01 資產 sync | ✅ 24 檔上傳、stale 被 `--delete` 移除 |
| moto：step02 HTML sync | ✅ 5 檔上傳 |
| moto：step03 失效＋等待 | ✅ invalidation `HR1OD9P6IN7CX` `Completed`、wait 通過 |
| moto：物件總數 | ✅ s3 29 ＝ 本地 29（html 5） |
| moto：快取標頭 | ✅ index.html `max-age=300`＋`text/html; charset=utf-8`；site.css `max-age=604800` |
| 清理 | ✅ moto server 關閉、無殘留 |

**判定：1.67 維持「部分」**——本地可驗證部分全數通過、workflow 補強完成；剩餘缺口全屬對外動作（下節）。無「失敗 3 次標待處理」項目。

## 四、缺口（對外動作阻塞）

| # | 缺口 | 阻塞原因 |
|---|---|---|
| 1 | push 到 main、觸發真實 Actions | 範圍禁止 push；本目錄非 git repo |
| 2 | OIDC 角色 `gha-site-deploy` 建立 | Lab 禁止建 IAM 角色；Lab 已中斷；信任／權限政策文件已備（README） |
| 3 | GitHub Variables 四項設定 | 需 repo 設定權限；實際值待 terraform apply 輸出 |
| 4 | Actions 部署紀錄觀察 | 依賴 1＋2＋3 |
| 5 | terraform apply／Cloudflare CNAME／ACM 新簽 | 對外動作（1.65 阻塞項，連帶 `SITE_BUCKET`／`SITE_DISTRIBUTION_ID` 無實際值） |

以上任一項完成前，1.67 無法升「完成」。

## 五、重放方法（供後續輪次復用）

```bash
# act（check job；repo 副本內執行）
act push --eventpath event-push.json -j check -P ubuntu-latest=catthehacker/ubuntu:act-latest

# moto（deploy job；先啟動 moto server 並建 bucket／distribution，vars 取代後逐 step 執行）
/tmp/motoenv/bin/python -m moto.server -p 5000 &
export AWS_ACCESS_KEY_ID=*** AWS_SECRET_ACCESS_KEY=*** AWS_ENDPOINT_URL=http://127.0.0.1:5000
bash deploy_step01.sh && bash deploy_step02.sh && bash deploy_step03.sh
```

腳本與事件檔位置：`~/.hermes/profiles/mian/cache/scratch/ua11/`（scratch 可能遭清理；本節方法可重建）。