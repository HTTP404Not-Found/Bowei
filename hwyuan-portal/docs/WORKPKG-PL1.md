# WORKPKG-PL1｜create 時未 mirror 不要先 sync（PK1 根因修復）

## 根因（PK1）

`app/routers/apps.py` 的 `create_app` 在 `db.commit()` 後立即無條件呼叫
`app_reconciler.sync_app(db, app, "create")`。但此時 image 仍是 **Docker Hub 參照**
（例 `n8nio/n8n:latest`，未 mirror 到 ECR、無 digest）：

1. ArgoCD apply 的 Deployment image = `n8nio/n8n:latest`
2. 集群 Kyverno ValidatingPolicy `tenant-images` 拒收（要求 `<ECR host>/<repo>@sha256:<64hex>`）
3. → Application OutOfSync/Missing 一陣子，app 卡在 CREATING
4. 等 `app_deploy_sync` job（Pass A `image_mirror.ensure_ecr_image` mirror 成功、
   寫回 `app.image`）→ Pass B 偵測漂移再 sync 才通

即：**應該動態跟最新（已 mirror）image，先 mirror 後 sync；未 mirror 就不要送 Argo。**

## 修法

### 闸門 helper（`app/routers/apps.py`）

新增 `_sync_to_argo_allowed(app)`（L53）：回傳
`image_mirror.is_ecr_digest_ref(app.image or "")` —— image 是否已是集群准入形
（ECR host ＋ `@sha256` digest）。

闸門條件看 `app.image` 而非 `app.image_digest` 的原因：

- `App.image_digest`（models.py L118）只有 **BuildJob 路徑**會寫；app create／
  `ensure_ecr_image` 路徑从不寫它（app 路徑恒空）。
- `ensure_ecr_image` 成功時寫回的是 `app.image`（完整 digest 參照，
  image_mirror.py L293-295）。
- 若以「digest 欄位有值」為條件，闸門永假、app 永遠不 sync。

### create（原 L207，現 L222-224）

```python
if _sync_to_argo_allowed(app):
    app_reconciler.sync_app(db, app, "create")
```

未 mirror → 不 sync，直接 return（CRUD 回應不變，status 仍 CREATING）。

### update（原 L1072，現 L1091-1092）

同上闸門。`AppUpdate` 無 image 欄位，update 不改 image；未 mirror 時送出去
只会被 VAP 拒，故一併闸控。

## mirror 後的閉環（步驟 2 驗證）

`app_deploy_sync.run_once` 既有流程已足夠，**無需補丁**：

- Pass A：`ensure_ecr_image` 成功 → `app.image` 寫回 ECR digest 參照、
  AuditLog `app.image_mirrored`。
- Pass B：新 app 在集群側無 Application → `actual is None` → `_drift(spec, None)`
  為 True → 进 pending（operation=`"create"`）→ `sync_app` apply 的是
  **mirror 後的 image**。status 仍 CREATING 不影響（漂移偵測不看 status；
  stuck＋cooldown 只是另一條兜底路徑）。
- Pass C：apply 後同輪 re-list → Healthy → `_writeback` 把 CREATING 转 RUNNING
  ＋ AuditLog `app.status_running`。
- 第二輪：無漂移 → 不再 apply（無 sync 風暴；`_last_apply` cooldown 雙保險）。

## 其他 sync_app 呼叫點（步驟 3：只在需要時改）

| 位置 | 路徑 | 決定 | 理由 |
|---|---|---|---|
| L421 | `_restart_worker`（真集群，背景 best-effort） | **不改** | restart 成功的前提是 Deployment 已存在（已過准入）→ image 必為准入形；且外層 try/except 已是 best-effort |
| L531 | `restart_app` mock 路徑（in-memory backend） | **不改** | in-memory backend 無 Kyverno 准入；`test_workpkg_mj.py` L64 斷言 `synced is True`；供測試／dev 用 |
| L1124 | `delete_app` | **不改** | 清理必須觸發：kubectl backend 用 `--ignore-not-found`（冪等）、InMemory pop 無害；送 delete 不會被 VAP 拒 |

## 測試

新增 `backend/tests/test_workpkg_pl1.py`（5 則，全離線：in-memory SQLite＋
TestClient＋InMemoryArgoCDClient＋FakeRunner）：

1. `test_create_unmirrored_image_does_not_sync` — **PL1 核心**：create 時
   `nginx:latest` → 無 Application、無 `("apply", "alice--web")` 呼叫、
   `app.image` 保持原樣等 mirror。
2. `test_create_ecr_digest_image_syncs_immediately` — 已是 ECR＋digest →
   create 直接 sync。
3. `test_update_unmirrored_image_does_not_sync` — 未 mirror 時 PATCH 同样不送。
4. `test_delete_still_syncs_when_unmirrored` — delete 不加闸門，清理仍觸發。
5. `test_deploy_sync_job_mirrors_then_syncs` — **閉環**：create 不 sync →
   `run_once(runner=FakeRunner)`（mock buildkitd pod 查找＋buildctl meta）→
   `mirrored=1`、`applied=1`、`running=1`；`app.image` 寫回
   `<ECR>/docker-hub/library-nginx@sha256:e…`；ArgoCD 收到的是 mirror 後 image；
   AuditLog 有 `app.image_mirrored`；第二輪 `applied=0`（無 sync 風暴）。

更新 `backend/tests/test_workpkg_ak.py`：6 個原本假設「create 立即 sync」的測試
改用准入形 image（`ECR_REF`）——create/update/delete sync、sync 失敗寫 audit、
reconcile drift／clean。`test_reconcile_all_deletes_orphans` 無需改
（orphan 斷言與 create 是否 sync 無關）。

## 維運注意

- mirror→sync 閉環需兩個開關：`APP_IMAGE_MIRROR_ENABLED=true`（否則
  `ensure_ecr_image` fail-loud → app 標 ERROR）與 `APP_DEPLOY_SYNC_ENABLED`
  （排程器預設關）。兩者皆關時，未 mirror 的 app 會停在 CREATING（等 operator
  開 job），這是預期行為——好過送出去被 VAP 拒。
- `ARGOCD_BACKEND=kubectl` 時 Pass B apply 的是准入形 manifest，不再觸發
  Kyverno 拒絕窗口。

## 驗證

- `pytest tests/test_workpkg_pl1.py tests/test_workpkg_ak.py tests/test_apps.py` → 48 passed
- 全量 `pytest tests/` → **1084 passed**, 0 failed（58.9s）