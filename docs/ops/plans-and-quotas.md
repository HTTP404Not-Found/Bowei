# hwyuan Cloud 方案與配額模板

> **【草稿】** 版本 v0.2｜2026-12-16 修訂（工作包 HO，task 2.22）｜狀態：草稿，數值為【推定】建議值，需依 benchmark 與使用者確認後定案。
> 依據：`tasks.md` 2.22 DoD（每個方案對應 ResourceQuota、LimitRange、映像大小上限、可用 tier 與連接埠數；變更方案時自動套用）；`decisions.md` 第 12、13 項；architecture.md（信任分級、映像大小、tcp-gateway）。
> v0.2 修訂：依 `docs/WORKPKG-GL.md`（BL-029，2026-12-16）建議值下修共享方案配額、修正專屬方案 pods／services 與 LimitRange，並回填 `hwyuan-portal/backend/data/plans.yaml`；價格相關註記【建議待 owner】見 §9。
> 價格欄位一律「待確認」（待任務 3.10 成本模型）。

## 1. 設計原則

1. **方案 → tier**：`shared`（共享池 Kata）或 `dedicated`（專屬節點）。租戶 namespace 以標籤 `platform.hwyuan.uk/plan` 記錄方案；`tier` 由方案推導。
2. **配額雙層**：`ResourceQuota`（namespace 總量上限）＋ `LimitRange`（單一容器／Pod 預設值與上下限）。方案上限以 `requests` 為準，避免節點被 overcommit 壓垮（architecture.md：方案 requests 要貼近實際用量）。
3. **映像大小上限**：以壓縮後大小計；超過者退件並提示「需改用專屬節點」（architecture.md）。由 image-inspector 回傳大小、准入政策檢查。
4. **連接埠數**：只計 `tcp.hwyuan.uk` 的 TCP/UDP 對外埠（tcp-gateway 建立的 NodePort／NLB listener）；HTTP 經 Traefik 不另計。NLB listener 每台最多 50 個（architecture.md），配額不得超過池容量。
5. **信任分級**：未完成付款驗證之新帳號只能使用 `shared-mini`，不可開對外埠（0 埠）、不可用專屬節點；驗證通過後才可選其他方案。
6. **變更方案自動套用**：方案為宣告式模板（Git），由 reconciler 對租戶 namespace 套用；見第 6 節。

## 2. 方案一覽（6 方案，涵蓋四類方案）

> 下表所有數值皆為【推定】，單位：CPU 為 vCPU、記憶體／儲存為 GiB；價格待確認。

| 方案代號 | 名稱 | tier | 信任等級 | 對外埠上限 | 映像壓縮上限 | CPU req/limit | 記憶體 req/limit | Pods | Services | NodePorts | PVC / 儲存 | 每堆疊服務 | 價格 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `shared-mini` | 共享池・入門（新帳號預設） | shared | 未驗證可用 | 0 | 512 MiB | 0.5 / 1 | 1 / 2 GiB | 5 | 5 | 0 | 1 / 1 GiB | 5 | 待確認 |
| `shared-std` | 共享池・標準 | shared | 驗證後 | 5 | 1 GiB | 2 / 4 | 6 / 12 GiB | 20 | 15 | 5 | 3 / 20 GiB | 10 | 待確認 |
| `shared-pro` | 共享池・進階 | shared | 驗證後 | 20 | 2 GiB | 4 / 8 | 12 / 24 GiB | 40 | 40 | 20 | 10 / 200 GiB | 10 | 待確認 |
| `ded-linux` | 專屬 Linux | dedicated | 驗證後 | 50 | 5 GiB | 30 / 60 | 120 / 240 GiB | 60 | 60 | 50 | 10 / 500 GiB | 10 | 待確認 |
| `ded-gpu` | 專屬 GPU | dedicated | 驗證後 | 20 | 10 GiB | 14 / 28 | 56 / 112 GiB | 28 | 28 | 20 | 5 / 500 GiB | 10 | 待確認 |
| `ded-win2022` | 專屬 Windows Server 2022 | dedicated | 驗證後 | 20 | 10 GiB | 12 / 24 | 48 / 96 GiB | 24 | 24 | 20 | 5 / 500 GiB | 10 | 待確認 |

補充：
- v0.2 起共享方案配額依 `docs/WORKPKG-GL.md`（BL-029）量化結論下修：單台 t3.large 僅 2 vCPU／8 GiB、worker allocatable 7,816.2 MiB，原值（合計 83 vCPU）遠超節點容量；新值以「1–2 台 t3.large 可承載」為上限【建議待 owner】。
- 專屬方案配額以「綁定機型扣除系統保留」為上限；v0.2 綁定建議【推定，待 owner】：`ded-linux`→m6i.8xlarge（32/128，配額 30/120 不變）、`ded-gpu`→g4dn.4xlarge（16/64，配額 14/56）、`ded-win2022`→m6i.4xlarge（16/64，保留 4 vCPU/16 GiB 給 Windows 與系統，配額 12/48）；`m6i.large` 等 Learner Lab 降級值不可作為正式依據。
- 單一 Pod 上限（LimitRange pod max）收斂為不超過方案配額（GL §一.5）：std 2/4Gi、pro 4/8Gi、gpu 14/56Gi、win 12/48Gi；`shared-mini` 維持 1 vCPU / 2 GiB。
- `ded-gpu` 另需 `nvidia.com/gpu: 1`（或該方案 GPU 數）配額，待 GPU 機型確認。
- `ded-win2022` 只接受 `os.version 10.0.20348.*`（Windows Server 2022）；映像較大故上限放寬為 10 GiB【推定】。
- compose 上限沿用 decisions.md 第 23 項：每堆疊 10 個服務、compose 檔 256 KiB、專案壓縮檔 10 MiB（依方案調整，待確認）。
- 子網域保留 30 天（decisions.md 第 5 項，待確認），與方案無關。
- pods 上限同步收斂（GL R3，pods × 預設 request ≤ requests 配額）：shared-pro 50→40（40×100m＝4 vCPU）、ded-gpu 40→28、ded-win2022 40→24（×500m）。

## 3. ResourceQuota 模板

以 `shared-std` 為例（每個方案一份，置於 `hwyuan-gitops/platform/plans/<plan>/resourcequota.yaml`【推定路徑】）：

```yaml
apiVersion: v1
kind: ResourceQuota
metadata:
  name: plan-quota
  namespace: tenant-<租戶>
  labels:
    platform.hwyuan.uk/plan: shared-std
spec:
  hard:
    requests.cpu: "2"    # v0.2（GL 建議；原 "4"）
    requests.memory: 6Gi  # v0.2（原 8Gi）
    limits.cpu: "4"      # v0.2（原 "8"）
    limits.memory: 12Gi   # v0.2（原 16Gi）
    pods: "20"
    services: "15"
    services.nodeports: "5"
    services.loadbalancers: "0"
    persistentvolumeclaims: "3"
    requests.storage: 20Gi
```

- `services.nodeports` 即對外埠上限的硬限制（tcp-gateway 每個 TCP/UDP 埠會建立 NodePort）；`services.loadbalancers` 固定 0（租戶不得自建 LB）。
- 專屬方案另加 GPU 資源：`requests.nvidia.com/gpu: "1"`（`ded-gpu`）。
- 配額以 namespace 為單位；共享池租戶可有多個應用，但共用同一 namespace 配額（由方案定義是否允許多 namespace【待確認】）。

## 4. LimitRange 模板

```yaml
apiVersion: v1
kind: LimitRange
metadata:
  name: plan-limits
  namespace: tenant-<租戶>
spec:
  limits:
    - type: Container
      defaultRequest:
        cpu: 100m
        memory: 128Mi
      default:
        cpu: 500m
        memory: 512Mi
      max:
        cpu: "1"       # v0.2（GL R4；原 "2"）
        memory: 2Gi   # v0.2（原 4Gi）
      min:
        cpu: 10m
        memory: 16Mi
    - type: Pod
      max:
        cpu: "2"      # v0.2（GL R4；原 "4"）
        memory: 4Gi  # v0.2（原 8Gi）
```

- 各方案只調整 `max`（單一容器上限）與 `default`／`defaultRequest`；`shared-mini` 之 Pod max 為 1 vCPU / 2 GiB；v0.2 起各方案 Pod／容器 max 收斂為不超過方案配額（std 容器 1/2Gi、Pod 2/4Gi；pro 容器 2/4Gi、Pod 4/8Gi；gpu Pod 14/56Gi；win Pod 12/48Gi）【建議待 owner】。
- 未指定 resources 的 compose 服務，套用 `defaultRequest`／`default`（architecture.md 列「未設定時套用方案預設」）。

## 5. 映像大小上限的落實

1. image-inspector 於解析 tag→digest 時回傳壓縮後大小（含所有層）。
2. 准入政策（VAP＋Kyverno 雙重驗證，architecture.md）比對 `platform.hwyuan.uk/plan` 對應上限；超過即拒絕，訊息：「映像超過方案 `<plan>` 上限 `<N>`，請縮小或改用專屬方案」。
3. 現有准入政策僅驗來源與 `@sha256:` digest；大小檢查為 **待實作**，需在 Kyverno 測試後回填（見 `hwyuan-gitops/KYVERNO-CLI-TESTS.md`）。
4. 專屬節點不套用共享池上限（仍受 10 GiB 硬上限保護）。

## 6. 方案變更時自動套用

1. 租戶於 console 選新方案 → API 檢查信任等級、付款狀態、目前用量是否超過新方案（超過則要求先縮容）。
2. API 寫入 DB `tenants.plan`（欄位名待確認）。
3. plan-controller／app-reconciler 偵測變更，render `<plan>` 模板 → 更新 namespace 的 ResourceQuota／LimitRange／NetworkPolicy（並同步 Argo CD Application）。
4. 若為降級：**先檢查現用量**；不刪既有資源，但新建立會被新配額擋下；提示租戶縮容至新上限。
5. 若為升級：先套新配額再放寬准入（如映像大小）。
6. 驗證：

```bash
kubectl -n tenant-<租戶> get resourcequota plan-quota -o yaml
kubectl -n tenant-<租戶> get limitrange plan-limits -o yaml
kubectl -n tenant-<租戶> describe resourcequota plan-quota
kubectl -n tenant-<租戶> get pods --no-headers | wc -l
```

> 上述 controller 與路徑為【推定】設計，實際 repo 結構與控制器名稱待確認（目前 hwyuan-gitops 多為 placeholder）。

## 7. 實作現況（對照 backend，唯讀盤點）

> 盤點日期 2026-12-16；來源：`hwyuan-portal/backend/`（`app/services/plans_data.py`、`data/plans.yaml`、`app/services/quotas.py`、`app/routers/quotas.py`）；「變更方案自動套用」與准入層部分依 CJ／FN／HO／KD／LN 證據更新（WORKPKG-MZ 對齊）。

| 文件設計 | 實作現況 | 差距 |
|---|---|---|
| 6 方案 ResourceQuota／LimitRange 模板 | ✅ `data/plans.yaml` 已定義全部 6 方案（代號 `dedicated-linux/gpu/win2022`，與文件 `ded-*` 對應），`plans_data.py` 完整驗證 schema（quota、limits、compose、gpu、os_constraint、信任分級：shared-mini 免驗證且 0 埠、`services_loadbalancers` 固定 0、requests ≤ limits） | 文件代號與 plans.yaml 代號不一致（`ded-linux` vs `dedicated-linux`），需統一 |
| 映像大小上限（准入政策檢查） | ⚠️ API 層已有：`quotas.py` 之 image size／volume size 檢查（`GET /v1/quotas/limits`、`POST /v1/quotas/check`，超過回 422），資料源 `plans.yaml` 之 `image_max_size_mb`／`volume_max_size_gib`；集群准入框架已落地（WORKPKG-LN：Kyverno CEL 5 條政策＋既有 8 條 VAP 真 apply、READY=true、enforcement 實測生效） | 准入框架雖在，但映像／卷**大小檢查規則**尚未寫入 CEL／VAP 政策（仍待實作，B3）；`plans.yaml` 之卷上限為【推定】值 |
| 變更方案自動套用（§6 reconciler） | ⚠️ plan-controller 已實作且經集群實測（WORKPKG-CJ→FN→HO→KD）：`plan_controller.py render／patch／apply`（dry-run 預設、`--execute` 實套）；HO 修訂 6 方案新配額（plans.yaml v0.2，見 §9）；KD 於 ns `t-kd22-apply` 真套用 6 方案（全 exit 0、讀回零不符、超額被 ResourceQuota 拒、升降級、失敗路徑；38 tests passed，測後 ns 已清除） | ~~無 plan-controller~~ 已解決；reconciler／GitOps **自動觸發**仍未實作（方案變更需人工 `apply --execute`，KD 未解 #1）；既有租戶 ns 舊 `tenant-quota`／`tenant-defaults` 未遷移 |
| DB `tenants.plan` 欄位 | ❌ `models.py` 之 `Tenant` 無 plan 欄位；配額以 `quota_apps/quota_cpu/quota_memory_mb` 表示；另有獨立 `Plan` 表（`plans`） | 文件所假設之欄位名與實作不符（pending-decisions B5） |
| 價格欄位 | ✅ `price_cents` 欄位已存在於 schema（int 或 null），全部 `null` | 待 3.10 成本模型回填 |

## 8. 待確認事項

- [ ] 所有數值（CPU／記憶體／Pods／映像大小／埠數）需以 benchmark 與成本模型調整（v0.2 已依 GL／BL-029 節點容量量化下修共享方案，尚待 owner 核准與 benchmark 複核）。
- [ ] 價格與計費單位（待 3.10）；v0.2 配額變更對定價的影響見 §9【建議待 owner】。
- [ ] 方案命名與是否保留 `shared-std/pro` 分級待使用者確認。
- [ ] 專屬節點機型與 GPU 數量（v0.2 已給綁定建議：linux→m6i.8xlarge、gpu→g4dn.4xlarge、win2022→m6i.4xlarge，【推定，待 owner】）。
- [ ] 是否允許單租戶多 namespace。
- [ ] Windows 映像實際大小（需 2.13／2.21 實測）。
- [ ] 映像大小准入檢查尚未實作（僅設計）。

## 9. 配額修訂記錄與價格相關註記（v0.2，2026-12-16，工作包 HO）

依 `docs/WORKPKG-GL.md`（BL-029）建議值修訂，已回填 `hwyuan-portal/backend/data/plans.yaml`：

| 方案 | requests CPU／記憶體（原→新） | limits CPU／記憶體（原→新） | Pods（原→新） | 單一 Pod max（原→新） |
|---|---|---|---|---|
| shared-mini | 1／2 GiB → 0.5／1 GiB | 2／4 GiB → 1／2 GiB | 5（不變） | 1 vCPU／2 GiB（不變） |
| shared-std | 4／8 GiB → 2／6 GiB | 8／16 GiB → 4／12 GiB | 20（不變） | 4／8 GiB → 2／4 GiB |
| shared-pro | 16／32 GiB → 4／12 GiB | 32／64 GiB → 8／24 GiB | 50 → 40 | 8／16 GiB → 4／8 GiB |
| dedicated-linux | 30／120 GiB（不變） | 60／240 GiB（不變） | 60（不變） | 16／64 GiB（不變） |
| dedicated-gpu | 16／60 GiB → 14／56 GiB | 32／120 GiB → 28／112 GiB | 40 → 28 | 16／64 GiB → 14／56 GiB |
| dedicated-win2022 | 16／60 GiB → 12／48 GiB | 32／120 GiB → 24／96 GiB | 40 → 24 | 16／64 GiB → 12／48 GiB |

價格相關註記（一律【建議待 owner】，`price_cents` 仍全部 `null`，未回填）：

- `docs/pricing.md` §2.4 之前提句引用舊 shared-std 配額（4 vCPU／8 GiB）；配額下修後「shared-std 滿配額 ≈ 1 台 t3.large」之成本結構改變，$29 定價假設需依新配額重核【建議待 owner】。
- `docs/pricing.md` §3 之 shared-pro 定價依據含「32 vCPU limit」；新值為 8 vCPU limit，溢价依據需重寫【建議待 owner】。
- 專屬方案建議價（ded-linux $199／ded-gpu $799／ded-win2022 $279）建立在「1 台邊際節點」假設，與配額隱含容量（2–15 台）不一致；低價與高配額不可並存，需 owner 於「調價」或「再降配額」間拍板【建議待 owner】。
- 本節僅記錄與標記，未修改 `docs/pricing.md`、`docs/cost-model.md` 本身。
