# WORKPKG-CG：2.4–2.7 後端 API 叢集端煙霧測試（唯讀）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行日期：2026-12-16（Asia/Taipei）
> 範圍：只讀。未修改任何 backend 檔、未 apply 任何集群資源、未刪除或搬移檔案。
> 本檔為唯一新增產出。

## 結論（摘要）

1. **程式碼端（本地）**：V 的 4 個 router（domains／usage／builds／compose_advanced）已存在且已在 `app/main.py` include；本地 pytest **291 passed**（V 包當時基線 240，其後其他工作包再加測試）。
2. **叢集端**：`hwyuan-portal` namespace 內 backend pod 正常 Running，但**執行中的鏡像是舊版**（image digest `sha256:0de471fa…`，ReplicaSet 建立於 2026-12-15T20:35Z，早於 V 包 2026-12-16 的改動）。執行中 API 的 `/openapi.json` 完全沒有 2.4–2.7 的任何路徑，甚至沒有 1.62 的 `/v1/stacks`。
3. **煙霧測試實測結果**：4 組新端點在 running backend 全部回 **404 Not Found**（路由不存在，非授權問題）；既有路由（`/health` 200、`/v1/tenants/me` 無 token 401「缺少bearer token」）行為正常，證明探測方法有效、backend 本體存活。
4. **NodePort 30090 對應的是 frontend（Next.js）**，不是 backend API；backend 僅 ClusterIP 8000。本機直連 30090 不通（安全群組／網路路徑【不確定】），實測改用 `kubectl port-forward` 對 `svc/backend` 與 `svc/frontend` 探測。
5. **前端整合缺口（附带發現）**：frontend `next.config.mjs` 為空（無 rewrites/proxy），且集群 env 未設 `NEXT_PUBLIC_API_BASE`（只有 server 侧 `BACKEND_URL`）→ 瀏覽器經 30090 造訪時前端以同源相對路徑打 API，會落到 Next.js 自身回 404 HTML。30090 對外煙霧測試前需先補 `NEXT_PUBLIC_API_BASE` 或 reverse proxy。

## 一、程式碼审查（唯讀）

### 1.1 main.py include 確認

`hwyuan-portal/backend/app/main.py` 已 include 全部 4 個 V router：

```python
# Phase 2 work package V (tasks 2.4-2.7)
application.include_router(domains.router)
application.include_router(usage.router)
application.include_router(compose_advanced.router)
application.include_router(builds.router)
```

### 1.2 四個 router 端點一覽（本地 openapi.json 實測列舉）

| 任務 | Router | 端點 | 認證 |
|---|---|---|---|
| 2.4 | `domains.py` | `POST /v1/apps/{app_id}/domains`（201）、`GET /v1/apps/{app_id}/domains`、`POST /v1/apps/{app_id}/domains/{domain_id}:verify`、`DELETE /v1/apps/{app_id}/domains/{domain_id}`（204） | Cognito JWT（`CurrentPrincipal`）；跨租戶 404 隔離；AuditLog 留痕 |
| 2.5 | `usage.py` | `GET /v1/usage/summary`（可選 `?app_id=` 過濾） | 同上；無租戶 404「租戶尚未建立」 |
| 2.6 | `compose_advanced.py` | `POST /v1/stacks:validate`、`POST /v1/stacks:convert-advanced` | 同上；`build:` 服務拒線 400＋指引 `POST /v1/builds`；缺 services 400 |
| 2.7 | `builds.py` | `POST /v1/builds`（201）、`GET /v1/builds`、`GET /v1/builds/{job_id}`、`POST /v1/builds/{job_id}:cancel` | 同上；仅公共 GitHub HTTPS repo（非法格式 400）；非 queued 取消 409 |

### 1.3 測試基線（本地實際執行）

```
cd hwyuan-portal/backend && .venv/bin/python -m pytest -q
→ 291 passed, 1 warning（warning 為既有 httpx deprecation）in 16.78s
```

V 包報告基線為 240 passed；其後其他工作包（如 Z 配額等）再增測試，總數上升屬預期。

## 二、叢集狀態（kubectl 實測）

### 2.1 Pods（`kubectl get pods -n hwyuan-portal`）

- `backend-887c84957-p4ns2`：**1/1 Running**，104m（node ip-172-31-30-184，IP 10.42.3.144）
- 其餘 6 個 backend pod 為 `Completed`（8h 前舊 ReplicaSet 殘留 Job/舊 pod，非 Running）
- `frontend-66665967d6-65vpg`：1/1 Running，104m

### 2.2 Services 與版本判定

| Service | Type | Port |
|---|---|---|
| backend | ClusterIP | 8000/TCP |
| frontend | NodePort | 3000:30090/TCP |

- backend Deployment 使用 image `…ecr.us-west-2.amazonaws.com/hwyuan-portal-backend@sha256:0de471fa9504…`，Revision 3，last update **2026-12-15T20:36Z**。
- **判定：running 鏡像早於 WORKPKG-V（2026-12-16）**。證據：running backend `/openapi.json` 只有 15 條路徑（`/health`、`/v1/apps`、`/v1/tenants`、`/v1/billing`、`/v1/registries`、`/v1/catalog`、`/v1/abuse`、`/v1/admin`、`/v1/subdomains`），**無** `/v1/usage/*`、`/v1/builds*`、`/v1/apps/{id}/domains*`、`/v1/stacks*`。
- ⚠️ 若要叢集端測到新端點，需重建並推送 backend image、更新 Deployment（本包唯讀，未執行）。

### 2.3 網路路徑

- 本機直連 `http://<node-ip>:30090` 全部 timeout（4 個 node IP 皆 000）→ 安全群組或路徑限制【不確定】；NodePort 对外可达性需在集群外環境另行驗證。
- 本包實際探測路徑：`kubectl port-forward svc/backend 18000:8000`、`kubectl port-forward svc/frontend 18090:3000`。

## 三、curl 煙霧測試（指令＋實測結果）

前置（本機执行；token 不寫入任何檔，用環境變數佔位）：

```bash
kubectl port-forward -n hwyuan-portal svc/backend 18000:8000 &
export TOKEN=*** Cognito access token>   # 勿提交、勿寫入文件
B=http://127.0.0.1:18000
H="-H Authorization:***"
```

### 3.1 基礎探測（實測）

| # | 指令 | 預期 | 實測（running 舊鏡像） |
|---|---|---|---|
| 0a | `curl $B/health` | 200 `{"status":"ok",…}` | ✅ 200 `{"status":"ok","version":"0.1.0"}` |
| 0b | `curl $B/v1/tenants/me`（無 token） | 401 | ✅ 401 `{"detail":"缺少bearer token"}` |
| 0c | `curl $B/openapi.json` | 含 2.4–2.7 路徑 | ❌ 無任何新路徑（舊鏡像） |

### 3.2 2.4 自訂網域（實測 + 部署新版本後預期）

```bash
curl -s -w "\n[%{http_code}]\n" $B/v1/apps/<APP_ID>/domains $H
curl -s -w "\n[%{http_code}]\n" -X POST $B/v1/apps/<APP_ID>/domains \
  -H 'Content-Type: application/json' $H -d '{"domain":"shop.example.com"}'
curl -s -w "\n[%{http_code}]\n" -X POST $B/v1/apps/<APP_ID>/domains/<DOMAIN_ID>:verify $H
curl -s -w "\n[%{http_code}]\n" -X DELETE $B/v1/apps/<APP_ID>/domains/<DOMAIN_ID> $H
```

| 情境 | 部署新版本後預期 | running 舊鏡像實測 |
|---|---|---|
| GET（有 token、租戶已建） | 200 `[]` 或綁定清單 | **404 Not Found**（路由不存在） |
| POST 合法網域 | 201 DomainOut，status=pending_verification | **404** |
| POST 非法格式 | 400 | **404** |
| POST :verify（未設 CNAME target） | 200，status=failed＋明確 error（V 設計：無 resolver 時不假裝成功） | **404** |
| DELETE | 204 | **404** |
| 無 token | 401 | 401（auth middleware 先於路由比對【不確定】——實測舊鏡像上新路徑回 404，顯示路由層先判定） |

### 3.3 2.5 用量儀表板

```bash
curl -s -w "\n[%{http_code}]\n" $B/v1/usage/summary $H
curl -s -w "\n[%{http_code}]\n" "$B/v1/usage/summary?app_id=<APP_ID>" $H
```

| 情境 | 預期 | 實測 |
|---|---|---|
| 有用量記錄 | 200 totals＋per-app＋方案基價＋estimated_total_cents | **404** |
| 空租戶 | 200 全零合同 | **404** |
| 租戶未建立 | 404「租戶尚未建立」 | **404**（無法區分是路由不存在还是租戶不存在） |

### 3.4 2.6 compose 進階

```bash
curl -s -w "\n[%{http_code}]\n" -X POST $B/v1/stacks:validate \
  -H 'Content-Type: application/json' $H \
  -d '{"services":{"web":{"image":"nginx:1.27","healthcheck":{"test":["CMD","curl","-f","http://localhost/"]},"depends_on":{"db":{"condition":"service_healthy"}}}}}'
curl -s -w "\n[%{http_code}]\n" -X POST $B/v1/stacks:convert-advanced \
  -H 'Content-Type: application/json' $H \
  -d '{"services":{"app":{"build":"./","image":"x"}}}'
```

| 情境 | 預期 | 實測 |
|---|---|---|
| validate（healthcheck＋條件 depends_on） | 200 四分類報告（mapped/adjusted/noted/blocked），ok=true | **404** |
| convert-advanced 含 `build:` | **400**＋指引改用 `POST /v1/builds` | **404** |
| 缺 services | 400 | **404** |

### 3.5 2.7 Git 建置

```bash
curl -s -w "\n[%{http_code}]\n" -X POST $B/v1/builds \
  -H 'Content-Type: application/json' $H \
  -d '{"repo_url":"https://github.com/octocat/Hello-World","image_name":"demo"}'
curl -s -w "\n[%{http_code}]\n" $B/v1/builds $H
curl -s -w "\n[%{http_code}]\n" $B/v1/builds/<JOB_ID> $H
curl -s -w "\n[%{http_code}]\n" -X POST $B/v1/builds/<JOB_ID>:cancel $H
```

| 情境 | 預期 | 實測 |
|---|---|---|
| POST 公共 GitHub repo | 201 BuildOut，status=queued（離線無 runner，不假裝執行） | **404** |
| POST 非法 URL（非 GitHub／非 HTTPS 等） | 400 | **404** |
| GET list / get | 200 | **404** |
| cancel queued job | 200 status=cancelled | **404** |
| cancel 非 queued job | 409 | **404** |

### 3.6 30090（frontend NodePort）端驗證

```bash
# 集群外（需安全群組放行）：
curl -s -o /dev/null -w "%{http_code}\n" http://<NODE_IP>:30090/
```

- 本機實測：4 個 node IP 均 timeout（不通）。
- port-forward 到 frontend 實測：`/` 回 200（Next.js 頁面正常）；`/health` 回 Next.js 404 HTML → **frontend 未 proxy 任何 API 路徑**（`next.config.mjs` 為空、未設 `NEXT_PUBLIC_API_BASE`），30090 無法直接當 API 入口。

## 四、判定與後續建議（本包未執行）

1. **叢集端 2.4–2.7 煙霧測試目前全數 404**，根因是 running backend 鏡像未含 V 改動 → 需走 build→push ECR→`kubectl set image`（或 gitops）流程重建部署後，重跑本檔 §3 全部指令。
2. 重建部署屬寫入操作，且需 ECR 憑証（Learner Lab 憑証已撤【依 WORKPKG-V 記錄】）→ 【不確定】目前是否有可用推送路徑。
3. 30090 对外 reachable 性與 frontend API base 設定，建议并入前端／部署工作包處理。
4. ACM 憑証、真實 DNS resolver、BuildKit in Kata runner 等 V 包已標記未做項，不影響本次合同級煙霧測試（以 pytest 291 passed 為準）。

## 五、證據索引

- pytest：`291 passed, 1 warning in 16.78s`（本地、含 V 的 25 個新測試在內之全集）
- running backend openapi 路徑列舉：僅 15 條 1.x 期路徑（見 §2.2）
- ReplicaSet 時間線：`backend-887c84957` 建於 2026-12-15T20:35:55Z，image digest `0de471fa…`；Deployment revision 3
- 煙霧實測 HTTP code：§3 各表「實測」欄（404×7、200×2、401×1）
- kubectl 指令全程唯讀（get／port-forward），未 apply、未 delete、未 exec 寫入
