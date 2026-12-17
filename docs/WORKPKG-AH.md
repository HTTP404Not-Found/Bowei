# 工作包 AH：Phase 3 混沌／壓測／DR 設計一致性檢查＋3.10 cost-model 重算＋3.12 launch-checklist 狀態更新

> 執行日期：2026-12-16｜執行者：subagent（工作包 AH）
> 範圍：`docs/phase3/`、`docs/cost-model.md`、本檔。未改 `STATUS-MATRIX.md`、`docs/INDEX.md`。
> 環境：無 AWS／叢集操作；計算用 python；所有價格標【推定】者沿用 `docs/cost-model.md` 既有約定。

---

## 1. 腳本路徑檢查表（步骤 2）

文件引用的腳本全數存在，語法檢查全數通過（`bash -n` 對 .sh、`node --check` 對 .js）。**無需新增腳本。**

| 文件 | 引用腳本 | 存在 | 語法檢查 | 執行狀態 |
|---|---|---|---|---|
| `docs/phase3/chaos-tests.md` §3.5 | `hwyuan-operators/tests/chaos-control-node.sh` | ✅ | `bash -n` OK | 未執行（DRY_RUN 預設） |
| `docs/phase3/chaos-tests.md` §3.6 | `hwyuan-operators/tests/phase3-chaos-az.sh` | ✅ | `bash -n` OK | 未執行 |
| `docs/phase3/chaos-tests.md` §3.7 → `stress-test-plan.md` | `hwyuan-operators/tests/phase3-stress-test.js`（k6） | ✅ | `node --check` OK | 未執行 |
| `docs/phase3/dr-drills.md` §3.8 | `hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh` | ✅ | `bash -n` OK | 未執行 |
| `docs/phase3/dr-drills.md` §3.9 | `hwyuan-operators/tests/phase3-dr-etcd-restore.sh` | ✅ | `bash -n` OK | 未執行 |
| `docs/phase3/launch-checklist.md` §4 | `hwyuan-operators/tests/exposure-scan.sh` | ✅ | `bash -n` OK | 已執行（3.1a，`docs/EXPOSURE-SCAN.md`） |
| `docs/phase3/launch-checklist.md` §4 | `hwyuan-operators/tests/isolation-test.sh` | ✅ | `bash -n` OK | 已執行（3.1，BLOCKED） |
| `docs/phase3/compose-compat-plan.md` | `hwyuan-operators/compose-normalizer/fixtures/`（10 檔）＋`scripts/run_compat_fixtures.py` | ✅（10/10 fixture） | n/a（yaml） | smoke 已跑（10/10，§6.1） |
| `docs/phase3/image-compat-plan.md` | `hwyuan-operators/image-inspector/`、`image-importer/` | ✅ | n/a | 部分實測（`lab/IMG-COMPAT.md`） |

另核對文件引用之路徑（非腳本）：`docs/runbooks/` 8 份、`docs/ops/` 5 份、`docs/legal/` 4 份、`lab/AWS_RESOURCES.md`、`lab/RDS-STATE.md`、`lab/IMG-COMPAT.md`、`lab/CLUSTER-STATUS.md`、`lab/CHART-TEST.md` 全數存在。

## 2. 一致性檢查發現與修正（步骤 1）

| # | 發現 | 处置 |
|---|---|---|
| 1 | `chaos-tests.md` 標頭聲稱「3.7 尚無腳本」，但 `phase3-stress-test.js` 已存在且 `stress-test-plan.md` 已引用 | **已修正**：標頭改為引用該 k6 腳本 |
| 2 | `chaos-tests.md` §3.7「本 Phase 未附 k6 腳本（範圍僅限 phase3-*.sh 三支）」與事實不符 | **已修正**：改為指向既有 k6 腳本與 stress-test-plan.md |
| 3 | `chaos-tests.md` 监控指令錯字 `cluster-autestor` | **已修正**為 `cluster-autoscaler` |
| 4 | `stress-test-plan.md` 前置條件「metrics-server 已部署 `[待確認]`」——實際上 RKE2 自帶 metrics-server 且 Running（`lab/CLUSTER-STATUS.md`）、HPA 指標链路已驗證（`lab/CHART-TEST.md`） | **已修正**：勾選並附證據；scale-up 驗證仍標 `[待實測]` |
| 5 | `compose-compat-plan.md` §5 要求回填 `compose-converter/STATUS.md`，該檔**不存在** | **已標註**：註明尚未建立、本輪先回填本檔 §6（不新建檔——超出本包寫入範圍的係其他 repo 目录，留待主 agent 決定） |
| 6 | `dr-drills.md`、`pentest-scope.md`、`image-compat-plan.md` 路徑引用與标记（`[待實測]`／`【推定】`）內部一致，無矛盾 | 無需修正 |
| 7 | 各文件對 30080 狀態描述一致（EXPOSURE-SCAN：CLOSED_REFUSED＝服務未部署） | 無需修正 |

## 3. 3.10 cost-model 重算（步骤 3）

**結果档：`docs/cost-model.md`（已更新）。** 重算要點：

- **新纳入資源**（舊稿漏列）：
  - RDS db.t3.micro（`lab/RDS-STATE.md` 實查 available）：執行個體 $0.017/hr × 730 = $12.41/月；20 GB gp2 × $0.115 = $2.30/月；小計 **$14.71/月**。
  - 公有 IPv4 × 4（2024-02 起 AWS 收費）：$0.005 × 4 × 730 = **$14.60/月**。
- **Lab 全時運行合計**：EC2 $242.94 ＋ EBS $2.56 ＋ RDS $14.71 ＋ IPv4 $14.60 ＋ 雜項 ≈$2.15 → **≈ $277/月**（不含 IPv4 ≈ $262）。舊稿 ≈$246 因漏列 RDS／IPv4 而偏低。
- **已關機情境**（EC2 stop）：省 EC2 計算費＋IPv4 費；仍付 EBS $2.56＋RDS（續跑）$14.71＋雜項 → **≈ $19.4/月**；RDS 也停 → **≈ $7.0/月**（僅儲存＋雜項）。
- **夜間停 3 台 worker 精算**：$0.0832 × (730 + 3×365) = **$121.47/月**（舊稿 30 天簡算 ~$150 已替換）。
- **定價連動更新**：Starter $29 × 10 租戶毛利由舊稿 15% 下修為 **≈4%**（成本基準 $277）；兩平點 9→**10 個 Starter**；正式環境（≈$330–380/月，纳入 RDS Multi-AZ＋ALB＋NAT＋IPv4）下 Starter 毛利為負或持平，已標記為拍板時需重新考慮。
- **可復算**：所有算式以「單價 × 數量 × 730」寫明於 §2 表格；python 復算值與文件一致（EC2 $242.94、RDS $14.71、IPv4 $14.60、合計 $276.96≈$277）。
- 單價來源分級：t3.large＝任務指定值；RDS $0.017/hr＝`lab/RDS-STATE.md` 記載；其餘＝【推定】公開價，上線前须 Pricing Calculator 复核（§5 已標）。

## 4. 3.12 launch-checklist 狀態更新（步骤 4）

**結果档：`docs/phase3/launch-checklist.md`（已重寫，每項附狀態＋依據）。**

- 31 項逐項標註：**✅完成 2、🟡部分 3、❌未完成 26**。
- ✅：還原前保留現場程序已寫入 runbook（`etcd-restore.md`）；無金鑰写入文件（本輪 regex 扫描 `docs/`、`lab/`、`scripts/` 无命中，唯一命中為 `.venv` 第三方套件原始碼字串）。
- 🟡：成本模型（重算完成、定價未拍板）；Runbooks 8/8 存在（草稿、15 處 `[待實測]`）；STATUS／結案文件（結案報告與 phase3-coverage 已更新、STATUS-MATRIX 過期待主 agent 處理）。
- ❌ 主要阻塞（與 `docs/WORKPKG-S.md` 關鍵阻塞項一致）：條款／PSL 未生效未提交；監控堆疊（1.9）未部署、SNS 無訂閱者；etcd 快照排程（0.24）未建、Velero（2.1）未部署、token 跨 Region 副本未驗證；3.1 BLOCKED＋3.2 S1/S2 未測；金流服務商待確認；`console.hwyuan.uk` DNS／憑證未做；3.5/3.8/3.9 未演練。
- 結論维持：**不得對外開放**；簽署表加註「31 項全 ✅ 後才可簽署」。

## 5. 修改檔案清單

| 檔案 | 动作 |
|---|---|
| `docs/phase3/chaos-tests.md` | 修正 3 處（3.7 腳本引用×2、cluster-autoscaler 錯字） |
| `docs/phase3/stress-test-plan.md` | metrics-server 前置條件勾選＋證據 |
| `docs/phase3/compose-compat-plan.md` | §5 標註 compose-converter/STATUS.md 尚未建立 |
| `docs/cost-model.md` | §1 盤點纳入 RDS/IPv4/SG；§2 重算（含已關機情境、算式表）；§3 擴 node 成本；§4 定價連動更新；§5 不確定事項更新 |
| `docs/phase3/launch-checklist.md` | 重寫：31 項逐項狀態＋依據＋狀態總表 |
| `docs/WORKPKG-AH.md` | 本檔（新增） |

未改：`STATUS-MATRIX.md`、`docs/INDEX.md`（範圍限制）。未新建腳本（检查發現所有引用腳本已存在且語法通過）。

## 6. 未解決事項（留待主 agent／後續）

1. `hwyuan-operators/compose-converter/STATUS.md` 不存在——converter 端回填去向待定（本包范围外）。
2. `STATUS-MATRIX.md` 記 3.x「未開始」已過期——更新不在本包写入範圍。
3. cost-model 所有【推定】單價未向 AWS API／Pricing Calculator 查證（無 AWS 操作授权於本包）。
4. 定價（plans.yaml price_cents）與 launch-checklist 其余 26 項❌需上游任務與使用者確認，非文件面可解。
5. 3.5–3.9 演練腳本均未執行（需叢集環境）；本包僅做設計一致性檢查。