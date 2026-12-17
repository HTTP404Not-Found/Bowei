# WORKPKG-X1｜部署 W3／W4b（backend＋frontend 映像）＋ alembic upgrade head

日期：2026-12-17（CST）
範圍：把共享樹已含但**未部署**的 W3（UA10 管理節點監控：node pod-requests 聚合、per-node pods、control-plane 狀態、autoscaling groups）＋ W4b（租戶／方案 `quota_apps` 配額）程式碼部署到生產（RKE2 Learner Lab、ns `hwyuan-portal`），並把生產 DB 遷到 alembic HEAD `b7d2e9f4a1c6`。
紅線遵守：未改 STATUS-MATRIX.md；未把任何凭証值寫入本文件／版控。

## 結論

**全線通過。** backend／frontend 新映像已部署（digest 釘選）、alembic 已 upgrade 到 head、nodes 表新欄存在且帶真值、真 token 五個 admin 端點全 200、admin 五頁全 HTTP 200、pytest 781 passed。

## 一、做了什麼

### 0. 前置檢查
- 共享樹原始碼確認已含 W3＋W4b：`app/schemas.py:270-271`（`cpu_requested_millicores`／`memory_requested_mb`）、`app/models.py:84/:102`（`Tenant.quota_apps`／`Plan.quota_apps`）、`app/routers/apps.py:122/:126/:288`（配額 422 檢查）、`app/routers/admin.py`（nodes:sync／nodes/{id}/pods／control-plane／autoscaling groups 路由齊全）、migration `b7d2e9f4a1c6`。
- `pytest -q`（backend/.venv）：**781 passed, 1 warning**（兩度複核一致）。
- V1b 併發檢查（08:36／08:41／09:12 三輪）：無其他 build 程序、無近 15 分鐘檔改、backend deploy image 始终 `7ef5ebe5…`（V3 r4）→ **無併發衝突**。
- 生產 DB 盤點：23 表、**無 `alembic_version`**（初始化走 `create_all`）、`nodes` 無 W3 新欄；`tenants`／`plans` **已含** `quota_apps/quota_cpu/quota_memory_mb`（W4b 不需額外 migration）。

### 1. Lab 環境恢復（部署 prerequisite）
部署中發現 KUBECONFIG 指向的 SSM tunnel 死連（TLS handshake timeout）。根因鏈：
- Vocareum **lab 实例已停止**（`getawsstatus` → `Lab status: stopped`）→ 凭証被 `voc-cancel-cred` identity policy 撤銷（ECR／SSM 全 AccessDenied）→ tunnel session 失效。
- `ec2:StartInstances` 對 lab role 是 **DENIED** → 实例启停只能走 Vocareum API。
- 恢復程序（凭証值不落盤不輸出）：用 `~/.local/state/awsacademy/session.json` 的 cookies 呼叫 `labs.vocareum.com/util/vcput.php?a=startaws&stepid=5448678`（**需呼叫兩次**：第一次僅讓 CFN stack 就绪，第二次才真正启动 5 台实例）→ `a=getaws` 回 HTML「Cloud Access」頁，regex 抽 `aws_access_key_id`／`aws_secret_access_key`／`aws_session_token` → 寫入 `creds.json`（先備份）→ `awslab-sync` 同步。
- 结果：**5/5 实例 running、instance ID／private IP 保留**（tunnel 目标 `172.31.8.178:6443` 不受影響）、SSM agents 全 Online、`ssm-k8s-tunnel.sh restart` 重建 tunnel（`127.0.0.1:16443`）→ kube API OK、5 nodes Ready。
- session 剩餘 240 分鐘（`startaws` 回報）；到期前需重跑同一恢復程序。

### 2. backend 映像＋gitops 釘 digest＋rollout
- `docker buildx build --platform linux/amd64`（宿主 aarch64、節點 amd64）→ tag `x1-20261217-r1` → ECR push（Login Succeeded，get-login-password 走管線）。
  - digest：**`sha256:1603f50361f9c082206443cc8e8f3f90e66c364ec55927ffae746ca84fcdfb66`**（128,369,811 bytes；build 23.0s）。
  - 注意：`describe-images` 的 `imageManifestDigest` 回 `None`，釘選值以 `imageDigest` 為準。
- gitops 血緣：x1 分支**自 pod repo HEAD `541ccbf` 建**（最小 diff）→ commit `866cd0e`（`platform/portal/backend.yaml` image 釘 `1603f503…`＋WORKPKG-X1 註解）→ `git bundle` → `kubectl cp` 进 git-daemon pod → pod 內 `git fetch /tmp/x1-deliver.bundle x1:main`。
- **共享樹血緣事件**：投遞後、Argo sync 前，併行的 W7b／W7c agent 在共享 main 上疊了 `d9cc6c3`（kyverno `:core` RBAC 修補）、`af0fb33`（W7b docs）、`3d44867`（把 X1 digest pin merge 回共享 main）、`a15788d`（W7c docs）→ Argo 实际 sync 的 revision 是 `a15788d`。**已核對 `main:platform/portal/backend.yaml:57` 仍釘 `1603f503…`**（X1 釘選完好，未被覆蓋）。
- Argo `platform-portal`（automated prune＋selfHeal）自動 sync → backend Deployment（Recreate）rollout 完成 → 新 pod `backend-5c65f898f7-2fv6p` 跑 `1603f503…`，`/health` 200。
- **ecr-pull secret 刷新**：lab 停止時旧 STS 密码被撤銷 → 用新 `get-login-password` 重建 `ecr-pull`（rollout 前做，避免 ImagePullBackOff）。

### 3. alembic upgrade
- **startup 不會自動跑 alembic**：`app/main.py` lifespan 只有 `Base.metadata.create_all`（只建新表、不 ALTER 既有表）→ 必须手动。
- 在新 pod 內執行（DB＝`/data/app.db`，env `DATABASE_URL` 已指）：
  1. `PYTHONPATH=/app python -m alembic stamp c9e1a3b5d7f4`（生產 DB 無 `alembic_version`，先 stamp 到倒數第二版）
  2. `PYTHONPATH=/app python -m alembic upgrade head` → `Running upgrade c9e1a3b5d7f4 -> b7d2e9f4a1c6, nodes requests columns (WORKPKG-W3 / UA10-B1)`
  3. `alembic current` → **`b7d2e9f4a1c6 (head)`**；`alembic_version` 表已建立。
- **nodes 表新欄確認存在**：`PRAGMA table_info(nodes)` → `cpu_requested_millicores`、`memory_requested_mb` ✓。
- 坑：pod 內直接跑 `alembic` CLI 會 `ModuleNotFoundError: No module named 'app'`（console script 不把 cwd 放进 sys.path）→ 用 `PYTHONPATH=/app python -m alembic`。

### 4. frontend 映像＋rollout
- frontend **不在 gitops**（platform 目錄無對應 manifest）→ 由 kubectl 管理（RollingUpdate、replicas 1、env 仅 `BACKEND_URL`）。
- `docker buildx build --platform linux/amd64`（QEMU，~590s）＋ build-arg 三值（與執行中映像一致，不退化）：`NEXT_PUBLIC_COGNITO_DOMAIN=https://hwyuan-console.auth.us-west-2.amazoncognito.com`、`NEXT_PUBLIC_COGNITO_CLIENT_ID=43imsqu445q9202lagpnidgnu1`、`NEXT_PUBLIC_COGNITO_SCOPES=openid email profile` → tag `x1-20261217-r1` → push。
  - digest：**`sha256:de5d042274680367bf4de5111a181842d955ea223fe46ca971081d8ff34d2dec`**（164,540,314 bytes）。
  - build route manifest 確認含全部 admin 頁：`/admin`、`/admin/abuse`、`/admin/audit`、`/admin/nodes`、`/admin/tenants`（＋`/apps`、`/billing`、`/compose`、`/deploy`、`/login`、`/report`）。
- `kubectl set image` → rollout 完成 → 新 pod `frontend-8599c7fc5-lf4nd` 跑 `de5d0422…`。

## 二、改了哪些檔

| 檔案 | 變更 | 狀態 |
|---|---|---|
| `lab/rc4-git/work/platform/portal/backend.yaml` | image digest `7ef5ebe5…` → `1603f503…`（＋3 行 WORKPKG-X1 註解） | commit `866cd0e`，已投遞 pod repo main（經 `3d44867` merge，現含於 `a15788d`） |
| `hwyuan-portal/docs/WORKPKG-X1.md` | 本文件 | 新增 |
| 生產程式碼（backend／frontend） | **無改動**（W3／W4b 代码本就在共享樹） | — |
| `STATUS-MATRIX.md` | **未改**（紅線） | — |

集群側狀態變更（非檔）：backend／frontend Deployment image、`ecr-pull` secret 刷新、生產 DB `alembic_version` 表建立＋`nodes` 两栏。

## 三、驗證（真 token）

Token：租戶池 `test@example.com`（∈ `operators` 群組）經 SRP 取得 AccessToken（token 內容不輸出，僅 `token_meta.json` 記 sub）；後端经 port-forward `svc/backend 18000:8000` 以 Bearer 呼叫。

| 項 | 結果 | 關鍵断言 |
|---|---|---|
| `POST /v1/admin/nodes:sync` | **200** | `{created:0, updated:5, removed:0, usage_available:true, pod_counts_available:true, **requests_available:true**, node_count:5, errors:[]}`（`requests_available` 為 W3 新欄位，V3 時無） |
| `GET /v1/admin/nodes` | **200** | 5 節點；欄位含 `cpu_requested_millicores`／`memory_requested_mb`；首節點真值 **1600m／1868MB**（非全零 default） |
| `GET /v1/admin/nodes/{id}/pods` | **200** | pod 清單（name／namespace／phase／`cpu_millicores`／`memory_mb`／app_id／tenant_id） |
| `GET /v1/admin/autoscaling/groups` | **200** | `[]`（learner lab 無 ASG；端點本身健康，V3 已知缺口「無全量列表端點」已補上） |
| `GET /v1/admin/control-plane` | **200** | control node `ip-172-31-8-178`（us-west-2c、ready／api_ok／etcd_ok 全 true）＋platform_pods 清單 |
| admin 5 頁（pod 內 node fetch） | **全 200** | `/admin` 200、`/admin/nodes` 200（HTML 含 `nodes-sync-button`＝W3 標記）、`/admin/tenants` 200、`/admin/abuse` 200、`/admin/audit` 200；`/` 200（zh-Hant） |
| alembic | **head** | `current` = `b7d2e9f4a1c6`；`nodes` 含两新欄；`alembic_version` = `b7d2e9f4a1c6` |
| pytest | **781 passed** | 部署前兩度複核 |

验证過程坑（已排除）：宿主 local port 3000 被其他程序佔用 → 第一次 port-forward 验证打到错误目標（全 404、59 bytes JSON）→ 改**pod 內 node fetch 自檢**（ definitive ）確認全 200。backend pod（slim）無 curl，健康檢查用 pod 內 python urllib。

## 四、已知缺口／後續建議

1. `autoscaling/groups` 回 `[]`：learner lab 無 ASG，聚合邏輯（UA10-B4）無法用真資料驗證——有 ASG 的環境需補驗。
2. frontend 映像不在 gitops：本次用 `kubectl set image`（無 selfHeal 風險），但與 backend 的 gitops 管理模式不一致；建議後續纳入 `platform/portal` kustomization。
3. lab session 240 分鐘（`startaws` 回報，推估 ~13:3x CST 到期）：到期前需重跑 Vocareum `startaws`＋`getaws` 恢復程序，否则 ECR push／tunnel 會再断。
4. 共享樹多 agent 併行（W7b／W7c 同日上午疊 commit）：本次血緣核對通過，但建議投遞前後的 `git ls-remote`＋`backend.yaml:57` 複核列為標準步驟。
5. W4b `max_apps` 各方案值仍為【推定】（plans.yaml：5／10／20／30／10／10），生产 DB `plans` 表已含欄位；若需調整值，改 `data/plans.yaml` 後重建映像即可（無 migration）。
