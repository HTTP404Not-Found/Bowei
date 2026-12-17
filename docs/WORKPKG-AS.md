# WORKPKG-AS — STATUS-MATRIX 第六版整合＋結案報告 v4（2026-12-16）

> 性質：回收整合包（不產出 repo 程式碼）。可寫範圍：`STATUS-MATRIX.md`、`docs/結案報告-v4-2026-12-16.md`、本檔。未改其他檔、未寫金鑰、未做對外動作。

## 一、輸入盤點

- `STATUS-MATRIX.md` 第五版：166 列（完成 5／部分 123／未開始 35／本機無法 3）。
- `docs/` WORKPKG 共 46 份（至 BB）；本轮回收 Wave 2 之 25 包：V、W、X、Y、Z、AA、AB、AD、AE、AF、AG、AH、AI、AJ、AK、AM、AN、AO、AQ、AR、AU、AV、AW、AX、BB。
- 新證據檔：`lab/RECOVERY.md`（AB）、`lab/CLUSTER-PLATFORM-INSTALL.md`（AU）、`lab/DNS-CLOUDFLARE.md`（BB）、`docs/phase2/`、`docs/evaluations/` 新評估（W）、`docs/EXPOSURE-SCAN.md`（AX）。
- **注意**：【WORKPKG-BC】檔不存在（find／grep 雙重確認）；1.17a 僅能補 AX 之 VAP 集群複驗註記。

## 二、方法

1. python regex `^\|\s*([0-9]+(?:\.[0-9]+)?[a-z]?)\s*\|` 解析矩陣（須含 `[a-z]?` 後綴，否則漏 11 列）→ 166 列確認。
2. 逐份 WORKPKG 掃描狀態判定行與 DoD 對照（`plan/docs/tasks.md`），僅採計「已驗證事實」；repo 層未套用之骨架依原則記「部分」不記「完成」。
3. 以結構化替換（split('|') 定位狀態欄與備註欄）寫入第六版，避免手改誤傷；統計表以計數器重算後回填。
4. 附錄節點表舊公網 IP 同步為 AB 恢復後新 IP。

## 三、產出與驗證

| 項目 | 結果 |
|---|---|
| `STATUS-MATRIX.md` 第六版 | 166 資料列 ✓；統計：完成 8／部分 143／未開始 12／本機無法 3＝166 ✓ |
| 狀態變更 | 升完成 3（1.24、1.34、1.50）；未開始→部分 23；僅補註記 63；共觸及 89 列 |
| `docs/結案報告-v4-2026-12-16.md` | 已建立（統計、環境變化、變更明細、缺口、驗收） |
| 本檔 | 已建立 |
| 複核 | 重新解析檔案確認 166 列與計數一致；舊 IP 僅存於歷史敘述（標注保留） |

## 四、判定原則備忘

- 「完成」僅給已有集群或本機實測證據者（1.24 chart 測試、1.34 AK 本機驗收、1.50 AU＋AW 實測）。
- 0.14 不升完成：BB 委派做法（Cloudflare API）與 DoD「Terraform＋Cloudflare provider」不符，且 zone 內無記錄。
- 0.14a 不升完成：ACM 已 ISSUED，但 DoD 亦要求 console／admin CNAME 指向 ALB（1.6 未實作）。
- 3.3 不升完成：9/9 代表映像全 Running，但「前 100 名＋五來源＋≥15 抽樣」未達。
- 2.13–2.16／2.20／2.21 等僅評估文件者記「部分」（文件交付屬實、實作未做），與 2.12 staging 先例一致。
- 【不確定】項如實標記（1.13b TCG、2.19 探針形式、1.50 Kata metrics）。

## 五、未解決事項（移交後續工作包／使用者決策）

1. 0.25 CNI 決策（canal→Calico）後重測 1.19a GNP enforcement 與 3.1 連線層隔離。
2. 1.5／1.7 NLB＋ALIAS 落地後回填 BB 之空 Route 53 zone。
3. 1.40 真實 exec／SPDY、1.38 真實 Argo CD client 接線。
4. Kyverno 副本 Pending 之節點容量問題。
5. 【WORKPKG-BC】是否存在於其他位置（本 repo 內確認不存在）。
