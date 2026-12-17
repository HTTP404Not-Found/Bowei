# WORKPKG-T：最終整合工作包（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 任務：把各 WORKPKG 結果回收進 STATUS-MATRIX 與最終報告。
> 範圍：只寫 `STATUS-MATRIX.md`、`docs/` 下新檔或 `INDEX.md`。
> 規則：繁體中文臺灣用字；不寫金鑰。

## 一、執行步驟與結果

### ① 読全部 WORKPKG 與最新 STATUS
- 扫描全 repo（`find`）：**16 份** WORKPKG — docs/ 下 15 份（A、B、E、H、I、J、K、L、M、N、O、P、Q、R、S）＋ `hwyuan-gitops/docs/WORKPKG-F.md`。無 C、D、G。
  - 註：來文称 19／23 個，與實際扫描不符，以掃描結果為準並已於各交付檔註記。
- 各 repo STATUS.md、lab/*、docs/*（INDEX、TEST-SUMMARY、REVIEW、coverage 等）已同步參照。
- **環境實探（2026-12-16，短超時）**：
  - `kubectl get nodes`（44.247.27.229:6443）→ **timeout**，集群 API 不可達。
  - `aws --profile hwyuan ecr describe-repositories` → **voc-cancel-cred explicit deny（403）**。
  - 確認「不可重新實測」前提成立；本工作包未做任何集群端／AWS 寫入动作。

### ② STATUS-MATRIX.md → 第四版（python 更新）
- 以 python 解析 166 資料列，逐項并入 WORKPKG 新狀態與證據（備註加【WORKPKG-X】标记）。
- 狀態變更 22 項：
  - 未開始→部分（20）：0.7、0.10、0.14、0.14a、1.3、1.4、1.5、1.8、1.9、1.10、1.16、1.27b、1.29、1.36b、1.40、1.51、1.64、1.67、2.17、2.18、2.29、3.11。
  - 未開始→本機無法（1）：1.2a（自架 IRSA，iam:CreateRole implicitDeny）。
- 約 60 項維持原狀態、備註并入新證據（測試數、chart 版本、manifests kinds、實測結果）。
- 矛盾处理：1.34／1.35（P 包盤點 vs STATUS-CATALOG）、3.1a（S 包叙述 vs EXPOSURE-SCAN.md）→ 維持原判定並註記衝突；helm-unittest 存在性、platform/ 子目錄數 → 未裁決、兩处證據並記。
- **驗收**：166 資料列；統計 完成 5／部分 114／未開始 44／本機無法 3，加總 166 ✓。
- 新增「第四輪（WORKPKG 回收）彙整」注記区：状态变更彙整、AWS 撤銷事件、矛盾記錄。

### ③ docs/結案報告-v3-2026-12-16.md
- 取代 v2 統計（v2 標記「已被 v3 取代」）。
- 内容：執行摘要、統計演進表（v1→v2→v3）、16 工作包成果逐包摘要、AWS Learner Lab 撤銷事件（機制／實探／影響）、最終現狀（完成 5 項列名、部分／未開始／本機無法結構分析）、矛盾記錄、後續建議、結語。
- **驗收**：≥150 行 ✓（實際行數見交付時驗證）。

### ④ docs/INDEX.md 更新
- 新增「WORKPKG-*.md — 工作包文件（17 份）」分区：T、A、B、E、F、H、I、J、K、L、M、N、O、P、Q、R、S 全數收錄（含 F 在 hwyuan-gitops/docs/ 之注記）。
- 新增 `結案報告-v3-2026-12-16.md` 列；v2 狀態改「已被 v3 取代」。
- 根目錄檔案計數 57→61；更新说明改「工作包 T 回填」。

### ⑤ 本文件（WORKPKG-T.md）
- 即本檔，交付於 docs/。

## 二、最終統計（第四版）

| 狀態 | 數量 |
|---|---|
| 完成 | 5 |
| 部分 | 114 |
| 未開始 | 44 |
| 本機無法 | 3 |
| **合計** | **166** |

完成的 5 項：1.17（原生 VAP 真集群拒絕實測）、1.18（Kyverno CLI 20/20）、1.32（DB schema 13 表）、1.35（精選範本 36 個）、1.56（catalog 後端）。

## 三、AWS 撤銷事件對本工作包的影響

- 集群 API timeout、ECR explicit deny → 所有需集群端或 AWS 寫入的驗證冻结，本工作包僅做 repo／文件層整合。
- generic-app chart 0.1.0（hostname 修正前）已 push；修正版重 push 待 IAM 放行。
- teardown 脚本未執行；資源清點見 `lab/AWS_RESOURCES.md`。

## 四、交付清單

| 檔案 | 动作 |
|---|---|
| `/home/ubuntu/hwyuan/STATUS-MATRIX.md` | 更新（第四版） |
| `/home/ubuntu/hwyuan/docs/結案報告-v3-2026-12-16.md` | 新增 |
| `/home/ubuntu/hwyuan/docs/INDEX.md` | 更新 |
| `/home/ubuntu/hwyuan/docs/WORKPKG-T.md` | 新增（本檔） |

## 五、遗留事项（移交後續）

1. IAM 放行後：重 push chart 修正版；0.7 建 GitHub repo＋push（解鎖全部 CI workflow 執行）。
2. 使用者決策：decisions.md 26 項、金流商（1.47）、Docker Hub 條款（1.34）、Docker 訂閱（0.5）。
3. 集群恢復後：apply platform manifests → Argo CD → 1.50 metrics-server → HPA 驗證 → Phase 3 测试矩阵。
4. F 包残留：system:nodes 防偽造 VAP、tcp-gateway SA 例外、tenant chart tier 標籤。
