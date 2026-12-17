# WORKPKG-HO：2.22 配額修訂（大包，接 GL）

> 執行日期：2026-12-16（CST，UTC+8）｜執行者：subagent（工作包 HO）
> 依據：`docs/WORKPKG-GL.md`（BL-029，2026-12-16）§2.8 建議值；task 2.22 DoD。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次（失敗 0 次）。
> 叢集影響：**無**。驗證全程為 plan-controller dry-run（`executed: false`、`commands: []`），未呼叫 kubectl 寫入。

## 一、結論

1. **`hwyuan-portal/backend/data/plans.yaml` 已依 GL 建議修訂**，六方案新配額（requests／limits，CPU vCPU、記憶體 GiB）：
   - shared-mini：0.5／1 → 1／2（原 1／2 → 2／4）；container.max 0.5／1Gi；Pod max 1／2Gi 維持。
   - shared-std：2／6 → 4／12（原 4／8 → 8／16）；container.max 1／2Gi、Pod max 2／4Gi（原 2／4Gi、4／8Gi）。
   - shared-pro：4／12 → 8／24（原 16／32 → 32／64）；pods 50→40；container.max 2／4Gi、Pod max 4／8Gi。
   - dedicated-linux：30／120 → 60／240 **不變**；標註綁定 m6i.8xlarge【推定，待 owner】。
   - dedicated-gpu：14／56 → 28／112（原 16／60 → 32／120）；pods 40→28、services 40→28；Pod max 14／56Gi；綁定 g4dn.4xlarge【推定，待 owner】。
   - dedicated-win2022：12／48 → 24／96（原 16／60 → 32／120）；pods 40→24、services 40→24；Pod max 12／48Gi；綁定 m6i.4xlarge（保留 4 vCPU／16 GiB 給 Windows 與系統）【推定，待 owner】。
   - pods × 預設 request ≤ requests 配額全部對齊（GL R3）：40×100m＝4、28×500m＝14、24×500m＝12。
2. **`docs/ops/plans-and-quotas.md` 升版 v0.2**：§2 一覽表、§3 ResourceQuota 範例（shared-std 2／6Gi、4／12Gi）、§4 LimitRange 範例（container 1／2Gi、Pod 2／4Gi）、補充條目、§8 待確認更新，並新增 **§9 配額修訂記錄與價格相關註記**（原→新對照表＋4 條價格註記，一律【建議待 owner】；`price_cents` 仍全部 `null`，未回填）。
3. **`hwyuan-operators/plan-controller/tests/test_plan_controller.py` 同步更新 7 處**硬編斷言（shared-std requests.cpu "4"→"2"、memory "8Gi"→"6Gi"、limits.memory "16Gi"→"12Gi"；shared-pro "16"→"4"（2 處）；shared-std container.max "4Gi"→"2Gi"；shared-mini downgrade limits.memory "4Gi"→"2Gi"；CLI dry-run 跳脫字串 "4"→"2"）。`plan_controller.py` 本体未改。
4. **驗證全數通過**：plan-controller pytest **38 passed**；backend pytest **359 passed**（`.venv/bin/python -m pytest`，Python 3.14／pytest 9.2.0）；plan-controller 對 namespace `t-fb-ho-verify` 以新值 dry-run，**六方案全部 exit 0**，渲染出的 hard 值與 §一.1 表一致。
5. **技術決策（偏離 GL 字面一處）**：shared-mini requests_cpu 採 `"0.5"` 而非 GL 表的 `"500m"` 字面——數值等價（K8s quantity 相同、`CPU_RE` 與 `_cpu_to_cores` 皆接受），但 backend `test_plans_data.py::test_requests_never_exceed_limits` 對 quota 值做裸 `float()`，`float("500m")` 會拋出 ValueError；採 `"0.5"` 可在不改 backend 測試的前提下維持 pytest 全綠（驗收條件）。

## 二、證據

### 2.1 修改清單（無刪除、無搬移）

| 檔案 | 變更 |
|---|---|
| `hwyuan-portal/backend/data/plans.yaml` | 六方案 quota／limits 修訂＋檔头修訂註記；215→218 行 |
| `docs/ops/plans-and-quotas.md` | v0.1-draft→v0.2；§2 表、§3／§4 範例、§8 更新、新增 §9；144→167 行 |
| `hwyuan-operators/plan-controller/tests/test_plan_controller.py` | 7 處斷言更新（見 §一.3） |
| `docs/WORKPKG-HO.md` | 本檔（新增） |

未修改（唯讀引用）：`docs/WORKPKG-GL.md`、`docs/pricing.md`、`docs/cost-model.md`、`docs/BACKLOG.md`、`app/services/plans_data.py`、`app/services/quotas.py`、backend 測試檔。

### 2.2 dry-run 驗證（`python3 plan_controller.py apply --plan <p> --namespaces t-fb-ho-verify`，無 `--execute`）

| 方案 | exit | requests.cpu／memory | limits.cpu／memory | pods |
|---|---|---|---|---|
| shared-mini | 0 | 0.5／1Gi | 1／2Gi | 5 |
| shared-std | 0 | 2／6Gi | 4／12Gi | 20 |
| shared-pro | 0 | 4／12Gi | 8／24Gi | 40 |
| dedicated-linux | 0 | 30／120Gi | 60／240Gi | 60 |
| dedicated-gpu | 0 | 14／56Gi | 28／112Gi | 28 |
| dedicated-win2022 | 0 | 12／48Gi | 24／96Gi | 24 |

shared-std 之 dry-run 輸出節錄（`executed: false`、`commands: []`，未碰叢集）：

```json
{"namespace": "t-fb-ho-verify", "plan": "shared-std",
 "patch_payload": "...\"requests.cpu\": \"2\", \"requests.memory\": \"6Gi\", \"limits.cpu\": \"4\", \"limits.memory\": \"12Gi\", \"pods\": \"20\"...",
 "executed": false, "commands": [], "error": null}
```

### 2.3 測試

- `hwyuan-operators/plan-controller`：`python3 -m pytest tests/ -q` → **38 passed in 0.40s**。
- `hwyuan-portal/backend`：`.venv/bin/python -m pytest -q` → **359 passed, 1 warning in 20.58s**（warning 為既有 Starlette httpx deprecation，與本次無關）。
- backend `test_plans_data.py`、`test_workpkg_z.py`、`test_workpkg_co.py` 未修改即全數通過（其斷言未硬寫共享方案舊配額值；`test_requests_above_limits_rejected` 以 shared-std limits_cpu="1" 構造 requests>limits，新值 2>1 仍成立）。

### 2.4 重现指令

```bash
cd hwyuan-operators/plan-controller && python3 -m pytest tests/ -q
cd ../../hwyuan-portal/backend && .venv/bin/python -m pytest -q
cd ../../hwyuan-operators/plan-controller && \
  python3 plan_controller.py apply --plan shared-std --namespaces t-<ns>   # dry-run，無 --execute
```

## 三、未解決事項（【建議待 owner】）

1. **價格未回填**：`price_cents` 全數維持 `null`；`docs/pricing.md`（工作包 CV）§2.4 前提句與 §3 定價依據引用舊配額（shared-std 4 vCPU／8 GiB、shared-pro 32 vCPU limit），需 owner 確認後重核（本包僅在 plans-and-quotas §9 標記，未改 pricing.md）。
2. **專屬方案機型綁定為【推定】**：m6i.8xlarge／g4dn.4xlarge／m6i.4xlarge 待 owner 拍板；低價（$199／$799／$279）與高配額不可並存，需「調價」或「再降配額」擇一。
3. **共享方案新配額（0.5／2／4 vCPU）待 owner 核准**，並建議以 benchmark 複核（plans-and-quotas §8 第一項）。
4. **集群准入與 reconciler 仍未實作**：plans.yaml 為唯一權威資料源，gitops 端 ResourceQuota manifest 尚未由此 render 落地（DoD「變更方案時自動套用」缺口，屬 2.22 後續／其他工作包）。
5. 小記：`plan_controller.py` 既有字串「不动叢集」為簡體用字（本次未改該檔，留待後續統一）；本 repo 非 git repo，無法以 git diff 追蹤，原值已記錄於 plans-and-quotas §9 對照表。