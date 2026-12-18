# WORKPKG-QP1｜租戶 CPU request 500→250m（limit 不變 1000m）＋ 查 6‑23 排程之謎

日期：2026-12-18（Asia/Taipei）
映像：backend `qp1-20261218`（ECR digest `sha256:835198606da7…`，與 sibling QS1 `d59c5f52…` 位元組相同，gitops 沿用 qs1 digest 避免雙重滾動）；frontend live `qj1-20261218`（已含 QP1 改動，無需重建）

## 使用者建議／目標
> 「把 500m 降到 100 到 250m，limit 維持不變，應用要用 CPU 時還是可以衝上去。降到 250m 之後，現有 7 個應用加上排隊的 3 個都放得下。」

＋ 要分辨「6‑23 有空位仍排不進」的三個可能原因。

---

## 一、QP1 實作（已完成）

### 1. 新欄位 `cpu_request_millicores`
- `backend/app/schemas.py` `RunOptions`：新增 `cpu_request_millicores: int | None = Field(default=None, gt=0, le=65535)`。
- 語義：`cpu_millicores` 維持做 **limit** 基準（`limit = min(cpu*2, 32000)`）；`cpu_request_millicores` 獨立控制 **request**。若無提供，request 沿用 `cpu_millicores`（向後兼容，舊 app 不受影響）。

### 2. `_helm_parameters` 拆分 request／limit
- `backend/app/services/argocd_kubectl.py`：
  ```python
  limit_cpu = min(cpu * 2, 32000)
  req_cpu = int(run_options.get("cpu_request_millicores") or cpu)
  req_cpu = max(1, min(req_cpu, limit_cpu))   # request 不得超過 limit
  put("resources.requests.cpu", f"{req_cpu}m")
  put("resources.limits.cpu", f"{limit_cpu}m")
  ```
- `backend/app/services/direct_deploy.py`：direct fallback 路徑同一拆分規則（保持一致）。

### 3. 現有 tenant app 迁移
- 備份 `/data/app.db` → `/data/app.db.bak-qp1`。
- DB active apps 實為 **2 個**（ubuntu4、gitea）；run_options 加 `cpu_request_millicores=250`（`cpu_millicores` 仍 500 → limit 1000 不變）。
- 經 `app_reconciler.sync_app(db, app, "update")` 正常路徑重新 sync ×2，回 `{'synced': True}`。
- 另 patch 2 個孤兒 ArgoCD apps（不在 DB apps 表）：ubuntu3 requests 1000m→250m、ubuntu5 500m→250m。

### 4. 新部署預設（DeployWizard）— 揀咗最少改動做法
- `frontend/app/deploy/DeployWizard.tsx`：**沿用所選 vCPU 做 limit**（`cpu*2`），額外送 `cpu_request_millicores = max(50, round(cpuVcpu*500))`（0.5 vCPU → request 250m／limit 1000m）。**不改既有 CPU 預設值、不動 quota、不改 limit 公式** — 改動最小且同helm路徑一致。
- `frontend/lib/api.ts` RunOptions TS 型別補 `cpu_request_millicores?: number | null`。

### 5. 測試
- 新增 `backend/tests/test_workpkg_qp1.py`（離線 FakeRunner，驗證 request/limit 拆分＋clamp）。
- 修 `test_apps.py`／`test_docker_run.py` 的 strict 断言（加新欄位 `cpu_request_millicores: None`）。
- backend pytest 全套通過；frontend `npx tsc --noEmit` rc=0。

---

## 二、部署（已完成）
- backend build `qp1-20261218` → push ECR。因與 sibling QS1 commit `d59c5f52` 映像位元組相同（7 檔 md5 全等），gitops 沿用 qs1 digest，唔提交第二個 digest（避免 Recreate 雙重滾動）。
- gitops commit `e13a1b6`（`git hash-object`＋`update-index` 只提交自己改動，QS1 diff 保留）→ push。
- ArgoCD hard refresh（annotate `platform-portal`）→ Synced/Healthy rev `e13a1b6ff98f…`。
- backend pod `backend-675689cf9b-8q87h` 1/1 Running，pod 內 grep 確認 QP1 程式碼存在。
- frontend：live `qj1-20261218` bundle grep 命中 `cpu_request_millicores`（push 06:40Z 晚於改動 06:02Z/06:07Z）→ **无需重建**。

---

## 三、驗證結果（部分通過）
- ✅ **QP1 生效**：所有新 RS pod `requests.cpu` 已 = 250m（gitea／my-stack-app／ubuntu3／ubuntu4／ubuntu5）。
- ✅ deployment resources：新 pod req=250m、limit 維持（gitea/ubuntu limit=1、my-stack limit=500m）。
- ❌ **排隊 pod 仍未排到 Running**（6 個 Pending）。根因见下節 — 唔係 QP1 代码問題，係 rollout 死結＋scheduler 佔用 gap。

---

## 四、6‑23 排程之謎（診斷結論）

### 現象
租戶 ns `t-c8818350d02170d02680` 有 6 個 pod Pending（含 QP1 新 250m pod），scheduler 報 `FailedScheduling: 0/6 nodes … 3 Insufficient cpu`。6‑23 用 `describe node` 睇落有 **535m free**，但 350m effective（250m request + 100m kata overhead）嘅 pod 都排不進。

### 三個 hypotheses 判定
| # | Hypothesis | 判定 | 證據 |
|---|-----------|------|------|
| 1 | 「空位」係假象（overhead 計入 Allocated） | **部分成立** | scheduler Allocated 公式計 pod overhead（buildkitd 250m + 每 kata pod 100m）。6‑23 實際 free = **535m**（唔係 735m）。原本 gitea 要 600m（500m+100m）> 535m → 排不進。呢層解釋最初現象。 |
| 2 | 隱藏／terminating／Failed pod 佔用配額 | **排除** | `qp1_final_sum.py` 按 phase 逐 pod 加總：6‑23 全部 13 個 pod 都 Running，加總 1465m ＝ `describe node` 完全一致。冇隱藏佔用。 |
| 3 | scheduler 挂咗／cache stale | **排除（但另有發現）** | scheduler 健康（lastState exitCode 0/Completed，非 crash）；static-pod manifest bounce（restartCount 13→15）後 pods 仍 Pending；零 request probe pod 可排入 5‑33，证明 scheduler 本体正常。 |

### 真正根因（兩個叠加）

**A. Rolling update 死結（主要、可操作）**

QP1 改咗 pod template（request 500→250m）→ 產生新 ReplicaSet。但所有 tenant deployment 策略係 `maxSurge=25% / maxUnavailable=25%`（replicas=1 → surge=1、unavailable=0）。ReplicaSet 實況：

| App | 舊 RS（QP1 前） | 新 RS（QP1 後） |
|---|---|---|
| ubuntu3 | `5cf5889dcb` **Running 1000m**（5‑33） | `57b45c748c` 250m Pending |
| ubuntu4 | `764f574499` **Running 500m**（10‑44） | `7997694879` 250m Pending |
| ubuntu5 | `cc58b7b9` **Running 500m**（6‑23） | `5545b8bd5` 250m Pending |
| gitea | `768b5c75d8` 500m Pending | `568f4f49b` 250m Pending |

- 舊 pod 要等新 pod Ready 先被终止（unavailable=0），但新 pod 排不進 → **死結**，舊 pod continuous 佔住 500–1000m。
- gitea 特别：舊新兩個 RS pod 都 Pending（从未 Ready），冇舊 Running pod 佔位，纯碎係下面 gap＋其他節點唔夠位。

**B. scheduler/kubelet ~200m 幽靈佔用（次要、根因未完全確認）**

即使 QP1 降到 250m，新 pod（350m effective）在 6‑23（API 話 535m free）都排不進。`OutOfcpu` 事件显示 kubelet `used: 1835` 但 API pod-list 加總只係 1635m（10‑44）——差 ~200m。呢個 gap 同 kata pod 数量相关（6‑23 同 10‑44 各 2 個 kata pod × 100m overhead = 200m），疑似 scheduler/kubelet 重複計咗 RuntimeClass overhead，**但未完全確認**。

已排除嘅方向：RuntimeClass overhead 放大（`kata` = `podFixed: cpu 100m` 確認，非 200m）、Failed/terminating/Succeeded pod 佔用、scheduler crash、節點 taint/pressure、加總算術錯誤。

### 三節點現況（`qp1_final_sum.py` 實測，scheduler 公式）
| 節點 | API 加總 | free(API) | 备注 |
|---|---|---|---|
| 6‑23 | 1465m | **535m** | 2 個 kata pod：buildkitd（ovh 250m）、ubuntu5-old（ovh 100m） |
| 10‑44 | 1660m | **340m** | my-stack-redis 350m、ubuntu4-old 600m 等 |
| 5‑33 | 1990m | **10m** | ubuntu3-old 1100m + 6 個 Succeeded job pod（250m，不佔 scheduler 配額） |

> 注：350m effective pod 在 10‑44（340m free）同 5‑33（260m Running free）本来就排不進（唔使 gap）；只有 6‑23（535m）先應該啱排，但俾 ~200m gap 擋住。

---

## 五、建议下一步（需用户確認，屬 Operational 改動）
1. **解 rolling update 死結**（主要）：舊 RS pod 係 QP1 前殘留，should be cleaned up。可揀：
   - 逐個 app 把舊 RS scale 落 0（`kubectl -n t-c88… scale rs <old-rs> --replicas=0`），释放資源俾新 pod；或
   - 临时改 deployment 策略做 `Recreate`（先杀舊 pod 再建新），接受短暂 downtime。
   - ⚠️ 共用 Lab 环境（QH1/QI1/QJ1/QF1 可能同時跑），建议先同用户确认先做。
2. **查 ~200m 幽靈佔用**（次要）：读 control node `/etc/rancher/rke2/config.yaml`（kube/system-reserved）＋ scheduler 日誌，确认係咪 overhead 重複計或 rke2 `v1.37.3+rke2r1` 特有行为。
3. QP1 代码本身已完成同验证，无需再改。

---

## 六、改了哪些檔
**代码（`hwyuan-portal`，非 git repo，無需 commit）：**
- `backend/app/schemas.py` — `RunOptions` 新欄位 `cpu_request_millicores`
- `backend/app/services/argocd_kubectl.py` — `_helm_parameters` request/limit 拆分＋clamp
- `backend/app/services/direct_deploy.py` — direct fallback 同一規則
- `backend/tests/test_workpkg_qp1.py` — 新增 QP1 測試
- `backend/tests/test_apps.py`、`backend/tests/test_docker_run.py` — 断言修正
- `frontend/app/deploy/DeployWizard.tsx`、`frontend/lib/api.ts` — 新部署預設送 request

**Gitops（`hwyuan-gitops`）：**
- `platform/portal/backend.yaml` — commit `e13a1b6`（沿用 qs1 digest）

**DB／集群：**
- `/data/app.db` — run_options 加 `cpu_request_millicores=250`（ubuntu4、gitea）＋ 备份 `app.db.bak-qp1`
- 孤兒 ArgoCD apps：ubuntu3、ubuntu5 requests patch 落 250m