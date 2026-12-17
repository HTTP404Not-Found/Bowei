# 工作包 U：回收 WORKPKG-C／D／G 缺漏（2026-12-16）

> 任務：WORKPKG-T 掃描時只看見 16 份 WORKPKG（漏了 T 掃描後才寫出的 `docs/WORKPKG-C.md`、`docs/WORKPKG-D.md`、`docs/WORKPKG-G.md`）。本包將三包結果回收進 STATUS-MATRIX（第五版）與結案報告，並裁決第四版遗留矛盾。
> 範圍：只寫 `STATUS-MATRIX.md`、`docs/INDEX.md`、`docs/結案報告-v3-2026-12-16.md`、本檔。
> 環境限制：AWS Learner Lab 憑證已撤（`voc-cancel-cred` explicit deny）、集群 API timeout——**本包未呼叫 aws CLI 或 kubectl**，全部只做本機檔案層；所有判定基於 repo／docs 證據與本機唯讀指令（`ls`、`helm plugin list`、`find`）。
> 全域規則：繁體中文臺灣用字；不寫入金鑰、密碼、權杖；不做對外動作。

## 一、執行步驟與結果

### ① 確認 WORKPKG 總數與閱讀来源
- `ls docs/WORKPKG-*.md` → docs/ 下 19 份（A、B、C、D、E、G–T）＋`hwyuan-gitops/docs/WORKPKG-F.md` → **全 repo 共 20 份（A–T）**。
- 詳讀 WORKPKG-C.md、WORKPKG-D.md、WORKPKG-G.md、WORKPKG-R.md、WORKPKG-T.md 与 STATUS-MATRIX.md（第四版，166 列）。

### ② STATUS-MATRIX.md → 第五版（python 更新）
- 以 python 解析 166 資料列，逐項并入 C／D／G 結果（備註加【WORKPKG-C】【WORKPKG-D】【WORKPKG-G】標記），共更新 30 列。
- **狀態變更 9 項（未開始→部分）**：
  - C 包：0.21、0.22（程式碼層完成、未 apply）、0.25、0.26、0.27（決策定案）。
  - D 包：1.12（kata-deploy 4.4.0 repo 端完成）、1.13d（官方 chart 内建 overhead 起點）。
  - 矛盾修正：1.50（CHART-TEST.md 記 metrics-server 已裝、HPA 曾回指標）、1.63（WORKPKG-M 已实作 `app/compose/page.tsx`）。
- **維持原狀態但并入證據**：0.3、0.20、1.11、1.55（C）；1.13、1.13a、1.13b、1.13c、1.14、1.15（D，集群端 BLOCKED）；1.19、1.19a、1.58、1.59、1.60、1.61（G，集群端全 BLOCKED）；1.34、1.35、3.1a（裁決，見下）。
- 新增「第五輪（WORKPKG-U）彙整」注記区（含 C／D／G 統計与矛盾裁決）。
- **驗收**：python 正則清點 166 資料列、無重复 id；統計 完成 5／部分 123／未開始 35／本機無法 3，加總 166 ✓。

### ③ 矛盾裁決（重查證據後挑定）
| 矛盾 | 重查證據 | 裁決 |
|---|---|---|
| 1.34／1.35：P 包盤點「未開始」vs STATUS-CATALOG | `hwyuan-portal/backend/STATUS-CATALOG.md`：1.35 有 pytest 實跑輸出（36 範本、70 passed）；1.34 router 未接線、快取在記憶體 | 1.34 部分、1.35 完成；P 包盤點屬誤記 |
| 3.1a：S 包「已複掃收尾」vs EXPOSURE-SCAN.md | `docs/EXPOSURE-SCAN.md`：掃描源 IP 在 SG 6443／9345 允許清單內、複掃待做 | 維持部分；S 包敘述不採 |
| helm-unittest 存在性：QA F6「不存在」vs WORKPKG-H「v1.3.0」 | 本機 `helm plugin list` → unittest **1.3.0 已安装**；charts 內 6 個 `*_test.yaml` | **存在**；F6 為時點較早資訊 |
| platform/ 子目錄數：QA F5 記 15、WORKPKG-E 記 18 | 本機 `ls hwyuan-gitops/platform/ \| wc -l` → **19**（D 包新增 kata-deploy/） | 以 19 為準；15／18 属较早時點 |
| 1.63：frontend STATUS「1-D 未做」 | `hwyuan-portal/frontend/app/compose/` 與 `.next` build 產物存在（WORKPKG-M 交付） | 未開始→部分 |
| 1.50：矩陣記「未裝 metrics-server」 | `lab/CHART-TEST.md`：rke2-metrics-server 存在、`kubectl top` 正常、HPA 曾回 0%→30%／70% | 未開始→部分 |

### ④ docs/結案報告-v3-2026-12-16.md 增補
- 檔首加「2026-12-16 第五版補充」注記（回收 20 包、總表以第五版為準）。
- 統計改第五版（完成 5／部分 123／未開始 35／本機無法 3）；統計演進表加 v3.1 列。
- 第三節改「20 包」，新增 WORKPKG-C／D／G 三段；附錄 A 加 C、D、G、U 四列；第六節改寫為「矛盾記錄與裁決」（7 項，含 WORKPKG 數量澄清）。

### ⑤ docs/INDEX.md 更新
- WORKPKG 分区 17→21 份：收錄 C、D、G 与 U（本檔）；注記改「T 包掃描時 16 份，第五版確認 20 份」。
- 結案報告 v3 列加「第五版補充」說明；檔首更新說明改「工作包 U 回填」。

### ⑥ 本文件（WORKPKG-U.md）
- 即本檔，交付於 docs/。

## 二、最終統計（第五版）

| 狀態 | 數量 |
|---|---|
| 完成 | 5 |
| 部分 | 123 |
| 未開始 | 35 |
| 本機無法 | 3 |
| **合計** | **166** |

## 三、C／D／G 回收重點摘錄

- **C**：0.3 定案文件完成（RKE2-FINAL-DECISION.md，关键定案「任何環境不设 node-external-ip」）；0.20／0.21／0.22 正式化 Terraform validate 通過但未 apply；1.55 曾實測 4 節點 Ready＋NodePort 全 200，HPA 測試資源遭控制節點失聯中斷（残留 `demo/whoami-hpa-test`＋`loadgen` 待清理）；0.23／0.24 BLOCKED。
- **D**：1.12 repo 端完成（官方 4.4.0 chart 渲染、kustomize build 通過 7 資源）；重要发现：4.x default RC handler 為 `kata-qemu-runtime-rs`，與 `platform/runtimeclasses/kata.yaml` 的 `handler: kata` 衝突且同名互打（属 2.17／E 包範圍，未改）；1.13 系列集群端 BLOCKED。
- **G**：chart 層 1.19／1.58／1.61 完成（helm unittest 32／32、lint 通過）；1.59／1.60 部分；集群端 6 項全 BLOCKED；移交 `dependencyWait.image` 佔位、examples ECR 佔位 digest、`traefikNamespaces` 與集群不符三項。

## 四、交付清單

| 檔案 | 动作 |
|---|---|
| `/home/ubuntu/hwyuan/STATUS-MATRIX.md` | 更新（第五版：C／D／G 並入＋矛盾裁決） |
| `/home/ubuntu/hwyuan/docs/結案報告-v3-2026-12-16.md` | 更新（第五版補充） |
| `/home/ubuntu/hwyuan/docs/INDEX.md` | 更新（WORKPKG 分区 21 份） |
| `/home/ubuntu/hwyuan/docs/WORKPKG-U.md` | 新增（本檔） |

## 五、驗收對照

- [x] STATUS-MATRIX 仍 166 資料列、統計加總 166（python 正則清點：5／123／35／3）。
- [x] C／D／G 每項皆有註記（【WORKPKG-C】×11、【WORKPKG-D】×8、【WORKPKG-G】×6，另 1.50／1.63 以【WORKPKG-U】標記裁決來源）。
- [x] 矛盾修正：1.34／1.35、3.1a、helm-unittest、platform/ 目錄數皆已裁決并保留注記；1.63／1.50 已更新。
- [x] 結案報告與 INDEX 已更新；WORKPKG-U.md 存在。
- [x] 未呼叫 aws CLI／kubectl；未改範圍外檔案；無金鑰写入。

## 六、遗留事项（移交）

1. 集群恢復後：清理 C 包 HPA 測試資源、補跑 scale-up；apply kata-deploy 前先解决 handler 衝突（D 包发现③）；G 包集群驗收（ns `pkg-g`＋真實映像）。
2. 2.17／E 包：回填 `platform/runtimeclasses/kata.yaml`（handler 命名與重复定義）。
3. frontend STATUS.md「1-D 未做」段落属 WORKPKG-M 前舊資訊，属 M 包範圍未改（本包只改矩陣與報告）。
4. WORKPKG-P 盤點表 1.34／1.35「未開始」誤記、WORKPKG-S 3.1a「已複掃收尾」敘述：原檔未改（不在本包範圍），裁決已記録於矩陣与報告第六節。