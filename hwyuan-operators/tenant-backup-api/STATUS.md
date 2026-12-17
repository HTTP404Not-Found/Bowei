# STATUS — tenant-backup-api（任務 2.1a）

> 更新：2026-12-16（工作包 CY）。狀態：**設計＋骨架完成；未連 Lab 實測**。

## DoD 對照（plan/docs/tasks.md 2.1a）

| DoD 項目 | 狀態 | 證據／缺口 |
|---|---|---|
| 租戶可對持久卷建立快照 | 🟡 骨架完成 | `service.create_backup` → Velero Backup CR（`includedNamespaces` 限定租戶 ns）；測試覆蓋；真實 K8s client 與 Lab 實測未做 |
| 租戶可還原 | 🟡 骨架完成 | `service.create_restore`（须 completed 備份、mapping 限本租戶 ns）；nodePort 冲突提示属前端 |
| 租戶可下載備份 | 🟡 骨架完成 | `download.issue_download`（presigned URL hook、前缀强制、1h【推定】）；boto3 issuer 与 S3 list hook 未接 |
| 費用計入帳單 | 🔴 阻塞 | 归户基础已设计（label/稽核/产物大小/专用桶）；金额分摊依赖 1.44 OpenCost（未开始） |

## 測試

- `python3 -m pytest tests/ -q` → **47 passed**（2026-12-16，Python 3.14.9、FastAPI 0.133.1、pytest 9.2.0）。
- 覆盖：CR 组装/命名/验证、跨租戶隔离全路径、配額、還原前置校验、下载前缀强制、HTTP 错误映射、稽核事件。

## 未做（属后续工作包，见设计文件 §13）

1. 真实 KubeClient＋Lab 端到端实测。
2. boto3 presign issuer＋S3 list＋lifecycle Terraform。
3. portal 接入（前端直连或 proxy）＋前端页面。
4. 排程 labelSelector 语义实测与 onboarding 打标签。
5. RBAC manifests 未 apply（`manifests/tenant-backup-rbac.yaml`）。

## 限制遵守

- 未写 `hwyuan-portal/backend/`（CO 修改中）；未刪除或搬移任何檔案；未写入任何金鑰。

## 2026-12-16 工作包 NY — 2.1a 測試缺口補強

- **`kubernetes` 加入 dev 依賴**（`pyproject.toml`）：此前 `test_real_kube.py`／`test_delete_dbr.py` 因 `importorskip("kubernetes")` 在乾淨環境默默 skip（矩陣記 65/65 但本機實際只跑到 55 passed＋2 skipped）。安裝後 real_kube 離線 fake 測試真正執行。
- 測試：venv（`pip install -e ".[dev]"`）`python -m pytest -q` → **65 passed、0 skipped**（與 WORKPKG-JQ 記的 65/65 對齊）。
- 殘留缺口（無本機可補者，承 WORKPKG-NV）：備份下載真 E2E 待 S3／MinIO 凭据；計費依賴 1.44；RBAC manifest 未 apply（Lab 中斷）。

## 2026-12-17 工作包 UA6 — 2.1a 備份下載真 E2E＋RBAC apply（撤銷前實測）

- **RBAC manifest 已 apply**：`tenant-backup-rbac.yaml` → SA／Role／RoleBinding created
  （ns `velero`）；`kubectl auth can-i --as system:serviceaccount:velero:tenant-backup-api`
  五項 yes（`backupstoragelocations` create 依設計為 no）。上方「RBAC manifest 未 apply」
  缺口已解除。
- **新增 3 檔（僅新增，未改 `download.py`／既有測試）**：
  `tenant_backup_api/presign_boto.py`（真 boto3 presign，one_time＋prefix 守衛）、
  `tests/test_presign_boto.py`、`scripts/download_e2e.py`。
- **真 E2E 全通**：list `hwyuan-velero-175827184138/backups/bs-demo-backup/` → 3 keys；
  presign 3 grants（ttl=300s）→ 3 次 GET 全 HTTP 200（27／9326／29 bytes）；
  越 prefix 鍵（`secrets/other-tenant.json`）拒绝签发 → **RESULT: PASS**。
- 上方「備份下載真 E2E 待 S3 凭据」缺口已解除（S3 凭据经 AWS_PROFILE=hwyuan 环境注入，
  未落任何金鑰）。剩餘：計費依賴 1.44 OpenCost → 待處理。
- 測試：venv `pytest tests/` **69 passed**（撤銷前實測）；2026-12-17 Lab session 遭撤銷
  （`voc-cancel-cred`），不影響本元件離線測試。詳見 `../../docs/WORKPKG-UA6.md`。
