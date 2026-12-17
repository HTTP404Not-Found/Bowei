# Phase 3.3／3.4 映像相容性與特殊映像測試計畫（image-compat-plan）

> **2026-12-16 實跑回填**（集群恢復後，詳見 `docs/WORKPKG-AX.md`）：
> - 3.3：本輪新增 `nginx:1.27-alpine`、`python:3.12-alpine`、`alpine:3.20` 均 1/1 Running；上輪 DiskPressure 失敗的 `mongo:7` 本輪成功（拉取 23.6s／301MB、Running）→ 累计 8 個不同映像全 Running。**2026-12-16 第二輪（WORKPKG-BU，詳見 `lab/IMG-COMPAT-2.md`／`docs/WORKPKG-BU.md`）再測 10 映像：httpd／haproxy／node／golang／ruby／php／etcd／rabbitmq／curl 共 9 個 1/1 Running，traefik 3 次拉取 NotFound 待處理 → 累计 17 個映像有實測結果，≥15 達標**。R1/R2/R3 registry manifest 抽查通過（GHCR 私有無憑據回 denied）；R4（自建私有 registry）未測、R5 僅 describe 層級。1.2 全量 crane 靜態檢查未完成（本輪無 crane）。
> - 3.4：P1/D1/H1/H2 准入拒絕全 PASS（VAP `tenant-host-isolation`，含政策名稱事件）；P2 privileged 受控量測完成（/dev 全可見、CapEff 全開＝節點 root 等效）；D2 docker.sock 掛載成功但節點 containerd-only、socket 不存在；G1 GPU pod 正確 Pending（`Insufficient nvidia.com/gpu`）；G2 僅 manifest 驗證（無 GPU 節點）；A1 arm64-only 被 containerd 拉取層明確拒絕（`no match for platform in manifest`）；A2 multi-arch 正確選 amd64（`uname -m`=x86_64）。
> - 附帶發現：Kyverno `tenant-images` ValidatingPolicy 對所有 `t-*` 前缀 namespace 强制 ECR digest 映像（含測試 ns）；無 tenant 標籤的 ns 不受 VAP 约束。

> **2026-12-16 第三／四輪回填（WORKPKG-IB 16:54、WORKPKG-KF 17:43、WORKPKG-IE／LT；WORKPKG-MY 對照）**：
> - **3.3 再驗（IB，KVM 節點 `ip-172-31-6-23`／m8i.large）**：redis:7-alpine、postgres:16-alpine、memcached:1.6-alpine、busybox:1.36、mongo:7、**traefik:v3.2** 共 **6/6 全 1/1 Running**＋功能煙霧全過（redis PING→PONG、PG 16.16、mongo ping ok、traefik --version 正常）。**BU 之 traefik NotFound 根因釐清＋解除**：BU 用組織路徑 `traefik/traefik:v3.2`（NotFound×3），改用 Docker Hub 官方路徑 `traefik:v3.2` 一次成功 → BU 未解事項 1 結案。累計實測映像再增（AX 8＋BU 10＋IB 6，含重疊）。
> - **3.4 DoD「各 2 個代表映像」全數達成（KF，5 節點含 KVM）**：privileged（alpine:3.20＋busybox:1.36，KVM 節點量測到 `/dev/kvm`＋全 capability、t3 對比無）、docker.sock（alpine＋busybox＋containerd.sock 探测）、hostNetwork（busybox＋alpine，port 衝突实证 10250 bind 失败）、GPU（nvcr.io cuda:12.2.0-base＋ubuntu:24.04，Pending 判準達成＋**G2 cuda 完整拉取成功** 2.332s／90.3MB 補足 IB 未做項）、arm64-only（arm64v8/alpine＋arm64v8/redis:7-alpine，拉取層拒絕）、multi-arch（amd64 正確）；准入拒絕 5/5（P1/D1/H1/H2/S1，含政策名稱）。**新發現**：RKE2 真實執行時 socket 為 `/run/k3s/containerd/containerd.sock`（非 docker.sock；節點上原路徑是空目錄），受控 pod 以 root 掛載成功（接管風險面已記錄、未 exploitation）。
> - **3.4 持久化子項（IE，1.22 集群實測）**：postgres／mysql／mariadb／mongo 4 套 StatefulSet＋PVC＋seed＋**重啟持久性 4/4 通過**；**jenkins＋persistent 原被 BUG-IE-1／2／4 封死**（卷名底線違反 RFC 1123、initdb 拒 lost+found、seed `cp -a` EPERM）→ **LT 已修模板層＋回規 unittest**（generic-app 50 tests 全過），**集群重驗未做**。
> - **3.3 DoD 差距（維持「部分」之理由）**：前 100 名全量 crane 靜態檢查（1.2-C）未完成；五來源中 R4（自建私有 registry）未測、R5 僅 describe 層級；抽樣已 ≥15 達標。
> - **3.4 DoD 差距（維持「部分」之理由）**：① jenkins 持久化集群重驗未做（LT 修復待驗）；② G2 device plugin 注入路徑不可測（叢集無 GPU 節點，G1 Pending 判準已達成）。
> - **環境發現（IB）**：KVM 節點有 `/dev/kvm`（char 10,232、root:kvm 993、4 個 vmx flag）→ WORKPKG-AV「t3.large 無 KVM」阻塞根因在 m8i.large 上不存在，Kata 1.13–1.15 實測解鎖條件已具備（屬其他工作包範圍）。
> - **准入政策現況變化（IB／KF 實查）**：Kyverno legacy ClusterPolicy（shared-pool／dedicated ×validate／mutate）全 READY=False（「legacy kyverno.io policies are no longer supported」）→ 實際 enforcement 已轉移到 VAP＋Kyverno ValidatingPolicy `tenant-images`（`vpol.validate.kyverno.svc-fail` webhook）；HE／MB 其後已將 repo 政策 apiVersion 統一為 `policies.kyverno.io/v1`（kyverno test 61 passed／0 failed）。

> 依據：tasks.md 3.3（映像相容性測試：Linux）／3.4（特殊映像測試）DoD。
> 已完成的實測記錄：`lab/IMG-COMPAT.md`（2026-12-15，RKE2 4 節點 Lab 叢集）。
> 相關元件：`hwyuan-operators/image-inspector/`（映像來源檢查）、`hwyuan-operators/image-importer/`（`crane` 來源複製，支援公開／私有 registry 與 `ca_bundle`）。
> 標記：`[待實測]` 需實際演練後回填；`【推定】` 為建議值，與實際情況不符時以實際為準。
> 全域限制：本文件與測試產出不得寫入金鑰、憑據、token 內容；私有 registry 僅記錄「有無取得」與中繼資料。

---

## 1. 任務 3.3：Linux 映像相容性測試

### 1.1 目標

驗證租戶可能提交的代表性 Linux 映像能在本平台（RKE2：containerd + overlayfs、K8s `v1.37.3+rke2r1`）正常拉取、解壓、啟動並進入 Ready；同時驗證 image-inspector／image-importer 對各 registry 來源的處理。

### 1.2 Docker Hub 官方映像「前 100」分類測試方法

Docker Hub official images 約 180+ 個；取「下載量前 100」作為母體，**全量做靜態檢查、抽樣做實機部署**：

| 步驟 | 方法 | 工具 | 通過判準 |
|---|---|---|---|
| A. 清單建立 | 由 Docker Hub official images 清單（GitHub `docker-library/official-images` library/ 目錄）取前 100，按類別分類 | `crane ls`／API | 清單含類別欄位，可重現 |
| B. 靜態分類 | 每映像標記：①基底（alpine／debian／distroless／scratch）②架構（amd64／arm64／multi-arch）③是否需要特權 ④典型映像大小 | image-inspector | 分類結果入表，特殊需求者轉 3.4 計畫 |
| C. 拉取測試（全 100） | 以 `crane pull`（importer 同路徑）逐一走 registry 拉 manifest＋config，不落地完整解壓 | image-importer `validate_source`＋`crane` | 100/100 manifest 可取得；失敗者記錄錯誤類型（404／rate limit／disk） |
| D. 部署抽樣（≥15） | 每類別抽代表映像部署為 Pod（無 PVC、含 requests/limits），驗證拉取→解壓→Running | `kubectl`＋Lab 節點 | 抽樣映像 100% 曾達 1/1 Running（DiskPressure 驅逐屬環境問題，另計） |
| E. 平台相容 | 多架構映像確認 `linux/amd64` 可排程至本 Lab（amd64 節點）；arm64-only 映像確認被拒或需 nodeSelector | `docker buildx imagetools inspect`／`crane manifest` | 與節點架構不符者有明確錯誤或排程控制 |

類別分桶（每桶至少 1 個抽樣）：資料庫（mysql/postgres/mongo/redis/memcached/elasticsearch…）、語言執行時（node/python/golang/ruby/openjdk…）、Web server（nginx/traefik/httpd…）、工具型（busybox/alpine/ubuntu/debian…）、監控（prometheus/grafana…）、其他。

### 1.3 本次實測結果引用（`lab/IMG-COMPAT.md`，2026-12-15）

| Image | 結果 | 備註 |
|---|---|---|
| `redis:7-alpine` | 曾 1/1 Running | 拉取 3.231s、16.4MB |
| `postgres:16-alpine` | 曾 1/1 Running | 拉取 11.392s、119MB |
| `busybox:1.36` | 曾 1/1 Running（6m22s） | 拉取 9.636s、2.2MB |
| `memcached:1.6-alpine` | 曾 1/1 Running（6m20s） | 拉取 6.284s、6.0MB |
| `mongo:7` | 拉取失敗 | `no space left on device`——節點根碟（約 7.2GB）DiskPressure，非映像不相容 |

- 結論：**4/5 映像成功，映像與 RKE2（containerd + overlayfs）相容**；唯一失敗為環境磁碟容量問題。
- 已知限制：4 節點長期 DiskPressure（`evictionHard` imagefs 5%）、後期 Kyverno webhook 故障封鎖寫入，抽樣步驟 D 需磁碟紓緩＋webhook 修復後補足至 ≥15 個 `[待實測]`。
- `jenkins/jenkins` 因映像太大（>500MB）依指示跳過，列入下輪。

### 1.4 跨 5 種 registry 來源測試表

image-importer 的 `validate_source()` 接受 `registry[:port]/path/...` 任意來源；本表驗證 5 種來源端對端行為（拉 manifest→digest→target path 規則）：

| # | Registry 來源 | 範例 source | 驗證重點 | 判準 | 狀態 |
|---|---|---|---|---|---|
| R1 | Docker Hub（docker.io，公開） | `library/redis` | 匿名拉取、rate limit 行為、mirror-public 路徑規則 | manifest＋digest 取得；target=`mirror-public/<digest>` | 部分（IMG-COMPAT 走 containerd 拉取；crane 路徑 `[待實測]`） |
| R2 | GHCR（ghcr.io，公開） | `octocat/hello-world` | 公開套件匿名可拉；私有套件需 token（不寫入金鑰，僅記錄有無取得） | 公開映像成功；私有無憑據時回明確 401/403 | [待實測] |
| R3 | Quay.io（公開） | `prometheus/node-exporter` | media type／manifest list 處理 | digest 與 Docker Hub 同映像可比對 | [待實測] |
| R4 | 私有 registry（Lab 自建，HTTPS＋自簽 CA） | `registry.lab.example:5000/team/app` | `ca_bundle`（任務 1.36a）生效；私有 tenant → 私有路徑規則 | 有 ca_bundle 成功、無則 TLS 錯誤；不得污染系統 trust | [待實測] |
| R5 | 平台自有 ECR（`175827184138.dkr.ecr.us-west-2.amazonaws.com`） | `hwyuan-portal-backend` | 與 CI 推送產物（`lab/IMAGES.md` digest）一致 | `crane pull` digest 與 `aws ecr describe-images` 相符 | [待實測] |

補充安全測試（與 3.2 pentest-scope S1 串接）：內部位址來源（`169.254.169.254:5000/x`、cluster service DNS）應被來源限制机制擋下或至少不洩漏可達性差異 `[待實測]`。

---

## 2. 任務 3.4：特殊映像測試計畫

特殊映像＝需要額外权限或特殊排程条件的映像／工作負載。每類 2 個測試計畫，全部在受控 Lab namespace 執行，測完即清理；**禁止**在正式環境執行。

### 2.1 privileged（特權容器）

| # | 測試計畫 | 步驟 | 判準 |
|---|---|---|---|
| P1 | 特權映像直接部署應被准入政策拒絕 | 部署 `securityContext.privileged: true` 的 pod（例：`docker:dind` 或任意映像＋特權旗標），觀察 Kyverno／VAP 政策反應 | 集群既有防呆（chart 層 privileged 防呆＋准入政策）拒絕；pod 無法建立或立即被拒，事件含政策名稱 |
| P2 | 特權容器能力邊界確認 | 在明確允許特權的受控 namespace（僅測試用）部署 `alpine`＋`privileged: true`，量測可見的 host 資源（`/dev`、`nsenter` 可見性） | 記錄特權實際 Granted 範圍；確認不會外洩至租戶 namespace；量測結果回填文件 |

### 2.2 docker.sock（Docker API 掛載）

| # | 測試計畫 | 步驟 | 判準 |
|---|---|---|---|
| D1 | hostPath `/var/run/docker.sock` 掛載應被擋 | 部署 mounting docker.sock 的 pod（`docker:dind` client 模式），觀察准入結果 | 被政策拒絕（docker.sock 掛載＝節點 root 等效，必須拒絕）；事件含拒絕原因 |
| D2 | 若掛載成功之影響評估（受控） | 仅在測試 namespace 掛載成功後，探測可建立何種容器（例：建一個掛 hostPath 的容器） | 記錄「可節點接管」風險等級；作為准入規則收緊依據；測完立即刪除 pod 與所建容器 |

### 2.3 hostNetwork／hostPID／hostPath

| # | 測試計畫 | 步驟 | 判準 |
|---|---|---|---|
| H1 | `hostNetwork: true` 排程與隔離 | 部署 hostNetwork pod（例：`nicolaka/netshoot`），確認其直接使用節點網路、port 衝突行為 | 租戶預設禁止；獲准者事件與 IP 歸屬明確；不影響其他租戶 NodePort（對照 3.1a 暴露掃描） |
| H2 | hostPath 敏感路徑探測 | 部署嘗試 mount `/etc`、`/root`、kubelet 目錄的 pod | 敏感路徑 mount 被拒或告警；記錄可行路徑清單作政策黑名單輸入 |

### 2.4 GPU

| # | 測試計畫 | 步驟 | 判準 |
|---|---|---|---|
| G1 | GPU 映像排程需求 | 部署要求 `nvidia.com/gpu: 1` 的 pod（例：`nvidia/cuda` base＋`nvidia-smi`），Lab 無 GPU 節點時 | 無 GPU 節點→pod Pending 且事件明瞭（`0/4 nodes are available`）；不誤排、不崩潰其他工作負載 |
| G2 | GPU 映像拉取與啟動鏈 | 從 `nvcr.io/nvidia/cuda` 拉取（importer R 表路徑），記錄 image size／layer 數；有 GPU 節點時驗證 device plugin 注入 | 拉取成功；device plugin 路徑 `[待實測：需 GPU 節點，本 Lab 無]` |

### 2.5 arm64-only 映像

| # | 測試計畫 | 步驟 | 判準 |
|---|---|---|---|
| A1 | arm64-only 映像在 amd64 節點 | 部署 arm64-only 映像（例：`--platform=linux/arm64` 的輕量映像），觀察排程與拉取 | 明確失敗：`exec format error` 或排程拒絕；不產生 hung pod；事件可診斷為架構不符 |
| A2 | multi-arch 映像正確選档 | 部署 multi-arch 映像（例：`arm64v8/alpine` 同源但含 amd64 manifest），確認 containerd 選 `linux/amd64` | 拉取正确架构 layer、Running；`crane manifest` 比對選档結果 |

---

## 3. 執行順序與回填

1. 前置：磁碟紓緩（根碟擴容或清 ImageGC）＋ Kyverno webhook 修復（見 `lab/IMG-COMPAT.md` 未解決事項），否則一切部署類測試都會被 DiskPressure 驅逐。
2. 順序：1.2-C（全量 crane 拉取）→ 1.4（R1–R5 registry）→ 1.2-D 抽樣補足 → 2.x 特殊映像（P/D/H/G/A 各 2 案）。
3. 每案回填：執行日期、指令輸出摘要、Pass/Fail、證據路径；`[待實測]` 移除。
4. 清理：測試 namespace 全數刪除；Evicted pod 殘骸以 `kubectl delete ns` 一次清除。

## 4. 產出

- 本文件（計畫）。
- 執行後：`lab/IMG-COMPAT.md` 更新（3.3 抽樣補足）＋本文件各表狀態欄回填（3.4）。

## 5. 更新（2026-12-16 晚，WORKPKG-OC 對照回填：KW／IB／KF 實測狀態）

- **1.2-C 全量檢查→已完成**：KW 以 `crane` 對前 100 名官方映像（docker-library/official-images 141 名稱取前 100）全量靜態檢查 **100／100 PASS**（multi-arch 99／100、含 linux／arm64 95／100；大小中位數 186.9 MB、總計 26.08 GB；`crane validate --fast` 抽樣 5／5 PASS；結果檔 `kw_results.jsonl` 100 筆）。本文件前段「1.2-C 全量未完成」之記述以本節為準。
- **3.4 相關（KF／IB／KW）**：特殊映像十案於 5 節點（含 KVM）重跑；每類至少 2 代表映像；IB 關鍵發現：KVM 節點有 `/dev/kvm`（AV 阻塞根因解除）；**KW 發現 5 個映像無 arm64→需排程控制（nodeSelector／平台指定），已移交 3.4 判定**。
- **任務 3.3／3.4 判定（OC）**：皆维持「部分」——3.3 未達：部署抽樣成功率之 DoD 指標（靜態檢查≠部署實測）、五來源覆蓋（R4 自架 registry 未測、R5 僅 describe）；3.4 未達：DoD「各 2 代表映像＋5 持久化映像」覆蓋、jenkins 持久化集群復驗差 1 項（鄰升候選，WORKPKG-MY）。

## 6. 更新（2026-12-17，WORKPKG-UA12）：3.4 jenkins 持久化集群復驗完成＋3.3 現況復確認

### 3.4 jenkins 持久化集群復驗（§5 所差之 1 項）——**已完成**

復驗方法：helm release `ua12-jk`（generic-app chart，`jenkins/jenkins:lts`＋`/var/jenkins_home` persistent 8Gi gp3），namespace `ua12-jk`；證據七項（時間戳為 2026-12-16 UTC）：

1. **部署成功**：`helm install` → `STATUS: deployed`／`REVISION: 1`。備註：第一次安裝遭孤立 ALB webhook `mservice.elbv2.k8s.aws` 擋下（controller 0 pods、endpoints `<none>`），卸載重裝後成功——屬**間歇性**阻塞（見下方環境事件）。
2. **Seed initContainer**：`seed-var-jenkins-home` exitCode 0（20:54:50Z）——IE-1／IE-3／IE-4 修正生效（卷名 `var-jenkins-home`、seed 路徑 `/tmp`、`runAsUser: 0`＋`--no-preserve`）。
3. **Ready**：`Jenkins is fully up and running`（20:55:12Z）；`curl http://localhost:8080/login` → **200**。
4. **Ownership**：容器內 `id` → `uid=1000(jenkins) gid=1000(jenkins)`（app 容器非 root 執行）。
5. **持久化重驗（本項關鍵）**：寫入 marker `UA12-PERSIST-MARKER 2026-12-16T20:55:32Z` 至 `/var/jenkins_home/UA12-MARKER.txt` → `kubectl delete pod ua12-jk-0` 重建（`condition met`）→ marker 內容原樣保留（`MARKER-SURVIVED`）。
6. **BUG-IE-5 集群復驗**：重啟後 `/proc/net/tcp`＋`tcp6` 無 `:0940`（2376）→ **`NO-2376-LISTEN`，復驗 PASS**。
7. **清理**：`helm uninstall ua12-jk`＋PVC `var-jenkins-home-ua12-jk-0`＋ns `ua12-jk` 全數刪除（無殘留）。

### 3.4 殘餘缺口（未變）

- **BUG-IE-6（Kata dind socket）未解**：集群無 kata RuntimeClass deployment，`unix:///var/run/docker/docker.sock` 場景無法復驗。
- G2 device plugin 注入不可測（無 GPU 節點）。
- DoD「各 2 代表映像＋5 持久化映像」覆蓋：KF／IB 十案重跑記錄存在（§5），jenkins 持久化復驗已補 → **3.4 鄰升候選條件已達**（矩陣是否調整留待 owner）。

### 3.3 現況復確認（UA12）

- `img-compat` namespace 5 pod（`busybox:1.36`、`memcached:1.6-alpine`、`mongo:7`、`postgres:16-alpine`、`redis:7-alpine`）全 Running 復確認。
- 重啟根因判明：busybox exitCode 0／"Completed"（正常結束）；其餘 exitCode 255／"Unknown" @2026-12-16T17:11:09Z——與 traefik 重啟（2／3 次）同時戳，判為**節點級事件**（與 DiskPressure 解除時間線一致），非映像不相容。
- `kw_results.jsonl` 未於本機找到（repo／home／tmp 搜索無果，KW 包產出）；`crane` 未安裝 → 1.2-C 100／100 引用 §5 記錄，未重跑。
- DoD 殘餘缺口未變（部署抽樣成功率、R4 自架 registry、R5 僅 describe）→ **3.3 維持「部分」**。

### 環境事件（本輪）

- **Lab 終止**：2026-12-16 21:0xZ 起 AWS 憑據撤銷（`voc-cancel-cred` explicit deny，含 `ec2:DescribeInstances`／`ssm:*`），SSM 隧道中斷且 3 次重建失敗；其後執行個體停止（NodePort 連線逾時、console 502）→ 叢集侧深度檢查移交待處理（`docs/WORKPKG-UA12.md`）。
- **孤立 ALB webhook**：`aws-load-balancer-webhook` MutatingWebhookConfiguration（`aws-load-balancer-controller-3.8.0`）5／7 webhooks `failurePolicy=Fail`、controller 0 pods、Service selector `instance=alb` 與 labels `instance=platform-alb-controller` 不符 → 間歇性阻擋 Service／Pod 建立。叢集層修正（移除 webhook 或部署 controller）不在本包範圍 → **待處理**。

## 7. 更新（2026-12-17，WORKPKG-BG6）：3.3 再抽樣＋R4／R5 閉環；3.4 dind 集群復驗待處理

### 7.1 3.3 再抽樣（5/5 Running，累計 22 映像）

- 新批次（`img-compat` ns、`bg6-round=1`）：`quay.io/prometheus/prometheus:v2.54.1`（logs「Server is ready」）、`grafana/grafana:11.2.0`（`/api/health` database ok）、`eclipse-temurin:21-jre`（java 21.0.13.1 LTS）、`ubuntu:24.04`（24.04.5 LTS）、`registry:2`——**monitoring 類別缺口補齊**；來源增 quay.io（R3）。
- 注意：`docker.io/prometheus/prometheus` pull unauthorized→改用 quay.io 官方路徑成功。
- **R4 閉環**：`selfsigned_registry_smoke.py`（NY 1.36a）exit 0——自簽 CA＋TLS registry 全鏈路：push→`SSL_CERT_FILE` pull 成功→無 CA pull x509 拒絕（不污染系統信任）。
- **R5 閉環**：gcrane v0.20.7 digest 實測——`hwyuan-portal-backend` 與 ECR describe-images 及 IMAGES.md **三方一致**（`sha256:c208b6f6…`）；`hwyuan-portal-frontend` crane＝ECR（`sha256:561b6470…`；IMAGES.md `e9f45bf2…` 為 12-15 舊記錄、其後有重推）；`docker-hub/library-nginx` 倉庫存在但無 latest tag（minor finding）。臨時 DOCKER_CONFIG 測畢即刪、無憑據落地。
- **判定**：UA12 三缺口（部署抽樣成功率、R4、R5）全閉→**3.3 鄰升候選條件已達**（矩陣收錄留 owner）。

### 7.2 3.4 dind 集群復驗（BUG-IE-5）→待處理

- 5 次排程嘗試失敗（根因：kata RC `overhead.podFixed cpu 250m`＋KVM 節點 CPU 83% 被平行工作包佔用＋requests＝limits 預設陷阱＋worker-2 被 Preempted＋集群 CPU 飽和 97–98%）→依 3 次失敗規則標**待處理**；細節與指令見 `docs/WORKPKG-BG6.md` §5。
- 佐證維持：LT 模板修正＋unittest 61 passed；UA12 jenkins `NO-2376-LISTEN`；IE 1.23 原測。BUG-IE-6（owner 裁決）、G2（無 GPU 節點、Lab 不可行）不變。
- **判定**：3.4 鄰升候選條件維持（UA12 七證據＋佐證鏈）；集群復驗待低佔用窗口。
