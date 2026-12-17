# tenant-backup-api（任務 2.1a：租戶自助備份）

租戶自助備份 API 骨架：封装 Velero `Backup`／`Restore` CR，提供建立快照、
還原、下載（presigned URL）三項自助操作，含租戶隔離、配額與稽核。

- 設計文件：`docs/phase2/2.1a-tenant-self-backup.md`
- 评估依据：`docs/evaluations/tenant-self-backup.md`（WORKPKG-W）
- 前置實測：`docs/WORKPKG-BS.md`（Velero 已实装：专用桶 `hwyuan-velero-175827184138`、排程 `daily-backup`）
- **不写 backend**：本元件为独立 FastAPI 服务；portal 接入方式见设计文件 §8。

## 结构

```
tenant-backup-api/
├── pyproject.toml              # pytest pythonpath=.、testpaths=tests
├── tenant_backup_api/
│   ├── models.py               # TenantContext、Backup/RestoreInfo、phase 列舉
│   ├── cr_builder.py           # Velero Backup/Restore CR 纯函数组装＋命名/验证/状态投影
│   ├── quota.py                # 配額（并发/总数/TTL，可注入）
│   ├── service.py              # 业务逻辑；KubeClient/AuditSink 协议＋fake（离线可测）
│   ├── download.py             # S3 presigned URL hook＋前缀强制
│   ├── auth.py                 # token→TenantContext hook（不连 Cognito）
│   └── app.py                  # FastAPI 薄层路由（/v1/tenants/{id}/backups|restores）
├── manifests/
│   └── tenant-backup-rbac.yaml # 平台侧 SA/Role/RoleBinding（velero ns，未 apply）
└── tests/                      # 47 测试（cr_builder/service/download+quota/app）
```

## 测试

```bash
cd hwyuan-operators/tenant-backup-api
python3 -m pytest tests/ -q        # 47 passed（Python 3.12+；本 repo 验证环境 3.14）
```

## 约定速查

- CR 建於 `velero` ns；名称 `tb-<tenant前8>-<stamp>-<seq>`／`tr-...`。
- label `hwyuan.uk/tenant`＝租戶归户；`hwyuan.uk/backup-source: tenant-self-service`。
- 自助 Backup 以 `includedNamespaces: [租戶 ns]` 显式限定，不依赖排程 labelSelector。
- 跨租戶存取：403（已认证）／404（不存在）；配額：429；未配置 S3：501。
- 不含任何金鑰；AWS 下载为可注入 hook。

## 即時煙霧測試（WORKPKG-EI 新增）

以真實 uvicorn 启动服务（offline fake 依赖，不连网、不连叢集），逐端点验证 HTTP 层：

```bash
cd hwyuan-operators/tenant-backup-api
python3 scripts/live_smoke.py --check    # 自检：9 项断言全过输出 RESULT: PASS
python3 scripts/live_smoke.py            # 前景常驻：127.0.0.1:8391（Ctrl-C 停止）
```

覆盖：/healthz 200、无 token 401、建立备份 201、列出、跨租户 401、
下载（S3 未配置）501、未完成备份还原 400、Completed 后还原 201、删除 204。

## 真 E2E（WORKPKG-JQ 新增）

接真实 K8s／Velero 的端到端验证（`scripts/real_e2e.py`）：HTTP 层→BackupService→
RealKubeClient→真实 API server→Velero 实际执行备份（FSB）。需要可用 cluster
（KUBECONFIG 指向含 Velero 的环境）与 `kubernetes` python 套件；不写任何金钥。

```bash
python3 scripts/real_e2e.py --timeout 300   # 21 项断言；结束自动清理测试资源
```

覆盖：前置探测（velero deploy／BSL）、初始空列表、建立 201＋CR 落地校验
（label／includedNamespaces／FSB）、get／list 投影、Velero 实际执行至
Completed（totalItems>0、expiration）、跨租户 list 隔离＋get 403、删除 204＋
CR 经 DeleteBackupRequest 真移除、130s 复活监控（backup-sync 回归）。

**删除语义（重要）**：直接 delete Backup CR 不会删物件 storage 资料，Velero
backup-sync 会在 ~60s 内把备份「复活」sync 回 cluster（真cluster实测，
Velero v1.18.2）。本 API 的删除一律走官方 `DeleteBackupRequest` 路径
（`cr_builder.build_delete_backup_request`），RBAC Role 须含
`deletebackuprequests` 权限（见 `manifests/tenant-backup-rbac.yaml`）。
