# WORKPKG-CT — 文件 QA：WORKPKG 三段完整性檢查＋link-check 重跑（2026-12-16）

> 範圍：`docs/WORKPKG-*.md` 全數掃描（快照時點 84 檔；掃描期間其他工作包並行新增檔案，77→84）。
> 性質：**唯讀檢查＋本報告新增**。未刪除、未搬移、未修改任何既有檔案。
> 工具：Python 掃描脚本（標題等價分類）＋ `scripts/link-check.py` 重跑。

---

## 一、結論

1. **三段完整性（結論／證據／未解決事項，含等價標題）**：
   - ✅ 完整：**60 / 84**（标题直接命中或等價標題覆盖三要素）。
   - 🟡 有等價段落但未用標準標題：**24 / 84**（明細見§三；其中 **7 檔建議補標準標題**：AA、AY、BI、CJ、CK、V、Z）。
   - 🔴 硬性缺段（三要素完全無任何等價內容）：**0 檔**。
2. **空檔檢查**：0 個「只有標題沒有內容」的空章節。
3. **占位／重複檢查**：
   - 无 TODO／FIXME；23 檔含 "placeholder" 字樣者幾乎皆為**技術性正當用法**（IRSA role ARN placeholder、`REPLACE_*` 範本、CUDA placeholder Job），非文件占位。唯一例外：`WORKPKG-P.md:51` 有一條模板残留連結 `[path](docs/path)`（見§四）。
   - 同名標題：`WORKPKG-AA.md` 有三個 `### 驗證`，屬各任務小节各自標題，**非重复缺陷**；无其他重复。
4. **link-check 重跑**：全 repo 278 份 md、无效引用 **81 筆**；其中源頭為 WORKPKG 檔者 **45 筆**。经人工复核，**约半数为误报**（backtick 引用以 `docs/` 为解析基準，实际存在于 repo 根或 `lab/`、`hwyuan-gitops/`）；**真实缺口**见§四。
5. 总体判定：**WORKPKG 文件结构合格率良好（71% 標準合格、29% 等價合格、0% 硬性缺段）**；主要风险集中在 link-check 的真实断链（AY 的 8 笔脚本引用）与 7 档缺标准结论标题。

---

## 二、證據

### 2.1 掃描方法（可重跑）

- 脚本逻辑：逐档抽取 `##`／`###` 标题 → 以关键词等价类归类三要素：
  - 結論：結論／摘要／總表／總覽／驗收／判定／完成度／狀態
  - 證據：證據／驗證／實測／測試／指令足跡／重跑／清理確認／結果／輸出
  - 未解決事項：未解決／待辦／缺口／移交／後續／遗留／阻塞／交接／下一步／待拍板
- 另检查：空章节（标题下无内容）、占位词（TODO／TBD／FIXME／待補／XXX）、同名标题重复。
- 快照中间产物：`~/.hermes/profiles/mian/cache/scratch/wp_ct_final.json`（84 档逐档结果）。

### 2.2 完整名单（60 档，标准或等价标题三要素齐备，已逐档验证）

A、AB、AD、AF、AG、AK、AM、AN、AO、AP、AR、AS、AU、AX、AZ、B、BB、BC、BD、BE、BF、BG、BH、BK、BM、BN、BP、BQ、BR、BS、BU、BV、BW、BX、BY、C、CB、CC、CE、CG、CH、CI、CN、CQ、CU、D、DA、E、G、H、J、K、L、M、O、P、Q、S、U、X

（其余 24 档见§三；逐档 JSON：`~/.hermes/profiles/mian/cache/scratch/wp_ct_final.json`）

### 2.3 link-check 重跑记录

- 执行：`python3 scripts/link-check.py`（2026-12-16 15:00 CST）。
- 输出：`docs/LINK-CHECK.md`（脚本内建输出档，重跑即重写此档；本工作包未手改其他任何档案）。
- 计数：Markdown 档 278；已检查引用 28（連結）＋3330（backtick）；外部連結略过 1794；**无效引用 81**。

---

## 三、24 档「等价合格」明细（建议补标准标题者标 ⚠）

| 檔案 | 缺的标准要素 | 实际承担该要素的等价标题／内容 |
|---|---|---|
| AA ⚠ | 結論 | 开头「性質」声明＋「交付清單」（无总括结论段） |
| AE | 結論 | 「對 DoD 缺口的影響」＋「交付內容」 |
| AH | 證據 | 步骤 1–4 小节内嵌发现与修正明细 |
| AI | 結論 | 「三項工作包內容」含逐项状态 |
| AJ | 證據 | 「驗收自檢」＋「一、做了什麼」 |
| AQ | 證據 | 「總覽（5 項）」含逐项状态 |
| AV | 未解決事項 | 「④ Overhead 校準現況」「⑤ 清理與保留」含后续项 |
| AW | 未解決事項 | 「集群端發現的問題（需回補 repo／集群設定）」 |
| AY ⚠ | 結論、證據 | 「做了什麼」「產出」含结果，无总括摘要 |
| BA | 未解決事項 | 「其他觀察」含【不確定】与 Kyverno 健康问题 |
| BI ⚠ | 結論、證據 | 任务 1–5 小节各含状态与实测 |
| BO | 證據 | 「四、驗收 self-check」 |
| CF | 未解決事項 | 「发现／注記」＋「Rollback（如需）」 |
| CJ ⚠ | 結論 | 「交付內容」＋「測試證據」（无总括结论） |
| CK ⚠ | 結論 | 「產出檔案」＋「實測結果」（无总括结论） |
| CM | 結論 | 「盤點結果（2026-12-16 實測）」 |
| CV | 證據 | 「2. 方法與產出」＋「3. 驗收對照」 |
| I | 結論 | 「七項任務現況與處置」 |
| N | 證據 | 「五、部署事實（來源 `lab/SITE-STATE.md`）」 |
| R | 證據 | 「總覽（R 節 17 項）」＋「本包補缺記錄」 |
| T | 結論 | 「二、最終統計（第四版）」＋「一、執行步驟與結果」 |
| V ⚠ | 結論、未解決事項 | 最弱：无 ## 级结论；各任务段内有「**未解決**：」bullet；开头引言含測試基線 240 passed |
| W | 證據 | 「三、驗收 self-check」 |
| Z ⚠ | 結論 | 「四、測試匯總」属證據；无结论段 |

---

## 四、link-check 真实缺口（人工复核后）

**误报（目标实际存在，仅解析基準问题）**：`kata.yaml`／`platform/runtimeclasses/kata.yaml`（实存于 `hwyuan-gitops/`）、`~/hwyuan/lab/ARGO-ESO-TEST.md`、`~/hwyuan/lab/CLUSTER-PLATFORM-INSTALL.md`（实存于 `lab/`）、`WORKPKG-BK.md`（检查时点后已由并行工作包建立）。

**真实缺口（建议后续工作包处理，本包不改档）**：

1. `docs/WORKPKG-AY.md`（8 笔）：`ay-chaos-monitor.sh`、`ay-chaos-monitor2.sh`、`ay-stress.py`、`ay-stress-30080/81/90.json` — 全 repo `find` 无对应档案，脚本疑未入库。
2. `hwyuan-infra/_aws-preflight.md`：被 `hwyuan-infra/README.md:74`、`STATUS.md:4`、`docs/WORKPKG-P.md:52` 引用但不存在。
3. `docs/WORKPKG-P.md:51`：模板残留連結 `[path](docs/path)`（文件占位，建议移除或改为实际路径）。
4. `docs/WORKPKG-AZ.md:36`、`docs/WORKPKG-AX.md:49`：引用 `~/.hermes/.../scratch/` 暂存路径（ ephemeral，建议改存 repo 内或删除引用）。
5. `docs/WORKPKG-BM.md:6`：`~/hwyuan/lab/ARGO-ESO-TEST.md` 写法含 `~`，解析失败（目标实存，建议改相对路径）。

---

## 五、未解決事項

1. **档案数仍在增长**：扫描期间 77→84（CB、CQ、CU、CV、CF、DA 等为并行工作包新增）；本报告数字以 2026-12-16 15:00 快照为准，最终结案前建议重跑一次扫描确认增量档案。
2. **7 档建议补标准「結論」标题**（AA、AY、BI、CJ、CK、V、Z）：内容实质存在，仅标题不合规；属编辑动作，超出本包唯读范围。
3. **§四真实断链 5 类**：需由对应 owner 工作包补档或修引用（AY 脚本入库、`_aws-preflight.md` 补档或改引用、P 档模板残留清除）。
4. **link-check 解析基準**：backtick 引用统一相对源档目录解析，导致 repo 根／`lab/` 路径大量误报；建议后续给 `scripts/link-check.py` 加多基准解析（本包未改脚本）。
5. `docs/LINK-CHECK.md` 因重跑被脚本重写（脚本内建行为），若需保留旧版请自备份取回。