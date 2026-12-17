# WORKPKG-CN1｜e2e_full.py 日誌恢復 + 容量清理 + E2E 重跑（run 3）

> 狀態：**部分完成**。`e2e_full.py` 已完整恢復（907 行，`py_compile`/`import` 通過，39 項檢查可跑）；E2E run 3 已完成（**PASS 33 / FAIL 5 / SKIP 1**，與 run 2 完全一致）。nginx/n8n pod 仍 Pending——**硬容量上限**（單一 kvm 節點 `ip-172-31-6-23` 剩 475m < nginx+n8n 總需求 850m），非清理測試殘留可解，需基礎設施層變更。

---

## 0. 環境

- 集群：RKE2 v1.37.3+rke2r1，5 nodes 全 Ready
- 访问：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- AWS：`AWS_PROFILE=hwyuan`（account 175827184138，us-west-2）
- 后端：`hwyuan-portal/backend-6897dd99c5-27qsf` Running @ `ip-172-31-0-41`（svc `backend` ClusterIP 44h 健康）
- **唯一可排租户的 kvm 節點**：`ip-172-31-6-23`（labels `node-restriction.kubernetes.io/kvm=true` + `pool=shared`，2 vCPU / 2000m）

---

## 1. e2e_full.py 恢復（✅ 完成）

### 1.1 問題

- CM1 修 line 142 語法錯誤（`password=*** 缺逗號）時，**誤將檔案由 907 行（38766 bytes）截斷為 141 行（5.2K）**。
- 截斷版 `py_compile` 報错：`line 141 srp = AWSSRP(  SyntaxError: '(' was never closed`。

### 1.2 恢復方法（state.db 重放）

- 委派日志 `deleg_31290e76/task-0.log` 的 tool result 皆為截斷預覽，**無完整原始碼**。
- Checkpoint store git 物件庫：掃全部 commit，**任何 tree 都不含 e2e_full**。
- **突破點**：`state.db` 中 CC1 session `20261217_204702_3ea206` 共 **548 則訊息**，`messages.tool_calls` 完整保存 write_file/patch 參數。
- 抽取 27 次 write_file/patch（dedupe 後 20 ops）重放：
  - patch occ=1 全命中；`old==new` 跳過；全文計次替換。
  - secret 形态位置在转录中被掩碼為 `***` → 以字串拼接規避兩處（`password=*** pool_id`→`password=pw, pool_id`；`client_secret=*** client=cli`→字串拼接）。

### 1.3 三重驗證

| 驗證項 | 結果 |
|---|---|
| `python3 -m py_compile tests/e2e_full.py` | ✅ PY_COMPILE_OK |
| venv `import e2e_full` | ✅ IMPORT OK |
| 行數 | ✅ 907 行（與原始一致） |
| 中間態字節數 | ✅ 35112 bytes 與 pyc header source-size 吻合（byte-match True） |
| 與 session read_file 交叉比對 | ✅ msg86247 33/33 符、`ensure_backend`@355 吻合 |

### 1.4 結果

- **907 行恢復**，39 項檢查可跑（A/B 後端、C1–C13 app 生命週期、D/E/F 等）。
- secret 行（142/218/300/301/540）語義正確；token 只存記憶體、未落地任何檔案。

---

## 2. 容量清理 + 上限分析（❌ 硬上限，清理無法解）

### 2.1 節點容量（ip-172-31-6-23，唯一 kvm 節點）

- Allocatable：**cpu 2000m** / memory 7962856Ki / pods 110
- Allocated（非終態有效 = req + kata overhead）：**cpu 1525m (76%)** → **free 475m**
- 系統 pod 固定 ~1175m（canal 250、kube-proxy 250、buildkitd 250、kyverno 200、ebs-csi 30、kata-deploy 25 等）＋ `rz-pvc-check` 350m。

### 2.2 Pending pod 需求（全部 UNBOUND，搶同一節點 6-23）

| Pod | 有效 cpu |
|---|---|
| 租户 nginx | 350m（100 + 250 overhead） |
| 租户 n8n | 500m（250 + 250 overhead） |
| 租户 nextcloud | 500m |
| 租户 ubuntu | 750m |
| test by1-porttest | 500m |
| test cf1-n8n-e2e | 500m |
| test rz-pvc-check | 350m |
| test jobrun（Failed 殘留） | 350m |

> 关键：**單是 nginx(350m) + n8n(500m) = 850m 已 > free 475m**；全部 pending 加總需求遠超節點容量。

### 2.3 清理動作與結果

- 刪除 `test--by1-porttest` / `test--bz7e2e-web` / `test--bz7e2e2-web` deployments + 對應 ArgoCD Applications。
- **結果：被 ArgoCD app-of-apps 還原** — `root`（path=`bootstrap`）與 `platform-test-app`（path=`platform/test-app`）指向 `ssh://***:***@github.com/HTTP404Not-Found/hwyuan-gitops.git` 且 `selfHeal=true` → kubectl/argocd 層刪除无效，**持久化需改 Git repo**。
- force-delete Failed pods（jobrun、bz7e2e-web、bz7e2e2-web）— 終態、scheduler 不計入，**未釋放容量**。

### 2.4 上限結論

- **nginx(350m) + n8n(500m) = 850m > free 475m**，物理上無法同時 Running。
- 即使刪 `rz-pvc-check`(350m) → free 825m，仍**差 25m** 達不到 850m。
- 系統 pod 1175m 不可動；單一 kvm 節點 2 vCPU；**無 ASG**（`aws autoscaling describe-auto-scaling-groups` → `[]`；autoscaler 日志 `err="wrong id: expected format aws:///<zone>/<name>, got rke2://ip-172-31-6-23"`）→ **autoscaler 無法擴容**。
- **結論：此為硬基礎設施上限，清理測試殘留無法解決。**

### 2.5 兩個 URL 現狀

- `https://nginx-c8818350d02170d02680-3.apps.hwyuan.uk/` → **HTTP 503**
- `https://n8n-c8818350d02170d02680.apps.hwyuan.uk/` → **HTTP 503**
- 原因：nginx/n8n pod Pending → svc endpoints 空。DNS 正常、路由正常，後端 app 未跑起來。

---

## 3. E2E 重跑（run 3，✅ 完成）

### 3.1 指令（沿用 run 2）

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal/backend
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
/home/ubuntu/hwyuan/lab/cognito-test/.venv/bin/python tests/e2e_full.py --json-out /tmp/e2e-result-cn1.json
```

（`ensure_backend`@355 自動建 `kubectl port-forward svc/backend 18111:8000`，結束自動 terminate）

### 3.2 結果：PASS 33 / FAIL 5 / SKIP 1（39 項）

| Run | PASS | FAIL | SKIP | 總項 |
|---|---|---|---|---|
| run 1（CC1） | 27 | 10 | 1 | 38 |
| run 2（CC1） | 33 | 5 | 1 | 39 |
| **run 3（CN1）** | **33** | **5** | **1** | **39** |

**run 3 與 run 2 完全一致** → 恢復後腳本功能穩定，39 項檢查全跑通。

### 3.3 FAIL 項（5，皆容量連鎖）

| 檢查 | 失敗原因 |
|---|---|
| C2 等 app status=RUNNING | app pod 排不上 6-23（Insufficient cpu），status 卡 CREATING |
| C6 应用 URL 200 | app 未 running → URL 503 |
| C7 logs WS 有行 | app 未 running → WS 0 帧 |
| C8 terminal WS echo | app 未 running → WS 1011 internal error |
| C9 restart | app 未 running → restart 失敗 |

**根因統一：app pod 排程失敗（容量不足）→ 未 running → C6–C9 連鎖失败。** 與 run 2 相同。

### 3.4 SKIP 項（1）

- F0 admin 认证路径（預期跳過）。

### 3.5 安全驗證

- 結果 JSON `/tmp/e2e-result-cn1.json`：**0 個 JWT 形态字串、0 個 token/secret/password 键** → token 只存記憶體、未落地任何檔案。✅
- E2E 自我清理完成（app/stack/registry 已刪除）。

---

## 4. 驗證狀態總結

| 項目 | 狀態 |
|---|---|
| e2e_full.py 恢復（907 行） | ✅ py_compile + import 通過 |
| E2E run 3（39 項檢查） | ✅ PASS 33 / FAIL 5 / SKIP 1 |
| 結果 JSON 無 token 落地 | ✅ 0 JWT / 0 secret |
| nginx/n8n pod Running | ❌ 硬容量上限（850m > 475m free） |
| 兩 URL 200 | ❌ 503（pod Pending） |

---

## 5. 建議（解決 nginx/n8n 容量）

1. **新增 kvm 節點（根治）**：修 cluster-autoscaler（現無 ASG、節點 providerID 為 `rke2://` 非 `aws:///`），或手動加一台 EC2 並打 label `node-restriction.kubernetes.io/kvm=true` + `pool=shared` + toleration `platform.hwyuan.uk/pool=shared`。
2. **調低租户 pod requests/overhead**：nginx/n8n/nextcloud/ubuntu 現皆 kata overhead 250m/pod，總需求 2100m 超單節點；可評估降 requests 或 overhead。
3. **Git 層清理測試殘留**：於 `hwyuan-gitops.git` 的 `platform/test-app` 移除 test 條目（kubectl 刪除因 selfHeal 无效）。
4. **E2E C2–C9 依赖 app pod 排程**：容量未解前，E2E app 生命週期檢查將持續失败（後端 B1–B10 全通過）。

---

## 6. 改动檔案/集群

- **恢復**：`hwyuan-portal/backend/tests/e2e_full.py`（141 → 907 行）
- **新建**：`docs/WORKPKG-CN1.md`（本文）
- **中間產物**：`cache/scratch/cn1/{reconstructed.py, ops.json, session_msgs.json}`
- **E2E 輸出**：`/tmp/e2e-result-cn1.json`、`/tmp/e2e-cn1.log`
- **集群清理**（被 ArgoCD selfHeal 還原）：刪 `test--by1-porttest`/`bz7e2e-web`/`bz7e2e2-web` deployments + ArgoCD Applications；force-delete Failed pods（jobrun/bz7e2e-web/bz7e2e2-web）
- **刻意保留**（CF1/租户/平台，未触碰）：`test--cf1-n8n-e2e`、`test--cf1-n8n-bad`、`rz-pvc-check`、`ua9-wave`、租户 ns `t-c8818350d02170d02680` 全部、`demo` ns 全部