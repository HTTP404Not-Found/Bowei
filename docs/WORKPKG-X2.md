# WORKPKG-X2｜1.58 Argo 門控 workaround（seeder Job 計數 bug）→ Argo 全鏈路 Synced

> 執行：Hermes（mian profile）｜2026-12-17 00:20–00:40 UTC
> 前置：WORKPKG-UA9（1.58 wave-gating 實測，Argo 端到端被 k8s Job 計數 bug 卡死）
> 範圍：小范围——git-daemon 測試 repo `ua9-wave.git`＋集群殘留清理＋Application 重建；**不改 chart、不改 STATUS-MATRIX.md、不改 portal/backend（X1）、不改 hwyuan-gitops.git（W7b）**

## 1. 摘要結論

| 項目 | 結果 |
|---|---|
| Argo 端到端（ua9-wave Application） | ✅ **sync=Synced health=Healthy**（rev `4deb55d`，op=Succeeded「successfully synced (all tasks run)」） |
| 三個 wave 全部 Created＋Healthy | ✅ wave 1（infra＋3 Service）／wave 2（db）／wave 3（web）全 Synced；db、web Deployment＋pod 1/1 Running |
| workaround 型态 | seeder Job → **db Deployment 的 `seed-data` initContainer**（語意等價：seed 先於 db 主容器） |
| chart 檔改動 | 無（1.58 chart 本身無缺陷；bug 在 k8s v1.37.3+rke2r1 層） |
| 残留問題 | 3 個舊 seeder pod 卡 Terminating（finalizer＋租戶 VAP 擋 patch，見 §5）；不影響本結論 |

## 2. 根因（UA9 既有證據＋本輪新證據）

**主因：k8s v1.37.3+rke2r1 Job 計數 bug（kubernetes/kubernetes#109164 模式）**
- seeder Job pod 已 Succeeded（`.status.conditions` SuccessCriteriaMet=True）但 `.status.succeeded` 未寫入、uid 滯留 `status.uncountedTerminatedPods.succeeded` → Job 永不 Complete。
- Argo wave 門控等 wave 1 全 Healthy → opState 卡 `Running | waiting for healthy state of batch/Job/seeder`（UA9 實測 6 分鐘；本輪接手時已卡 ~3.5 小時）→ wave 2/3（db/web）永不部署（OutOfSync/Missing）。

**本輪新發現（加速/加重bug 後果的因素）：**
1. **ECR pull token 失效**：`ecr-pull` secret（UA9 20:59Z 建立）到 23:36Z 已被 ECR 拒（pod `seeder-jj4gb` 事件：`HEAD ... 403 Forbidden` → Failed）。Job 重試的新 pod（`seeder-cx4lq`，节点 ip-172-31-6-23 映像快取命中）Succeeded，但計數仍卡。**教訓：tenant ns 的 ecr-pull 需週期性刷新**（平台已有 `platform/ecr-secret-refresh` 機制，可借鏡）。
2. **terminated pod 被外部刪除且刪不掉**：3 個 seeder pod 的 deletionTimestamp（23:30:30／23:39:02／23:47:06Z）早於 X2 接手——疑似 descheduler（每 2 分鐘一轮）類機制清滅 terminated pod；刪除卡在 `batch.kubernetes.io/job-tracking` finalizer（Job controller 因計數 bug 卡死、不移 finalizer）→ pod 長期 Terminating。
3. **租戶 VAP 擋住救援 patch**：`tenant-runtimeclass-and-nodes` 的驗證 `!has(object.spec.nodeName)`（「租戶 Pod 不得設定 nodeName」）對**已排程 pod 的任何 UPDATE**（含移除 finalizer 的 patch）一律 Deny → 殘留 pod 無法用 kubectl 清理。**平台級發現，移交平台包評估**（建議：binding 加 matchConditions 排除既有 pod 的 UPDATE，或僅限 CREATE）。
4. **卡死的 sync operation 會擋 automated sync 撿新 revision**：operationState 钉住旧 revision（a9e3fa4）且 phase=Running → 推新 commit 後 automated sync 不會重啟。對策：delete＋recreate Application（ua9-wave 無 finalizer，無 cascade，干净）。

## 3. Workaround 內容（repo commit `4deb55d`，branch main）

改 `ua9-wave.yaml`（git-daemon `/git/ua9-wave.git`）：
- **移除** Job `seeder`（wave 1）與 Service `seeder`（wave 1，無 endpoint 的頭部服務，隨 Job 一併移除）。
- **db Deployment（wave 2）新增 initContainer `seed-data`**：`echo "seeded at $(date -u +%FT%TZ)"`——原 Job 的 seeding 語意等價移轉（init 完成後 db 主容器 `httpd -f -p 6379` 才啟動）。
- wave 結構保留：wave 1＝Namespace/NetworkPolicy/ResourceQuota/LimitRange＋Service db、db-primary、web；wave 2＝db；wave 3＝web（`wait-for-deps` init `until nc -z db 6379` 不变）。
- 檔尾加 X2 註解記錄移除原因與替代方案評估。

**替代方案評估（未採用理由）：**
| 方案 | 評估 |
|---|---|
| seeder Job 改 PreSync hook | Argo 仍等 hook Job 完成才進 Sync phase → 同一計數 bug 照樣卡死；且 hook Job 同樣受 ECR/token、pod 清除 churn 影響。否決 |
| per-resource annotation 跳過 wave 健康等待 | Argo CD 無此 annotation。否決 |
| `resource.customizations.health.batch.Job`（argocd-cm） | 实例級設定、影響集群所有 App（含 X1 backend 等）→ 否決 |
| 修 Job spec（OnFailure/completions 等） | bug 在 controller 計數路徑，非 spec 可避。否決 |

## 4. 實作步驟（可複現）

1. **刷新 ECR pull secret**：`python3 …/ua9/mksecret.py t-ua9--argowave` → `kubectl apply -f ecr-pull-t-ua9--argowave.json` → 立即刪 json（token 不落交付物、不回顯）。
2. **改 repo**：本機 clone（先 `kubectl cp` bare repo 出來）→ 改 `ua9-wave.yaml` → commit `4deb55d` → push 回 bare → `kubectl cp` 回 pod `/tmp/ua9-wave.git.new` → **`chown -R root:root`**（RY/RC4 教訓：cp 保留 uid 1000，git daemon 為 root，未 chown 會「dubious ownership」拒所有 fetch）→ 旧 repo 備份為 `/git/.ua9-wave.git.bak-x2` → swap。**未觸碰 `hwyuan-gitops.git`（W7b 使用中）**。
3. **清卡死狀態**：`kubectl delete application ua9-wave -n argocd`（無 finalizer、無 cascade；卡死 Running op 一併消失）→ `kubectl delete job seeder --cascade=foreground` → 後因 pod finalizer 卡住再 `--force --grace-period=0` → `kubectl delete service seeder`。
4. **重建 Application**：同 UA9 spec（repoURL git://git-source…:9418/ua9-wave.git、targetRevision main、destination t-ua9--argowave、automated prune:false selfHeal:false），加 X2 註解。
5. **驗證**：automated sync 自動接新 revision → 见 §5。

## 5. 驗證結果（真集群，2026-12-17 00:31–00:36Z）

```
application ua9-wave:  sync=Synced  health=Healthy  rev=4deb55de1cc8…
operationState:        Succeeded | successfully synced (all tasks run)
```
- **9 個 repo 資源全 Synced**：Namespace/NetworkPolicy/ResourceQuota/LimitRange（health 空、不擋門控）、Service db・db-primary・web＝Healthy、Deployment db・web＝**Healthy**。
- **wave annotation 实測**：Service×3＝1、Deployment db＝2、Deployment web＝3（三 wave 結構保留）。
- **seed 語意實測**：db pod `db-b946f9695-b9nwd` initContainer `seed-data` 日志 `seeded at 2026-12-17T00:31:01Z`（先於 db 主容器）；db endpoints `10.42.2.81` → web `wait-for-deps`（nc db 6379）通過。
- **pod 實測**：`db-b946f9695-b9nwd` 1/1 Running、`web-f7f4f8ff6-4lhg5` 1/1 Running（無重啟、無 deletionTimestamp）。
- **wave 時序**：sync 於 ~00:30:5x 開始 → wave 2 db 建立、init 00:31:01 → wave 3 web 隨後建立（門控語意如設計运行；wave 1 資源已存在故立即 Healthy）。

**残留（不影响結論）：**
- 3 個旧 seeder pod（`seeder-cx4lq`／`seeder-d29cg`／`seeder-jj4gb`）卡 Terminating：`batch.kubernetes.io/job-tracking` finalizer 無法移除（Job 已 force delete；且租戶 VAP `tenant-runtimeclass-and-nodes` 挡任何對已排程 pod 的 UPDATE patch）。**移交平台包**：修 VAP binding（排除既有 pod UPDATE）後 `kubectl patch … finalizers:[]` 即可清；或等集群升級修復 Job 計數 bug 的版本。
- UA9 §6 其他残留（helm release `ua9wave`＋ns `t-ua9--wave`、ns `ua9-probe`、default/`webhook-probe`）未動——非 X2 範圍。
- git-daemon 內舊 repo 備份 `/git/.ua9-wave.git.bak-x2` 保留（可回溯 a9e3fa4）。

## 6. 結論

1.58 的 Argo 端到端路徑在 **seeder Job → initContainer** 的 repo 級 workaround 下全鏈路打通：改 repo → Argo automated sync → 三 wave 全部 Created＋Healthy（Synced/Healthy，op Succeeded）。k8s v1.37.3+rke2r1 的 Job 計數 bug（#109164 模式）為平台層問題，圖表層无需改動；待集群升級至修復版本後可還原 Job 形式（repo 历史備份可追溯）。附帶發現兩項平台級問題（ECR token 週期失效、租戶 VAP 挡 pod UPDATE 救援）已記錄移交。

## 7. 規則遵循

- 繁體中文輸出 ✅；未改 `STATUS-MATRIX.md` ✅；未改 `hwyuan-charts/**`（無缺陷）✅
- 未觸碰 `portal/backend`（X1 部署中）、未觸碰 `hwyuan-gitops.git`（W7b 同步中）✅
- 憑證：ECR token 僅经 `mksecret.py`→secret 直寫集群，json 即刪、未回顯、未落交付物 ✅
- 模型呼叫：本包 <20 次（上限 60）✅
- 失敗 3 次標「待處理」：本包無三次失敗項 ✅
