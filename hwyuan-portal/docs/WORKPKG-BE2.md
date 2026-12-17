# WORKPKG-BE2：緊急 — portal backend pod Pending（Insufficient cpu／PV zone affinity）→ /v1/* API 全滅

日期：2026-12-17（UTC）。包：BE2。繁中；token／密碼值一律不落地。
環境：Lab RKE2 集群（KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml）、AWS_PROFILE=hwyuan、5 nodes（4 worker＋1 control-plane，worker allocatable cpu=2000m）。
承接：BE1（同系列，/apps 卡載入中）。相關：WORKPKG-BD1（`~/hwyuan/docs/WORKPKG-BD1.md`，平行包，其 §一.4／§二.6 記載同一根因與清理動作）。

## 問題

- ns `hwyuan-portal` 的 `backend-5479fdbd94-9mmln` Pending 6m+，Deployment 0/1 available。
- 所有 `/v1/*` API 下線，前端頁面無法載入（frontend pod 本身 Running，但 backend 不可達）。
- Events：`0/5 nodes are available: 1 node(s) didn't match PersistentVolume's node affinity, 1 node(s) had untolerated taint(s), 3 Insufficient cpu`；cluster-autoscaler `NotTriggerScaleUp` ×39（無 ASG 可扩）。
- `kubectl top` 各節點實際 CPU 用量低（33%/18%/19%/6%/53%）→ 是 requests（分配量）占滿，不是用量。

## 診斷（做了什麼）

1. **backend 本身請求極小**：`requests cpu=50m / memory=128Mi`（limits 500m/512Mi），無 nodeSelector/affinity/initContainers/overhead → 問題不是 backend 要太多。
2. **PVC zone affinity 縮小範圍**：`backend-data`（RWO gp3 1Gi，Bound）→ PV `pvc-38803198-a7b6-4d1f-ae4f-13cf73f299f6` nodeAffinity `zone In [us-west-2c]` → 只能排到 2c 的兩台 worker：
   - `ip-172-31-8-178`：2c 但 control-plane taint（NoSchedule），backend 無 toleration；
   - `ip-172-31-30-184`（2b）、`ip-172-31-38-199`（2a）：zone 不符。
   - 唯一候選：`ip-172-31-0-41` 與 `ip-172-31-6-23`。
3. **兩台 2c 節點 requests 飽和**（describe node「Allocated resources」）：
   - 0-41：cpu 1940m/2000m（97%）；
   - 6-23：cpu 1675m/2000m（83%），且其他包 in-place resize 使容量震盪（buildkitd 250m、ll-probe 350m 持續變大）。
4. **容量被誰占**：平行工作包殘留的測試／probe pods——0-41 上最大者是 `default/bd1-probe9`（runtimeClassName=kata，request 250m，另加 kata overhead 250m 計入排程；此即 API 側彙總 1690m 與 describe 1940m 的差距來源）。與 BD1 包診斷一致（§一.4：「壓垮排程的最後一根稻草」）。
5. **對照實驗（排除 PVC 因素）**：自建 `be2-2c-probe`（busybox，requests 50m/64Mi，nodeSelector zone=us-west-2c，**無 PVC**）→ 仍 `0/2 nodes are available: 2 Insufficient cpu`（0-41、6-23 都拒）。另查 `backend-data` 無 VolumeAttachment（無 attach/detach 卡住）→ **確認純屬 requests 容量問題，與 PVC/VolumeBinding 無關**。探針用畢即刪。
6. **排程器側**：kube-scheduler（static pod @8-178）`restartCount=6`；日誌有啟動期瞬時錯誤（`127.0.0.1:6443 connection refused`、`system:kube-scheduler forbidden`），但 `kubectl auth can-i --as system:kube-scheduler` 全 yes → RBAC 正常，屬啟動窗口錯誤，非根因。
7. 另一自建對照 `be2-sched-probe`（無 zone 限制、50m）曾成功排上 38-199 → 排程器本體功能正常，問題特定於 2c 節點容量。用畢即刪。

## 處理（時間線，UTC）

| 時間 | 事件 |
|---|---|
| ~06:53 | 本包開始診斷（其間旧 pod 由 `9mmln` 換為 `4fnlm`，仍 Pending） |
| 07:07:56 | kube-scheduler 重啟（attempt 6，exit 0 "Completed"） |
| 07:09:19 | 外部 controller（GitOps/app-reconciler）觸发 rollout：RS `backend-5975575574` |
| ~07:10–07:14 | **平行包 BD1 force-delete `bd1-probe9` 等殘留 probe pods**（見 WORKPKG-BD1.md §二.6）→ 0-41 釋放 ~310m 排程容量 |
| 07:14:45 | RS `backend-776f7d6875`；新 pod `backend-776f7d6875-scw8w` **成功排上 ip-172-31-0-41** |
| 07:16+ | 本包端到端驗證回復 |

- **本包未修改任何 Deployment／manifest／其他 pod 的 requests**（避免影響平行包）；動作限於：診斷、對照實驗探针（用畢即刪）、驗證。
- 容量釋放由平行包 BD1 執行（刪 bd1-probe9 等）；本包實測確認 `bd1-probe9` 已 NotFound。
- Deployment `backend` generation=42、revision annotation "40" → 外部 controller 高頻 reconcile，rollout 頻繁。

## 驗證（實測：kubectl port-forward + Python urllib）

| 項 | 結果 |
|---|---|
| backend pod | `backend-776f7d6875-scw8w` **1/1 Running**@ip-172-31-0-41，0 restarts |
| `GET /health` | **200** |
| `GET /v1/apps`（無 token） | **401**（端點存活、auth 生效） |
| frontend `GET /` | **200** |
| `bd1-probe9` | NotFound（清理確認） |
| kube-scheduler | restartCount 稳定 6，無新增重啟 |

注：backend image 為精簡镜像（無 curl/wget），HTTP 驗證经 `kubectl port-forward svc/backend 8000` 與 `svc/frontend 3000` ＋ urllib 取狀態碼；未持憑證測登入後視圖（不猜憑證，與 BD1 同）。

## 遗留與風險

1. **0-41 幾乎無餘裕**：backend 排入後 cpu requests 1990m/2000m（**99%，僅剩 10m**）。backend pod 若被 evict／重排，極可能再 Pending；6-23（目前 83%）為唯一替代，但 RWO PVC zone affinity 決定只能落一台。
2. **殘留 probe pods 是重複性根因**：bd1-probe9、buildkitd、ll-probe 等長期占住 2c 節點 requests。建議：probe pods 加 TTL／用畢即刪慣例、或 dedicated 測試節點池、default ns 加 ResourceQuota。
3. **zone 2c 結構性容量不足**：僅兩台 2c worker 且無 ASG，任何 zone-affine PVC 的工作負載都可能排不上（呼應 BD1 §四.2：扩節點／加 ASG／調整 PV zone 策略）。
4. **kube-scheduler 曾重啟 6 次**（每次 exit 0 "Completed"）：重啟原因未完全查明；若再重啟＋容量緊繃，排程失敗可能再現。
5. **Deployment 被外部高頻 reconcile**（generation 42）：每次 rollout 新 pod 都需重新排程，容量緊繃時風險放大。