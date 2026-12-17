# WORKPKG-BZ3｜Kata 隔離強制（VAP fail-closed＋chart/deploy 寫 runtimeClassName＋ns tier）

日期：2026-12-17。環境：RKE2 v1.37.3 lab 叢集（5 節點全 amd64）、KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml。
交付：gitops repo commit `973f267`（GitHub SSH，main）＋本文件；portal 樹 `direct_deploy.py` 原始碼修正＋映像 `bz3-20261217-r1`（已推 ECR，digest 未 bump，見「残留」）。

## 背景（review 發現）

1. VAP `tenant-runtimeclass-and-nodes` 共享規則只擋「指定了非 kata」（`has(rc) && rc != 'kata'`）——未指定 runtimeClassName 的 Pod 放行，隔離可被繞過。
2. Kyverno controller 實際已裝且運行（review 假設不成立）；但 tier-based 政策（mutate/validate）只在有 `platform.hwyuan.uk/tier` 標籤的 ns 生效——7 個租戶 ns 缺 tier 標籤，政策靜默不觸發。
3. `direct_deploy.py`（portal 樹）pod spec 無 runtimeClassName；建 ns 只寫 tenant 標籤。
4. `generic-app` chart 未渲染 runtimeClassName（僅透傳顯式值）。
5. kata RuntimeClass nodeSelector 只有 pool/kata-runtime 標籤——4 台 worker 全部符合；t3.large 無 KVM（`/dev/kvm`），排到會建 VM 失敗卡 ContainerCreating。叢集唯一 KVM 節點：`ip-172-31-6-23`（worker-kvm，m8i.large）。

## 變更

### gitops repo（commit 973f267＋文件 commit）

1. `policies/vap/tenant-runtimeclass-and-nodes.yaml`——共享規則改 fail-closed：
   `variables.tier != 'shared' || (has(object.spec.runtimeClassName) && object.spec.runtimeClassName == 'kata')`
   未指定 → 拒。dedicated 規則（不得指定 rc）不變。`operations` 維持 `["CREATE"]`（X4教訓：UPDATE 會堵已排程 Pod）。
2. `charts/generic-app/templates/_helpers.tpl`＋`values.yaml`——`tier=shared` 時無條件渲染 `runtimeClassName: kata`（顯式 `.Values.runtimeClassName` 優先；dedicated 不渲染；windows 路徑不變）。
3. `platform/kata-deploy/manifests/kata-deploy.yaml`——兩組 RuntimeClass 的 nodeSelector 加 `node-restriction.kubernetes.io/kvm: "true"`。
4. `charts/generic-app/tests/dind_test.yaml`——拆「dedicated→不渲染」／「shared→強制 kata」兩例；3 個 snapshot 更新。
5. 節點標籤（已執行）：`kubectl label node ip-172-31-6-23 node-restriction.kubernetes.io/kvm=true`。
6. ns tier backfill（7 個，皆已有 tenant 標籤）：`t-c8818350d02170d02680`、`t-kb-test`、`t-test`、`t-ua9--argowave`、`t-ua9--wave`、`fb-ctl-net`、`iq-demo` → `platform.hwyuan.uk/tier=shared`。

### portal 樹（非 git repo；映像交付）

7. `backend/app/services/direct_deploy.py`——新增 `DEFAULT_TIER = "shared"`；pod spec 寫死 `"runtimeClassName": "kata"`；建 ns 一併寫 tier 標籤。`py_compile` ✓、pytest（venv，`-k 'direct or bq1'`）**31 passed** ✓。
8. 映像 `hwyuan-portal-backend:bz3-20261217-r1`（linux/amd64）已建並推 ECR：digest `sha256:ec75283912c3a64988ad8b018cd6fc8691eed7af5729db7c328414f749f33624`。**`platform/portal/backend.yaml` digest 未 bump**——理由：live `ARGOCD_BACKEND=kubectl`（direct 路徑休眠、零線上影響），且 portal 樹有並行工作包變更（BZ7 等），避免混入未測試程式碼；留待下次後端建置一併交付。

## 驗證（全部通過）

- `helm unittest charts/generic-app`：**60/60 passed**、snapshot 5/5（含 BZ3 新兩例）。
- pytest（backend/.venv）：direct/bq1 相關 **31 passed**。
- **T1 注入**：tier=shared ns 建未寫 rc 的 Pod → admission 後 `spec.runtimeClassName=kata` ✓。
- **T2 覆蓋**：rc=runc 的 Pod 被 API 層拒（`RuntimeClass "runc" not found`——集群無此物件）；mutate 為無條件覆蓋，任何 rc 最終皆 kata（VAP 規則為 Kyverno 缺失時的最後防線）。
- **VAP 拒絕（時間盒測試，~20s）**：暫時移除 `shared-pool-mutate-cel` → 建未寫 rc 的 Pod → **Deny**：
  「共享池（tier=shared）Pod 必須設定 runtimeClassName=kata（未指定或指定其他 → 拒；BZ3 fail-closed）」✓
  → 立即從 repo 還原政策 → 同一 Pod 重建 → 自動注入 kata ✓ → 測試 ns 刪除、Argo selfHeal 確認 Synced/Healthy。
- **KVM 收斂**：T1 Pod 事件「3 node(s) didn't match Pod's node affinity/selector」（t3 被 kvm 標籤排除）＋「1 Insufficient cpu」（m8i）✓。
- **舊 app 未被堵**：c881 nextcloud 舊 pod（無 rc）`Running/ready=true`，新 RS pod（rc=kata）`Pending`——服務未中斷，rollout 等容量 ✓。
- **kata 實際可用**：`build-system/buildkitd` 在 kata 上 `Running`；`t-ll-test/ll-probe` Running。
- Argo：`973f267` 已同步（repo-server 快取滯留經 `rollout restart` 排除）；live VAP 表達式與 RC nodeSelector 已核對更新。

## 容量風險（⚠️ 單台 KVM 節點）

- `ip-172-31-6-23`（m8i.large）CPU requests 1675m/2000m（83%）；kata 每 pod overhead `250m CPU＋320Mi`。
- 現 Pending（等 m8i 容量）：c881 n8n/nginx/nextcloud 新 pod、t-test by1-porttest/rz-pvc-check 等——**舊 pod 繼續服務，無中斷**。
- 建議：(a) 增加 KVM 節點（m8i/m7i 級；加入後必須補打 `node-restriction.kubernetes.io/kvm=true`，kata-deploy 註解已標明）；(b) 或調降租戶 app requests/replica 數；(c) 監控 m8i Allocatable 與 Pending 清單。
- 回滾：git revert 對應 commit（VAP/chart/RC 皆走 gitops）；節點標籤可移除 `kubectl label node ip-172-31-6-23 node-restriction.kubernetes.io/kvm-`。

## 残留事項

- `platform/portal/backend.yaml` digest 未 bump（見變更 8）；direct 路徑修正於下次後端建置生效。
- `ua9-wave`（git://git-source @ `4deb55d`）與 `platform-usage-dashboard`（`d7265be`）rev 落後——非 BZ3 範圍。
- 新增 KVM 節點時必須補打相同標籤（已寫入 kata-deploy manifest 註解）。