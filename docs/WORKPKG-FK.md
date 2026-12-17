# WORKPKG-FK — BACKLOG 量測類實地量測（BL-005／BL-006／BL-007／BL-012）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行：2026-12-16 15:45–16:00 CST（Asia/Taipei）
> 範圍：`docs/BACKLOG.md` 量測類條目（BL-005 PostgreSQL 快取 migration、BL-006 HPA scale-down、BL-007 NodePort 外部複驗、同場加測 BL-012 轉址語意）。**只新增本檔**；未改 code、未刪除或搬移任何檔案；未寫入任何金鑰、密碼或權杖。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、namespace `hwyuan-portal`；節點 v1.37.3+rke2r1 ×4 全 Ready；本機量測出口 IP `140.245.120.154`（非叢集內網）。

---

## 一、結論

| 編號 | 事項 | 量測結果 | 驗收狀態 |
|---|---|---|---|
| BL-005 | PostgreSQL 快取 migration 是否已套用運行中後端 | **否**。運行中 backend 的 `DATABASE_URL=sqlite:////tmp/dev.db`（非 PostgreSQL）；程式走 `PostgresTTLCache` 分支但 Session 實際綁 SQLite；`catalog_cache_entries` 表存在（0 列）但 `alembic_version` 表不存在 → Alembic migration 未在 runtime 執行過，表是 `Base.metadata.create_all()` 建出來的 | ✅ 有實際輸出 |
| BL-006 | HPA scale-down 收斂觀察 | ✅ **實測到完整循環**：`chart-pkg/basic` 2→4→5（CPU 燒載）→縮回 **2**；`SuccessfulRescale New size: 2; reason: All metrics below target`，`lastScaleTime=2026-12-16T07:56:48Z`，距 CPU 落回目標以下約 4m40s（符合預設 300s scale-down stabilization window） | ✅ 有實際輸出 |
| BL-007 | NodePort 30080／30090 外部可達性 | ✅ **外部複驗通過**：以 AWS `describe-instances` 取得 4 節點當前 public IP，4×2=**8 組全 HTTP 200**（30080 nginx、30090 hwyuan-portal 前端）。註：`kubectl get nodes` 的 EXTERNAL-IP（44.247.27.229）為過期值，用該 IP 會 timeout（與 BL-057 一致） | ✅ 有實際輸出 |
| BL-012 | HTTP→HTTPS 實測 308 vs 任務文字 301 | 重測仍為 **308**（`http://whoami.apps.hwyuan.uk/` → `Location: https://whoami.apps.hwyuan.uk/`），與 DN 包一致；語意差異待 owner 拍板不變 | ✅ 有實際輸出（決策仍待 owner） |

> 其他量測類條目（BL-015、BL-016、BL-029、BL-048、BL-055、BL-066、BL-067、BL-071）不在本包範圍，未量測。

---

## 二、證據

### BL-005 PostgreSQL 快取 migration（runtime 佐證）

**指令與輸出（2026-12-16 約 15:48–15:52 CST）**

```
$ kubectl -n hwyuan-portal get deploy backend -o jsonpath='{.spec.template.spec.containers[0].env}'
[{"name":"APP_ENV","value":"production"},{"name":"DATABASE_URL","value":"sqlite:////tmp/dev.db"}]

$ kubectl -n hwyuan-portal exec deploy/backend -- env | grep -iE 'DATABASE|CATALOG|POSTGRES'
DATABASE_URL=sqlite:////tmp/dev.db
（無 CATALOG_CACHE_BACKEND → 套用程式預設值 postgres）

$ kubectl -n hwyuan-portal exec -i deploy/backend -- python -   # 於 Pod 內執行
engine: sqlite:////tmp/dev.db
cache_class: PostgresTTLCache
row_count: 0
alembic_row: None

# sqlite /tmp/dev.db 實際 schema
tables: ['abuse_reports','apps','audit_logs','autoscaling_groups','build_jobs',
         'catalog_cache_entries','custom_domains','image_imports','nodes',
         'phone_verifications','plans','registries','stacks','subdomains',
         'tenants','usage_records','wallet']
alembic_version -> ERR: no such table: alembic_version
catalog_cache_entries -> []   （0 列）
```

**佐證檔（程式碼事實，未改動）**
- `hwyuan-portal/backend/app/routers/catalog.py:47`：`CATALOG_CACHE_BACKEND` 預設 `postgres` → `PostgresTTLCache(SessionLocal)`。
- `hwyuan-portal/backend/app/main.py:39`：`Base.metadata.create_all(bind=engine)`（啟動建表）。
- `hwyuan-portal/backend/alembic/versions/a1c0e5f9d2b4_catalog_cache_entries_1_34.py`：migration 檔存在，但 runtime DB 內無 `alembic_version`。
- 全叢集 PostgreSQL 盤點：`kubectl get deploy,sts -A | grep -iE 'postgres|pgbouncer'` 僅 `img-compat/deployment.apps/postgres 1/1`（屬 img-compat，非 portal backend；backend 無對應 Service／env）。

**判讀**
1. 運行中 backend 的 DB 是 SQLite（容器內 `/tmp/dev.db`，Pod 重啟即重新 `create_all`）；**並未接 PostgreSQL**，因此「PostgreSQL 快取 migration 是否已套用到運行中後端」= 未套用（也無從套用）。
2. `catalog_cache_entries` 表在 SQLite 內存在且 0 列，來源是啟動時 `create_all()`，不是 Alembic（`alembic_version` 不存在）。
3. 程式層選到的類別確實是 `PostgresTTLCache`，只是 `SessionLocal` 實質指向 SQLite → 對外表現等於「用 SQLite 表做 TTL 快取」。

---

### BL-006 HPA scale-down 收斂（實測）

**叢集現有 HPA 盤點（量測前）**

```
$ kubectl get hpa -A
NAMESPACE   NAME              REFERENCE              TARGETS              MINPODS   MAXPODS   REPLICAS   AGE
chart-pkg   basic             Deployment/basic       cpu: 2%/70%          2         5         2          8h
default     cert-demo         Deployment/cert-demo   cpu: <unknown>/70%   2         5         2          10h
demo        whoami-hpa-test   Deployment/whoami      cpu: <unknown>/70%   2         5         2          8h
```

- `default/cert-demo`：`AbleToScale=False, FailedGetScale: deployments.apps "cert-demo" not found`（目標已不存在）。
- `demo/whoami-hpa-test`：`ScalingActive=False, FailedGetResourceMetric: missing request for cpu in container whoami`（`whoami` container resources 為 `{}`）→ 這顆 HPA 目前無法計算 replicas，**不能**用來觀測 scale-down。
- AW 包當初的 `hpa-demo` 已不在叢集（HPA 僅餘上列 3 顆）。
- 因此選 `chart-pkg/basic`（nginx:1.27-alpine，requests cpu 100m、limits cpu 500m，minReplicas 2、maxReplicas 5、target cpu 70%，無自訂 behavior → 套預設：scaleDown stabilizationWindowSeconds=300）做實測。

**實測方法**：對 `chart-pkg/basic` 兩個 Pod 各用 `kubectl exec` 跑 75 秒 `while :; do :; done` 燒 CPU，每 15 秒輪詢 HPA；燒載結束後持續輪詢至縮回 2。（耗時約 10 分鐘；只影響 2 個測試 Pod，未改任何 manifest。）

**時序（UTC 日誌原文摘錄；CST = UTC+8）**

```
07:50:11 baseline: basic  Deployment/basic  cpu: 2%/70%    2  5  2  8h
07:50:29 basic  Deployment/basic  cpu: 2%/70%    2  5  2
07:50:45 basic  Deployment/basic  cpu: 128%/70%  2  5  2
07:51:02 basic  Deployment/basic  cpu: 467%/70%  2  5  4
07:51:18 basic  Deployment/basic  cpu: 490%/70%  2  5  5   ← 到達 maxReplicas=5
07:51:34 basic  Deployment/basic  cpu: 198%/70%  2  5  5
07:51:50 basic  Deployment/basic  cpu: 192%/70%  2  5  5
07:52:07 basic  Deployment/basic  cpu: 6%/70%    2  5  5   ← 燒載結束，CPU 落回目標以下
07:52:23 ~ 07:56:46  cpu: 2–3%/70%   2  5  5     （stabilization window 期間維持 5）
07:57:03 basic  Deployment/basic  cpu: 3%/70%    2  5  5
07:57:19 basic  Deployment/basic  cpu: 2%/70%    2  5  2   ← 縮回 minReplicas=2
07:58:25 ~ 08:00:03  cpu: 2–3%/70%  2  5  2
```

**HPA events 與最終 status（08:00:05 UTC 擷取）**

```
$ kubectl -n chart-pkg get events --field-selector reason=SuccessfulRescale --sort-by=.lastTimestamp
LAST SEEN   TYPE     REASON              OBJECT                          MESSAGE
9m32s       Normal   SuccessfulRescale   horizontalpodautoscaler/basic   New size: 4; reason: cpu resource utilization (percentage of request) above target
9m16s       Normal   SuccessfulRescale   horizontalpodautoscaler/basic   New size: 5; reason: cpu resource utilization (percentage of request) above target
3m16s       Normal   SuccessfulRescale   horizontalpodautoscaler/basic   New size: 2; reason: All metrics below target

$ kubectl -n chart-pkg get hpa basic -o jsonpath='{.status}'
currentMetrics: cpu averageUtilization=2, averageValue=2m
currentReplicas=2, desiredReplicas=2, lastScaleTime=2026-12-16T07:56:48Z
conditions: AbleToScale=True (ReadyForNewScale) / ScalingActive=True (ValidMetricFound)
            ScalingLimited=True (TooFewReplicas：「desired < minReplicas」= 已收斂到下限)

$ kubectl -n chart-pkg get pods -o wide
basic-5979bd8bd5-4qwdp   1/1 Running   2 (40m ago)   9h     ...
basic-5979bd8bd5-szx5j   1/1 Running   0             9m32s  ...
```

**判讀**
- scale-up 2→4→5 與 scale-down 5→2 均為 HPA 控制器自動觸發，全程 `SuccessfulRescale` 事件可稽。
- CPU 於 07:52:07Z 落回目標以下、`lastScaleTime` 07:56:48Z 才縮容，延遲 ≈4m40s–5m，與 Kubernetes 預設 scale-down `stabilizationWindowSeconds=300` 一致；縮容步幅一次 5→2，符合預設 policy（每 15s 可縮 100%）。
- BL-006（AW 僅記 scale-up 1→3）的「scale-down 收斂」已補測完成（以 chart-pkg/basic 為對象）。

---

### BL-007 NodePort 外部可達性（外部複驗）

**節點當前 public IP（AWS EC2 describe-instances；region us-west-2）**

```
i-0e7dea754142475b3  172.31.0.41    44.243.159.68   sg-0a0ded879f15b2787
i-089739bd5c907ece9  172.31.8.178   16.147.49.51    sg-0a0ded879f15b2787
i-09ea8faaf36422b4e  172.31.30.184  34.212.27.127   sg-0a0ded879f15b2787
i-0be8fe69d3ce5fab2  172.31.38.199  54.184.57.55    sg-0a0ded879f15b2787
```

> 對照：`kubectl get nodes -o wide` 僅 control-plane 顯示 EXTERNAL-IP `44.247.27.229`、其餘 `<none>`；`44.247.27.229` 已不在現行 instance 清單內（過期標註，呼應 BL-057）。首次以該 IP 測 30080/30090 全部 timeout，屬 IP 過期而非服務故障。

**外部量測（來源 IP 140.245.120.154，非叢集網路）**

```
$ for ip in 44.243.159.68 16.147.49.51 34.212.27.127 54.184.57.55; do
    for p in 30080 30090; do curl -sS -o /dev/null -m 6 -w "%{http_code}\n" http://$ip:$p/; done
  done
44.243.159.68:30080 -> HTTP 200 (0.39s)      44.243.159.68:30090 -> HTTP 200 (0.37s)
16.147.49.51:30080  -> HTTP 200 (0.35s)      16.147.49.51:30090  -> HTTP 200 (0.35s)
34.212.27.127:30080 -> HTTP 200 (0.37s)      34.212.27.127:30090 -> HTTP 200 (0.37s)
54.184.57.55:30080  -> HTTP 200 (0.36s)      54.184.57.55:30090  -> HTTP 200 (0.40s)
```

**回應內容抽樣**
- `http://44.243.159.68:30080/` → nginx 預設歡迎頁（`<title>Welcome to nginx!</title>`）。
- `http://34.212.27.127:30090/` → hwyuan-portal 前端 HTML（`<html lang="zh-Hant">`、Next.js `/_next/`）。

**SG 規則（hwyuan-lab-sg，節點均掛此 SG）**
- tcp 30080：`0.0.0.0/0`
- tcp 30090：`0.0.0.0/0`
- tcp 80：`0.0.0.0/0`
- tcp 6443：僅 `140.245.120.154/32`（= 本機出口 IP）
- tcp 30879：僅 `hwyuan-apps-nlb-sg`
- 另含自我 SG 全協定規則

**附帶觀測（連動 BL-055，未變更判定）**
- 以本機（在 6443 allow-list 內）測 `https://16.147.49.51:6443/version` → HTTP 401（TLS 可通）。與 BL-055 一致：allow-list 內來源無法自證「清單外不可達」，BL-055 仍待清單外來源複掃。

**判讀**
- BL-007 的外部可達性已於本包直接複驗：**30080／30090 在 4 個節點公網 IP 全數 HTTP 200**，SG 亦明列 0.0.0.0/0。
- 風險維持：節點 public IP 會浮動（BL-056）、kubectl EXTERNAL-IP 標註失真（BL-057）→ 複驗時務必以 `aws ec2 describe-instances` 為準。

---

### BL-012 HTTP→HTTPS 轉址（同場加測）

```
$ curl -skI -m 10 -o /dev/null -w 'status=%{http_code} redirect=%{redirect_url}\n' \
    http://whoami.apps.hwyuan.uk/
status=308 redirect=https://whoami.apps.hwyuan.uk/

$ curl -skI https://console.hwyuan.uk/api/   → status=308 → https://console.hwyuan.uk/api
$ curl -skI https://console.hwyuan.uk/      → status=200
$ curl -skI https://whoami.apps.hwyuan.uk/  → status=200
```

**判讀**：與 WORKPKG-DN 記載一致（Traefik `redirectScheme permanent=true` 固定語意 308，RFC 7538）。「任務文字 301 vs 實測 308」仍需 owner 拍板是否接受 308（功能等價、保留 method/body）。

---

## 三、未解決事項

1. **BL-005（環境前提待決）**：目前 runtime 後端是 SQLite（`/tmp/dev.db`，Pod 重啟即失）；要讓「PostgreSQL 快取」成為事實，需先提供 portal backend 的 PostgreSQL 連線（目前叢集僅 img-compat 有 postgres，且未接線）並改 `DATABASE_URL`，再跑 `alembic upgrade head`（現 DB 無 `alembic_version`）。此屬部署／設定決策與變更，非本量測包（不改 code）可完成。
2. **BL-006（HPA 對象差異）**：AW 包原 `hpa-demo` 已不在叢集；現存兩顆 demo HPA 有缺陷（`whoami-hpa-test` 缺 cpu requests → ScalingActive=False；`cert-demo` 目標 Deployment 不存在 → FailedGetScale）。若需保留該 demo 的 scale-down 佐證，需補 `whoami` 的 resources.requests（或重建 hpa-demo）；本次已用 `chart-pkg/basic` 取得合法 scale-down 收斂證據。
3. **BL-007（IP 浮動）**：外部複驗雖全 200，但節點無 EIP、public IP 會變（BL-056），且 `kubectl` EXTERNAL-IP 標註過期（BL-057）；後續複驗／文件引用一律改用 AWS API 查詢，勿用 kubectl 標註。
4. **BL-012（待 owner）**：308 vs 301 語意差異仍需拍板；本次重測未改變結論。
5. **本包未覆蓋之量測類條目**：BL-015、BL-016、BL-029、BL-048、BL-055、BL-066、BL-067、BL-071（建議另包處理）。
6. **副作用聲明**：僅在 `chart-pkg/basic` 兩個 Pod 內做 75 秒 CPU 燒載（`kubectl exec`，未改任何 Deployment／HPA／Service／manifest），HPA 已自動回到 minReplicas=2（2/2 Ready），無殘留臨時資源。
