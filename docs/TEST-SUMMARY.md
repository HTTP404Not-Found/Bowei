# TEST-SUMMARY.md — 各 repo 測試／驗證總表

- 日期：2026-12-16（Asia/Taipei）
- 方式：本文件所有數字均為**當日實際執行結果**（非引用舊文件），重現指令見各節。
- OpenAPI 匯出：`hwyuan-portal/backend/openapi.json`（`app.openapi()`，OpenAPI 3.1.0，**28 條 path**，JSON 合法）。

## 統一總表

| Repo／元件 | 驗證方式 | 結果 | 備註 |
|---|---|---|---|
| hwyuan-portal/backend | pytest | **148 passed / 0 failed**（6.85s） | Python 3.14＋後端 `.venv`；14 個測試檔 |
| operators/abuse-worker | pytest | 28 passed | |
| operators/app-reconciler | pytest | 14 passed | |
| operators/billing-worker | pytest | 13 passed | |
| operators/compose-normalizer | pytest | 26 passed | |
| operators/image-importer | pytest | 29 passed | |
| operators/node-broker | pytest | 22 passed | |
| operators/tcp-gateway | pytest | 15 passed | operators Python 測試合計 **147 passed** |
| hwyuan-operators（Go） | `go test -count=1 ./...` | **29 passed / 0 failed** | compose-converter 17＋node-attestor 12；Go 1.27.1 linux/arm64 |
| hwyuan-charts | `helm lint`（generic-app／stack／tenant） | **3 charts linted, 0 failed** | helm（~/.local/bin） |
| hwyuan-gitops（policies/kyverno） | `kyverno test`（5 個測試目錄） | **20 passed / 0 failed** | shared-pool-validate 8、shared-pool-mutate 3、dedicated-mutate 2、dedicated-validate 3、tenant-images 4；kyverno CLI v1.19.2 |

**合計：444 項測試通過、0 失敗**（backend 148＋operators Python 147＋Go 29＋kyverno 20；helm lint 為靜態檢查另計）。

## 重現指令

### 1. portal backend（pytest＋OpenAPI 匯出）

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal/backend
.venv/bin/python -m pytest -q          # → 148 passed

.venv/bin/python -c "import json; from app.main import app; json.dump(app.openapi(), open('openapi.json','w'), indent=2, ensure_ascii=False); print(len(app.openapi()['paths']))"
# → 28
```

### 2. operators（Python pytest）

```bash
PY=/home/ubuntu/hwyuan/hwyuan-portal/backend/.venv/bin/python
cd /home/ubuntu/hwyuan/hwyuan-operators
for d in abuse-worker app-reconciler billing-worker compose-normalizer image-importer node-broker tcp-gateway; do
  (cd "$d" && "$PY" -m pytest -q)
done
```

### 3. operators（Go）

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators
export PATH=$PATH:/usr/local/go/bin
go test -count=1 ./...                 # ok: compose-converter, node-attestor
go test -count=1 -v ./... | grep -c '^--- PASS'   # → 29
```

### 4. helm lint

```bash
cd /home/ubuntu/hwyuan/hwyuan-charts
for c in charts/*/; do helm lint "$c"; done
# → 3 chart(s) linted, 0 chart(s) failed（每個 chart 各一行）
```

### 5. kyverno CLI test

```bash
cd /home/ubuntu/hwyuan/hwyuan-gitops/policies/kyverno
for d in tests/*/; do kyverno test "$d" --remove-color; done
# 2＋3＋3＋8＋4＝20 tests passed / 0 failed
```

## 與先前報告的差異

- 先前回報「backend 105 passed、27 條 path」；本次實測為 **148 passed、28 條 path**（其後新增測試與路由所致），以本表實測值為準。
- 詳細政策測試記錄見 `hwyuan-gitops/KYVERNO-CLI-TESTS.md`；Go 測試明細見 `hwyuan-operators/VERIFY.md`。