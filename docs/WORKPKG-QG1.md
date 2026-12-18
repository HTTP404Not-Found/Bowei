# WORKPKG-QG1：刪除全部測試殘留 namespace（31 個）

日期：2026-12-18。範圍：cluster 內 QA 殘留 namespace 全數刪除、對應 ArgoCD Application 移除、portal DB（tenants/apps/subdomains）測試租戶列清理。保留清單（23 ns）未碰；主租戶 `t-c8818350d02170d02680` 的 app/pod 未碰；未碰 node/drain（QB1 進行中）。

## 一、做了什麼

### 1. 快照（刪除前）

- 31 個目標 ns 逐一 `kubectl get all | wc -l`＋pod 數＋helm secret 數（存 `snapshot.tsv`）。
- ArgoCD app 盤點：45 個 app，其中 8 個指向刪除目標：
  - `test--by1-porttest`、`test--cc1-e2e-161023`、`test--cc1-stack-161023-web`、`test--cf1-n8n-bad`、`test--rz-pvc-check` → `t-test`
  - `ua9-wave` → `t-ua9--argowave`
  - `platform-staging`、`platform-test-app` → 由 ApplicationSet（`platform/*` git directory generator）生成，selfHeal=true
- 內容確認：31 個 ns 全部為測試負載（nginx demo、whoami、hn-peer/hf-legal probe、redis wave、PVC check、kube-root-ca 殘留等），**無真實業務負載，無需停手列名**。

### 2. 刪除顺序（app → DB → ns）

1. **刪 8 個 ArgoCD Application**（`kubectl -n argocd delete app --wait=false`）。
2. **發現重建**：`test--by1-porttest`、`test--rz-pvc-check` 被 portal backend 重建（DB 中 `deleted_at IS NULL` 且 status=RUNNING 的 app 會被 reconcile 重建）；`platform-staging`、`platform-test-app` 被 root/ApplicationSet 從 git 重建。
3. **portal DB 清理**（pod `backend-5f996f88f6-ts9ns`，PVC `/data/app.db`）：
   - 備份 `/data/app.db.bak-qg1`（696,320 bytes，先於任何修改）。
   - soft-delete 測試租戶（`test`/`t-test`，id `56b7e7f0…`）3 個 active apps（rz-pvc-check、by1-porttest、cf1-n8n-bad）：設 `deleted_at`。
   - 刪該租戶 17 筆 subdomains 列（含 3 筆 ACTIVE，避免 dangling）。
   - 刪該租戶 tenants 列（FK pragma=0，無约束問題）。
   - 主租戶 `c8818350d02170d02680` 未動（active apps：n8nio、ubuntu4 保留）。
4. **gitops repo**（`hwyuan-gitops` clone，working tree 乾淨、與 origin/main 同步）：
   - 刪 `platform/staging/`、`platform/test-app/` 目錄 → commit `b8f65a0` push 至 `HTTP404Not-Found/hwyuan-gitops.git` main。
5. **手動刪 4 個殘留 app**（platform-staging、platform-test-app、test--by1-porttest、test--rz-pvc-check）→ 37 apps（45−8 ✓）。
6. **刪 31 個 namespace**（`kubectl delete ns --wait=false`）：`staging`、`test-app` 在 ApplicationSet 移除時已一併消失（NotFound），其余 29 個成功送出。

### 3. 未碰清單（遵守约束）

- `t-c8818350d02170d02680`：4 個 pod（n8nio、ubuntu3/4/5）全 Running，未碰。
- node/drain：未執行任何 node 操作（QB1 進行中）。
- 保留 23 ns 全部未碰。

## 二、改了哪些檔／系統

| 对象 | 变更 |
|---|---|
| Kubernetes namespaces | 刪除 31 個（cert-demo、chart-pkg、ebs-iy-test、efs-cb-test、fb-ctl-net、hn-peer、img-ja-test、iq-demo、iq-dind-test、jf-test、ll-probe-client、mk-exec-probe、recovery-test、sched-probe-tmp、staging、sysbox-test、test-app、ua3-evict、ua3-kata、ua9-probe、vxlan-ii-test、t-fb-test、t-hf-test、t-hn-test、t-kb-test、t-kcflowuser、t-ll-test、t-test、t-ua12、t-ua9--argowave、t-ua9--wave） |
| ArgoCD Applications | 刪 8 個（5 個 `test--*`、`ua9-wave`、`platform-staging`、`platform-test-app`）；45 → 37 |
| gitops repo | commit `b8f65a0`：刪 `platform/staging/`、`platform/test-app/`（已 push main） |
| portal DB `/data/app.db` | 備份 `app.db.bak-qg1`；soft-delete 3 apps、刪 17 subdomains、刪 1 tenant（test 租戶） |
| 本檔 | `.upload-bowei/docs/WORKPKG-QG1.md`（新增） |

## 三、驗證結果

| 項目 | 結果 | 證據 |
|---|---|---|
| 剩餘 ns = 保留清單 | ✅ **exact match（23 個）** | `diff keep_sorted.txt ns_after.txt` 無輸出；無 Terminating、無卡 finalizer |
| Pods 總數 | ✅ 137 → **117**（−20，全為刪除 ns 的 pod） | `kubectl get pods -A \| wc -l` |
| 主租戶 pod | ✅ 4/4 Running 未受影響 | `kubectl -n t-c881… get pods` |
| ArgoCD apps | ✅ 37 個，無任何 app 指向已刪 ns；**無重建**（DB 清理＋git 目錄刪除生效） | destination 分佈：32 cluster-scoped、1 argocd、4 t-c881… |
| Node requests | ✅ 总量下降（CPU 9100m→8870m、Mem 12538Mi→11706Mi） | 注意：QB1 同期 drain 造成節點置換（30-184 消失、6-23 新節點），逐節點對比有噪聲；總量方向正確 |
| Console | ✅ `https://console.hwyuan.uk/` → **200** | curl http_code |
| Portal | ✅ backend/frontend 1/1 Running | DB 清理後無 recreate 行為 |

## 四、遗留／备注

- **孤兒租戶列**：DB 尚存 `yuenhowai20050213`（ns `t-yuenhowai20050213` 不存在於 cluster）。不在本包刪除清單，未動；如需清理請另立任務。
- `test-app` ns 原有一枚 `apps-hwyuan-uk-tls` secret（whoami 測試用，無 ingress 引用），隨 ns 一併刪除；不影響 console/apps 正式憑證（在 traefik/ingress 層）。
- 快照與清單存於 `~/.hermes/profiles/mian/cache/scratch/qg1/`（ns_before.txt、snapshot.tsv、argo_apps.tsv、not_in_keep.txt）。