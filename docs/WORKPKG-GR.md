# WORKPKG-GR — BL-050 收尾：operators CI 加 `live_smoke.py --check` ＋ STATUS-PHASE2.md 舊敘述修正

> 執行：2026-12-16（sub-agent，工作包 GR）。
> 範圍：`hwyuan-operators/.github/workflows/tests.yml`、`hwyuan-gitops/STATUS-PHASE2.md`（僅 L29 一句）、新增本檔。
> 未刪除或搬移任何檔案；未寫入任何金鑰、密碼或權杖；兩 repo 均非 git repo（`git status` → fatal），未 commit/push。

---

## 一、結論

1. **BL-050 之 CI 缺口已補**：`tests.yml` 的 python job 新增步驟「即時煙霧測試（live_smoke --check）」，僅對 `matrix.service == 'tenant-backup-api'` 執行 `python scripts/live_smoke.py --check`；安裝步驟對 tenant-backup-api 加裝 `uvicorn>=0.27`（live_smoke.py 以真實 uvicorn 啟動 HTTP 層所需，pytest 本身不需）。
2. **BL-050 之 README 部分已由 WORKPKG-ER 完成**（14 元件清單、581 測試數），本包只補 CI 驗證命令；BL-050 兩項至此全數閉合（BACKLOG.md 狀態更新不在本包範圍，見未解決事項 1）。
3. **「及 plan-controller 等」之解讀**：CI matrix 已於 WORKPKG-ER 補齊 12 個 Python 元件（含 plan-controller、tenant-backup-api），本包未再動 matrix；全 repo 僅 tenant-backup-api 有 `scripts/live_smoke.py`（plan-controller 無煙霧腳本，其 32 個單元測試已由矩陣 pytest 覆蓋），故 live_smoke 步驟只掛 tenant-backup-api。
4. **STATUS-PHASE2.md L29 舊敘述已修正**（WORKPKG-FL 未解決事項 3 移交）：原句「版本號 v1.30.5+rke2r1 為【推定】範例值……留待整合包／實作包更新」已改為「已回填（WORKPKG-FL 驗證，2026-12-16）」，並載明 versions-configmap／plan-server／plan-agent 三處版本鎖均為 `v1.37.3+rke2r1`、kustomize build 14 資源、集群 ConfigMap 已套用。僅改該一行，相鄰 DW 回填註記與其他段落未動。
5. **驗證**：乾淨 Python 3.12 venv 完整模擬 CI 步驟（pytest＋pyyaml → fastapi＋httpx＋uvicorn → pytest → live_smoke）：tenant-backup-api **47 passed**＋**live_smoke RESULT: PASS（exit 0）**；`yaml.safe_load` 驗證 tests.yml 通過，matrix 仍為 12 元件，步驟清單正確。

## 二、證據（2026-12-16 實測）

### 1. tests.yml 變更

```diff
       - name: 安裝依賴
         run: |
           python -m pip install --upgrade pip
           pip install pytest pyyaml
-          # tenant-backup-api 額外需要 FastAPI／httpx（TestClient）
+          # tenant-backup-api 額外需要 FastAPI／httpx（TestClient）；
+          # uvicorn 供 scripts/live_smoke.py 啟動真實 HTTP 層（WORKPKG-GR／BL-050）
           if [ "${{ matrix.service }}" = "tenant-backup-api" ]; then
-            pip install "fastapi>=0.110" "httpx>=0.27"
+            pip install "fastapi>=0.110" "httpx>=0.27" "uvicorn>=0.27"
           fi
@@
       - name: pytest
         run: pytest -v
 
+      - name: 即時煙霧測試（live_smoke --check）
+        if: matrix.service == 'tenant-backup-api'
+        run: python scripts/live_smoke.py --check
+        # 以 offline fake 依賴啟動真實 uvicorn，打全部 HTTP 端點後自動退出；
+        # 不連網、不連叢集、不需任何金鑰（BL-050；WORKPKG-EI §三-6 移交）
```

### 2. CI 等效模擬（乾淨 Python 3.12.3 venv，照 workflow 步驟順序）

```
$ python3.12 -m venv gr-venv && gr-venv/bin/pip install pytest pyyaml "fastapi>=0.110" "httpx>=0.27" "uvicorn>=0.27"
$ cd tenant-backup-api && gr-venv/bin/pytest -q
47 passed, 1 warning in 0.79s          # warning 為 starlette TestClient deprecation，非失敗
$ gr-venv/bin/python scripts/live_smoke.py --check
GET /healthz → 200 {'status': 'ok', 'component': 'tenant-backup-api', 'task': '2.1a'}
GET backups (no token) → 401
POST backups → 201 name=tb-t-demo-202612160806-001
GET backups → 200 count=1
GET backups t-other → 401
POST :download (no S3) → 501
POST restores (incomplete) → 400
POST restores (completed) → 201 name=tr-t-demo-202612160806-001-002
GET restores → 200 count=1
DELETE backup → 204
RESULT: PASS                            # exit 0
```

live_smoke.py 自備 `sys.path.insert`（scripts/ 上一層），且 CI `defaults.run.working-directory` 已設為元件目錄，故 `python scripts/live_smoke.py --check` 無需安裝套件即可 import；不連網、不連叢集（FakeKubeClient／FakeTenantResolver）、無金鑰。

### 3. YAML 驗證

```
$ python3 -c "import yaml; d=yaml.safe_load(open('.github/workflows/tests.yml'))"
→ YAML OK; steps: [checkout, setup-python, 安裝依賴, pytest, 即時煙霧測試（live_smoke --check）]
→ matrix: 12 元件（billing-worker…plan-controller、tenant-backup-api），與 WORKPKG-ER 交付一致
```

### 4. STATUS-PHASE2.md L29 修正

- 前：「版本號 v1.30.5+rke2r1 為【推定】範例值。**DW 回填（2026-12-16）**：……SUC versions-configmap 應回填 v1.37.3；ConfigMap 屬程式碼資產，不在本包 STATUS 回填範圍，留待整合包／實作包更新。」
- 後：「版本號 v1.30.5+rke2r1 原為【推定】範例值 → **已回填（WORKPKG-FL 驗證，2026-12-16）**：……`versions-configmap.yaml` 之 `RKE2_VERSION` 與 plan-server／plan-agent 版本鎖均為 `v1.37.3+rke2r1`；`kubectl kustomize` build OK（14 個資源），集群端 `rke2-version-lock` ConfigMap 已套用同一版本。（原 DW 回填註記……由本行取代；詳見 `docs/WORKPKG-FL.md`。）」
- 核對來源：`versions-configmap.yaml` L12 實為 `RKE2_VERSION: "v1.37.3+rke2r1"`；WORKPKG-FL §一-1～4 已驗證三處一致＋集群已套用。
- 保留未動：同句「CI 逐 minor 檢查與 AMI 同步更新未實作」仍屬實（WORKPKG-FL 未解決事項 4），未在本次範圍。

### 5. 修改／新增檔案清單

```
修改：hwyuan-operators/.github/workflows/tests.yml（標題註解、安裝依賴加 uvicorn、新增 live_smoke 步驟）
修改：hwyuan-gitops/STATUS-PHASE2.md（僅 §2.2 狀態一行）
新增：docs/WORKPKG-GR.md（本檔）
```

## 三、未解決事項（移交）

1. **BACKLOG.md BL-050 狀態未更新**：兩項（README、CI live_smoke）均已閉合，但 `docs/BACKLOG.md` L78 不在本包範圍檔單，未改；建議 owner 標記 BL-050 為已解（或另開文件同步包）。
2. **CI 從未在 GitHub 實際執行**：`hwyuan-operators` 非 git repo（承 WORKPKG-ER 未解決事項 4），本包以乾淨 3.12 venv 等效模擬驗證；實際 GitHub run 待 push 後確認。
3. **`docs/CI.md` operators 列仍記舊矩陣**（「billing-worker、tcp-gateway、node-broker、compose-normalizer 跑 pytest tests/」）：屬 WORKPKG-ER 範疇的文件落後，不在本包範圍，未改。
4. **Makefile／scripts/run-all-tests.sh 仍未含 live_smoke 與新 2 元件**（承 WORKPKG-ER 未解決事項 1）：本包僅改 GitHub workflow，本機一鍵測試腳本未動。
5. **plan-controller 無煙霧腳本**：矩陣 pytest 已覆蓋其 32 個測試；若未来需要 HTTP／CLI 層即時驗證，须另行新增腳本（不在本包範圍）。
6. **STATUS-PHASE2.md 其他舊敘述**（如 §2.1a「租戶自助備份—未開始」與 tenant-backup-api 骨架已交付之落差）：FL 只移交 L29 一句，其餘未動，留待整合包盤點。