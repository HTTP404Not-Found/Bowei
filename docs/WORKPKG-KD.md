# WORKPKG-KD：2.22 — plan-controller 新配額實 apply 到 t-* 測試 ns（大包）

> 執行日期：2026-12-16（CST，UTC+8）｜執行者：subagent（工作包 KD）
> 依據：`docs/WORKPKG-HO.md`（plans.yaml 六方案新配額修訂）、`docs/WORKPKG-FN.md`（缺陷 A／B 修復後之 execute 路径）、`docs/WORKPKG-EN.md`。
> 工具：`hwyuan-operators/plan-controller/plan_controller.py`（未修改本體）；KUBECONFIG=`hwyuan/lab/kubeconfig.yaml`。
> 限制遵守：未刪除或搬移任何 repo 檔案；未寫入任何金鑰；同一步驟失敗未達 3 次（失败 0 次）。
> 叢集影響：僅自建測試 ns `t-kd22-apply`，測完已刪除並驗證消失（NotFound）；未觸碰其他 agent 之 t-* ns（未用 `--discover`）。

## 一、結論

1. **HO 修訂後之新配額已「真 apply」到測試 ns 並通過 ResourceQuota 驗證**：對 `t-kd22-apply` 以 `plan_controller.py apply --plan <id> --execute` 逐一套用六方案（shared-mini／shared-std／shared-pro／dedicated-linux／dedicated-gpu／dedicated-win2022），全部 **exit 0、`executed: true`、三步驟（delete→apply ResourceQuota→apply LimitRange）returncode 全 0**。
2. **集群讀回值與 plans.yaml 渲染值逐鍵比對一致**：以 `build_quota_hard()` 產生期望值、`kubectl get resourcequota plan-quota -o json` 讀回實際值，數值化比對（處理 K8s quantity 正規化，如 `"0.5"`→`500m`）後**六方案零不符、零殘留多餘鍵**。
3. **升級→降級實測通過（FN 缺陷 B 之集群端驗證）**：shared-mini → dedicated-gpu（GPU 鍵 `requests.nvidia.com/gpu: 1` 出現）→ 降回 shared-mini，**GPU 鍵完全消失**，無 strategic-merge 殘留；label `platform.hwyuan.uk/plan` 隨方案更新。
4. **配額實質 Enforcement 實測通過**（shared-mini，hard requests.cpu=500m）：
   - 合規 Pod（100m／128Mi）→ 建立成功；第二顆（400m／256Mi）→ 成功，`used.requests.cpu=500m` 達上限。
   - 超額 Pod（300m）→ **被拒**：`exceeded quota: plan-quota, requested: limits.cpu=500m,requests.cpu=300m, used: limits.cpu=1,requests.cpu=500m, limited: limits.cpu=1,requests.cpu=500m`。
   - LimitRange 同時生效：requests.cpu=1 之 Pod 被拒（`must be less than or equal to cpu limit of 500m`，即 shared-mini container.max）。
5. **失敗路徑實測通過**：对不存在之 ns `t-kd22-nonexistent` execute → **exit 1**、`executed: false`、error 記錄 `namespaces "t-kd22-nonexistent" not found`（FN 缺陷修復之 exit code 語意在集群端成立）。
6. **單元測試無回歸**：`python3 -m pytest tests/ -q` → **38 passed**。
7. **集群准入政策交互影響（ observation，非缺陷）**：ns 內建 Pod 須符合 Kyverno `tenant-images` 政策（映像需平台 ECR 前綴＋digest）；實測以政策核准之 ECR nginx digest 映像建立成功，證明 plan-controller 套用的配額與集群准入政策可並存運作。

## 二、證據

### 2.1 六方案實 apply＋讀回比對（ns `t-kd22-apply`）

| 方案 | apply exit | executed | 三指令 rc | spec.hard 與 plans.yaml 渲染比對 |
|---|---|---|---|---|
| shared-mini | 0 | true | [0,0,0] | 一致（requests.cpu 500m＝"0.5" 正規化） |
| shared-std | 0 | true | [0,0,0] | 一致（2／6Gi、4／12Gi、pods 20） |
| shared-pro | 0 | true | [0,0,0] | 一致（4／12Gi、8／24Gi、pods 40） |
| dedicated-linux | 0 | true | [0,0,0] | 一致（30／120Gi、60／240Gi、pods 60） |
| dedicated-gpu | 0 | true | [0,0,0] | 一致（14／56Gi、28／112Gi、pods 28、含 GPU 鍵） |
| dedicated-win2022 | 0 | true | [0,0,0] | 一致（12／48Gi、24／96Gi、pods 24） |

shared-std 首次實 apply 之集群讀回（`kubectl get resourcequota plan-quota -n t-kd22-apply -o jsonpath='{.spec.hard}'`）：

```json
{"limits.cpu":"4","limits.memory":"12Gi","persistentvolumeclaims":"3","pods":"20",
 "requests.cpu":"2","requests.memory":"6Gi","requests.storage":"20Gi",
 "services":"15","services.loadbalancers":"0","services.nodeports":"5"}
```

與 HO 修訂值（2／6Gi requests、4／12Gi limits、pods 20）完全一致；LimitRange 讀回 container max 1／2Gi、Pod max 2／4Gi，亦與 plans.yaml `limits` 區塊一致。

### 2.2 降級殘留檢查（FN 缺陷 B）

dedicated-gpu 套用後 spec.hard 含 `"requests.nvidia.com/gpu":"1"`；降回 shared-mini 後讀回：

```json
{"limits.cpu":"1","limits.memory":"2Gi","persistentvolumeclaims":"1","pods":"5",
 "requests.cpu":"500m","requests.memory":"1Gi","requests.storage":"1Gi",
 "services":"5","services.loadbalancers":"0","services.nodeports":"0"}
```

GPU 鍵消失、無舊鍵殘留。

### 2.3 Enforcement 實測（shared-mini hard：requests.cpu 500m／pods 5）

```
$ kubectl apply -f kd-okpod.yaml     # 100m/128Mi
pod/kd-okpod created                  # exit 0
$ kubectl apply -f kd-pod2.yaml      # 400m/256Mi
pod/kd-pod2 created                   # exit 0；used.requests.cpu=500m（達上限）
$ kubectl apply -f kd-pod3.yaml      # 300m/64Mi（會超額）
Error from server (Forbidden): pods "kd-pod3" is forbidden: exceeded quota: plan-quota,
requested: limits.cpu=500m,requests.cpu=300m, used: limits.cpu=1,requests.cpu=500m,
limited: limits.cpu=1,requests.cpu=500m
$ kubectl apply -f kd-overquota.yaml # requests.cpu=1（超過 container.max 500m）
Error: spec.containers[0].resources.requests: Invalid value: "1":
must be less than or equal to cpu limit of 500m   # LimitRange 擋下
```

### 2.4 失敗路徑

```
$ python3 plan_controller.py apply --plan shared-std --namespaces t-kd22-nonexistent --execute
"executed": false,
"error": "Error from server (NotFound): ... namespaces \"t-kd22-nonexistent\" not found"
REAL_EXIT=1
```

### 2.5 重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl create namespace t-kd22-apply
cd hwyuan-operators/plan-controller
python3 -m pytest tests/ -q                                    # 38 passed
python3 plan_controller.py apply --plan shared-std --namespaces t-kd22-apply           # dry-run
python3 plan_controller.py apply --plan shared-std --namespaces t-kd22-apply --execute # 真套用
kubectl get resourcequota plan-quota -n t-kd22-apply -o jsonpath='{.spec.hard}'        # 驗證
kubectl delete namespace t-kd22-apply                          # 測完清理
```

### 2.6 修改清單（無刪除、無搬移）

| 檔案 | 變更 |
|---|---|
| `docs/WORKPKG-KD.md` | 本檔（新增） |

未修改：`plan_controller.py`、`tests/`、`plans.yaml`、其他 WORKPKG 文件。集群側僅建／刪測試 ns `t-kd22-apply`（含其內 plan-quota／plan-limits／測試 Pod），測後已驗證消失。

## 三、未解決事項

1. **gitops／reconciler 自動落地仍未實作**（承接 HO §三.4）：本次為手動呼叫 plan-controller `apply --execute`；DoD「變更方案時自動套用」需后续工作包接入 reconciler 或 ArgoCD，使 plans.yaml 變更自動 render 到租户 ns。
2. **既有租户 ns 之舊配額物件未遷移**：集群上 `t-fb-test`、`t-hn-test` 等 ns 仍有其他工作包建立之 `tenant-quota`／`tenant-defaults`（舊值 4／8Gi 等），與 plan-controller 之 `plan-quota`／`plan-limits` 命名不同；正式上線時需決定命名遷移策略（避免雙重配額并存）。本包未觸碰這些 ns。
3. **共享方案新配額與專屬方案機型綁定仍待 owner 核准**（承接 HO §三.2、3）；配額數值本身已可正確落地集群。
4. **Kyverno `tenant-images` 政策與配額之互動**：配額 enforcement 驗證需使用政策核准之 ECR digest 映像；后续自動化建 ns＋預設 workload 的工作包需將此政策納入（否则預設映像会被拒）。
5. 集群 API server 會將 `"0.5"` 正規化為 `500m`（數值等價，不影響 enforcement）；文件比對時需数值化比較，文書上已標注。
