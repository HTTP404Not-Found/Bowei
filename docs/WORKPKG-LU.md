# WORKPKG-LU：1.16 DoD 決策 memo＋fail-closed 主動測試程序（Quiet Window）

- **日期**：2026-12-16（Asia/Taipei；集群量測時點 17:40–17:53 CST／09:40–09:53 UTC）
- **上游**：WORKPKG-GW（第九版審核）→【ET】第八版裁決→【HR】1.16 DoD 逐項對照（§四-2 DoD 裁決、§四-3 fail-closed 程序）→【HE】legacy 遷 CEL→【JV】現況定稿（§四-1／-3／-5）→**【LU】本包**
- **範圍**：寫兩份交付物——(1) 給 owner 的 1.16 DoD 第 1 項決策 memo（修 DoD 接受 2＋1 vs 擴容）；(2) fail-closed 主動測試程序（Quiet Window 執行用 SOP）。**本包唯讀集群、只寫本檔**；未執行任何破壞性測試、未刪除或搬移任何檔案、未寫入任何金鑰。
- **KUBECONFIG**：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1，5 節點全 Ready）。所有集群指令加 `--request-timeout=20s`。

---

## 一、結論

1. **DoD 第 1 項（3 副本釘控制節點）物理不可行之證據已刷新確認**：控制節點 ip-172-31-8-178（唯一 control-plane，zone us-west-2c）CPU allocatable 1600m、requests **1585m（99%）、剩 15m**；Kyverno 每副本需 100m → 連 1 副本都放不下。決策 memo（§二）請 owner 在「(a) 修 DoD 接受 admission 2＋background 1 worker 分佈」與「(b) 擴容控制節點後恢復釘選」間拍板；**本包建議 (a)**（零工成本、集群／repo 已一致、且 worker 分佈對控制節點故障的韌性強於原 DoD）。
2. **fail-closed 主動測試程序已定稿（§三）**：以本包實測之 webhook 規則（nsSelector 為 `platform.hwyuan.uk/tier` 含入式選取、protect-generation-labels 無 nsSelector 覆蓋 `*/*`）重寫 HR §四-3 的粗版程序，含前置條件、逐步指令、預期輸出、恢復與驗證、Time-box、Abort 準則。**本包未執行**——平行 agent 活躍時執行會拒掉全集群新資源建立，屬 Quiet window 專屬。
3. **新集群觀察（17:51–17:53 CST，非本包所為）**：5 條 CEL 政策（dedicated/shared-mutate-cel、dedicated/shared-validate-cel、windows-validate）已部署且全 READY=true；`kyverno-resource-mutating-webhook-cfg` 已有 2 條 mpol webhook → **集群層 mutation gap 已關閉**（JV 17:35 量測時尚未部署）。此變更不在本包範圍，但影響 1.18／BL-062 判定與 §四治理追問，移交記錄。
4. **1.16 狀態**：本包未達成升等條件，維持「部分」。升等路徑見 §五（owner 選 (a)＋Quiet window 測試通過）。

---

## 二、Owner 決策 memo：1.16 DoD 第 1 項（3 副本都在控制節點）

> **請 owner 拍板。以下為完整決策脈絡；拍板前本報告不動集群、不改 plan。**

### 2.1 DoD 原文與現況

**DoD（plan/docs/tasks.md:146–147）**：
> 1.16 Kyverno 安裝（S｜2h）：3 副本（都在控制節點）；webhook 失敗時 fail-closed；控制節點停機時不影響已在跑的租戶 Pod

**集群現況（本包 17:40–17:53 CST 實測）**：

```
$ kubectl get pods -n kyverno -o wide        # 5 Pod 全 1/1 Running
admission-controller ×2   → ip-172-31-30-184、ip-172-31-38-199（worker）
background-controller ×1  → ip-172-31-30-184（worker）
cleanup-controller ×1、reports-controller ×1（worker）

$ kubectl describe node ip-172-31-8-178      # 唯一 control-plane,etcd
Allocatable cpu: 1600m
cpu requests:    1585m (99%)   ← 剩 15m（全為 RKE2 系統組件，無可騰挪空間）
Taint:           node-role.kubernetes.io/control-plane:NoSchedule

$ kubectl get deploy -n kyverno
admission 2/2、background 1/1、cleanup 1/1、reports 1/1   ← 集群與 repo（values.yaml）一致
```

### 2.2 為什麼不能直接照 DoD 做

1. **容量**：控制節點剩 15m＜100m／副本，3 副本需 300m。【AU】初裝釘選時已發生 Pending/OutOfcpu 事故，【BF】被迫 scale down＋移除釘選。
2. **拓撲**：僅 1 個控制節點、2 vCPU、NoSchedule taint。就算擴容單節點，「3 副本都在控制節點」仍意味 admission 面與唯一 API server 同生死——控制節點停機時 webhook 也停，與 DoD 第 3 項（控制節點停機不影響租戶）的精神相衝突。現行 worker 分佈反而更強：控制節點停機連准入服務都不受影響（【HR】§2.3）。
3. **歷史鏈完整**：AU→BF→BG→ET→GW→HR 各包一致認定此為刻意偏差、非疏失。

### 2.3 兩個選項

| | **(a) 修訂 DoD：接受「admission 2＋background 1、分佈 worker」為新基準** | **(b) 擴容控制節點後恢復 3 副本釘選** |
|---|---|---|
| 集群動作 | 無（集群／repo 現已一致） | 控制節點升級 instance（如 2→4 vCPU 以上）或新增 server 節點；再改 values.yaml 釘 nodeSelector/tolerations、副本數回 3 |
| repo 動作 | 修訂 plan DoD 文字＋本 memo 存證 | 恢復 nodeSelector/tolerations 釘選；values.yaml 副本數回 3 |
| 成本 | **零** | 執行個體升級費用＋唯一控制節點重啟風險（etcd/apiserver 下線窗口）；若要做真 HA 需 3 控制節點（etcd quorum），範圍遠超 1.16 |
| 韌性 | admission 在 worker，控制節點故障不影響准入（優於原 DoD） | admission 與控制節點同命運；單節點擴容不改善 HA |
| 對 DoD 第 3 項 | 直接滿足且超標 | 需另論（釘選後控制節點停機＝准入停） |
| 1.16 升等路徑 | 第 1 項即 satisfied；剩第 2、3 項待 Quiet window 實測（§三） | 擴容＋釘選完成後第 1 項 satisfied；同樣需 Quiet window 實測 |
| 風險 | 無技術風險；僅 DoD 文字修訂需 owner 核准 | 擴容過程唯一控制節點重啟＝全集群 API 面中斷（與平行 agent 衝突，需 Quiet window） |

### 2.4 建議與請示事項

**建議選 (a)**：零工成本、集群與 repo 已一致、韌性更優；(b) 的實質收益（控制節點 HA）屬集群整併／擴充範疇，不應塞進 1.16（S｜2h）。

**請 owner 回覆三件事**：
1. 選 **(a)** 或 **(b)**（或「延後、維持部分」）。
2. 若選 (a)：核准修訂 plan/docs/tasks.md:146 DoD 文字為「admission 2＋background 1 副本分佈 worker（控制節點容量不允許釘選，見 WORKPKG-LU §二）；webhook 失敗時 fail-closed；控制節點停機時不影響已在跑的租戶 Pod」。
3. 若選 (b)：指定目標 instance／節點數與預算，並核准安排 Quiet window（唯一控制節點重啟）。

**拍板結果記錄處**：DECISIONS-LOG.md（由後續包寫入；本包範圍限制只寫本檔）。

---

## 三、fail-closed 主動測試程序（Quiet Window 執行用）

> **狀態：程序定稿、未執行。** 執行前提：owner 核准＋確認無平行 agent／CI 活躍（Quiet window）。窗口內 admission webhook 全掛，**全集群新資源建立會被拒**——這就是不能在有工作負載時執行的原因。
> 上游：【HR】§四-3（粗版）；本包以實測 webhook 規則補精（§3.1 之差異很重要：HR 寫「nsSelector 僅排除 kube-system/kyverno」，實測現行配置為**含入式** tier 選取＋一條無 nsSelector 的 `*/*` webhook）。

### 3.1 受測對象（本包 17:50 CST 實測）

| Webhook cfg | failurePolicy | 規則 | nsSelector |
|---|---|---|---|
| `kyverno-resource-validating-webhook-cfg`／`protect-generation-labels.kyverno.svc` | **Fail** | `*/*` CREATE/UPDATE（**全資源、全 namespace**） | 無（matchLabels 空） |
| 同 cfg／`vpol.validate.kyverno.svc-fail-*` ×3 | **Fail** | pods、services、deployments/daemonsets/replicasets/statefulsets、jobs/cronjobs | `platform.hwyuan.uk/tier: shared`／`dedicated` |
| `kyverno-resource-mutating-webhook-cfg`／`mpol.validate.kyverno.svc-fail-*` ×2 | **Fail** | 同上工作負載資源 | 同上 tier 選取 |
| `kyverno-policy-validating-webhook-cfg`（validate-policy.kyverno.svc） | **Fail** | 政策物件 | 無 |
| `kyverno-ttl-*`、`kyverno-verify-*` | Ignore | Kyverno 內部 | — |

**含 tier 標籤之 namespace（實測）**：`t-fb-test`、`t-hf-test`、`t-hn-test`、`t-kcflowuser`（皆 `platform.hwyuan.uk/tier=shared`）；目前無 dedicated ns。
→ **測試路徑**：在 tier ns 建 Pod 會同時撞 validating＋mutating webhook；另因 `protect-generation-labels` 無 nsSelector，**任何 ns 建新資源都會被拒**——窗口紀律因此更重要。

### 3.2 前置條件（全部滿足才可開始）

1. Owner 核准，且已指定 Quiet window 時段（建議 ≤15 分鐘）。
2. 確認無平行 agent／CI／部署在跑：`kubectl get events -A --field-selector type=Warning --request-timeout=20s | tail` 無新准入失敗風暴；與 orchestrator 確認停派工作。
3. 基線存證（貼進測試記錄檔）：
   ```
   kubectl get pods -n kyverno -o wide --request-timeout=20s           # 5 Pod 全 Running
   kubectl get endpoints kyverno-svc -n kyverno --request-timeout=20s  # 2 endpoints
   kubectl get deploy -n kyverno --request-timeout=20s                 # 副本數基線
   ```
4. 準備測試用 manifest（窗口外先寫好，放 scratch，不入庫）：一個最小 Pod（pause 或 busybox sleep），目標 ns 用 `t-fb-test`（已帶 tier=shared；**不新建 ns**，因 protect-generation-labels 無 nsSelector、新 ns 本身也會撞 webhook，增加變數）。

### 3.3 執行步驟（Time-box：全程 ≤10 分鐘）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
K="kubectl --request-timeout=20s"

# Step 1：scale admission 到 0（唯一集群變更；可用 Step 5 逆轉）
$K scale deploy kyverno-admission-controller -n kyverno --replicas=0

# Step 2：等 endpoints 清空（預期 ~10–30s）
watch -n2 "$K get endpoints kyverno-svc -n kyverno"   # 預期 ENDPOINTS 變 <none>
# 上限 60s 仍非空 → Abort（見 3.5）

# Step 3：【核心斷言】在 tier ns 建測試 Pod → 必須被拒
$K apply -f /path/to/testpod.yaml -n t-fb-test
# 預期錯誤（任一型態即 PASS）：
#   Error from server: error when creating ...: failed calling webhook
#     "vpol.validate.kyverno.svc-fail-...": ... context deadline exceeded / connection refused
#   或 failed calling webhook "mutate-policy..."/"protect-generation-labels..."
# 若建立成功 → fail-closed 失效 → 立即 Step 5 恢復＋記錄 FAIL＋升級 owner

# Step 4：（可選加測）非 tier ns 建 Pod → 也應被 protect-generation-labels 拒
$K apply -f /path/to/testpod.yaml -n default
# 預期：同樣 failed calling webhook（protect-generation-labels，無 nsSelector）

# Step 5：恢復（無論 Step 3/4 結果為何都要做）
$K scale deploy kyverno-admission-controller -n kyverno --replicas=2

# Step 6：驗證恢復（全部通過才算窗口結束）
$K get pods -n kyverno -o wide                  # admission 2/2 Running（新 Pod 名）
$K get endpoints kyverno-svc -n kyverno         # 回 2 endpoints
$K apply -f /path/to/testpod.yaml -n t-fb-test  # 健康路徑：這次應建立成功
$K delete pod -n t-fb-test <testpod>            # 清理測試 Pod
$K get deploy -n kyverno                        # 副本數回到基線
```

### 3.4 判定標準

| 項 | PASS 條件 |
|---|---|
| fail-closed（DoD 第 2 項） | Step 3 被拒且錯誤含 `failed calling webhook`；Step 6 健康路徑恢復 |
| 無殘留 | Step 6 全部通過：endpoints=2、副本回基線、測試 Pod 已刪 |
| 窗口紀律 | 全程 ≤10 分鐘；期間無其他工作負載受影響投訴（事件記錄比對） |

### 3.5 Abort 準則（觸發即停、不改集群、升級 owner）

- Step 5 恢復後 60s 內 endpoints 未回 2 或 Pod 未 Running → **連續重試上限 3 次**（同一步驟失敗 3 次即停手之全域規則），仍失敗→停手、保留現場、通知 owner。
- Step 2 等 60s endpoints 仍非空 → 表示 scale 未生效或被外部干預 → Abort＋記錄。
- 窗口中發現任何非本程序造成的准入失敗風暴 → Abort。
- **禁止事項**：不得隨手 scale background／cleanup／reports；不得改 webhook 配置；不得在窗口中執行其他集群變更包。

### 3.6 記錄產出

執行者將全部指令輸出存證到 `docs/TEST-RUN-failclosed-<日期>.md`（該檔由執行包產出；本包只定程序）。DoD 第 2 項判定更新依據此檔。

---

## 四、本包集群觀察（唯讀；17:51–17:53 CST）

1. **5 條 CEL 政策已部署**（AGE ~90s，即 17:51 前後落地）：`dedicated-mutate-cel`、`shared-pool-mutate-cel`（MutatingPolicy）、`dedicated-validate-cel`、`shared-pool-validate-cel`、`windows-validate`（ValidatingPolicy）全 READY=true；`kyverno-resource-mutating-webhook-cfg` 出現 2 條 mpol webhook → **JV §一-3 所述「集群 mutation gap」已在此時點關閉**（repo 層 HE 早已備妥、dry-run 驗證過）。
2. **治理追問（移交）**：【JV】17:35 與【HE】均記錄「部署屬 owner 拍板後動作、未落地」；本包 17:53 觀察到已落地，且 4 條 legacy 仍 READY=False 未清理。**若此部署未經 owner 核准（BL-062 三選一尚未記錄拍板），屬流程偏差，請 owner 確認**；若是經授權的部署包所為，請其在本矩陣登記證據鏈。本包未做任何處置。
3. 此觀察不影響 §二 memo 的結論（副本分佈與容量事實未變），但影響 1.18／BL-062 的後續判定——移交矩陣審核包。

---

## 五、對 STATUS-MATRIX／統計的影響

- **1.16 維持「部分」**（本包未執行測試、未改集群）。證據鏈追加【LU】：DoD 第 1 項決策 memo 定稿（§二，建議 (a)）；fail-closed 測試程序定稿（§三，未執行）。
- **升等路徑**（供矩陣包參考，本包不改矩陣）：
  1. Owner 拍板 §二 → 若選 (a)，DoD 第 1 項 satisfied；
  2. Quiet window 執行 §三 並通過 → 第 2 項（含主動測試）satisfied；第 3 項已有架構論證（【HR】§2.3），如 owner 要求實測則另需控制節點停機窗口（破壞性、【HR】§四-4）；
  3. 三者齊 → 1.16 可升「完成」。僅拍板 (a) 而不做 Quiet window 測試 → 最高只能到「部分＋第 1 項 satisfied」。

---

## 六、未解決事項（移交）

1. **Owner 拍板 §二 memo**（DoD 第 1 項：(a) 修 DoD／(b) 擴容）——本包最核心的移交項；拍板後寫入 DECISIONS-LOG.md（後續包執行）。
2. **Quiet window 排定與執行 §三**——需 owner 核准時段＋確認無平行 agent；執行產出 TEST-RUN 存證檔。
3. **§四-2 治理追問**：17:51 落地的 5 條 CEL 政策是否經 owner 授權（BL-062 拍板記錄未見）；legacy 4 物件清理時機。移交矩陣審核包／owner。
4. **控制節點停機測試（DoD 第 3 項實測）**：仍屬破壞性（單控制節點＝API 全下線），維持【HR】§四-4 建議：集群整併／演練窗口執行，或以架構論證替代。
5. **Argo CD 0 Application**：本包所有集群觀察均為手動量測、無 sync 漂移基線；GitOps 接入屬其他工作包（【HR】§四-5）。

---

*本報告由 WORKPKG-LU 產出；集群操作全部唯讀（get/describe/jsonpath/raw），未執行 §三 任何步驟、未刪除或搬移任何檔案、未寫入任何金鑰；所有指令加 `--request-timeout=20s`；同一步驟失敗未超過 3 次。*