# WORKPKG-PQ1｜緊急修復：push PA4 chart 改動 → ArgoCD helm template 恢復

時間：2026-12-18（CST）

## 結果摘要
- ✅ **根因修復**：PA4 的 chart 改動（`ports[].hostname` schema、`ingressroute-tls.yaml`）先前只在本地、未 commit/push → ArgoCD 用 GitHub 舊 chart，`values.schema.json` 不允 `ports.0.hostname` → backend 送 `--set ports[0].hostname=…` 時 helm template 失敗 → app ComparisonError / sync Unknown。
- ✅ commit `1ba5a19` 已 push origin/main（6 檔，+363/−14）。
- ✅ **nginx app 恢復**：hard refresh 後 `Synced` @ `1ba5a19`，ComparisonError condition 消失；IngressRoute 正確渲染（`match: Host(...)`＋`tls.secretName: apps-hwyuan-uk-tls`）。
- ✅ **同租戶 ubuntu3/ubuntu5 未受此錯誤阻塞**（本就 Synced）；`test--df1-nginx`、`test--cf1-n8n-e2e` 亦 Synced @ `1ba5a19`。
- ⚠️ Pod 仍 Pending＝**集羣容量問題**（`Insufficient cpu`、node affinity、autoscaler 未擴；helm params 被外部改成 requests 500m/limits 1000m），與 PQ1（chart/schema）無關，留給容量工作包。

## 做了什麼
1. `git status --short` 確認 PA4 改动存在：3 modified（ingressroute.yaml、values.schema.json、values.yaml）＋3 untracked（ingressroute-tls.yaml、tests/pa4_ingress_test.yaml、tests/ports_sync_test.yaml）。
2. 只 add 上述 6 檔（docs/*.md、platform/cert-manager/ 留給其他包，未 commit）。
3. `git commit -m "PA4: per-port HTTP hostname + TLS SNI passthrough (values.schema ports[].hostname; ingressroute-tls.yaml)"` → `git push`（`1eae8f8..1ba5a19 main`）。
4. 驗證：nginx app  initially 仍显示旧 ComparisonError（快取）→ `kubectl annotate application ... argocd.argoproj.io/refresh=hard` → 60s 後 Synced @ `1ba5a19`、condition 清空。

## 改了哪些檔
- `charts/generic-app/templates/ingressroute.yaml`（修改）
- `charts/generic-app/values.schema.json`（修改，允許 `ports[].hostname`）
- `charts/generic-app/values.yaml`（修改）
- `charts/generic-app/templates/ingressroute-tls.yaml`（新增，TLS SNI passthrough）
- `charts/generic-app/tests/pa4_ingress_test.yaml`（新增）
- `charts/generic-app/tests/ports_sync_test.yaml`（新增）

## 驗證
- `kubectl -n argocd get application c8818350d02170d02680--nginx`：SYNC=Synced，REV=`1ba5a192…`，`status.conditions` 為空。
- IngressRoute `c8818350d02170d02680--nginx`（ns `t-c8818350d02170d02680`）spec 含 `entryPoints:[websecure]`、`tls.secretName: apps-hwyuan-uk-tls`。
- 其他 app：ubuntu3/ubuntu5 Synced；`test--cf1-n8n-bad` OutOfSync/Missing（其命名即為預期的 bad app，非本包範圍）。
- ⚠️ Pods（nginx/ubuntu3/ubuntu5）Pending：`FailedScheduling 0/6 nodes（2 Insufficient cpu、3 node affinity 不符）`＋Kyverno `shared-pool-mutate-cel` mutation 未套用警告——容量/池問題，非 chart 問題。
