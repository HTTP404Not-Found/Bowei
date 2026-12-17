# WORKPKG-DY — STATUS 測試數回填工作包紀錄

> 日期：2026-12-16（Asia/Taipei）
> 位置：`/home/ubuntu/hwyuan/`
> 產出：`docs/WORKPKG-DY.md`（本檔）＋ `hwyuan-operators/STATUS.md` 與 4 個元件 STATUS.md 回填
> 範圍：`hwyuan-operators/**/STATUS.md` ＋ `docs/WORKPKG-DY.md`（新檔）
> 基準：`docs/TEST-RUN-final.md`（工作包 DC，15:05–15:10）；差異均逐一重跑驗證
> 限制遵守：未刪除或搬移任何檔案、未改任何 code／測試、無任何步驟失敗 3 次、未寫入金鑰。

## 一、結論

工作包 DY 把 `hwyuan-operators/STATUS.md`（根）與各元件 `STATUS.md` 的測試數一次性回填到最新：

- 根 `STATUS.md` 舊表合計 **285（12 元件）** → 更新為 **549（13 元件：Python 502＋Go 47）**，並補入 `tenant-backup-api`（47，🟡 骨架完成）一列。
- 4 個元件 STATUS 的「狀態／結果」標頭為過時值 → 已回填：**dispatch-engine 30→52、image-importer 29→105、image-inspector 45→57、node-attestor 12→20**。
- 其餘元件 STATUS 最新段已是最新數（abuse-worker 50、billing-worker 51、compose-normalizer 30、node-broker 38、tcp-gateway 28、docker-run-parser 30、app-reconciler 14、tenant-backup-api 47），未改。
- 每個數字均於 2026-12-16 以乾淨 shell 重跑確認（0 失敗）。

## 二、以 TEST-RUN-final 為對照基準之差異分析

| 元件 | TEST-RUN-final（DC 15:05–15:10） | 本次重跑（最新） | 差異 | 說明 |
|---|---:|---:|---:|---|
| abuse-worker | 50 | 50 | 0 | — |
| app-reconciler | 14 | 14 | 0 | — |
| billing-worker | 51 | 51 | 0 | — |
| compose-normalizer | 30 | 30 | 0 | — |
| image-importer | 39 | **105** | **+66** | 工作包 DO 於 15:18 新增 `tests/test_ssrf.py`（66 tests：SSRF 守衛＋egress NetworkPolicy，修 pentest S7-1），在 DC 執行之後。檔案實證：`test_ssrf.py` mtime 15:18:37、`WORKPKG-DO.md` mtime 15:22:07、`TEST-RUN-final.md` mtime 15:11:34 |
| node-broker | 38 | 38 | 0 | — |
| tcp-gateway | 28 | 28 | 0 | — |
| dispatch-engine | 52 | 52 | 0 | — |
| docker-run-parser | 30 | 30 | 0 | — |
| **operators Python 小計（DC 九元件）** | **332** | **398** | **+66** | 差異全部來自 image-importer（WORKPKG-DO） |
| image-inspector | 未跑（不在 DC 九元件範圍） | 57 | — | 45 核心＋12 `test_kata_job.py`（工作包 AQ） |
| tenant-backup-api | 未跑（不在 DC 九元件範圍） | 47 | — | 新元件（任務 2.1a，工作包 CY）；骨架完成 |
| **operators Python 全部 11 元件** | — | **502** | — | 332＋66＋57＋47；亦為舊 BJ 記錄 277（當時六元件）之後的最新口徑 |
| Go：node-attestor | 20 | 20 | 0 | — |
| Go：compose-converter | 27 | 27 | 0 | — |
| **Go 合計** | **47** | **47** | 0 | — |
| **總計（13 元件）** | — | **549** | — | Python 502＋Go 47 |

口徑說明：DC 的「operators 332」是九個 Python 元件（50+14+51+30+39+38+28+52+30）；本次根 STATUS.md 的口徑是全部 13 個元件（加上 image-inspector、tenant-backup-api 與 Go 兩套件）。兩者不衝突，僅口徑不同；本檔已把兩者都列出。

## 三、工作包全表（驗收用）

| 項 | 步驟 | 指令（實際執行） | exit code | 結果 |
|----|------|------------------|-----------|------|
| DY-1 | 重跑 operators Python 11 元件 | `cd hwyuan-operators/<元件> && <backend venv>/python -m pytest -q` | 0（各元件） | ✅ 502 passed / 0 failed |
| DY-2 | 重跑 operators Go 兩套件 | `cd hwyuan-operators && go test -count=1 ./node-attestor/ ./compose-converter/` | 0 | ✅ 47 pass / 0 fail |
| DY-3 | 逐檔 collect 對照 per-file 分解 | `python -m pytest --collect-only -q <test_*.py>` | 0（各檔） | ✅ 見第四節 |
| DY-4 | 讀 `docs/TEST-RUN-final.md` 逐項對照 | read_file | — | ✅ 差異僅 image-importer +66 |
| DY-5 | 回填 `hwyuan-operators/STATUS.md` | write_file | — | ✅ 285→549、12→13 元件 |
| DY-6 | 回填 4 個元件 STATUS 標頭 | patch（4 檔 9 處） | — | ✅ dispatch 30→52／importer 29→105／inspector 45→57／attestor 12→20 |
| DY-7 | 產出本檔 | write_file | — | ✅ |

## 四、重跑證據（2026-12-16，乾淨 shell）

環境：Python 3.14.9（`hwyuan-portal/backend/.venv`，pytest 9.2.0）、Go 1.27.1 linux/arm64。

```
compose-normalizer: 30 passed in 0.29s
image-inspector: 57 passed in 0.10s
image-importer: 105 passed in 0.12s
dispatch-engine: 52 passed in 0.04s
docker-run-parser: 30 passed in 0.03s
node-broker: 38 passed in 0.06s
tcp-gateway: 28 passed in 0.03s
billing-worker: 51 passed in 0.11s
abuse-worker: 50 passed in 0.06s
app-reconciler: 14 passed in 0.02s
tenant-backup-api: 47 passed, 1 warning in 1.20s
go: node-attestor ok、compose-converter ok
```

逐檔分解（`--collect-only -q` 確認）：

| 元件 | 測試檔分解 | 合計 |
|---|---|---:|
| compose-normalizer | `tests/test_normalize.py` 30 | 30 |
| image-inspector | `test_inspector.py` 45＋`test_kata_job.py` 12 | 57 |
| image-importer | `tests/test_importer.py` 29＋`tests/test_executor.py` 10＋`tests/test_ssrf.py` 66 | 105 |
| dispatch-engine | `test_engine.py` 30＋`test_matrix.py` 22 | 52 |
| docker-run-parser | `test_parser.py` 30 | 30 |
| node-broker | `tests/test_node_broker.py` 22＋`tests/test_aws_ssm.py` 16 | 38 |
| tcp-gateway | `tests/test_tcp_gateway.py` 15＋`tests/test_nlb_real.py` 13 | 28 |
| billing-worker | `tests/test_billing_worker.py` 13＋`test_billing_extensions.py` 18＋`test_k8s_client.py` 11＋`test_opencost_real_integration.py` 9 | 51 |
| abuse-worker | `tests/test_abuse_worker.py` 28＋`test_sns_consumer.py` 5＋`test_sns_consumer_more.py` 7＋`test_trust_flow.py` 10 | 50 |
| app-reconciler | `tests/test_reconciler.py` 14 | 14 |
| tenant-backup-api | `tests/test_app.py` 10＋`test_cr_builder.py` 17＋`test_download_quota.py` 6＋`test_service.py` 14 | 47 |
| Go | node-attestor 20（`attestor_test.go` 12＋`aws_client_test.go` 8）＋compose-converter 27 | 47 |

（`tenant-backup-api` 的 1 個 warning 為 FastAPI／starlette 套件層 deprecation 提示，非失敗。）

## 五、改動檔案清單（全部在範圍內；未刪除或搬移任何檔案）

| 檔案 | 改動 |
|---|---|
| `hwyuan-operators/STATUS.md` | 加測試數基準註記（引 TEST-RUN-final／WORKPKG-DO／本檔）；總表 12→13 元件、合計 285→549，更新 11 個數字、新增 tenant-backup-api 列；檔案清單樹 update；測試方式摘要表 update（image-inspector／dispatch-engine 指令改為全跑 `pytest`，原指令只跑單檔，只會得到 45／30）；第六節 node-attestor（12 tests）→（20 tests） |
| `hwyuan-operators/dispatch-engine/STATUS.md` | 標頭測試指令改 `python3 -m pytest -v`、結果 30→**52**；檔案清單補 `matrix.py`／`DISPATCH-MATRIX.md`／`test_matrix.py`（22）；新增「工作包 AQ 回顧（1.37 派送矩陣）」段（原檔缺 matrix 資訊） |
| `hwyuan-operators/image-importer/STATUS.md` | 標頭結果 29→**105**（括註 test_importer 29＋test_executor 10＋test_ssrf 66）；檔案清單補 `tests/test_executor.py`（10）、`tests/test_ssrf.py`（66） |
| `hwyuan-operators/image-inspector/STATUS.md` | 標頭測試指令改 `python3 -m pytest -v`、結果 45→**57**（45＋test_kata_job 12）；檔案清單補 `kata_job.py`、`test_kata_job.py`（12） |
| `hwyuan-operators/node-attestor/STATUS.md` | 標頭「（12 tests）」→**（20 tests）**；內文測試行改「attestor_test.go 12＋aws_client_test.go 8（工作包 AE）＝20 tests」 |
| `docs/WORKPKG-DY.md` | 新檔（本檔） |

## 六、未解決事項／備註

1. **`compose-converter/` 無 STATUS.md**（全部元件中唯一缺的；根 STATUS.md 原文即寫「各元件的詳細 DoD 對照見其子目錄 STATUS.md」）。本次不在「回填測試數」範圍內新建（要補 DoD 對照需另開工作包）；其 27 tests 已列於根表與 Go 47 合計，根表已加註指向本檔。
2. **`hwyuan-operators/VERIFY.md` 仍是 Go 舊輸出（33 tests）**，現為 47；不在本次範圍（範圍限 `**/STATUS.md`＋本檔）。根 STATUS.md 檔案清單的 VERIFY.md 註記已改「Go 合計 47 tests」；VERIFY.md 本身若要一致需另包回填。
3. 各元件 STATUS 的「檔案」表為原始實作時的 per-file 數（例：abuse-worker 表列 `test_abuse_worker.py` 28），本次逐檔 collect 確認為該檔實測值（28，無誤），故不改；元件總數以最新段／標頭為準。
4. 其他總表文件（`docs/VERIFY-ALL.md` 等）不在本次範圍，未動。
5. 根 STATUS.md 的「合計 549」包含骨架階段的 `tenant-backup-api`（47，🟡 骨架完成），狀態欄已註明。
