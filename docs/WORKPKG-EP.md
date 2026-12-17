# 工作包 EP：修 loki-gateway svc 無 endpoints

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`）；KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- 前置／關聯工作包：EA（回報 loki-gateway svc 無 endpoints）、EF（回報 gateway deploy 缩零 0/0）
- 範圍：cluster 資源（logging ns）＋ `hwyuan-gitops/platform/loki/`（values.yaml、manifests.yaml）＋本檔
- 限制遵守：未刪除或搬移任何檔案；同一步驟失敗未達 3 次；輸出無金鑰

## 一、結論摘要

| 項 | 結果 |
|---|---|
| loki-gateway endpoints | **修復完成**：`10.42.1.27:8080`（非空）；pod `loki-gateway-7b489db8bd-*` 1/1 Running，readiness `/` 回 `OK` |
| 根因①（縮零） | `platform/loki/values.yaml` 的 `gateway.replicas: 0`（SingleBinary 渲染骨架一併把 gateway 設 0）→ deployment selector/labels 本身正確（`component=gateway`），但無 pod → endpoints `<none>` |
| 根因②（Resolver） | chart 渲染的 nginx.conf 硬編碼 `resolver kube-dns.kube-system.svc.cluster.local.`；本集群 DNS 為 **rke2-coredns**（`rke2-coredns-rke2-coredns` svc，10.43.0.10），無 `kube-dns` svc → 扩副本後 nginx 啟動即 `host not found in resolver` CrashLoopBackOff |
| 修法 | ① gateway deploy 扩至 1 replica；② ConfigMap `loki-gateway` 的 resolver 改指 `rke2-coredns-rke2-coredns.kube-system.svc.cluster.local.`；③ gitops 檔同步（manifests.yaml replicas 0→1、resolver、checksum/config annotation；values.yaml 加註解說明） |
| 功能驗證 | gateway pod 內 `wget http://127.0.0.1:8080/` → `OK`；`/loki/api/v1/labels` → 401（代表已正確轉發到 loki 本體，401 為 loki 端 auth 行為，非链路問題） |

## 二、診斷證據

### 2.1 初始狀態（修复前）

```
$ kubectl -n logging get deploy,svc,endpoints
deployment.apps/loki-gateway   0/0     ← replicas=0
service/loki-gateway           ClusterIP 10.43.203.32  80/TCP
endpoints/loki-gateway         <none>   ← 無 endpoints
```

- svc selector：`app.kubernetes.io/component=gateway, instance=loki, name=loki` — 與 deployment pod template labels **一致**，故 EA 敘述「selector 要求 component=gateway 但無此組件」精確來因是 **deployment 縮零**（EF 已標註 replicas 0/0），并非 selector 錯置。
- deployment 模板（nginx-unprivileged:1.29-alpine，port 8080，掛 ConfigMap `loki-gateway`）完整存在，ConfigMap 內容為完整 nginx 反代設定（proxy_pass → `loki.logging.svc.cluster.local:3100`）。

### 2.2 扩副本後的二次故障（resolver）

```
$ kubectl -n logging scale deploy loki-gateway --replicas=1
$ kubectl -n logging logs deploy/loki-gateway
/docker-entrypoint.sh: No files found in /docker-entrypoint.d/, skipping configuration
[emerg] host not found in resolver "kube-dns.kube-system.svc.cluster.local." in /etc/nginx/nginx.conf:33
→ CrashLoopBackOff

$ kubectl -n kube-system get svc | grep -i dns
rke2-coredns-rke2-coredns   ClusterIP  10.43.0.10  53/UDP,53/TCP   ← 無 kube-dns svc
$ kubectl -n logging run dnstest ... -- nslookup kube-dns.kube-system.svc.cluster.local
** server can't find kube-dns.kube-system.svc.cluster.local: NXDOMAIN
```

nginx 在啟動時解析 `resolver` 指定位址失敗 → emerg 退出。这是 chart 預設值與 RKE2 DNS 服務名的環境差異（上游 chart 假定 kube-dns 存在）。

## 三、修復步驟與驗證

### 3.1 集群修復（logging ns）

1. `kubectl -n logging scale deploy loki-gateway --replicas=1`
2. 取出現行 ConfigMap `loki-gateway` 的 nginx.conf，將 resolver 行：
   - 舊：`resolver kube-dns.kube-system.svc.cluster.local.;`
   - 新：`resolver rke2-coredns-rke2-coredns.kube-system.svc.cluster.local.;`
   以 `kubectl create cm --dry-run=client -o yaml | kubectl apply` 更新（未刪除物件），並補回 helm 慣例 labels（`helm.sh/chart=loki-7.7.0` 等）。
3. `kubectl -n logging rollout restart deploy loki-gateway` → pod 1/1 Running。
4. 同步 deployment pod template 的 `checksum/config` annotation 為新 nginx.conf 的 sha256（`d536c3a5…94ef61`），觸發一次干净 rollout；`rollout status` 回 `successfully rolled out`。

### 3.2 修复後狀態

```
$ kubectl -n logging get deploy,svc,endpoints,pods -l app.kubernetes.io/component=gateway
deployment.apps/loki-gateway   1/1   1   1
service/loki-gateway           ClusterIP 10.43.203.32  80/TCP
endpoints/loki-gateway         10.42.1.27:8080        ← 非空 ✔
pod/loki-gateway-7b489db8bd-*  1/1 Running 0 restarts
$ kubectl -n logging exec deploy/loki-gateway -- wget -qO- http://127.0.0.1:8080/
OK
```

附帶觀察：`loki-headless` endpoints 亦含 gateway pod IP（chart 設計使然，無影響）。

### 3.3 Gitops 檔同步（`hwyuan-gitops/platform/loki/`）

| 檔 | 變更 |
|---|---|
| `manifests.yaml` | ① ConfigMap nginx.conf resolver → `rke2-coredns-rke2-coredns.kube-system.svc.cluster.local.`（加 WORKPKG-EP 註解）② gateway Deployment `replicas: 0 → 1`（加註解）③ gateway pod template `checksum/config` → 新 sha256 |
| `values.yaml` | `gateway.replicas` 保留 `0`（chart 7.7.0 validate 規則要求 SingleBinary 下 scalable 目標為 0），加註解說明实际值以 manifests.yaml 手動维护為準 |
| 驗證 | `kubectl kustomize platform/loki` → build OK |

## 四、未解決事項／后续建議

1. **helm 重渲染風險**：若日后以 `helm template` 重產 manifests.yaml，`gateway.replicas: 1` 與 resolver 修改會被覆盖（chart validate 可能拒绝 SingleBinary＋gateway>0）。届時建議改用 kustomize strategic-merge patch（掛在 kustomization.yaml）承载这两項override，或將本檔改动列為「渲染後手動 patch」清单。
2. **gateway 是否為必要**：SingleBinary 模式下 loki svc 本身即可承接查詢/推送；gateway 价值在统一入口与未来切 SimpleScalable。若决策不要 gateway，可改删 deployment＋svc（本包未删，遵守「不得刪除」限制）。
3. **上游 chart 差异**：任何使用本集群的 chart（凡硬编 `kube-dns` resolver）都会有同样问题；建议盘点其他 chart 的 resolver/DNS 假定（如 nginx-ingress、cert-manager webhook 等）。
4. **EA/EF 回報檔**：WORKPKG-EA.md 第 67 行、WORKPKG-EF.md 第 49/71 行的「loki-gateway 無 endpoints／缩零」描述已由本包修復，后续盤點可引用本檔結案。