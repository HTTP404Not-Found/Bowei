# WORKPKG-GG：BL-064 cert-demo 零副本殘留清理建議＋BL-057 節點位址引用註記

> 日期：2026-12-16（Asia/Taipei，量測時點 15:59–16:01 CST）
> 執行者：工作包 GG sub-agent
> 範圍：只新增 `docs/WORKPKG-GG.md`（新檔）。未修改任何既有文件；未刪除或搬移任何檔案；未執行任何叢集刪除指令；未寫入任何金鑰或憑證。
> 來源：`docs/BACKLOG.md` BL-064（第 92 行）、BL-057（第 85 行）。

## 結論

1. **BL-064（cert-demo 殘留）建議：本包先不刪，維持現狀，列為「可選清理」；若 owner 未明確授權平台命名空間清理，就不刪。** 實際盤點發現殘留橫跨兩個命名空間、共 10 個物件：`cert-demo` 命名空間 6 個（Deployment 0/0、2 個舊 ReplicaSet、Service、IngressRoute、PDB），以及 `default` 命名空間 4 個同一次誤套用留下的物件（Service、IngressRoute、PDB、HPA）。BACKLOG 只記到 `cert-demo` 命名空間，若照字面只清該命名空間，會留下 `default` 內同名 IngressRoute 與早已 `FailedGetScale` 的 HPA。建議由 owner 拍板後交平台包一次精準清理，命令與回滾方式見 §1.2；本包不執行。
2. **BL-057（節點位址引用）**：`STATUS-MATRIX.md` 已由 WORKPKG-FJ 於 EC2 表前加註（第 208 行）；但 `docs/` 內仍有 **24 份非 WORKPKG 文件、122 行** 引用節點位址（另 64 份封存型 `WORKPKG-*.md`、236 行）。本包受「只寫 `docs/WORKPKG-GG.md`」限制，未改動其他文件；本檔 §2 提供統一註記文字與逐檔行號清單，每一列均標注「**以 `aws ec2 describe-instances` 為準**」，可供下一文件治理包直接套用。
3. **現況再驗證 BL-057**：2026-12-16 15:59 CST 執行 `aws ec2 describe-instances` 取得 5 台（含新加入的 `hwyuan-worker-kvm`）；同時 `kubectl get nodes -o wide` 對 `ip-172-31-8-178` 仍顯示舊 EXTERNAL-IP `44.247.27.229`（AWS 實值為 `16.147.49.51`，kubeconfig server 亦為後者），證明節點物件位址仍會殘留舊值，文件不得以 kubectl 顯示值為準。

## 一、BL-064：cert-demo 殘留盤點與清理建議

### 1.1 現況盤點（2026-12-16 15:59 CST，唯讀查詢）

`cert-demo` 命名空間（Namespace 建立於 2026-12-15T21:40:24Z）目前僅有下列 6 個工作物件（另有系統自動建立的 `default` ServiceAccount 與 `kube-root-ca.crt` ConfigMap，非殘留）：

| 類型 | 名稱 | 狀態／重點 |
|---|---|---|
| Deployment | `cert-demo` | **0/0**、revision 2；標籤含 `app.kubernetes.io/managed-by=Helm`、`helm.sh/chart=generic-app-0.1.0`，但叢集內**無 Helm release Secret** |
| ReplicaSet | `cert-demo-6cf694496f` | 0/0/0（21:41:18Z） |
| ReplicaSet | `cert-demo-c785745f5` | 0/0/0（21:42:51Z） |
| Service | `cert-demo` | ClusterIP `10.43.44.27`、連接埠 80；Endpoints 為 `<none>` |
| IngressRoute（traefik.io/v1alpha1） | `cert-demo` | `Host(cert-demo.apps.hwyuan.uk)`、entryPoints `web` |
| PodDisruptionBudget | `cert-demo` | `maxUnavailable: 1`；`InsufficientPods`、`currentHealthy: 0` |

**BACKLOG 未記載的額外殘留**：`default` 命名空間有同一次 generic-app chart 誤套用留下的 4 個 `cert-demo` 物件：

| 類型 | 名稱 | 建立時間 | 狀態／重點 |
|---|---|---|---|
| Service | `cert-demo` | 2026-12-15T21:40:28Z | ClusterIP `10.43.21.170`；Endpoints 為 `<none>` |
| IngressRoute | `cert-demo` | 2026-12-15T21:40:29Z | 同一個 `Host(cert-demo.apps.hwyuan.uk)`，與 `cert-demo` 命名空間版本重複 |
| PodDisruptionBudget | `cert-demo` | 2026-12-15T21:40:27Z | `InsufficientPods`、`currentHealthy: 0` |
| HorizontalPodAutoscaler | `cert-demo` | 2026-12-15T21:40:29Z | min 2／max 5；`AbleToScale=False`，訊息：`deployments.apps "cert-demo" not found`（`FailedGetScale`） |

- 時序與 `lab/CHART-TEST.md` 第 54 行「第一次 apply 誤落入 `default` ns，已刪除該誤建 deployment」吻合：當時只刪了 Deployment，其餘 4 個物件殘留至今。
- 這 4 個 `default` 物件建立時間（21:40:27–29Z）早於 `cert-demo` 命名空間內物件（21:41:17–19Z），可佐證是同一輪誤套用後重新套用的產物。
- `cert-demo` 命名空間與 `default` 命名空間的 Service 皆無 Endpoints；`curl -sS -m 10 http://cert-demo.apps.hwyuan.uk/` 回 **503**（DNS 仍由 wildcard 解析到 `54.188.250.23`／`32.184.216.21`，但無後端）。
- `kubectl get secrets -A` 查無 cert-demo 的 Helm release Secret，因此**不能**用 `helm uninstall`，只能逐物件以 kubectl 處理。

### 1.2 建議（先不刪）

**建議：暫不刪除。** 理由：

1. `docs/BACKLOG.md` 第 92 行已註明 cert-demo 屬平台命名空間、非測試殘留授權範圍；本包沒有 owner 授權，不應跨越邊界。
2. 殘留不佔用運算資源（Deployment 0/0、無 Pod、無 PVC），只有物件數與一條 503 路由的噪音；誤刪風險高於保留風險。
3. 實際殘留橫跨兩個命名空間、10 個物件；若未整批盤點就刪，會留下 `default` 的同名 IngressRoute、PDB、Service 與失敗 HPA，且 `default` 的 HPA 指向不存在的 Deployment，日後若有人在該命名空間建立同名 Deployment，會被它意外接管。
4. `cert-demo` 是 generic-app chart 1.21 的實測案例（`docs/phase1-coverage.md`、`lab/CHART-TEST.md`）。文件紀錄不依賴線上物件，但 `cert-demo.apps.hwyuan.uk` 目前仍可解析、回 503；刪除後該網址會變成 Traefik 404，需 owner 確認沒有對外展示或驗證用途。
5. 兩份 IngressRoute 規則相同（同 Host、同 entryPoint、皆指向無 Endpoints 的 Service），本身就處於衝突狀態；清理只做一半會更難追查。

**若 owner 同意清理，建議列為平台包工作，並依下列順序執行（本包未執行、未測試刪除）：**

1. 清理前唯讀確認：`kubectl get deploy,rs,svc,ingressroute,pdb -n cert-demo`、`kubectl get svc,ingressroute,pdb,hpa -n default -l app.kubernetes.io/instance=cert-demo`，並確認無其他相依（ArgoCD Application、DNS 明確記錄、監控規則）。
2. 先備份 YAML 到 `/tmp`（不寫入 repo）：
   `kubectl get deploy,rs,svc,ingressroute,pdb -n cert-demo -o yaml > /tmp/cert-demo-backup-$(date +%F-%H%M).yaml`
   `kubectl get svc,ingressroute,pdb,hpa -n default -l app.kubernetes.io/instance=cert-demo -o yaml >> /tmp/cert-demo-backup-$(date +%F-%H%M).yaml`
3. 先移除路由與控制器，再移除工作負載，最後才處理命名空間：
   `kubectl delete ingressroute cert-demo -n default`
   `kubectl delete hpa cert-demo -n default`
   `kubectl delete pdb cert-demo -n default`
   `kubectl delete svc cert-demo -n default`
   `kubectl delete ingressroute cert-demo -n cert-demo`
   `kubectl delete pdb cert-demo -n cert-demo`
   `kubectl delete svc cert-demo -n cert-demo`
   `kubectl delete deployment cert-demo -n cert-demo`
   （Deployment 會 cascade 刪除 2 個 ReplicaSet；確認後再 `kubectl delete ns cert-demo`。）
4. 回滾：以備份 YAML `kubectl apply -f /tmp/cert-demo-backup-*.yaml`，或依 `lab/CHART-TEST.md` 重新 `helm template` 後套用。
5. 清理後驗證：`kubectl get all,ingressroute,hpa,pdb -n cert-demo` 應無殘留（或整個命名空間不存在）；`kubectl get svc,ingressroute,hpa,pdb -n default -l app.kubernetes.io/instance=cert-demo` 應為空；`curl http://cert-demo.apps.hwyuan.uk/` 應不再回 503（預期 404）。

**最小風險選項**：若 owner 只想先移除明確失敗的物件，可只處理 `default/hpa cert-demo`（已 `FailedGetScale`、目標 Deployment 不存在）與重複的 `default/ingressroute cert-demo`；其餘留待平台包。即使如此，仍應由 owner 明確同意後再由平台包執行。

## 二、BL-057：節點位址引用註記

### 2.1 權威值（2026-12-16 15:59 CST，`aws ec2 describe-instances --region us-west-2`）

| 名稱 | Instance ID | 狀態 | 私有 IP | 公有 IP | AZ |
|---|---|---|---|---|---|
| `hwyuan-control` | `i-089739bd5c907ece9` | running | `172.31.8.178` | `16.147.49.51` | us-west-2c |
| `hwyuan-worker-1` | `i-0be8fe69d3ce5fab2` | running | `172.31.38.199` | `54.184.57.55` | us-west-2a |
| `hwyuan-worker-2` | `i-09ea8faaf36422b4e` | running | `172.31.30.184` | `34.212.27.127` | us-west-2b |
| `hwyuan-worker-3` | `i-0e7dea754142475b3` | running | `172.31.0.41` | `44.243.159.68` | us-west-2c |
| `hwyuan-worker-kvm` | `i-0eacd984ee9376403` | running | `172.31.6.23` | `184.35.219.188` | us-west-2c |

- **新增節點**：`hwyuan-worker-kvm` 為量測時新加入的第 5 台（`kubectl get nodes` 顯示 `ip-172-31-6-23` Ready、AGE 約 5 分鐘）；既有文件與 `STATUS-MATRIX.md` 的 4 節點表尚未收錄。此節點是否長期保留，仍待 owner／建立它的工作包確認。
- **kubectl 與 AWS 不一致（BL-057 重現）**：`kubectl get nodes -o wide` 對 `ip-172-31-8-178` 的 EXTERNAL-IP 仍列 `44.247.27.229`（AWS 實值 `16.147.49.51`），且 node annotation 仍殘留舊 `rke2.io/external-ip`；其餘 4 台 EXTERNAL-IP 為 `<none>`。本機 kubeconfig 的 server 為 `https://16.147.49.51:6443`，與 AWS 查詢一致。

### 2.2 統一註記文字（建議原文）

> 〔BL-057 註記〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。

### 2.3 已具註記

- `STATUS-MATRIX.md` 第 208 行（EC2 表上方，WORKPKG-FJ，2026-12-16）：「引用節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 之 EXTERNAL-IP annotation 曾殘留舊 IP」。
- `docs/WORKPKG-FJ.md` 第 19、47 行；`docs/WORKPKG-EE.md` 第 102 行；`docs/BACKLOG.md` 第 85 行（來源敘述，非文件標注）。

### 2.4 待標注清單（`docs/` 內非 WORKPKG 文件，24 份／122 行；量測時點 16:00 CST）

以下每一列引用的節點位址，均應標注「**以 `aws ec2 describe-instances` 為準**」：

| 優先 | 檔案 | 行號 | 類型／備註 |
|---|---|---|---|
| 1 現行操作 | `docs/FINAL-URLS.md` | 6、34–37、51、72 | 公網 IP 表、kubectl 節點名、舊 IP 對照 |
| 1 現行操作 | `docs/KUBECONFIG-AND-ACCESS.md` | 29、38、39、135、157、167、179、191、193、203 | 舊 control IP `44.247.27.229`、`describe-instances` 查核步驟 |
| 1 現行操作 | `docs/ONCALL-CHEATSHEET.md` | 44、45 | 節點 IP 輪詢指令（舊 IP） |
| 1 現行操作 | `docs/TROUBLESHOOTING.md` | 4、25、35、62、151 | kubeconfig、hairpin、節點名 |
| 1 現行操作 | `docs/demo-guide.md` | 12–15、28、34–41、46–47 | 4 節點公網 IP 與展示 URL（舊 IP） |
| 1 現行操作 | `docs/faq.md` | 46–49、51 | NodePort URL（舊 IP） |
| 1 現行操作 | `docs/RKE2-FINAL-DECISION.md` | 21、22 | tls-san（舊 IP）、worker 連 control 私有 IP |
| 1 現行操作 | `docs/IAC-STATE.md` | 17–20、31 | EC2 控制節點、EIP 敘述（舊 IP） |
| 1 現行操作 | `docs/DELIVERABLES.md` | 28、29 | 4 節點×4 NodePort 表 |
| 1 現行操作 | `docs/runbooks/etcd-restore.md` | 24、46、71 | 節點名 `ip-172-31-8-178` 與 S3 前綴 |
| 1 現行操作 | `docs/runbooks/staging-env.md` | 39 | 節點名 `ip-172-31-38-199` |
| 1 現行操作 | `docs/phase3/launch-checklist.md` | 51 | etcd 快照路徑含節點名 |
| 1 現行操作 | `docs/phase3/stress-test-plan.md` | 27 | `NODE_URL` 舊 control IP |
| 2 評測／報告 | `docs/EXPOSURE-SCAN.md` | 5、18、41–76 | 多輪掃描；表內為舊 control IP `44.247.27.229` |
| 2 評測／報告 | `docs/ISOLATION-TEST.md` | 5、36 | 當輪公網 IP、4 節點名 |
| 2 評測／報告 | `docs/evaluations/control-plane-metrics-security.md` | 17、24、25、45、91 | control 私有 IP、新舊公網 IP 對照 |
| 2 評測／報告 | `docs/kyverno-lab-notes.md` | 15、87 | control 節點名 |
| 2 評測／報告 | `docs/BACKLOG.md` | 42 | BL-014 敘述內含 worker-1 私有 IP |
| 2 評測／報告 | `docs/結案報告-2026-12-16.md` | 59、98–101、107、142、216 | 4 節點表與舊公網 IP |
| 2 評測／報告 | `docs/結案報告-v2-2026-12-16.md` | 44、133 | VPC CIDR、cert-demo pod 所在節點名 |
| 2 評測／報告 | `docs/結案報告-v3-2026-12-16.md` | 121 | 舊 control IP |
| 2 評測／報告 | `docs/結案報告-v4-2026-12-16.md` | 19 | 舊公網 IP 全數變更記錄 |
| 2 評測／報告 | `docs/結案報告-v5-2026-12-16.md` | 181 | 舊 control IP |
| — 非節點 | `docs/RESOURCE-INVENTORY.md` | 18、28 | 命中 `172.31.*` 為 EFS mount target／VPC CIDR，非節點位址，免標注 |

- 另有 **64 份** `docs/WORKPKG-*.md`（封存型工作包，236 行）含節點位址；這些是各時點快照，不建議逐行改寫。建議下一文件治理包以「檔首一行總註記」或於 `docs/INDEX.md` 統一宣告方式處理。重現清單指令：
  `grep -rlE '16\.147\.49\.51|54\.184\.57\.55|34\.212\.27\.127|44\.243\.159\.68|184\.35\.219\.188|172\.31\.[0-9]+\.[0-9]+|ip-172-31-[0-9]+-[0-9]+' docs --include='*.md' | grep 'WORKPKG-' | wc -l` → **64**（量測時點）。
- 上述 24 份清單**尚未實際寫入**（本包範圍只允許新增本檔）；建議套用方式：現行操作文件（優先 1）於檔首或節點位址段落前加 §2.2 註記；評測／報告快照（優先 2）至少於檔首加一次，或保留原文並於索引加註「歷史快照，位址以 AWS 為準」。

## 證據

1. **BACKLOG 原文**：`docs/BACKLOG.md` 第 92 行 BL-064「cert-demo 縮零殘留（deployment 0/0＋svc＋2 舊 RS），屬平台 ns 非測試殘留授權範圍」；第 85 行 BL-057「引用節點位址時以 `aws ec2 describe-instances` 為準」。
2. **cert-demo 命名空間資源**：`kubectl get deploy,rs,svc,ingressroute,pdb -n cert-demo` → Deployment `cert-demo` 0/0；ReplicaSet `cert-demo-6cf694496f`、`cert-demo-c785745f5` 皆 0/0/0；Service `cert-demo` ClusterIP `10.43.44.27`；IngressRoute `cert-demo`；PDB `cert-demo`。`kubectl get deploy cert-demo -n cert-demo -o yaml` 顯示 spec.replicas=0、revision 2、last-applied 為 `generic-app-0.1.0`、無 HPA／無 PVC；`kubectl get endpoints cert-demo -n cert-demo` → `<none>`。
3. **default 命名空間額外殘留**：`kubectl get svc,ingressroute,pdb,hpa -n default -l app.kubernetes.io/instance=cert-demo` → 4 筆（Service、IngressRoute、PDB、HPA）；HPA yaml 的 `status.conditions` 含 `AbleToScale=False`、`reason: FailedGetScale`、訊息 `deployments.apps "cert-demo" not found`；`kubectl get endpoints cert-demo -n default` → `<none>`。`kubectl get secrets -A | grep cert-demo` → 無 Helm release Secret。
4. **路由與 DNS**：`kubectl get ingressroute cert-demo -n default -o jsonpath='{.spec.routes[0].match}'` 與 `-n cert-demo` 同為 `Host(cert-demo.apps.hwyuan.uk)`；`getent hosts cert-demo.apps.hwyuan.uk` → `54.188.250.23`、`32.184.216.21`；`curl -sS -o /dev/null -m 10 -w '%{http_code}' http://cert-demo.apps.hwyuan.uk/` → **503**。
5. **AWS 權威值**：`aws ec2 describe-instances --region us-west-2`（2026-12-16 15:59 CST）回 5 台 running，名稱／ID／私有 IP／公有 IP 如 §2.1 表；`aws sts get-caller-identity` 顯示帳號 `175827184138`（此處不記憑證內容）。
6. **kubectl 不一致**：`kubectl get nodes -o wide` → 5 台 Ready，`ip-172-31-8-178` 的 EXTERNAL-IP 為 `44.247.27.229`（與 AWS `16.147.49.51` 不符）；`kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}'` → `https://16.147.49.51:6443`；`kubectl get nodes -o json` 顯示 control 的 `status.addresses` 仍含 `44.247.27.229`、annotation `rke2.io/external-ip` 同為舊值。
7. **文件引用掃描**：以節點位址樣式（現行／舊公網 IP、`172.31.*`、`ip-172-31-*`）掃 `docs/**/*.md`，量測時點得到非 WORKPKG 24 份／122 行（清單見 §2.4）、WORKPKG 64 份／236 行；`docs/` 共 237 份 `.md`（16:00 CST）。`STATUS-MATRIX.md` 第 208 行已含 WORKPKG-FJ 的 BL-057 註記。
8. **範圍與限制遵守**：本包僅以 write_file 新增 `docs/WORKPKG-GG.md`；未執行 `rm`、`mv`、`kubectl delete`、`kubectl apply`；未寫入任何金鑰或憑證。重複性唯讀查詢皆一次成功，無同一步驟失敗 3 次情事。

## 未解決事項

1. **BL-064 清理尚未執行**（依指示先寫建議）：需 owner 明確授權平台命名空間清理，並由平台包執行；`docs/BACKLOG.md` 未記載 `default` 命名空間的 4 個額外殘留（Service／IngressRoute／PDB／HPA），建議 owner 拍板時一併納入。
2. **BL-057 其他文件尚未實際加註**：本包範圍僅新增 `docs/WORKPKG-GG.md`，`docs/` 內 24 份現行／報告文件與 64 份封存 WORKPKG 仍待下一文件治理包依 §2.4 清單套用統一註記。
3. **節點清單已變動**：量測時新增 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`172.31.6.23`／`184.35.219.188`），既有 4 節點表（含 `STATUS-MATRIX.md`）未收錄；此節點是否長期保留待確認，且 `ONCALL-CHEATSHEET.md` 等文件的「4 節點」假設需一併更新。
4. **`cert-demo.apps.hwyuan.uk` 對外仍回 503**：清理後預期變 404；需 owner 確認是否仍有展示需求。
5. **`lab/` 與 repo 根目錄文件**（如 `lab/*.md`）同樣含舊節點 IP，不在本包 `docs/` 掃描與可寫範圍；若要求全 repo 一致，需另立文件治理包。
6. **BACKLOG／INDEX 未收錄本檔**：`docs/BACKLOG.md`、`docs/INDEX.md` 不在本包可寫範圍；BL-064、BL-057 的結案狀態與 `WORKPKG-GG.md` 索引待主 agent 或下一文件治理包補記。
