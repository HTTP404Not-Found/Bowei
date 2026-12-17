# WORKPKG-JQ：任務 2.1a tenant-backup-api 真 E2E（接真 K8s）＋缺陷修正

日期：2026-12-16
執行者：sub-agent（Hermes，工作包 JQ）
依據：`docs/WORKPKG-CY.md`（骨架）、`docs/WORKPKG-EI.md`（47 tests＋live_smoke 9/9、E2E 未做）、`docs/phase2/2.1a-tenant-self-backup.md` §13（第 1 步＝真实 KubeClient＋Lab 端到端）、cluster：Velero v1.18.2／K8s v1.37.3+rke2r1（`lab/kubeconfig.yaml`）
範圍遵守：**未改 backend**（CO 修改中，零触碰）；未刪除或搬移任何檔案；未寫入任何金鑰；對叢集只做本包測試資源的建立與清除（`t-jq-e2e` ns、`tb-jqe2e-*` backups，結束全部清掉，實測確認 cluster 恢復原狀）。

## 一、結論

| 交付物 | 狀態 | 位置 |
|---|---|---|
| RealKubeClient（kubernetes python client 轉接器，實作 service.py 的 KubeClient Protocol） | 🟢 完成 | `tenant_backup_api/real_kube.py`（新增） |
| 真 E2E 脚本（HTTP 層→service→真 K8s→Velero 實際執行） | 🟢 完成，**21/21 PASS** | `tenant_backup_api/scripts/real_e2e.py`（新增） |
| 真 E2E 實跑：backup list／create／delete＋get＋租戶隔離＋Velero 實際完成備份 | 🟢 完成（run5：21 passed / 0 failed） | 見證據 §2 |
| **真 E2E 發現缺陷 1：phase `InProgress` 不在骨架 enum → HTTP 500** | 🟢 已修（`_phase()` 安全投影＋enum 補 `InProgress`） | `models.py`、`service.py`、`quota.py`；回归 `tests/test_phase_compat.py` |
| **真 E2E 發現缺陷 2：直接 delete Backup CR 不刪 storage 資料 → backup-sync ~60s 後「复活」** | 🟢 已修（改走官方 `DeleteBackupRequest` 路徑） | `cr_builder.py`、`service.py`、`real_kube.py`；回归 `tests/test_delete_dbr.py`；E2E 含 130s 复活監控斷言 |
| 離線測試 | 🟢 **65/65 通過**（原 47＋real_kube 9＋phase_compat 4＋delete_dbr 5） | `tenant-backup-api/tests/` |
| live_smoke 回归（骨架 HTTP 層未受修改影響） | 🟢 9/9 PASS | `scripts/live_smoke.py --check` |
| 下載備份（DoD 第三項）真 E2E | 🔴 未做（需 S3/MinIO 凭据設定，本包禁寫金鑰） | 見未解決事項 3 |
| 费用計入帳單（DoD 第四項） | 🔴 未做（依賴 1.44 OpenCost，承 EI 未解決事項） | 見未解決事項 4 |

设计文件 §13 第 1 步「真实 KubeClient＋Lab 端到端」达成；且超出原計畫——真 E2E 抓出 2 個骨架與真实 Velero 的介接缺陷（離線 fake 測不出來），皆已修正並補回归測試。

## 二、證據

### 1. 環境與依賴

```
$ kubectl get deploy velero -n velero          # KUBECONFIG=lab/kubeconfig.yaml
velero   1/1   1/1   1   3h20m
$ kubectl api-resources --api-group=velero.io | grep -E "backups|restores|deletebackup"
backups                        bp   velero.io/v1    false    BackupStorageLocation... (namespaced)
restores                       ...  velero.io/v1    false
deletebackuprequests           dbr  velero.io/v1    false
$ kubectl get backups.velero.io -n velero      # E2E 前既有資源（ untouched ）
bs-demo-backup   bs-src-backup  （均 Completed）
$ kubectl get backups.velero.io -n velero -o ... | grep image   # velero-server image
velero/velero:v1.18.2
```

依賴：系統 pip 受 PEP 668 保護，改用 venv（`~/.hermes/.../scratch/tba-e2e-venv`，Python 3.14，kubernetes 37.0.3、fastapi、httpx、pytest、uvicorn）。**未動系統套件、未寫入任何金鑰**（凭据只經 `KUBECONFIG` 檔案由 kubernetes client 讀取）。

### 2. 真 E2E 實跑（run5，最终结果）

链路：FastAPI TestClient（HTTP 層）→ `BackupService`（骨架業務層，仅修缺陷）→ `RealKubeClient` → 真实 API server → Velero controller 实际执行（FSB，snapshotVolumes=false，與 WORKPKG-BS 實測路徑一致）。

```
$ python3 scripts/real_e2e.py --timeout 300
[PASS] velero namespace 存在
[PASS] velero deployment 就绪 — ready=1
[PASS] BSL default Available — phase=Available
[PASS] HTTP GET backups（初始）→ 200 空列表
[PASS] HTTP POST backups → 201 — name=tb-jqe2e-202612160955-001
[PASS] 命名格式 tb-jqe2e-*
[PASS] 真实 API：Backup CR 存在于 velero ns
[PASS] CR label hwyuan.uk/tenant
[PASS] CR includedNamespaces=[租戶 ns] — ['t-jq-e2e']
[PASS] CR snapshotVolumes=false＋FSB
[PASS] HTTP GET backups/{name} → 200
[PASS] HTTP GET backups → 含刚建的一笔
[PASS] Velero 实际执行：phase→Completed — totalItems=4（4 個資源实际備份完成）
[PASS] expiration 已计算（ttl 168h） — 2026-12-23T09:55:59Z
[PASS] 跨租戶 list 看不到该备份 — other_count=0（真实 labelSelector 語義實測通過，結EI未解決事項2）
[PASS] 跨租戶 get → 403
[PASS] HTTP DELETE backups/{name} → 204
[PASS] 真实 API：Backup CR 已删除（Velero 经 DBR 清 storage 后移除）
[PASS] 删除后 list 不再含该笔
[PASS] 等待 130s（2 个 backup-sync 周期）后未复活
RESULT: PASS（21 passed / 0 failed）
```

结束後 cluster 狀態實測：`t-jq-e2e` ns NotFound、`tb-jqe2e-*` 與 `dbr-*` 全部不存在、僅剩既有 `bs-demo-backup`／`bs-src-backup`——**無殘留**。

### 3. 缺陷 1：phase `InProgress` → HTTP 500（run3 實測捕捉）

Velero **v1.18 起執行中 phase 為 `InProgress`**（骨架 enum 只有旧版 `Running`）。run3 在備份執行中 GET 時：

```
File ".../tenant_backup_api/service.py", line 314, in _to_backup_info
    phase=BackupPhase(st["phase"]),
ValueError: 'InProgress' is not a valid BackupPhase   → HTTP 500
```

修正：
- `models.py`：`BackupPhase`／`RestorePhase` 補 `IN_PROGRESS`，並计入 `ACTIVE_*_PHASES`（配額語義：進行中算 active）。
- `service.py`：新增 `_phase()` 安全投影——任何未知 phase 值映射 `UNKNOWN` 不抛錯（ Velero 升級不再打挂 API）；`_to_backup_info`／`_to_restore_info`／`delete_backup` 改用。
- `quota.py`：計數改用安全投影。
- 回归：`tests/test_phase_compat.py`（4 tests：InProgress 计入 active、未知值→Unknown、datetime creationTimestamp→ISO str、fake 路徑字串不變）。

### 4. 缺陷 2：delete 後 backup「复活」（run4 實測捕捉）

run4 的 DELETE 回 204、CR 当时消失，但 ~60s 後 CR 又出現。velero-server log 實測：

```
time="2026-12-16T09:38:44Z" level=info msg="Found 1 backups in the backup location
  that do not exist in the cluster and need to be synced" controller=backup-sync
time="2026-12-16T09:38:44Z" level=info msg="Successfully synced backup into cluster"
  backup=tb-jqe2e-202612160934-001
```

根因：直接 delete Backup CR **不會**刪除物件 storage 內的備份資料；backup-sync controller 會把 storage 中仍存在、cluster 中已消失的 backup 重新 sync 回 cluster（實測兩個殘留 CR 的 creationTimestamp 晚於其名稱時間戳，且 velero log 無对应 Queueing 記錄——證明是 sync 重建而非新備份）。對租戶自助備份這是**資料留存／計費缺陷**：租戶「刪除」備份後資料其實還在。

修正（Velero 官方刪除路徑）：
- `cr_builder.py`：新增 `build_delete_backup_request()`（`DeleteBackupRequest` CR，`spec.backupName`）。
- `service.py`：`delete_backup()` 改为建立 DBR（Velero 先刪 storage 資料、再移除 Backup CR；進行中的 backup 亦適用）。audit detail 加 `"mode": "DeleteBackupRequest"`。
- `real_kube.py`：`PLURAL_BY_KIND` 補 `"DeleteBackupRequest": "deletebackuprequests"`。
- `FakeKubeClient.create()`：模擬 DBR→移除对应 Backup（離線測試語義不變，47 原有測試全數通過）。
- 回归：`tests/test_delete_dbr.py`（5 tests）＋ E2E 內建 **130s 复活監控斷言**（run5 PASS）。
- 附帶：`scripts/real_e2e.py` 新增 preclean（冪等：開跑前用 DBR 清掉歷史殘留，run5 實測清掉 run3/run4 留下的 2 筆）。

### 5. 测试总量与回归

```
$ python3 -m pytest tests/ -q
65 passed, 1 warning in 1.52s        # 原 47（未改）＋9 real_kube＋4 phase_compat＋5 delete_dbr
$ python3 scripts/live_smoke.py --check
RESULT: PASS（9/9）                   # HTTP 層回归，修改未破坏骨架行为
```

## 三、未解決事項

1. **delete 為非同步語義**：API 回 204 時 Backup CR 與 storage 資料尚待 Velero DBR 處理完成（實測數秒～數十秒）。前端／文件應说明「刪除中」狀態（可 poll get 或 list DBR）。骨架無 DBR 狀態查詢端點——如需，屬新增功能（本包未做）。
2. **進行中 backup 的刪除路徑未真cluster實測**：DBR 對 `InProgress` backup 的取消＋刪除語義依 Velero 文件推定（E2E 只測 Completed 後刪除）。【不確定】
3. **下載備份未真 E2E**：`POST .../backups/{name}:download` 需 S3/MinIO bucket 与 presign 金鑰設定（本包禁寫金鑰；承 EI 未解決事項）。DoD「下載備份」因此未驗。
4. **费用計入帳單未做**：依賴 1.44 OpenCost／計費整合（承 EI 未解決事項 5），非本包範圍。
5. **namespace 約定冲突仍未統一**（承 CY 未解決事項 1）：E2E 用 `t-jq-e2e`（呼應 cluster 既有 `t-*` 慣例）经 FakeTenantResolver 映射；正式接入時 resolver 实现需與平台 ns 命名約定對齊。
6. **RealKubeClient 未接 RBAC manifest 實測**：E2E 用 kubeconfig 管理员凭据跑通；SA 最小权限在真实 cluster 的驗證未做。⚠️ 已補：`manifests/tenant-backup-rbac.yaml` 的 Role 新增 `deletebackuprequests`（get/list/watch/create）——没有此权限部署后 delete 会 403（WORKPKG-JQ 修正的一部分；manifest 仍未 apply，沿用本包「不 apply」慣例，apply 留給部署工作包）。
7. **STATUS-MATRIX.md 2.1a 列更新**：本包範圍限定 `tenant-backup-api/`＋本文件，矩陣更新留給 parent（建議註記：【WORKPKG-JQ】真 E2E 21/21 PASS＋2 缺陷修正（InProgress phase、DBR 刪除路徑）；65/65 tests）。