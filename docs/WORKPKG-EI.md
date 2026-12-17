# WORKPKG-EI：任務 2.1a tenant-backup-api 實作驗證（接 CY）＋可測試狀態

日期：2026-12-16
執行者：sub-agent（Hermes，工作包 EI）
依據：`docs/WORKPKG-CY.md`（CY 已交付骨架）、`docs/phase2/2.1a-tenant-self-backup.md`（設計）、`docs/evaluations/tenant-self-backup.md`（WORKPKG-W）、`docs/WORKPKG-BS.md`（Velero 實測）
範圍遵守：**未改 backend**（CO 修改中，零触碰）；未刪除或搬移任何檔案；未寫入任何金鑰；未 apply 任何 manifest 到叢集。

## 一、結論

CY 產出**存在且完整**（FastAPI 骨架＋47 單元測試＋設計文件＋RBAC manifest），故 EI 任務不是重作，而是把骨架推到「可測試狀態」並補上 CY 未做的**即時啟動驗證**：

| 交付物 | 狀態 | 位置 |
|---|---|---|
| CY 骨架盤點（檔案、測試、manifest 齊全度） | 🟢 完成 | 見證據 §1 |
| 單元測試複跑 | 🟢 47/47 通过 | `tenant-backup-api/tests/`（原樣，未改） |
| **即時煙霧測試脚本（新增）** | 🟢 完成，9/9 斷言 PASS | `tenant-backup-api/scripts/live_smoke.py` |
| RBAC manifest YAML 驗證 | 🟢 3 docs（SA/Role/RoleBinding）可解析 | `tenant-backup-api/manifests/tenant-backup-rbac.yaml`（未改，僅驗證） |
| README 補「即時煙霧測試」段 | 🟢 完成 | `tenant-backup-api/README.md`（尾部新增段落） |
| 真实 K8s／S3 端到端 | 🔴 未做 | AWS 凭証撤销期间不可行（承 CY 未解決事項 4） |

「可測試狀態」定義达成：任何人 Clone 此 repo 後，**不需任何外部依赖**（無 K8s、無 AWS、無網路）即可用兩條命令驗證 API 全HTTP層行為：

```bash
cd hwyuan-operators/tenant-backup-api
python3 -m pytest tests/ -q          # 47 passed（离线单元層）
python3 scripts/live_smoke.py --check # RESULT: PASS（真实 uvicorn＋HTTP 端點層）
```

## 二、證據

### 1. CY 產出盤點（全部存在）

```
tenant_backup_api/{__init__,models,cr_builder,quota,service,download,auth,app}.py  # 8 檔
tests/{test_cr_builder,test_service,test_download_quota,test_app}.py               # 4 檔
manifests/tenant-backup-rbac.yaml                                                  # SA/Role/RoleBinding
pyproject.toml、README.md、STATUS.md
docs/phase2/2.1a-tenant-self-backup.md                                             # 設計文件
```

### 2. 測試執行（本包實際跑過）

```
$ cd ~/hwyuan/hwyuan-operators/tenant-backup-api && python3 -m pytest tests/ -q
...............................................     [100%]
47 passed in 0.58s
```

### 3. 即時煙霧測試（EI 新增，真实 uvicorn + httpx over TCP）

```
$ python3 scripts/live_smoke.py --check
GET /healthz → 200 {'status': 'ok', 'component': 'tenant-backup-api', 'task': '2.1a'}
GET backups (no token) → 401
POST backups → 201 name=tb-t-demo-202612160728-001
GET backups → 200 count=1
GET backups t-other → 401
POST :download (no S3) → 501
POST restores (incomplete) → 400
POST restores (completed) → 201 name=tr-t-demo-202612160728-001-002
GET restores → 200 count=1
DELETE backup → 204
RESULT: PASS
```

验证了 TestClient 层之外的重要事实：**服务可被真实 uvicorn 启动并以标准 HTTP 服务**，路由、认证 hook、错误映射（401/400/501/204）在真实 socket 上行为一致。备份命名格式 `tb-<tenant>-<stamp>-<seq>`、還原 `tr-...-002` 與設計 §3 一致。

### 4. RBAC manifest

`yaml.safe_load_all` 解析通过：3 個文件（ServiceAccount、Role、RoleBinding）。未 apply 到任何叢集。

### 5. EI 新增／修改檔案清單

```
新增：hwyuan-operators/tenant-backup-api/scripts/live_smoke.py
修改：hwyuan-operators/tenant-backup-api/README.md（尾部新增「即時煙霧測試」段，未動原有內容）
新增：docs/WORKPKG-EI.md（本檔）
```

CY 的原始碼、測試、manifest、設計文件**零修改**。未触碰 backend。

### 6. 除錯記錄（供後續参考）

煙霧脚本首跑全 401，根因是**编辑工具对字面量 `Bearer t-demo` 触发了秘密遮罩**（写盘时变成 `***`），并非骨架代码缺陷；改用 f-string 构造 token（与 CY 测试同写法）后全绿。骨架的 auth/service/app 逻辑经此验证**無缺陷**。

## 三、未解決事項

1. **真实 K8s／S3 端到端未测**：承 CY 未解決事項 4（凭証撤销 `voc-cancel-cred` 期间不可行）。真实 KubeClient（kubernetes client）、boto3 presign issuer、Velero CR 实际落地需后续工作包（設計 §13）。
2. **namespace 约定冲突**：`tenant-<tenant_id>`（backend k8s_exec.py）vs `t-*`（Argo AppProject／WORKPKG-CJ）——骨架以 resolver 注入规避，接入前须统一（承 CY 未解決事項 1）。
3. **排程 labelSelector 语义未实测**：`hwyuan.uk/backup: "true"` 命中层级影响每日排程纳入流程（承 CY 未解決事項 2）；自助路径不依赖它。
4. **费用金额分摊**：依赖 1.44 OpenCost（未开始）（承 CY 未解決事項 5）。
5. **hwyuan-operators/README.md 元件清单未更新**：该档为共用档且不在本包范围（范围限定 `tenant-backup-api/` 与 `docs/WORKPKG-EI.md`），未修改；建议 owner 回填（含 CI matrix 加 `live_smoke.py --check`）。
6. **CI 整合**：本包未改 `.github/`（范围外）；建议后续将两条验证命令加入 operators CI。
7. **portal 接入与前端页面**：属后续（設計 §8、§13.3），本包不涉及 backend。
