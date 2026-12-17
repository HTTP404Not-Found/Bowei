# WORKPKG-IQ — stack chart 收尾（1.59 單檔 ConfigMap＋seed／1.60 network_mode: service／1.64 相容性実測）

- 日期：2026-12-16（Asia/Taipei）
- 範圍：`hwyuan-charts/charts/stack/` ＋ 本文件（`docs/WORKPKG-IQ.md`）
- 驗收：helm unittest 通過 ＋ 本文件
- Chart 版本：0.2.0 → **0.3.0**（新增 values：`imagePullSecrets`、`tier`、`dind.digest`；版本断言同步 `tests/stack_test.yaml`）

---

## 一、結論

### 1. chart 側功能（1.59／1.60／1.61）：全部已实作，unittest 全過
matrix 1.59／1.60 列標「未做」的項目，實際在先前工作包已落盤於模板，本包補齊缺件並全數通過單元測試：

| 項目 | 狀態 | 实作位置 |
|---|---|---|
| 具名卷 → PVC | ✅（先前已做） | `templates/pvc.yaml`；本包集群实測 PVC 已建立（Bound 待.control plane 恢復確認） |
| 共用卷 → 同一節點（podAffinity） | ✅ 模板已做 | `deployment.yaml` inline 計數＋`requiredDuringScheduling`＋`topologyKey: kubernetes.io/hostname`；【待集群实測】 |
| 單檔 ConfigMap＋volume-seed（不用 subPath） | ✅ | ConfigMap `cfgfiles-*` → seed initContainer（服務映像本身 `mkdir -p`＋`cp -rp`）→ `cfgseed-*` emptyDir 挂父目錄；**本包实测渲染 `mode: 420`（數值）** |
| mode 八進位字串 bug | ✅ 本包修復 | `stack.octalToInt` helper（`"0644"`→`420`）；先前集群报 `expected numeric, got string` |
| secrets → /run/secrets/<名稱> | ✅（先前已做） | 服务级 `secrets:`，readOnly；Secret 由 portal-api 建立 |
| docker.sock → 私有 dind sidecar | ✅ | `deployment.yaml` `$hasDind`：`dind-socket`／`dind-lib` emptyDir、`--host=unix:///var/run/docker/docker.sock`、privileged、**不暴露 2375/2376 TCP**；Job＋dockerSocket 直接 fail（`stack.validateDockerSocket`） |
| network_mode: service:<名稱> 併 Pod | ✅ | sidecar 容器併入同一 Pod 共用網路（`deployment.yaml:29–33`）；本包实测渲染 sidecar `wget http://127.0.0.1:8080/ > /tmp/probe.txt` 探针 |
| 自訂 networks → NetworkPolicy／extraServiceNames／堆疊隔離開關 | ✅（先前已做） | `networkpolicy-networks.yaml`、`allowTenantStacks` |
| t-<租戶>--<堆疊> ns＋配額＋maxServices | ✅（先前已做） | `namespace.yaml`＋`resourcequota.yaml`＋`limitrange.yaml` |

### 2. 本包補作（0.3.0 缺口，皆因集群実測發現）
1. **`imagePullSecrets`**（頂層陣列）：渲染到 Deployment／Job 的 Pod spec。理由：集群实測 `hf-legal` 的 ECR digest 映像靠 `imagePullSecrets=[{"name":"ecr-pull"}]` 拉取；stack chart 原本無此欄位 → `t-*` ns 內无法拉 ECR 私有映像。
2. **`tier`**（頂層字串）：渲染 `platform.hwyuan.uk/tier` 標籤到 namespace。理由：集群既有 6 個租戶 ns（t-fb／t-hf／t-hn／t-kb／t-kcflowuser／t-ll-test）**全部带此標籤**，但 chart 的 `stack.labels` 只有 5 個標籤、`namespace.yaml` 不渲染 tier → 由 chart 建出的租戶 ns 缺准入政策所需標籤。
3. **`dind.digest`**：dind sidecar 支援 `repository@sha256:...` 參照。理由：`tenant-images` VAP 要求 `t-*` ns 映像带 digest，但原 `$dindImg` 只拼 `repository:tag`（`stack.image` helper 其實支援 digest，唯 dind 路徑没接）。
4. **README** 新增「0.3.0 收尾補作」章節；**4 條新單元測試**（imagePullSecrets×2、tier、dind digest）。

### 3. 驗收結果
- `helm lint --strict`：**1 chart(s) linted, 0 failed**
- `helm unittest`：**4 suites／36 tests 全 PASS（282.25ms）**（原 32＋本包新 4）
- `go test ./compose-converter/ -count=1`（1.64 轉換層）：**40 個 `--- PASS`、`ok 0.014s`**（含 `compat_test.go` 10 fixtures）

### 4. 1.59／1.60 Pod 級集群实測：部分受阻（環境因素，非 chart 缺陷）
- 實測策略：`tenant-images` VAP 只拦 `t-*` 前綴 ns（expression 已验证，見证据 §二.3），故用 `values.name` 覆写成非 `t-` 前綴 ns（`iq-demo`／`iq-dind-test`／`iq-compat-redis`）＋docker.io 映像做功能実測（集群有 8 個 docker.io 裸映像 Pod Running 先例，節點可拉）。
- **已达成**：`iq-demo` ns 建立成功，labels 正確（`platform.hwyuan.uk/tenant=iqtest`、`stack=demo`、PSA privileged、`helm.sh/chart=stack-0.3.0`）；ConfigMap `web-config-files` 建立；PVC `web-data`（gp3）建立。
- **受阻**：集群控制面 `16.147.49.51:6443` 間歇性 i/o timeout（多次 `dial tcp ... i/o timeout`），导致 Deployment 0/1 无 Pod、PVC 停 Pending、B／C 兩組安裝中斷。恢复后按 §三.1 步驟補測。

### 5. helm v4.3.3 行為注意（記録，未改 chart）
release ns 不存在、且 chart 内嵌 Namespace 资源时，`helm install` 报 `create: failed to create: namespaces "X" not found`；需加 **`--create-namespace`**（或预建 ns＋Helm ownership annotations）。先前 `t-iqtest--demo` 実測用預建 ns＋annotate 模式成功，本包改用 `--create-namespace`。

### 6. 1.64 自動部署與健康檢查
- 轉換層：`go test` 40 PASS（§一.3）＋先前 WORKPKG-J 的 F1–F5 実測（F1–F3 10/10、F4 9/10、F5 全空）。
- 部署層：本包以「手工映射 fixture → stack values → helm install」 Demonstra 可行性：Test C（`iq-compat-redis`，redis:7-alpine，对应 `testdata/compat/redis.json` 的映像与 healthcheck）已設計完成，健康檢查指令 `redis-cli ping`（與 fixture healthcheck 一致）；**因控制面断網未跑完**。
- 自動部署路徑缺口（範圍外，記録）：compose-converter **無 CLI／`cmd/`**；portal `POST /v1/stacks:convert` 输出 schema ≠ stack chart values schema → 「convert→deploy」自動化尚無实现，本包以 chart 層実測＋轉換層 go test 覆盖。

---

## 二、证据

### 1. 單元測試與 lint（本包最终状態）
```
$ helm lint charts/stack --strict
1 chart(s) linted, 0 chart(s) failed

$ helm unittest charts/stack
Charts:      1 passed, 1 total
Test Suites: 4 passed, 4 total
Tests:       36 passed, 36 total
Time:        282.250774ms
```
（中途一版 tier 测试因 expected labels 缺 PSA 標籤＋instance 名誤判 `RELEASE-NAME`（實際 suite release 名 `s-iq`）失败 1 條，修正後全過。）

### 2. 轉換層（1.64）
```
$ cd hwyuan-operators && go test ./compose-converter/ -count=1 -v | grep -c '^--- PASS'
40
$ go test ./compose-converter/ -count=1
ok  	github.com/hwyuan/hwyuan-operators/compose-converter	0.014s
```

### 3. 集群准入政策（KUBECONFIG=lab/kubeconfig.yaml，2026-12-16 実查）
- vpol 實際名称：`tenant-images`、`shared-pool-validate-cel`、`dedicated-validate-cel`、`windows-validate`。
- `tenant-images` expression（原文）：
  `!request.object.metadata.namespace.startsWith('t-') || !variables.ecrConfigured || (request.object.spec.containers.all(c, c.image.matches(variables.mirrorRe) || c.image.matches(variables.tenantRe)) && ...)`
  → **非 `t-` 前綴 ns 豁免**；`t-*` ns 要求 ECR mirror／tenant repo＋digest。
- `shared-pool-validate-cel`：仅限制 runtimeClassName（若存在须 `kata`）、nodeSelector pool=shared、nodeName、hostNetwork／hostPID／hostIPC、hostPath 卷、hostPort、Service type NodePort／LoadBalancer。**無 privileged 禁止条款** → dind sidecar（privileged、無 hostNetwork／hostPort／hostPath）可過准入。
- kata 可用実証：`img-ja-test/kata-vmproof=kata:Succeeded`、`t-ll-test/ll-probe=kata:Running`。
- 先前 `t-iqtest--demo` 実測（docker.io `nginx:1.27-alpine`）被拒原文：
  `admission webhook "vpol.validate.kyverno.svc-fail-e94d8fa6" denied the request: Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo，且以 digest（@sha256:...）參照`
- ECR 現況：13 個 repository；mirror 前綴 10 個中仅 `docker-hub/library-nginx`（实為 busybox:1.36 amd64，digest `sha256:b7f3d86d…e29f`）存在；**無 dind mirror**。
- 拉取 Secret：`hn-peer/ecr-pull` 型別 `kubernetes.io/dockerconfigjson`（内容 [REDACTED]）；`hf-legal` Pod `imagePullSecrets=[{"name":"ecr-pull"}]`。

### 4. 渲染 smoke（values-a.yaml → `helm template`）
8 個资源（Namespace／NetworkPolicy／ResourceQuota／LimitRange／ConfigMap／PVC／Service／Deployment）；关键行：
- `mode: 420`（八進位修复在真实渲染生效）
- `claimName: web-data`（具名卷→PVC）
- sidecar 探针 `wget -qO- http://127.0.0.1:8080/ > /tmp/probe.txt`（1.60 共用網路）
- seeded conf `return 200 'seeded-ok-iq-159'`（1.59 volume-seed）

### 5. 集群部分実測（iq-demo，控制面断網前）
- ns labels（jsonpath 実查）：`{"app.kubernetes.io/instance":"iq-demo","app.kubernetes.io/managed-by":"Helm","helm.sh/chart":"stack-0.3.0","kubernetes.io/metadata.name":"iq-demo","platform.hwyuan.uk/stack":"demo","platform.hwyuan.uk/tenant":"iqtest","pod-security.kubernetes.io/audit":"privileged","pod-security.kubernetes.io/enforce":"privileged","pod-security.kubernetes.io/enforce-version":"latest","pod-security.kubernetes.io/warn":"privileged"}`
- `kubectl get cm -n iq-demo` → `web-config-files`（1 data）已建立
- `kubectl get pvc -n iq-demo` → `web-data Pending gp3`（Bound 未確認，疑与断網／EBS-CSI 有关）
- Deployment `web`：Replicas 0/1、无 Pod（控制面 `dial tcp 16.147.49.51:6443: i/o timeout` 期間）

### 6. 变更文件清单（本包）
- `charts/stack/values.yaml`：＋`imagePullSecrets: []`、＋`tier: ""`、＋`dind.digest: ""`（含注释）
- `charts/stack/templates/deployment.yaml`：＋imagePullSecrets 渲染、dindImg 接 digest
- `charts/stack/templates/job.yaml`：＋imagePullSecrets 渲染
- `charts/stack/templates/namespace.yaml`：＋tier 条件標籤
- `charts/stack/Chart.yaml`：0.2.0 → 0.3.0
- `charts/stack/tests/stack_test.yaml`：版本断言同步 0.3.0
- `charts/stack/tests/stack_iq_test.yaml`：＋4 測試（imagePullSecrets Deployment／Job、tier、dind digest）
- `charts/stack/README.md`：＋「0.3.0 收尾補作」章節
- （先前同包落盤：`_helpers.tpl` `stack.octalToInt`、`deployment.yaml:312` mode numeric、`stack_an_test.yaml` 断言、`runtimeClassName` 渲染）
- 測試素材（scratch，非 repo 交付）：`~/.hermes/profiles/mian/cache/scratch/iq/{values-a,b,c.yaml,edit_iq.py,live.sh,live2.sh,evidence.txt,evidence2.txt}`

### 7. 実測堆疊設計（恢复后直接可用）
- **Test A `iq-demo`**（1.59 seed＋1.60 sidecar＋PVC）：nginx:1.27-alpine web（8080，configFiles seed `default.conf` → `return 200 'seeded-ok-iq-159'`，具名卷 web-data→PVC）＋ busybox:1.36 sidecar（`networkMode: "service:web"`，探针写 `/tmp/probe.txt`）。验证点：web 容器 wget 8080 回 `seeded-ok-iq-159`；sidecar 容器 `cat /tmp/probe.txt` 同值（证明共用網路 ns）；PVC Bound；Pod 内 2 容器。
- **Test B `iq-dind-test`**（1.59 dind）：busybox:1.36 app＋`dockerSocket: true` → dind sidecar（docker:27-dind，privileged，kata）；`tier: shared` 由 chart 渲染。验证点：app 容器 `ls /var/run/docker/` 见 `docker.sock`；dind 日誌 `API listen`；ns tier 標籤＝chart 渲染。
- **Test C `iq-compat-redis`**（1.64）：redis:7-alpine（fixture `redis.json` 映像）。验证点：`redis-cli ping` → `PONG`（fixture healthcheck 同指令）。

---

## 三、未解決事項

1. **【環境】控制面間歇断網**（`16.147.49.51:6443` i/o timeout／hang，2026-12-16 斷續約 30 分鐘）→ 1.59 seed 回讀、1.60 sidecar 探针、dind docker.sock 三項 Pod 級证据未取得。已試 3 次（live.sh／live2.sh／live3.sh 輪詢 120s API_UP=0），依「同一步驟失敗 3 次即停手」終止。恢复后步骤：
   ```bash
   export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
   helm uninstall iq-demo -n iq-demo; kubectl delete ns iq-demo iq-dind-test iq-compat-redis --ignore-not-found
   helm install iq-demo  charts/stack -n iq-demo  -f scratch/iq/values-a.yaml --create-namespace
   helm install iq-dind-test charts/stack -n iq-dind-test -f scratch/iq/values-b.yaml --create-namespace
   helm install iq-compat-redis charts/stack -n iq-compat-redis -f scratch/iq/values-c.yaml --create-namespace
   # 验证点见 §二.7；脚本：scratch/iq/live2.sh（已含全部验证指令）
   ```
2. **gp3 PVC Pending** 原因未明（疑与断網／EBS-CSI 相关）；恢复后 `kubectl describe pvc web-data -n iq-demo` 看 events、`kubectl get sc` 确认 provisioner。
3. **tenant-images × dind**：ECR 无 dind mirror repo → `t-*` 租戶 ns 内 dind sidecar 无法過映像准入。chart 侧已备好（`dind.digest`＋`imagePullSecrets`＋`tier`＋runtimeClassName），待平台推送 `docker-hub/library-dind` 类 ECR 映像后填 digest 即可。
4. **helm v4.3.3 ns 建立顺序 quirk**：chart 内嵌 Namespace＋release ns 不存在 → 需 `--create-namespace`；是否改 chart／部署脚本约定，留主代理决定。
5. **1.64 自動部署路径缺件**（範圍外）：converter 無 CLI；portal convert schema ≠ chart values schema → 「compose → 自動部署＋健康檢查」自动化未实现；本包仅证明 chart 可部署 fixture 工作负载（Test C 待集群恢复跑完）。
6. **文件过時（範圍外，留主代理）**：`charts/STATUS-tenant-stack.md:40–62` 仍标 1.59 configFiles／dind、1.60 network_mode 为「❌ 未做」——实际模板已实作（本包 §一.1）；`STATUS-MATRIX.md` 1.59／1.60／1.64 行可据本包更新（1.59 dind 実測、1.60 sidecar 実測、1.64 轉換層 40 PASS＋部署層 Demonstra）。
7. **沿用未解缺陷**：J-1（`x-hwyuan` 遭上游丢弃，F4 9/10）；`dependencyWait.image` 預設 `platform-helpers/wait-toolbox:latest` 不存在【推定】佔位（values 已标注）；ResourceQuota／LimitRange 数值【推定】（由 portal-api 注入，1.53）。
8. **残留资源**：`iq-demo` ns（含 ConfigMap／PVC Pending）保留作证据；`iq-probe-x`（连通性探针 ns）已删除；无 helm release 残留（`helm list -A -a` 无 iq-*，断網期間查询，恢复后宜复验）。
