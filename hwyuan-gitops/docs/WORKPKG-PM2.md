# WORKPKG-PM2：修 shared-pool-validate-cel 擋 finalizer 清理 → 清 jobrun 殭屍 pod

日期：2026-12-18（台北）　commit：`a0edf02`（main）　狀態：**政策修正＋殭屍清理完成並驗證；ubuntu5 仍 Pending（被並行測試 pod 占容量，見 §5）**

## 1. 卡點與根因

`policies/kyverno/shared-pool-validate-cel.yaml` 的「租戶 Pod 不得設定 nodeName」規則原寫法：

```yaml
- expression: "!has(request.object.spec.nodeName)"
```

套用於 `operations: [CREATE, UPDATE]`、`resources: [pods]`、namespaceSelector `tier=shared`。
後果：**任何對已排定 pod 的 UPDATE 都被拒**——包含 kube-controller-manager 清
`batch.kubernetes.io/job-tracking` finalizer 的 patch。`t-test` 兩個 jobrun 殭屍 pod
（`jobrun-cd4a3746f5354583b81c841af956949e-ndkfz` @6-23、`jobrun-e3e9bfcbf1e7417090154394edb881aa-w772h` @10-44）
因此卡 finalizer、force-delete 無效，各佔 350m（100m request＋250m 開銷），10-44 容量被占死。

## 2. 修正

只在「CREATE 已設 nodeName」或「UPDATE 且 nodeName 由空→非空（新設定／改值）」時拒；
UPDATE 而 nodeName 未變（只改 finalizers／metadata 等）放行：

```yaml
- expression: >-
    !(has(request.object.spec.nodeName) && request.object.spec.nodeName != '') ||
    (request.operation == 'UPDATE' &&
     has(request.oldObject) && has(request.oldObject.spec) &&
     has(request.oldObject.spec.nodeName) &&
     request.oldObject.spec.nodeName == request.object.spec.nodeName)
```

安全邊界：排定器綁定節點走 `pods/binding` 子資源（不在本政策 resourceRules），租戶仍無法自行綁節點；
CREATE 帶 nodeName 仍拒（原測試斷言不改）。

## 3. 測試（Kyverno CLI v1.20.0）

- 新增 `tests/shared-pool-validate-cel-update/`（2 斷言）：用 CLI operation simulation
  （`values.globalValues request.operation: UPDATE`，kyverno PR #16787）驗證
  「nodeName 未變的 UPDATE→放行」（含 job-tracking finalizer 的 pod）與「無 nodeName 的 UPDATE→放行」。
- 【CLI 限制】v1.20.0 UPDATE 模擬下 `oldObject` 一律為資源自身拷貝，無法構造「舊空→新有」
  （kyverno/kyverno#18346，未修）；該 deny 分支與 CREATE 共用同一表達式路徑，由主目錄
  `deny-nodename`（CREATE＋nodeName→fail）斷言覆蓋。
- 全套：**8 目錄 47 斷言全綠**（3+5+4+12+2+9+5+7）；`kubectl kustomize policies/kyverno` BUILD OK。
- `KYVERNO-CLI-TESTS.md` 矩陣、`.github/workflows/validate.yml` 註解同步更新。

## 4. 上線與殭屍清理（實測）

1. commit `a0edf02` push → ArgoCD `platform-kyverno-policies` hard refresh → **Synced/Healthy @ a0edf02**；
   集群上 ValidatingPolicy 表達式已更新（實讀確認）。
2. 兩個殭屍 pod 的 owning Job 已不存在（`kubectl get job` NotFound，無需再刪）。
3. `kubectl -n t-test patch pod <pod> --type merge -p '{"metadata":{"finalizers":[]}}'`
   **兩個都成功**（Kyverno 放行 UPDATE＝修正生效的直接證據）→ pod 立即消失。

## 5. 節點與排程現況（清理後實測）

| 節點 | Allocated | 剩餘 | 備註 |
|---|---|---|---|
| ip-172-31-10-44 | **1730m/2000m (86%)** | 270m | 殭屍 w772h（350m）已清，但 **CF1 的 `test--cf1-n8n-e2e` e2e deployment（350m＝250m req＋100m overhead，2026-12-17T21:09:50Z 建立、crash-looping 7+ restarts）剛卡進來把空間吃回** |
| ip-172-31-6-23 | 1525m/2000m (76%) | 475m | 殭屍 ndkfz（350m）已清； rz-pvc-check（200m）等仍在 |

`t-c8818350d02170d02680` 三隻全 Pending（scheduler：2 Insufficient cpu／3 node affinity 不符／1 taint）：

- **ubuntu5**：500m req＋100m kata overhead＝**600m** → 10-44 剩 270m、6-23 剩 475m，**皆塞不下**。
- **ubuntu3**：1000m req＋100m overhead＝**1100m** → 任何單節點都放不下（最大剩餘 475m），屬容量規劃問題。
- **nginx**：500m＋100m＝600m，同 ubuntu5。
- cluster-autoscaler 對 ubuntu5 持續 `NotTriggerScaleUp`（pod nodeSelector 含
  `node-restriction.kubernetes.io/kvm=true` 等標籤，疑與任何可擴充 node group 的 labels 不符——infra 待查）。

10-44 明細（1730m）：n8n-e2e 350m＋t-ua9--wave web/db 400m＋系統/監控/日誌 980m（kube-proxy 250、canal 250、
kyverno 100、prometheus 100、loki 50、git-daemon 50、ebs-csi 80、其他 ~100）。

## 6. 結論與建議

- **PM2 範圍內完成**：政策缺陷修正（含 regression 測試）、上線、兩隻殭屍 pod 清除——全部實測驗證。
- **ubuntu5 排不到的剩餘阻塞不是政策問題**，是容量問題：10-44 被 CF1 crash-looping 的 n8n-e2e
  e2e deployment（350m）占住。刪 pod 無效（deployment 會重建）；需 **CF1 scale-down 或刪除
  `t-test/test--cf1-n8n-e2e` deployment** → 10-44 剩 620m ≥ 600m，ubuntu5 即可排上（nginx 同理）。
  未代為執行：屬其他工作包進行中的測試資源。
- ubuntu3（1100m）非單節點可容納，需要嘛降 request、要嘛擴容 node group／修 autoscaler 標籤匹配。
- 順帶觀察：ubuntu5 pod 上有 `kyverno-scan shared-pool-mutate-cel: mutation is not applied` 背景掃描
  warning（mutate 政策對已存在 pod 無法 retroactive，屬既有現象、與本案無關）。

## 7. 改動檔案

- `policies/kyverno/shared-pool-validate-cel.yaml`（nodeName 規則修正）
- `policies/kyverno/tests/shared-pool-validate-cel-update/`（新：kyverno-test.yaml／resources-update.yaml／clusterresources.yaml）
- `policies/kyverno/tests/shared-pool-validate-cel/kyverno-test.yaml`（註解）
- `KYVERNO-CLI-TESTS.md`、`.github/workflows/validate.yml`（矩陣／註解同步）
- `docs/WORKPKG-PM2.md`（本檔）