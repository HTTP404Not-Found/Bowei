# WORKPKG-IE：1.21／1.21b／1.22／1.23 generic-app chart 集群實測再驗

- 日期：2026-12-16（Asia/Taipei）
- 集群：us-west-2，RKE2 `v1.37.3+rke2r1`，**5 節點全 Ready**（`ip-172-31-8-178` control-plane/etcd、`ip-172-31-0-41`、`ip-172-31-30-184`、`ip-172-31-38-199`、`ip-172-31-6-23`＝新 m8i.large＋NestedVirtualization）
- Chart：`hwyuan-charts/charts/generic-app` version `0.1.0`／appVersion `1.0.0`（12 templates、8 unittest 檔）
- 工具：helm `v4.3.3+gcd79a89`、helm-unittest `1.3.0`、kubectl（KUBECONFIG=`lab/kubeconfig.yaml`）
- 測試 ns（自建、測完已清理）：`chart-ie`（**無** tenant 標籤＝對照組）、`chart-ie-dind`（`platform.hwyuan.uk/tenant=ie`＋`tier=shared`＋PSA privileged＝租戶組）
- 原則：只動自建資源；未刪除／搬移任何 repo 檔案；chart 原始碼本包**未修改**（所有 bug 以 values 層 workaround 驗證並如實記錄）；同一步驟失敗未超過 3 次。

---

## 一、結論

| 任务 | 判定 | 說明 |
|---|---|---|
| **1.21** Deployment/Service/IngressRoute/PDB/安全渲染 | **通過（集群實測）** | ie-basic 2/2 Running 跨 2 節點；`enableServiceLinks=false`、`automountServiceAccountToken=false`、ephemeral-storage 1Gi/4Gi 注入、自訂 readiness、Service endpoints、ClusterIP DNS、IngressRoute CR 被接受、PDB maxUnavailable=1 全部實測確認。OCI `helm pull` 讀回仍被 `voc-cancel-cred` deny 擋（沿袭既往，非本包新问题）。 |
| **1.21b** HPA autoscaling | **通過（chart 侧）** | metrics-server 健康下 HPA 由 1 擴到 3（target cpu 60%，實測每 pod ~500m、平均 500%）。Argo CD ignoreDifferences/selfHeal 屬 platform 侧，非 chart 範圍（維持前判）。 |
| **1.22** StatefulSet/PVC/seed/Job/CronJob/interactive | **有條件通過** | 4 套 DB（pg/mysql/mariadb/mongo）StatefulSet＋PVC＋seed＋**重啟持久性 4/4 通過**；CronJob 多個 Job Complete；interactive stdin/tty＋`exec -i` 通過。但發現 3 個 chart bug（BUG-IE-1/2/3/4，見下），其中 `examples/job.yaml` 原样在集群**會失敗**、jenkins＋persistent 被 bug 封死；job 模式以 workaround 通過並讀回資料。 |
| **1.23** dind（Kata） | **部分通過（DoD 偏差）** | dind sidecar 渲染正確；runc 對照組 app 端 `docker ps/build/run` 全通；Kata Pod 於租戶 ns 被 VAP 例外准入、dind 容器內 `docker ps/build/run` 全通；負面对照（privileged 無 kata）被 VAP 403 拒绝。**但**：(a) chart 未設 `DOCKER_TLS_CERTDIR=""`，dockerd 额外监听 `tcp://0.0.0.0:2376`（TLS）→ 違反 DoD「ss -lnt 看不到 2375/2376」（2375 確實未听，2376 在听）＝BUG-IE-5；(b) Kata 下 **app 容器**無法透過共用 emptyDir unix socket 連 dockerd（virtiofs 限制）＝BUG-IE-6，DoD「Kata 內 docker ps/build 可用」仅在 dind 容器層級成立。 |

### Bug 清單（本包新發現，均未修，需 owner 裁決）

| ID | 嚴重度 | 現象 | 根因 | Workaround（已實測） | 建議修法 |
|---|---|---|---|---|---|
| **BUG-IE-1** | 高 | `helm install` jenkins（VCT path `/var/jenkins_home`）被 API 拒：StatefulSet invalid（volume 名含底線違反 RFC 1123） | `generic-app.volName` helper 只做 `replace "/" "-"`，未滤 `_`（`var-jenkins_home` 非法） | values 加 `volumes[].name: var-jenkins-home`（schema 已支援 `name` 覆寫） | helper 對 path  additionally `replace "_" "-"` |
| **BUG-IE-2** | 中 | postgres StatefulSet CrashLoopBackOff：`initdb: directory "/var/lib/postgresql/data" exists but is not empty ... contains a lost+found directory` | EBS gp3 mkfs.ext4 在 PVC 根建 `lost+found`；seed initContainer 只拷貝映像的空目錄，initdb 拒绝非空資料目錄 | env 加 `PGDATA=/var/lib/postgresql/data/pgdata`（子目錄）→ 一次通過 | chart 文件告示 postgres 需 PGDATA 子目錄；或 seed/empty-dir 預處理 |
| **BUG-IE-3** | 高 | **chart 自帶 `examples/job.yaml`（busybox＋persistent `/backup`）集群直接失敗**：seed initContainer `cp -a /backup/. /seed-target/` 於 busybox 無 `/backup` → Init:Error，Job 反复重建（實測 4 個失败 Pod） | `seedInitContainers` 對所有模式的 persistent 卷无条件注入，未檢查映像是否有該路徑 | job values 改用映像存在的目錄（`path: /tmp`）→ Job Complete＋PVC 資料讀回成功 | seed 僅對 service/interactive 注入，或加 `[ -d <path> ]` 存在性判断 |
| **BUG-IE-4** | 中 | jenkins（非根映像）seed 失败：`cp: preserving times for '/seed-target/.': Operation not permitted`（Init:Error） | seed initContainer 以映像預設用户（jenkins, uid 1000）跑 `cp -a`（含 preserve ownership），對 root 持有的挂载點目錄 EPERM；values 無 initContainer user 覆寫 | **無 values 層 workaround**；jenkins 首启改以無 persistent（Deployment）驗證通過（"Jenkins is fully up and running"） | seed 改 `cp -a --no-preserve=ownership` 或 initContainer 以 root 跑 |
| **BUG-IE-5** | 高（DoD 違反） | dind sidecar 未設 `DOCKER_TLS_CERTDIR=""` → docker:dind entrypoint 自动加上 `--host=tcp://0.0.0.0:2376 --tlsverify --tlscacert /certs/...` → **pod netns 实測 `:::2376 LISTEN`**（`netstat -lnt`＋`/proc/net/tcp` 0x0940） | chart dind helper 只給 `args: --host=unix:///var/run/docker/docker.sock`，未关 TLS 預設（docker 27 cmdline 实測：預設 unix＋tcp2376 與 chart arg 同时存在） | 無（dind 块只有 image/tag/resources，無法注入 env） | dind container 加 `env: [{name: DOCKER_TLS_CERTDIR, value: ""}]` |
| **BUG-IE-6** | 中（Kata 限制） | Kata Pod 內 **app 容器** `docker ps/build` 失敗：`Cannot connect to the Docker daemon at unix:///var/run/docker/docker.sock`；socket 檔在 app 挂载點可見（`srw-rw---- root:docker`）但 connect 不通；同 Pod 的 dind 容器 themselves 完全正常 | Kata（virtiofs/FUSE）下跨容器共用 emptyDir 的 AF_UNIX socket 不可靠；runc 下同一設計完全正常（對照实測） | 在 **dind 容器內**執行 docker（`docker ps`/`build`/`run` 全通，`ie-kata-dind-ok`） | 文件告示「Kata 下 docker 指令需於 dind 容器內執行」；或評估改 TCP+TLS 由 app 端連（但與 DoD 禁 TCP 矛盾，需 owner 裁決） |

### 觀察項（非 bug）

- **STS rollout 停滯**：`helm upgrade ie-pg`（加 PGDATA env）後 template 已更新（currentRevision≠updateRevision），但 pod 因 CrashLoop 未 Ready，RollingUpdate 不自動替換 → 需手動 `kubectl delete pod` 才重建。操作須知，建議写入 chart 文件。
- socket 路徑偏差：chart 用 `/var/run/docker/docker.sock`（共用 emptyDir 挂 `/var/run/docker`），DoD 文字寫 `/var/run/docker.sock`；功能等價，記錄為文档偏差。
- `attach -i`（無真終端）報 `Unable to use a TTY`——與 WORKPKG-BK 結論一致：interactive 驗證用 `exec -i`。

---

## 二、證據

### 2.1 静态驗證（chart 本體）

- `helm unittest charts/generic-app`：13 suites／50 tests／5 snapshots **全 passed**（400.96ms）。
- `helm lint --strict` ＋ 5 個 examples 逐一 lint：**0 fail**（僅 `[INFO] icon is recommended`）。
- ECR `us-west-2/hwyuan-charts/generic-app`：tag `0.1.0` 存在（`imagePushedAt=1797375296.186`）→ OCI push 侧有集群外佐證；`helm pull` 讀回仍受 `voc-cancel-cred` explicit deny（`ecr:BatchGetImage`）限制未驗。

### 2.2 集群實測矩陣（真 `helm install`，共 14 個 release）

映像（集群可拉取，覆寫 examples 的佔位 ECR 位址）：`nginx:1.27-alpine`、`busybox:1.36`、`mysql:8.0`、`mariadb:11`、`mongo:7`、`jenkins/jenkins:lts`、`docker:27-dind`（app 端配 `docker:27-cli`）；`storageClass` 全部覆寫為 `gp3`（chart 預設 `ebs-gp3` 集群不存在）。

| Release | ns／模式 | 结果 | 关键實測證據 |
|---|---|---|---|
| ie-basic | chart-ie／service | ✅ | 2/2 Running 跨 2 節點；`enableServiceLinks=false`、`automount=false`、`ephemeral-storage` requests 1Gi/limits 4Gi；readiness `wget -q --spider http://127.0.0.1/`；endpoints 2 位址；pod 內 `wget -qO- http://ie-basic/` 回 `<!DOCTYPE html>`；IngressRoute `Host(\`ie-basic.apps.hwyuan.uk\`) → ie-basic:http` 被接受；PDB maxUnavailable=1（ALLOWED DISRUPTIONS 1） |
| ie-hpa | chart-ie／service+HPA | ✅ | HPA min=1 max=3 target=60% → `currentReplicas=3`、`currentMetrics` 平均 **500%**；`kubectl top` 每 pod 495–501m；deploy replicas=3 ready=3；events 僅初期 `FailedComputeMetricsReplicas`（pod unready 瞬態）後正常擴容 |
| ie-pg | chart-ie／STS | ✅（BUG-IE-2 workaround 後） | 原始 values CrashLoop（`initdb ... lost+found`，日誌留存）；加 `PGDATA=/var/lib/postgresql/data/pgdata` upgrade＋手動刪 pod → Running；寫入 `ie_t(42)` → 刪 pod 重建 → `SELECT * FROM ie_t` → **42** ✅ |
| ie-mysql | chart-ie／STS | ✅ | Running；`CREATE DATABASE ietest; INSERT t VALUES(7)` → 刪 pod 重建 → **7** ✅ |
| ie-mariadb | chart-ie／STS | ✅ | 同上 → **7** ✅ |
| ie-mongo | chart-ie／STS | ✅ | `insertOne({v:99})` → count=1 → 刪 pod 重建 → **mongo count=1** ✅（重啟期間 Pending ~2.5m＝EBS 重新挂载，属正常） |
| ie-jenkins | chart-ie／STS | ❌ 被封死 | 第一次： admission 拒（BUG-IE-1，`var-jenkins_home` 非法卷名）；加 `name: var-jenkins-home` 後：seed initContainer `cp: preserving times for '/seed-target/.': Operation not permitted`（BUG-IE-4，非根映像）→ 无 values workaround |
| ie-jenkins2 | chart-ie／service（無 persistent） | ✅ | `Jenkins is fully up and running`（日誌实測）→ 首启成功僅以無持久化路徑驗證 |
| ie-job | chart-ie／job | ❌（BUG-IE-3 实证） | examples 情境（busybox＋persistent `/backup`）：initContainer `seed-backup` `cp -a /backup/. /seed-target/` → Init:Error，Job 重建 4 個失败 Pod 後 uninstall（證據留存於本輪終端記錄） |
| ie-job2 | chart-ie／job | ✅（workaround） | `path: /tmp`（busybox 存在）→ Job **Complete 1/1**；PVC `ie-job2-tmp` Bound；reader pod 挂载同一 PVC `cat /mnt/ie.txt` → **`ie-job2-data-42`** ✅ |
| ie-cron | chart-ie／cronjob | ✅ | `schedule: "* * * * *"`（required 驗證文字存在）；实測 3 個排程 Job 全 **Complete**（4–5s） |
| ie-interactive | chart-ie／interactive | ✅ | pod `stdin=true tty=true`；replicas 強制 1；`printf 'hello-from-exec-ie\n' \| kubectl exec -i ... -- cat` → 原样回顯 ✅；`attach -i` → `Unable to use a TTY`（無真終端，预期） |
| ie-dind-runc | chart-ie（無 tenant 標籤）／service+dind | ✅ | dind sidecar `docker:27-dind` privileged=true、**ports=None**、args `--host=unix:///var/run/docker/docker.sock`、emptyDir `dind-socket→/var/run/docker`＋`dind-lib→/var/lib/docker`；app 端 `DOCKER_HOST` 注入；dockerd ready；**app 容器 `docker ps` ✅、`docker build`＋`docker run` → `ie-build-ok` ✅**；privilege 無 kata 仍被准入（VAP 只作用 tenant 標籤 ns，符合 namespaceSelector 設計） |
| ie-dind | chart-ie-dind（tenant=ie, tier=shared）／service+dind | ⚠️ 部分 | pod 被 VAP 例外准入（shared＋privileged＋`runtimeClassName=kata`）；排程於 `ip-172-31-6-23`；dockerd **27.5.1 ready**；**dind 容器內** `docker ps` ✅、`build`＋`run` → **`ie-kata-dind-ok`** ✅（sha256:84d900e2…）；**app 容器 connect 失敗**（BUG-IE-6）；**pod netns `:::2376 LISTEN`**（BUG-IE-5，DoD 違反） |

### 2.3 VAP（准入）实证

- **负面对照**（chart-ie-dind，tenant ns）：apply privileged 無 runtimeClassName 的 pod → **403 denied**：`ValidatingAdmissionPolicy "tenant-host-isolation" ... denied the request: privileged is only allowed in kata runtime or on your own tenant's dedicated nodes` ✅
- **例外路径**：同 ns `runtimeClassName=kata`＋privileged → 准入並排程 ✅
- **非租戶 ns 對照**：chart-ie（無 tenant 標籤）privileged 無 kata → 准入 ✅（`namespaceSelector` 只比對 tenant 標籤，設計如此）
- `tenant-runtimeclass-and-nodes`（禁 nodeName／dedicated 禁 RC）未单独构造负例（非本包范围，前輪已有单元級佐證）。

### 2.4 dind 关键日誌摘录

```
# docker:27-dind entrypoint 實際 cmdline（runc 與 kata 相同）：
docker-init -- dockerd --host=unix:///var/run/docker.sock --host=tcp://0.0.0.0:2376 \
  --tlsverify --tlscacert /certs/server/ca.pem --tlscert /certs/server/cert.pem \
  --tlskey /certs/server/key.pem --host=unix:///var/run/docker/docker.sock
# ↑ 前三個 --host/tls 為映像預設（DOCKER_TLS_CERTDIR=/certs 实測存在），最後一個才是 chart args

# app 容器 netns（runc 與 kata 相同）：
tcp 0 0 :::2376 :::* LISTEN        # /proc/net/tcp 0x0940 → DoD「看不到 2375/2376」违反（2376）
# 2375（0x0937）无监听 ✅

# kata app 容器：
DOCKER_HOST=unix:///var/run/docker/docker.sock
Cannot connect to the Docker daemon at unix:///var/run/docker/docker.sock.  # socket 檔可见但 connect 不通（virtiofs）
# kata dind 容器（同 pod）：docker ps ✅ / build+run → ie-kata-dind-ok ✅
```

### 2.5 清理記錄（測完清理，符合範圍授權）

- `helm uninstall`：chart-ie 11 個（ie-basic、ie-hpa、ie-pg、ie-mysql、ie-mariadb、ie-mongo、ie-job2、ie-cron、ie-interactive、ie-jenkins2、ie-dind-runc）＋ chart-ie-dind 1 個（ie-dind）；更早已 uninstall ie-job、ie-jenkins（失败證據 release）。合計 14 個。
- `kubectl delete ns chart-ie chart-ie-dind` → 实測均 `NotFound` ✅；`kubectl get pvc -A | grep ie-` → 無残留 ✅；負面对照 pod 从未准入、無殘留。
- 未触碰任何既有 ns／资源（kyverno、argocd、metrics-server、ebs-csi、t-iso-*、t-img-*、kata-test 等）。

---

## 三、未解決事項

1. **BUG-IE-1～6 未修**：本包遵守「不修改 chart 原始碼之外的東西」最小介入，全部以 values workaround 验证並记录；修法建議見上表，需 owner（chart maintainer）裁決後修模板＋補回規 unittest（BUG-IE-1/3/4/5 均可模板級修复；BUG-IE-6 属 Kata/virtiofs 限制，需文件化或架构裁決）。
2. **`examples/job.yaml` 與 `examples/dind.yaml` 在集群的原样可用性**：job.yaml 実測失敗（BUG-IE-3）；dind.yaml 的 app 端 DOCKER_HOST 設計在 Kata 下不通（BUG-IE-6）且會触发 2376 监听（BUG-IE-5）→ 两个 example 在修复前不应被当作「可直接 helm install」的範本，建议加註解或修复后再宣称。
3. **OCI `helm pull` 讀回**：仍被 IAM `voc-cancel-cred` explicit deny（`ecr:BatchGetImage`）挡；ECR 侧 tag 0.1.0 存在已佐證 push，讀回驗收維持 BLOCKED（沿袭 WORKPKG-AW）。
4. **Argo CD ignoreDifferences／selfHeal 不干預 HPA**：platform 侧（hwyuan-gitops），非 generic-app chart 範圍，維持「超範圍」判定。
5. **IngressRoute 實際請求未打**：仅验证 CR 被 traefik CRD 接受與渲染（host/svc/port 正確）；集群無对外 Gateway/entrypoint 路由，端到端 HTTP 未測（與 1.24 前輪結論一致）。
6. **1.21a `stopSignal`**：本輪未重驗；前輪判定「僅記錄未渲染」維持。
7. **STATUS-MATRIX／hwyuan-charts STATUS 回填**：本包未直接改共享跟踪檔（避免与并行 agent 冲突）；建议回填文字見附录，由 owner 或后续包套用。
8. `hy-test` ns 仍卡 Terminating（本輪之前既存在，未触碰）。

---

## 附录 A：建议回填（供 owner 套用）

**STATUS-MATRIX.md（1.21–1.23 列）**：
- 1.21：部分 → **通過（集群實測，WORKPKG-IE）**；残留：OCI pull 讀回（voc-cancel-cred）
- 1.21b：部分 → **通過（chart 侧；Argo 侧超範圍）**
- 1.22：部分 → **有條件通過（BUG-IE-1/2/3/4；持久性 4/4 实測；examples/job.yaml 原样失败）**
- 1.23：未實測 → **部分通過（BUG-IE-5 DoD 違反：2376 监听；BUG-IE-6 Kata app 端 socket 不通；dind 容器内 build/run 可用）**

**hwyuan-charts/STATUS.md**：1.22「postgres/mysql/mariadb/mongo 首啟與重啟資料」→ 已集群實測（重啟持久性 4/4 ✅；postgres 需 PGDATA 子目錄，見 BUG-IE-2）；1.23 dind → 已實測，附 BUG-IE-5/6。

## 附录 B：关键 workaround values（重现用）

```yaml
# BUG-IE-1（jenkins 卷名）
volumes:
  - path: /var/jenkins_home
    name: var-jenkins-home      # 显式合法名，绕开 volName underscore 问题
    type: persistent

# BUG-IE-2（postgres initdb vs lost+found）
env:
  - name: POSTGRES_HOST_AUTH_METHOD
    value: trust
  - name: PGDATA
    value: /var/lib/postgresql/data/pgdata   # 子目录，容忍 EBS lost+found

# BUG-IE-3（job 模式 seed 目录必须存在於映像）
volumes:
  - path: /tmp                  # busybox 存在 /tmp；不要用 /backup 之类不存在路径
    type: persistent
    size: 1Gi
    storageClass: gp3

# 通用：storageClass 覆寫為 gp3（集群无 ebs-gp3）
```

*dind 完整 values 與 14 個 release 的原始 values 存於執行端 scratch（`~/.hermes/profiles/mian/cache/scratch/ie/`，ephemeral）；本附錄已含全部 workaround 要點，可重現。*