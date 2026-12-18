# WORKPKG-QD1 — CPU 預設預留 250m → 100m（新部署預設＋現有租戶 app）

日期：2026-12-18（Asia/Taipei）
前置：QP1（request/limit 拆分機制）。QD1 只降**預設預留量**，limit 公式 `min(cpu*2, 32000)` 不动。

## 背景

- KVM 3 台節點 CPU requests 已 75–86%；`git` 與 `my-stack-db-0` Pending。
- 每個 tenant pod 預留 250m＋kata overhead 100m＝350m → 節點塞不下。
- 使用者指示：「預設預留降到 100m」——新部署預設＋現有租戶 app 都要改。

## 改了什麼（程式碼，5 處）

| 檔案 | 變更 |
|---|---|
| `frontend/app/deploy/DeployWizard.tsx` | 新部署 request 預設公式 `cpuVcpu*500` → `cpuVcpu*200`（0.5 vCPU → request **100m**／limit 1000m；下限 50m 不变） |
| `backend/app/services/compose_convert.py` | compose 服務預設 `cpu_millicores` 250 → **100** |
| `backend/app/routers/stacks.py` | convert 路徑同上前值 250 → **100** |
| `backend/app/services/stack_deploy.py` | `build_spec` definition 未填時 fallback 250 → **100** |
| `backend/app/schemas.py` | `StackServiceIn.cpu_millicores` default 250 → **100** |

**不动**（這些是 app cpu size＝limit 基準，改了會動 limit）：
`AppCreate.cpu_millicores` default 250、`models.App.cpu_millicores` column default 250、
`direct_deploy` `values.get("cpu_millicores", 250)` fallback。

⚠️ 後果註記：stack 服務走 `request=cpu`（無獨立 request 欄位），definition cpu 250→100 後
stack 服務 **limit 也由 500m 变 200m**（2×100）——這是「stack 定義 cpu → 100」的直接結果，
QP1 的 request/limit 拆分機制本身没动。

## DB 變更（tenant `9d7f21a0…`／ns `t-c8818350d02170d02680`）

1. 備份：pod 內 `/data/app.db` → `/data/app.db.bak-qd1`（sqlite backup API，live-safe）。
2. apps 表 3 筆 active app（ubuntu4／app／git）：`run_options.cpu_request_millicores` 250 → **100**。
3. stacks 定義 3 筆（b5335542／7b7177c3／65b5268c，皆 my-stack）：
   `definition.services[].cpu_millicores` 250 → **100**。
   （第一次更新因 shallow-copy 未持久化——SQLAlchemy JSON 欄位 old/new 共享巢狀 dict → 无 diff；
   改 `copy.deepcopy` 後成功。）

## Resync（走源頭，不手改 cluster）

- `app_reconciler.sync_app` ×3（ubuntu4／app／git）→ ArgoCD Application helm parameters 更新。
- stack 7b7177c3（redis／app）：`build_spec`＋`client.apply` 直接套更新後定義。
- stack 65b5268c（web／cache／db）：正式路徑 `StackDeployment`＋`run_deployment`
  （mirror no-op → apply → health wait）→ **stack status = running**。

## 驗證結果

| 對象 | requests.cpu | limits.cpu | 狀態 |
|---|---|---|---|
| `git` | 100m | 1000m（不变） | **Running／ArgoCD Healthy**（原 Pending 18m+ → 排入） |
| `ubuntu4`／`app` | 100m | 1000m（不变） | Running |
| `my-stack-app` | 100m | 200m | Running／Healthy |
| `my-stack-redis`／`web`／`cache` | 100m | 200m | Running／Healthy |
| `my-stack-db`（StatefulSet） | 100m | 200m | spec 已更新；**pod crash-loop**（見下） |

- Pending 解除：`git` 排入並 healthy；`my-stack-db-0` 已排入（不再 Pending）。
- backend 全套 pytest **1175 passed**；frontend `tsc --noEmit` 通過。

## 發現但未修（超出 QD1 範圍，需使用者決定）

1. **`my-stack-db-0` crash**：`Database is uninitialized and password option is not specified`。
   stack 定義 db 服務 env 是 `MARIADB_ROOT_PASSWORD: "${DB_PASSWORD}"`（compose 插值占位符，
   原 compose 的 `.env` 未上傳）；且 `stack_deploy.build_spec` **不帶 env/command 進 values**
   （只有 ports/cpu/mem/volumes）→ chart 收到的 db 容器根本没有 env。
   → 屬 stack env 传递缺口＋密码来源問題，未自行 invent 密码。
2. **舊殘留 app（未刪，照指示停手回報）**：`ubuntu3`、`ubuntu5` 兩個 ArgoCD Application
   （DB apps 表已無对应 active app，QP1 時已標記為孤兒）仍 Running、各佔 250m request。
   删除可再释放 ~700m（含 overhead），但**未自行删除**。
3. backend pod 内存上限 512Mi，期間 OOMKilled 過 2 次（與 QD1 無關，既有問題）。

## 部署

- backend：`qd1-20261218` → ECR `@sha256:f44939c0…155d93d0` → gitops `platform/portal/backend.yaml`
  （commit `f027fec`；**修正 commit `6d5b0fe`**：`f027fec` 的 digest 字串截斷成 63 字元 →
  kubelet `InvalidImageName: invalid checksum digest length`，補正為 ECR 實際 64 字元）
  → ArgoCD `platform-portal` hard refresh＋sync → **Synced／Healthy**，`/health` 200。
- frontend：`scripts/build-frontend.sh qd1-20261218`（含 Cognito build-args）→ push 成功
  → `kubectl set image deploy/frontend …:qd1-20261218` → **1/1 Running**；
  `curl https://console.hwyuan.uk/login | grep -c '尚未設定 Cognito'` → **0** ✓。

## 部署後事件（lab 關閉＋重啟）與最終狀態

1. **Lab 全數實例停止**（control＋3 worker＋3 KVM worker，`stopped`）＋舊 AWS creds 被撤
   （`voc-cancel-cred` explicit deny）→ kube API（SSM tunnel 127.0.0.1:16443）中斷。
   還原：`awslab-sync` 刷新 `[hwyuan]` creds → `aws ec2 start-instances`（6 台全啟動）
   → `ssm-k8s-tunnel.sh restart` → **6 nodes Ready**、kube API 恢复。
2. backend 重啟後首次 liveness probe（/health timeout 1s）失敗过一次→ restart 後收敛
   **1/1 Running**（lab 重啟後冷啟動，非程式回归）。
3. `my-stack-cache` pod 因節點重啟卡在 containerd 異常状态（exit 255／logs 不可取）
   → **删 pod 重建**（pod 層操作，非删 app）→ 新 pod **1/1 Running** ✓。
4. 最終 tenant ns 狀態：`git`／`app`／`ubuntu4`／`my-stack-app`／`redis`／`web`／`cache` 全
   **Running**、requests.cpu 全 **100m**；`my-stack-db-0` 已排入（100m）但维持
   CrashLoopBackOff（MARIADB_ROOT_PASSWORD 缺口，見上）；`ubuntu3`／`ubuntu5` 孤兒仍 250m（未删）。

## 教訓

- SQLAlchemy JSON 欄位更新必须 `copy.deepcopy` 再改巢狀值，否则 old/new 共享参照 → 无 diff → commit 静默失效。
- **Digest 必须验长度**：从 build/push 输出抄 digest 时可能被截断（本次 64→63 字元）→
  kubelet `InvalidImageName`。commit 前用 `python3 -c "print(len('<digest>'))"` 验 64，
  或以 `aws ecr describe-images --image-ids imageTag=…` 的为准。
- backend pod（512Mi）内跑长任务脚本会被 OOM 波及；`kubectl cp` 的档案会随 container restart 消失，
  改用 stdin `cat >` 写入＋`setsid`  detached 启动。
- 前景 exec 上限 600s；Next.js build >10min 必须 background＋notify。