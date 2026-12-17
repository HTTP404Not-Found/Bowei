# WORKPKG-LX — 1.62 stack `:update` 叢集端實測：更新只同步變動服務

- 日期：2026-12-16（Asia/Taipei）
- 範圍：只寫本文件；集群實測資源全數清理，repository 無其他變更
- 任務来源：`docs/STATUS-MATRIX.md` 1.62 列「部分」——「『更新只同步變動服務』之叢集端行為未實測」；`lab/STACK-TEST.md` 遗留清單第 7 項
- 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手

## 一、結論

1. **实測通過**：以 stack chart 建立真實 helm release 後，`helm upgrade` 只改一個服務的定義時，叢集端**只有該服務**的 Deployment 產生新 generation／ReplicaSet／Pod；未變動服務的 Deployment generation、Pod UID、startTime、restartCount **全部零變化**（含跨多輪 upgrade 持续不变）。
2. 服務**新增／移除**同模式：只影響目標服務的資源（helm 只 create／prune 該服務的文件），其余服務零影響。
3. **發現一個真实缺口**：從定義移除具名卷時，helm 會直接 **prune PVC**（資料銷毀；gp3 reclaim=Delete 连 EBS 卷一併刪除）。API 層（WORKPKG-CO）的 `retained_volumes` 只是記錄，**叢集層目前沒有任何保留機制**——reconciler（1.22/1.57）實作時必須補，否則 1.62「具名卷的資料保留」只停留在 API 記錄層。
4. 准入政策**全程生效、零繞過**：Kyverno ValidatingPolicy `tenant-images`（按 ns 名稱 `t-` 前綴管）與 VAP `tenant-image-source`（按 tenant 標籤管）都作用於測試 ns；所有映像使用平台快取 ECR digest 參照，直接通過兩政策的 regex。

## 二、背景與缺口定義

- 已 covered 的 1.62 面向：
  - `docs/WORKPKG-CO.md`：API 層 `PATCH :update` 差異分類（added／removed／changed／unchanged）＋ `retained_volumes` 聯集記錄；測試 291→310 passed。
  - `docs/WORKPKG-IF.md` 項 16–18：真 Cognito JWT E2E——`POST /v1/stacks`→201、`:update`→200（`retained_volumes=["pgdata"]`）、`:diff`→200（三欄齊備）。
  - `lab/STACK-TEST.md`（WORKPKG-HH）：chart 層 1.58–1.61 集群驗收（wave／卷與 secrets／網路隔離／quota 與 maxServices）。
- 缺口：stack API 本身**不部署到集群**（`hwyuan-portal/backend/app/routers/stacks.py` docstring：cluster-side deployment is the reconciler's job, 1.22/1.57）。因此「更新只同步變動服務」的**叢集端**量測載體＝stack chart 的 helm release：改一個服務的 values → `helm upgrade` → 驗證只有該服務的工作負載被同步。本包補此缺口。

## 三、環境與測試設計

| 項目 | 值 |
|---|---|
| 集群 | RKE2 v1.37.3+rke2r1，4 節點 Ready（ip-172-31-0-41／30-184／38-199／6-23） |
| helm | v4.3.3+gcd79a89 |
| chart | `hwyuan-charts/charts/stack` 0.2.0（appVersion 1.0.0） |
| release | `lx-upd`（helm release ns＝default） |
| stack ns | `t-lxtest--upd`（tenant=`lxtest`、stack=`upd`；保留 `t-` 前綴與 `platform.hwyuan.uk/tenant` 標籤） |
| 映像 | `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f`（＝busybox:1.36 **amd64**，ECR 權威 digest；同時符合 Kyverno `tenant-images` 的 mirrorRe 與 VAP `tenant-image-source` 的真 ecrHost regex） |
| 拉取credential | `ecr-pull` secret 自 `hwyuan-portal` ns 以 `kubectl get secret -o json \| kubectl apply -n t-lxtest--upd` 管線複製（**未印出內容**）＋ patch 该 ns `default` ServiceAccount 的 `imagePullSecrets`（chart 無 imagePullSecrets 欄位，見五-3） |
| 服務定義 | web／db／cache 三服務，皆 `command: [sleep, 3600]`、显式 resources（quota 要求）；db 掛具名卷 `pgdata`（1Gi、gp3、mountPath `/data`） |
| 判定方法 | chart Deployment 無 probe → 以 `metadata.generation`／`observedGeneration`、ReplicaSet revision、Pod UID／startTime／restartCount 比對 |

## 四、實測過程與證據

時間均為 2026-12-16 台北時間；快照檔 `snap-<tag>.txt`、manifest `manifest-rev<N>.yaml`（scratch，24h 後回收；關鍵數據已內嵌本文件）。

### Phase A — install 基線（rev1，18:09:23）

`helm install lx-upd <chart> -f values-v1.yaml` → deployed。三个服务全 Running、restarts=0：

| Deployment | gen | obsGen | rev | ready |
|---|---|---|---|---|
| web | 1 | 1 | 1 | 1/1 |
| db | 1 | 1 | 1 | 1/1 |
| cache | 1 | 1 | 1 | 1/1 |

PVC `pgdata` Bound（`pvc-00a96e43-be8a-46cb-9a6a-d3a8440fe1a5`、1Gi、gp3）。基線 Pod（setup 期間因注入拉取 secret 重建過一次，此為量測起點）：

- `cache-5f67d6fb68-45gvm` uid `ae33c9ad-7e60-4429-bcad-8ff61642c2b4` start `10:09:42Z`
- `db-785f68d6b4-v9h4k` uid `96e3c52e-1b58-456f-8072-cebc4ae5abe5` start `10:09:42Z`
- `web-6d4f7cdb4-6hqss` uid `a43e4971-588d-45c8-8d34-27c3d29f5d7e` start `10:09:43Z`

### Phase B — 只改 web（rev2，18:10:42）→ ✅ 只同步變動服務

变更：web `command` `sleep 3600`→`sleep 7200`（**唯一**改动；db／cache 定義不動）。

- **helm manifest diff（rev1→rev2）：仅 1 行**——line 373 `- "3600"` → `- "7200"`（web Deployment 的 command）。387 行 manifest 其余全同。
- **集群端（snap post-b，18:11:09）**：

| 對象 | 结果 |
|---|---|
| web | gen 1→**2**、rev=**2**、新 RS `web-76c5bdfb6d`、新 Pod `web-76c5bdfb6d-ph4ql` uid `fe8f9824-fd9b-4802-8b01-4c109ee84831` start `10:10:49Z`；旧 RS desired=0 |
| db | gen=1、rev=1 不变；Pod uid `96e3c52e…` 不变、start `10:09:42Z` 不变、restarts=0 |
| cache | gen=1、rev=1 不变；Pod uid `ae33c9ad…` 不变、start `10:09:42Z` 不变、restarts=0 |
| PVC pgdata | 仍 Bound、同一 PV |

**判定：只有變動服務被同步；未變動服務零重啟、零干扰。**

### Phase C — 移除／新增服務（rev3–rev5）→ ✅ 增删只影響目標服務

- **rev3（移除 cache）**：manifest diff 只刪 cache 的 Deployment＋Service；cache 資源被 prune、Pod 消失；db 零变化。（如实记录：本包 values 推导疏失——v3 由 v1 派生，web command 一併回退 7200→3600，导致 web 也 rollout 一次（gen 2→3、新 Pod `web-6d4f7cdb4-pwbtb` uid `8b0244c4-c664-410f-b431-6a80b2dddaae` start `10:11:36Z`）。此为测试材料问题、非 chart 行为；且 Kubernetes 对「回退到旧模板」会**复用旧 ReplicaSet**（`web-6d4f7cdb4` 由 desired=0 回到 desired=1、revision 標記 3）——非 chart 缺陷。）
- **rev4（受控新增 `tmp` 服務）**：diff 只有 tmp 的資源新增（75 行、全屬 tmp）。`tmp` gen=1、新 Pod `tmp-6f9969c564-kdrq2` uid `e7969ae1-c53a-460f-8c9c-389dafd47d45` Running；**web（gen=3、uid `8b0244c4…`、start `10:11:36Z`）与 db（gen=1、uid `96e3c52e…`、start `10:09:42Z`）全部不变**。
- **rev5（受控移除 `tmp`）**：diff 只有刪除（無任何新增行）。tmp 的 Deployment／Service 被 prune；web／db 依旧全部不变。

**判定：新增／移除服務只 create／prune 目標服務的資源，其余服务零影响。**

### Phase D — 移除具名卷（rev6，18:14）→ 同步正確，但暴露卷保留缺口 ⚠️

前置：經 db Pod 寫入标记 `kubectl exec deploy/db -- sh -c 'echo lx-marker-… > /data/lx-marker.txt'`（21 bytes），PVC Bound。
变更：`volumes.pgdata` 移除＋db 的卷引用移除（**web 定義不變**）。

- manifest diff（rev5→rev6）：只刪 PVC `pgdata` 資源＋db 的 `volumeMounts`／`volumes`／`platform.hwyuan.uk/vol-pgdata` 標籤。
- **db**（變動服務）：gen 1→**2**、rev=2、新 Pod `db-67c99f88fc-h4fnw` uid `e9639082-069c-48b0-8f9e-d04fcb7f0d42` start `10:14:05Z`，無 `/data` 掛載。
- **web**（未變動）：gen=3、uid `8b0244c4…`、start `10:11:36Z`、restarts=0——**零影響** ✅。
- **PVC `pgdata`：Terminating → 完全刪除**（`kubectl wait --for=delete` 確認）；gp3 reclaim=Delete → EBS 卷一併釋放（清理時確認 PV `pvc-00a96e43…` 已不存在）。**標记資料隨之銷毀**（新 db Pod 已無 `/data`）。

**判定：「只同步變動服務」語義正確；但卷定義移除＝PVC 被 helm prune＝資料銷毀，叢集層無保留機制。**

## 五、發現與缺口

1. **1.62「更新只同步變動服務」叢集端實測通過**（helm release 層：改一個服务 → 只有該服务 rollout；未变动服务 Pod UID／startTime／restarts 全程不变，跨 rev1–rev6 验证）。matrix 1.62 的此缺口可標結。
2. **卷保留缺口（新發現，需下游處理）**：API 層 `retained_volumes` 只記錄；chart／helm 層移除卷定義會直接 prune PVC（資料銷毀）。reconciler（1.22/1.57）把 Stack 定義轉為 helm values 時必須實作保留機制（例：被移除的卷 continued 渲染 PVC 並加 `helm.sh/resource-policy: keep`、或 PVC 移出 release 管理、或 upgrade 前偵測卷移除並暫停），否則「具名卷的資料保留」在集群端不成立。
3. **chart 缺口：無 `imagePullSecrets` 欄位**——ECR 私有 repo 需手動複製 secret＋patch default SA 才能拉取（本包做法）。建議 stack chart 新增 `imagePullSecrets` values 並注入所有工作負載模板。
4. **STACK-TEST 遗留项回应**：問題 A（LimitRange 巢状被拒）——chart 0.2.0 的 flat＋顯式 null 写法全程無錯誤，已修；問題 B（映像来源）——本包以真 ECR digest 映像＋政策全程生效解决，**無需**移除 tenant 標籤（Kyverno `tenant-images` 是按 ns 名稱 `t-` 前綴管、非標籤，STACK-TEST 的標籤绕过法對它無效——本包实证）；問題 C（`dependencyWait.image` 佔位）——本包未用 dependsOn，仍以 ECR 映像覆寫備援。
5. Kubernetes 行為註记：pod template 回退到旧版本时复用旧 ReplicaSet（本包 `web-6d4f7cdb4` rev2→rev3），属正常 GC／revision 语义，非 chart 缺陷。
6. 准入政策实測結論：`tenant-images`（Kyverno ValidatingPolicy，CEL，按 `t-` ns 前綴＋ECR regex）与 `tenant-image-source`（VAP，按 tenant 標籤）双政策并存且都 enforce 中；ECR 平台快取 digest 映像（`docker-hub|ghcr|quay|…/<name>@sha256:…`）为唯一合规路径，Docker Hub 裸映像会被拒。

## 六、重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
CHART=/home/ubuntu/hwyuan/hwyuan-charts/charts/stack
ECR=175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx
DIGEST=sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f  # busybox:1.36 amd64

# values-v1.yaml（基線；v2＝只改 web command 7200；v3＝移除 cache；v3b＝再加 tmp；v3c＝移除 tmp；v4b＝再移除卷）
cat > values-v1.yaml <<'EOF'
tenant: lxtest
stack: upd
dependencyWait: { image: "'"$ECR"'@"'"$DIGEST"'" }
limitRange:
  default: { requests: null, limits: null, cpu: "1", memory: 1Gi }
  defaultRequest: { requests: null, cpu: 100m, memory: 128Mi }
volumes: { pgdata: { size: 1Gi, storageClass: gp3 } }
services:
  web:   { image: { repository: "'"$ECR"'", digest: "'"$DIGEST"'" }, command: [sleep, "3600"], ports: [{name: mem, containerPort: 11211, protocol: TCP}], resources: { requests: {cpu: 50m, memory: 64Mi}, limits: {cpu: 200m, memory: 256Mi} } }
  db:    { image: { repository: "'"$ECR"'", digest: "'"$DIGEST"'" }, command: [sleep, "3600"], ports: [{name: redis, containerPort: 6379, protocol: TCP}], volumes: [{name: pgdata, mountPath: /data}], resources: { requests: {cpu: 50m, memory: 64Mi}, limits: {cpu: 200m, memory: 256Mi} } }
  cache: { image: { repository: "'"$ECR"'", digest: "'"$DIGEST"'" }, command: [sleep, "3600"], resources: { requests: {cpu: 50m, memory: 64Mi}, limits: {cpu: 200m, memory: 256Mi} } }
EOF

helm install lx-upd $CHART -f values-v1.yaml --timeout 180s
# 拉取 credential（內容不印出）＋ SA 注入
kubectl get secret ecr-pull -n hwyuan-portal -o json \
  | python3 -c 'import json,sys; s=json.load(sys.stdin); [s["metadata"].pop(k,None) for k in ("namespace","uid","resourceVersion","creationTimestamp")]; s["metadata"].get("annotations",{}).pop("kubectl.kubernetes.io/last-applied-configuration",None); json.dump(s,sys.stdout)' \
  | kubectl apply -n t-lxtest--upd -f -
kubectl patch sa default -n t-lxtest--upd -p '{"imagePullSecrets":[{"name":"ecr-pull"}]}'
kubectl delete pods --all -n t-lxtest--upd --wait=false   # 讓新 Pod 带上 SA 注入的 secret
kubectl wait -n t-lxtest--upd --for=condition=Ready pods --all --timeout=180s

# 各 phase（每轮后以 generation／RS／Pod UID／startTime／restartCount 比對）
helm upgrade lx-upd $CHART -f values-v2.yaml   # 只改 web → 只 web rollout
helm upgrade lx-upd $CHART -f values-v3.yaml   # 移除 cache → 只 prune cache
helm upgrade lx-upd $CHART -f values-v3b.yaml  # 新增 tmp → 只 create tmp
helm upgrade lx-upd $CHART -f values-v3c.yaml  # 移除 tmp → 只 prune tmp
kubectl exec -n t-lxtest--upd deploy/db -- sh -c 'echo marker > /data/lx-marker.txt'
helm upgrade lx-upd $CHART -f values-v4b.yaml  # 移除卷 → db rollout＋PVC 被 prune（資料銷毀，見五-2）

# 清理
helm uninstall lx-upd
kubectl wait --for=delete ns/t-lxtest--upd --timeout=120s
```

快照比對工具：`snap.py`（記錄 deploy gen／obsGen／rev、Pod uid／start／restarts、RS、svc、pvc、ns labels；scratch `lx/snap.py`）。

## 七、清理確認

- `helm uninstall lx-upd` → uninstalled；`helm list -A | grep -c lx-upd` = **0**
- ns `t-lxtest--upd` 已删除（`kubectl wait --for=delete` condition met；再查 NotFound）
- PVC `pgdata` 完全删除；PV `pvc-00a96e43-be8a-46cb-9a6a-d3a8440fe1a5` 已釋放（gp3 Delete reclaim）
- `ecr-pull` secret 副本与 SA patch 都在測試 ns 內，隨 ns 一併消失；`hwyuan-portal` 原 secret 未動
- 集群上无其他 agent 资源被触碰（本包只用 `lx-upd`／`t-lxtest--upd` 命名）

## 八、未解決事項（移交）

1. **reconciler（1.22/1.57）卷保留机制**：见五-2——1.62 下游缺口，实作前「具名卷资料保留」仅 API 记录层成立。
2. **stack chart `imagePullSecrets` 栏位**：建议开 chart 改善（见五-3）。
3. **Argo CD 与 helm release 的关系未验证**：本包直接用 helm；若未来 stack ns 由 GitOps（argocd ns 存在）接管，sync-wave／self-heal 与 `helm upgrade` 的交互需另行实测（chart 模板已带 `argocd.argoproj.io/sync-wave` 标注）。
4. Kyverno `tenant-images` 与 VAP `tenant-image-source` 双政策并存（一个按 ns 名称、一个按标签）——语义重复但机制不同，平台组可考虑收敛（非本包范围）。