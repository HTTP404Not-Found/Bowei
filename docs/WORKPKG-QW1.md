# WORKPKG-QW1：compose stack PVC StorageClass `ebs-gp3` → `gp3`（2026-12-18）

## 結果摘要

| 項目 | 狀態 |
|---|---|
| chart 預設 SC 改正（ebs-gp3 → gp3） | ✅ commit `7e0345d` 已 push `hwyuan-gitops` |
| helm unittest | ✅ 76 tests / 20 suites / 5 snapshots 全過 |
| 舊 Pending PVC（ebs-gp3）刪除、重建為 gp3 | ✅ 新 PVC `sc=gp3`、WaitForFirstConsumer、無新 ProvisioningFailed |
| StatefulSet volumeClaimTemplates | ✅ ArgoCD auto-sync 重建，`gp3` |
| my-stack-web | ✅ Running（ip-172-31-5-33）、ArgoCD Healthy |
| my-stack-cache | ✅ Running（ip-172-31-6-23）、ArgoCD Healthy（SC 修好後排入） |
| my-stack-db-0 | ⚠️ Pending — **純 CPU 容量問題**（見下），非 SC 問題 |
| deployment `65b526…` 終態 | ❌ 未達 running/succeeded（原有記錄已係 `failed`：240s 健康等待逾時） |

## 做了什麼

1. **根因確認**：`compose_convert.py`／`stack_deploy.py`／`argocd_kubectl.py` 都**冇**寫死 storageClass——
   compose named volume → chart `volumes[].persistent`，storageClass 留空 → 落 chart template 預設值
   `{{ .storageClass | default "ebs-gp3" }}`。集群實際 SC 係 `gp3`（default、ebs.csi.aws.com、WFC），
   `ebs-gp3` 不存在 → PVC ProvisioningFailed ×9。portal 代碼無需改。
2. **改 chart**（`hwyuan-gitops/charts/generic-app`，7 檔）：
   - `templates/pvc.yaml`、`templates/statefulset.yaml`：預設 `ebs-gp3` → `gp3`
   - `values.yaml` 註解、`examples/job.yaml`、`examples/persistent.yaml`
   - `tests/statefulset_test.yaml`（4 處＋測試標題）、`tests/__snapshot__/statefulset_test.yaml.snap`
   - `helm unittest`：76/76 過。commit `7e0345d` push main。
   - `hwyuan-charts/`（非 git repo，local mirror）同步改 generic-app＋stack chart 所有 ebs-gp3 → gp3，僅本地、無 push。
   - `hwyuan-gitops/platform/ebs-csi/` 內嘅 ebs-gp3 係歷史命名偏差註解（該档建嘅就係 `gp3`），不动。
3. **集群操作**（ns `t-c8818350d02170d02680`）：
   - ArgoCD app `…--my-stack-db` hard refresh（`argocd.argoproj.io/refresh=hard`）→ 新 chart 渲染 gp3，app 變 OutOfSync。
   - 舊 STS `volumeClaimTemplates` 不可變 → 刪 PVC `db-data-…--my-stack-db-0`（Pending、無資料）＋刪 STS
     → ArgoCD auto-sync（prune+selfHeal）重建 STS（gp3）＋PVC（gp3、WFC）。
   - **冇刪任何 app／冇改任何 resources**。
4. **未重觸發 deploy**：deployment `65b526…` DB 記錄已係 `failed`（09:34:55 逾時）。db-0 而家排唔入
   （CPU 唔夠，見下），重觸發只係再等 240s 再 fail，故**暫緩**；容量解決後先再
   `POST /v1/stacks/65b5268c62984ee29dcb766fed5b8cb2:deploy`。

## db-0 阻塞：KVM 節點 CPU 容量（實測，含 kata overhead）

每個租户 pod 係 kata runtime，`spec.overhead.cpu=100m`，排程計 `requests 250m + overhead 100m = 350m`。

| KVM 節點 | allocatable | requests（含 overhead） | free |
|---|---|---|---|
| ip-172-31-10-44 | 2.00 | 1735m (86%) | **265m** |
| ip-172-31-5-33 | 2.00 | 1690m (84%) | **310m** |
| ip-172-31-6-23 | 2.00 | 1915m (96%，cache 排入後) | **85m** |

- db-0 要 **350m**；cache 已攞咗 6-23 唯一塞得落嘅 350m。三台都差 40–265m → db-0 Pending（FailedScheduling「3 Insufficient cpu」）。
- 非 KVM 節點（0-41 free 0.78、38-199 free 1.01）有 CPU，但租户 pod node affinity 只收 KVM shared pool，用唔到。
- **觀察（僅報告，冇行動）**：`my-stack-app`＋`my-stack-redis` 兩個 pod 喺 10-44 Running（各 ~350m），屬 failed
  deployment `7b7177…`（services redis/app）嘅殘留。若 owner 確認係孤儿並清掉，10-44 騰出 ~700m → db-0 即刻排得。
  按包指令「不要自行刪任何 app」，未動。

## 驗證證據

- 新 PVC：`spec.storageClassName=gp3`、`status.phase=Pending`（WFC 等 pod）、Events 僅
  `WaitForFirstConsumer`／`WaitForPodScheduled`；`ProvisioningFailed ebs-gp3` 最後一次係舊 PVC（刪前），重建後零新增。
- 新 STS：`.spec.volumeClaimTemplates[*].spec.storageClassName` = `gp3`。
- ArgoCD：web/cache = Synced+Healthy；db = Synced+Progressing（等 pod）。
- git：`hwyuan-gitops` main `7e0345d`（push 成功）；QT1  concurrently 改動冇被卷入（只 add 自己 7 檔）。

## 后续（要 owner／后续包決定）

1. 騰 ≥350m CPU 喺任何一台 KVM（最簡單：清 `7b7177…` 残留嘅 my-stack-app/my-stack-redis，需確認）。
2. 容量好後重觸發 `POST /v1/stacks/65b526…:deploy`（或等 db app Healthy 後後台 sync）→ 3 服務 Running、deployment 終態。