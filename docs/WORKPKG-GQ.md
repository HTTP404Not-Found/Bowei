# WORKPKG-GQ：BL-068 — import.sh 擴充：Cloudflare NS 委派 ×12＋ACM 驗證 CNAME ×2 收編

> 日期：2026-12-16（臺北時間）｜狀態：完成（修改 `hwyuan-infra/terraform/dns/import.sh`＋新增本檔；**未執行任何 terraform import／plan、未寫入 AWS／Cloudflare**）
> 範圍：`hwyuan-infra/terraform/dns/import.sh`（修改）、`docs/WORKPKG-GQ.md`（本檔，新增）。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。

## 一、結論

1. **`import.sh` 由 7 條擴充為 21 條 import 指令**：新增 `cloudflare_record.ns_delegation["<sub>|<0-3>"]` ×12（apps／tcp／node 各 4 筆 NS 委派）與 `cloudflare_record.acm_validation["console.hwyuan.uk|<驗證記錄名>"]` ×2（console／admin，BB 文件中寫入 Cloudflare 的兩筆），補齊 WORKPKG-EJ 刻意排除、WORKPKG-GD #4 所列 16 筆未收編記錄中的 14 筆 Cloudflare 側記錄。
2. **record id 不手抄**：執行期向 Cloudflare API 唯讀 GET 查詢（`dns_records?type=NS&name=<子網域>`、`dns_records?type=CNAME&name=<驗證記錄名>`），比對 content（去尾點、不分大小寫）取 id；token **只從環境變數 `CLOUDFLARE_API_TOKEN` 讀取**，不寫檔、不回顯。無 token 時 dry-run 降級：印出 5 條 curl 查詢指令提示，record id 以 `<cf-record-id>` 佔位；`--execute` 缺 token 直接 exit 1（不觸碰 terraform）。
3. **NS key 索引順序以 `terraform.tfstate` 的 `name_servers` 實際順序為準**（模組 for_each key＝`"<sub>|<idx>"`，idx 為 `aws_route53_zone.delegated[sub].name_servers` 位置；BB 表格順序與 state 順序不同——BL-066——故 BB 僅為 fallback 且印 WARN）。
4. **修正 WORKPKG-GD 未解決事項 #1**：`-var-file=` 移至 ADDR ID 之前（21 條指令全部套用）。
5. **新增 `--no-cf` 選項**（只收編 Route 53 zone／ACM）；`--help` 更新；execute 模式分兩階段：Phase 1 Route 53 zones＋ACM → Phase 2 Cloudflare 記錄（zone／憑證收編後**重新解析**，反映 state 實際順序，呼應 GD #2 for_each 取 computed 屬性的限制）；execute 時自動將 `TF_VAR_cloudflare_api_token` 由 `CLOUDFLARE_API_TOKEN` 匯出（僅記憶體，供 terraform cloudflare provider）。
6. **明確範圍外**：apps 憑證的 Route 53 驗證 CNAME（`_b9f6…apps.hwyuan.uk`，GD #4 第 16 筆）屬 Route 53 記錄非 Cloudflare，且模組有 GD #5 重複記錄瑕疵（兩個 for_each key 共用同一記錄）、import id 格式 README 標註【不確定】——不納入腳本，見未解決事項 #2。

## 二、證據

| 驗收項 | 結果 |
|---|---|
| `bash -n import.sh` | 通過（exit 0） |
| dry-run（無 token） | 通過：印出 **21 條**指令（原有 7＋新增 14）＋5 條 curl 查詢指令提示；`<cf-record-id>` 佔位 14 處 |
| dry-run（有 token，環境變數已設） | 通過：21 條指令、**0 佔位**（14 筆全為 CF API 真實 record id，唯讀 GET，無任何寫入） |
| 映射獨立核對 | 通過：Python 腳本另行查 CF API＋讀 state，按（記錄名, content）核對腳本輸出之 id，**正確 14／14、錯誤 0** |
| `--no-cf` | 通過：僅 7 條指令，`cloudflare_record` 出現 0 次 |
| `--execute` 缺 token 防呆 | 通過：exit 1、印 ERROR、未觸碰 terraform |
| state 未動 | `terraform.tfstate` serial 5、mtime 2026-12-16 16:00（與本包開始前一致） |
| CF zone id 解析 | `9e29dba065c1687ac5da88dca57c0ff2`，來源 `docs/WORKPKG-BB.md`「zone（id …）」（fallback：環境變數 `CF_ZONE_ID`、`terraform.tfvars.example`） |
| 簡體字殘檢 | 通過：無簡體字殘留（繁體中文台灣用字） |
| 金鑰檢查 | 通過：腳本與本檔無任何 token／密鑰值；腳本內 32-hex 字串僅為 BB 文件既有之 ACM 驗證記錄名（公網 DNS 記錄，非金鑰）；dry-run 提示之 curl 指令以 `$CLOUDFLARE_API_TOKEN` 變數名表示 |

關鍵映射範例（state `name_servers` 順序 → CF record id，dry-run 實測輸出）：

| terraform 位址 | NS／記錄 | Cloudflare record id |
|---|---|---|
| `cloudflare_record.ns_delegation["apps|0"]` | ns-1520.awsdns-62.org | `589d239aec99b246a20021c529df3ee2` |
| `cloudflare_record.ns_delegation["apps|1"]` | ns-1789.awsdns-31.co.uk | `f027db162cc2795ecd0bd91a888598c9` |
| `cloudflare_record.ns_delegation["apps|2"]` | ns-466.awsdns-58.com | `7b8a5af125866de05c2ef5fdb9369de1` |
| `cloudflare_record.ns_delegation["apps|3"]` | ns-866.awsdns-44.net | `5a3eaebe90787d8ae8cb7c691f8d11b0` |
| `cloudflare_record.acm_validation["console.hwyuan.uk|console.hwyuan.uk"]` | `_4adcf37b….console.hwyuan.uk` | `8cd02bf183d6e828a33d959f312e797a` |
| `cloudflare_record.acm_validation["console.hwyuan.uk|admin.hwyuan.uk"]` | `_975f8eac….admin.hwyuan.uk` | `1d4ac76f92dcff62392667c1dd32d313` |

（tcp／node 各 4 筆同法由 state 順序解析，完整 21 條以 `bash import.sh`（有 token）dry-run 輸出為準。）

開發過程修正兩處腳本缺陷（皆未達 3 次失敗）：REPO_ROOT 層級（`../..`→`../../..`，BB 文件路徑）、execute 模式 `CF_CMDS` 未初始化即被輸出段引用（unbound variable）。

## 使用方式（給後續執行者）

```bash
cd hwyuan-infra/terraform/dns
terraform init                                   # 若尚未 init
export CLOUDFLARE_API_TOKEN=…                    # 只經環境變數，勿寫入檔案
bash import.sh                                   # dry-run：21 條指令（有 token 時解析真實 id）
bash import.sh --no-cf                           # 只收編 Route 53 zone／ACM（7 條）
bash import.sh --execute                         # 實際收編（Phase 1→Phase 2）
terraform plan -var-file=terraform.tfvars.example  # 確認差異收斂
```

## 三、未解決事項

1. **execute 未實跑**【不確定】：本包僅完成腳本與 dry-run 驗證。14 筆 Cloudflare import 在 GD #2（for_each 取資源 computed 屬性、部分 state 下 Terraform 拒收）情況下是否全數被收，須以 `--execute`＋`terraform plan` 實測；`aws_acm_certificate_validation` ×2 預期失敗（GD #3／BL-067，provider 不支援 import），腳本已於完成回報中標註屬預期。
2. **apps 憑證的 Route 53 驗證 CNAME 未納入**（GD #4 第 16 筆，`_b9f6f039….apps.hwyuan.uk` → zone `Z02622313PJERHS2R12NW`）：屬 Route 53 記錄（非 Cloudflare API 可查），且模組 `local.acm_validation` 對 apps 憑證產生兩個 for_each key 共用同一記錄（GD #5 重複記錄瑕疵）、import id 格式 README 標註【不確定】；待模組瑕疵修正後另行處理。
3. **console 驗證 FQDN 雙後綴瑕疵未修**（GD #5：`_4adcf….console.hwyuan.uk..hwyuan.uk`，源於 `main.tf` 的 `"${v.name}.${var.parent_domain}"`）：本包範圍不含 `main.tf`；import 收編後 plan 可能顯示 FQDN 差異，需修模組後再 apply。
4. **BB 表格 NS 順序與 state `name_servers` 順序不一致**（BL-066）：腳本以 state 順序為準；若 terraform.tfstate 不存在或無 zone 資源，fallback 至 BB 順序並印 WARN，此時 key 索引可能錯誤，須以 state／plan 覆核。
5. **INDEX.md／BACKLOG.md 未更新**：本包範圍僅 `import.sh`＋本檔；`docs/BACKLOG.md` BL-068 列狀態與 `docs/INDEX.md` WORKPKG 區補列，留待下一整合包處理（承 WORKPKG-GJ 未解決事項 #4 慣例）。
6. **承前未解決事項**：tags 政策待拍板（GD #6，import 後 plan 會顯示 zone tag 新增）；Learner Lab 期限（BB #5，labs 重置收編資源一併消失）；憑證區域（BB #2／BL-069，若最終 ALB 不在 us-east-1 需另建憑證）。