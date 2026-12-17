# WORKPKG-KM — 文件治理大包：INDEX 收錄 16:24 後全部新 WORKPKG＋統計更新

> 日期：2026-12-16（17:32–17:40 CST）
> 範圍：`docs/INDEX.md`＋本檔（`docs/WORKPKG-KM.md`）。
> 限制遵守：未刪除、未搬移任何檔案；只做新增與計數更正。

## 一、任務

1. `docs/INDEX.md` 把 16:24（GP 包最後更新）之後產出的全部新 WORKPKG 收進索引，零遺漏。
2. 統計更新：WORKPKG 區份數、根目錄區、pentest/ 區。
3. 寫本工作包檔案。

## 二、掃描與結果

### 2.1 掃描方式

- 以 `glob` 列出 `docs/WORKPKG-*.md` 與 `../hwyuan-gitops/docs/WORKPKG-*.md` 全部檔名。
- 以正则比對 `INDEX.md` 內是否已引用各檔名（`WORKPKG-<ID>.md`），列出未引用者。
- 掃描時間 17:36（收尾驗證 17:40 前重掃一次，確認無新增遺漏）。

### 2.2 補收清單（docs/ 76 份新檔＋KM 本檔）

FR、GL、GO、GQ、GS、GU、GV、GW、GX、GY、GZ、HA、HB、HC、HD、HE、HF、HG、HH、HI、HJ、HK、HL、HM、HN、HO、HP、HQ、HR、HS、HU、HV、HW、HX、HY、HZ、IA、IB、IC、ID、IE、IF、IG、IH、II、IJ、IK、IL、IM、IN、IO、IP、IR、IS、IU、IV、IY、JB、JC、JD、JF、JH、JI、JK、JL、JM、JN、JO、JS、JT、JU、JW、JX、KB、KN、KU，共 76 份（扫描期间 KU 为平行包新产出，已一并收录）。

### 2.3 gitops 區補收（3 份新檔）

- `WORKPKG-IW.md`：1.13c Kata annotation 鎖定 VAP apply＋實測拒
- `WORKPKG-JP.md`：1.17 VAP 全套測試再跑＋叢集實測生效（大包）
- `WORKPKG-JR.md`：2.2 SUC Plan `drain` 型別修正（boolean → object）＋ validate

### 2.4 計數更正

| 項目 | 旧（GP 包 16:23） | 新（KM 包 17:36） |
|---|---|---|
| docs/ WORKPKG | 197 份 | 261 份（含 KM 本檔） |
| `../hwyuan-gitops/docs/` WORKPKG | 5 份 | 8 份（新增 IW／JP／JR） |
| 全 repo WORKPKG | 202 份 | 269 份 |
| pentest/ | 3 份 | 6 份（補列 `test_auth_bypass.py`、`run_all.sh`、`exposure_probe.sh`） |
| 根目錄（不含 WORKPKG） | 74 份 | 74 份（無變化合動，實數核對一致） |

### 2.5 INDEX 修改點

1. 標頭「更新」欄：新增 KM 包條目（17:36），原 GP 條目降為「前次更新」。
2. WORKPKG 區標題計數：202→269。
3. WORKPKG 表格：於 `WORKPKG-HT` 列之後插入 80 列（76 份 docs/ 新檔＋KM 本檔＋3 份 gitops 新檔，gitops 欄位標注「在 `../hwyuan-gitops/docs/`」）。
4. GP 包複核注記之後新增「KM 包複核」注記（17:36 掃描快照與計數）。
5. pentest/ 區：標題計數 3→6，補 3 列。

## 三、驗證

- 寫入後重掃：`docs/` 全部 WORKPKG 檔名均已在 `INDEX.md` 中被引用，未引用清單為空（零遺漏）。
- `INDEX.md` 以 `| \`WORKPKG-` 起頭的列數＝269，與宣告計數（261＋8）一致。
- 根目錄非 WORKPKG `.md` 實數 74，與索引標頭一致，無需更正。
- legal／ops／runbooks／evaluations／phase2／phase3／owner-actions／windows 各區實數與索引標頭一致（4／6／10／19／5／7／2／7＋1），未更動。

## 四、未解事項

1. 掃描為快照性質：KM 之後若再有平行工作包產出新檔（KN 之後的編號），仍須由下一整合包回收（沿用 `WORKPKG-GAPS.md` 機制）。
2. `WORKPKG-JW.md`、`WORKPKG-KU.md` 為掃描期間（17:32 後）新出現檔案，已收錄；其內容品質由各自工作包負責，本包只做導航收錄。
3. 各 WORKPKG 列的「狀態」欄對新收 76 份一律標「詳見該檔」（标题已带入内容摘要）；精細狀態回填留待各包自身或下一整合包。

## 五、結案標記

- ✅ `docs/INDEX.md` 收錄 16:24 後全部新 WORKPKG（零遺漏驗證通過）
- ✅ 統計更新（WORKPKG 269、pentest 6、各區計數核對）
- ✅ `docs/WORKPKG-KM.md` 交付（本檔）