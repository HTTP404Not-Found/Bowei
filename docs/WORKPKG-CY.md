# WORKPKG-CY：任務 2.1a 租戶自助備份 — 設計＋骨架（tenant-backup-api）

日期：2026-12-16
執行者：sub-agent（Hermes，工作包 CY）
依據：`plan/docs/tasks.md` 300–301 行 DoD、`docs/evaluations/tenant-self-backup.md`（WORKPKG-W）、`docs/WORKPKG-BS.md`（Velero 實裝實測）、`hwyuan-gitops/platform/velero/schedule.yaml`
範圍遵守：**未写 backend**（`hwyuan-portal/backend/` CO 修改中，本包零触碰）；未刪除或搬移任何檔案；未写入任何金鑰；未 apply 任何 manifest 到叢集。

## 一、結論

| 交付物 | 狀態 | 位置 |
|---|---|---|
| 設計文件 | 🟢 完成 | `docs/phase2/2.1a-tenant-self-backup.md`（新檔；架构、API、CR 约定、RBAC、配額、下載、费用归户、DoD 逐条、后续步骤） |
| API 骨架 | 🟢 完成 | `hwyuan-operators/tenant-backup-api/`（Python/FastAPI；models、cr_builder、quota、service、download、auth、app＋RBAC manifest） |
| 单元测试 | 🟢 47/47 通过 | `tenant-backup-api/tests/`（离线 fake KubeClient/AuditSink/PresignIssuer，不连网） |
| 元件文件 | 🟢 完成 | `tenant-backup-api/README.md`、`STATUS.md`（DoD 對照） |
| Lab 端到端實測 | 🔴 未做 | AWS 凭証撤销期间不可行；验收改以单元测试替代（设计文件 §10.5），后续工作包认领 |

設計要點（与 WORKPKG-W 评估的差异）：

1. **独立服务而非 backend router**：backend 被 CO 修改中（本包禁写）；且 velero ns 的 K8s 权限与 portal DB 权限分离符合最小权限。portal 接入留两选项（设计 §8）。
2. **自助备份不依赖排程 labelSelector**：Backup CR 以 `includedNamespaces: [租戶 ns]` 显式限定；`hwyuan.uk/backup: "true"` 标签语义【不確定】，仅用于每日排程纳入，留待实测。
3. **租戶隔离在应用层**：CR 名称＋`hwyuan.uk/tenant` label 绑定租戶；跨租戶 get/delete/restore/download 一律 403（稽核可区分）；Velero 官方 RBAC 粒度【不確定】，故平台侧 SA 最小权限（仅 velero ns backups/restores）。
4. **下载采前缀强制**：presigned URL 签发前验证 S3 鍵以 `backups/<backup-name>/` 起头，防越权下载他租備份。
5. **费用计入帐单不假装完成**：归户基础（label/稽核/产物大小/专用桶）已设计；金额分摊明确标注依赖 1.44 OpenCost。

## 二、證據

### 1. 測試執行

```
$ cd ~/hwyuan/hwyuan-operators/tenant-backup-api && python3 -m pytest tests/ -q
...............................................                          [100%]
47 passed in 1.04s
```

环境：Python 3.14.9、FastAPI 0.133.1、httpx、pytest 9.2.0、pyyaml（皆已预装，未新增安装）。

### 2. 测试覆盖（按档）

| 档 | 覆盖 |
|---|---|
| `tests/test_cr_builder.py` | 命名格式（tb-/tr-）、RFC1123 拒绝、CR shape（ns=velero、labels、annotations、includedNamespaces、FSB 默认）、cluster-scoped opt-in、mapping、状态投影默认值 |
| `tests/test_service.py` | 建立/列出/取得/删除＋稽核、跨租戶 get/delete 拒绝、并发与总数配額、未完成备份不可还原、mapping 来源限本租戶 ns、跨租還原拒绝、還原配額 |
| `tests/test_download_quota.py` | presigned URL 签发、越 prefix 拒绝、空列表、配額三规则 |
| `tests/test_app.py` | 401（无 token／路径租户不符／未知租戶）、201 建立、隔离（B 看不到 A）、403、404、501（S3 未配置）、下载 URL＋稽核、还原流程 201/429/400、restores 列表/取得/403 |

### 3. 新增檔案清單（全部为新檔，零修改既有档）

```
docs/phase2/2.1a-tenant-self-backup.md
docs/WORKPKG-CY.md（本档）
hwyuan-operators/tenant-backup-api/pyproject.toml
hwyuan-operators/tenant-backup-api/README.md
hwyuan-operators/tenant-backup-api/STATUS.md
hwyuan-operators/tenant-backup-api/manifests/tenant-backup-rbac.yaml
hwyuan-operators/tenant-backup-api/tenant_backup_api/__init__.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/models.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/cr_builder.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/quota.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/service.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/download.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/auth.py
hwyuan-operators/tenant-backup-api/tenant_backup_api/app.py
hwyuan-operators/tenant-backup-api/tests/test_cr_builder.py
hwyuan-operators/tenant-backup-api/tests/test_service.py
hwyuan-operators/tenant-backup-api/tests/test_download_quota.py
hwyuan-operators/tenant-backup-api/tests/test_app.py
```

### 4. 与既有实装的对齐核对（只读）

- `hwyuan-gitops/platform/velero/schedule.yaml`：`daily-backup`、03:00 UTC、ttl 168h、FSB、`hwyuan.uk/backup: "true"` labelSelector → 骨架 TTL/FSB 预设与之对齐。
- `docs/WORKPKG-BS.md`：专用桶 `hwyuan-velero-175827184138`、`snapshotVolumes: false`＋FSB 实测路径、nodePort 冲突（30080/30081）、凭証逾期风险 → 全部纳入设计 §5/§7/§10。
- `hwyuan-portal/backend/app/models.py`（只读）：`Tenant.namespace` unique、`AuditLog(tenant_id, actor, action, target, detail)` → 骨架 AuditSink 契约与其对齐；**未写 backend 任何档**。

## 三、未解決事項

1. **namespace 约定冲突**：`tenant-<tenant_id>`（backend k8s_exec.py）vs `t-*`（Argo AppProject／WORKPKG-CJ）。骨架不硬编码（resolver 给定），接入前须统一。【不確定】
2. **排程 labelSelector 语义未实测**：`hwyuan.uk/backup: "true"` 命中 namespace 层还是资源层，影响「租戶 ns 纳入每日排程」的 onboarding 打标签流程；自助路径已不依赖它。
3. **Velero RBAC 粒度**：官方是否支持按租戶限制直接建 Backup/Restore CR（CR 建在 velero ns 而非租戶 ns）；本设计采应用层隔离＋最小 SA 规避。【不確定】
4. **Lab 端到端未测**：凭証撤销（`voc-cancel-cred`）期间不可行；真实 KubeClient、boto3 presign、端到端验收留待后续工作包（设计 §13，每步 ≤4h）。
5. **费用金额分摊**：依赖 1.44 OpenCost（未开始）；本包仅交付归户基础。OpenCost 对 S3 物件级分摊粒度【不確定】。
6. **hwyuan-operators/README.md 元件清单未更新**：该档列 12 元件／281 测试，新增 tenant-backup-api 后统计已变；因 README 属共用档且本包范围限定「新目录」，未修改——建议 owner 或下一工作包回填（含 CI matrix）。
7. **前端页面与 portal 接入**：属后续（设计 §8、§13.3）。
