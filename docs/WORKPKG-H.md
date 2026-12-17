# 工作包 H｜hwyuan-charts：generic-app 收尾（9 項 29h）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16。範圍：`charts/generic-app/`＋本文件。工具：helm v4.3.3、helm-unittest v1.3.0、kubectl（RKE2 v1.37.3，KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml）、aws CLI（profile `hwyuan`，账号 175827184138）。

## 結論

- **盤點**：1.21／1.21a／1.21b／1.22／1.22a／1.23／1.24／1.52 模板與 values 均已實作（見 STATUS.md、STATUS-FOLLOWUP.md、VERIFY-FOLLOWUP.md）；缺口為 helm-unittest 測試檔／快照（已有 4 檔但無集群實測）、OCI push、集群 install、`hostname` 渲染 bug。
- **helm lint**：chart＋5 個 examples 全部退出碼 0。
- **helm-unittest**：4 測試檔、20 tests、5 snapshots 全過（新增 1 條 hostname 回規測試）。
- **修正**：`hostname`（IngressRoute Host 規則，可含點）原本被渲染進 `spec.template.spec.hostname`，K8s 拒绝含點值 → 集群 install 失敗。已自 `_helpers.tpl` podSpec 移除，並加回規測試。
- **OCI push**：建 ECR repo `hwyuan-charts/generic-app`（us-west-2），`helm registry login`＋`helm push` 成功（0.1.0，digest `sha256:6a70bee12f6b7c22b3f431f11636022b06bd2153c679e1fd23a148022e534369`，`ecr list-images` 確認 tag 0.1.0）。**注意**：此 push 發生在 hostname 修正前；修正後重 push 被 IAM explicit deny（`voc-cancel-cred`）擋住（見下）。
- **集群 install**：`examples/basic` 成功 install 到 ns `chart-pkg`（release `basic`），Deployment 2/2、2 pods Running（排到無 DiskPressure 的節點）、HPA／PDB／Service／IngressRoute／ServersTransport 全建立。
- **2.19 Windows**：模板已實作（`os.name: windows`＋runtimeClassName＋privileged 防呆），集群排程驗證需 Windows 節點（R 包），本包無法測。

## 證據（實際輸出）

### ① helm lint（chart＋全部 examples）

```
$ cd charts/generic-app && helm lint . && for f in examples/*.yaml; do helm lint . -f $f; done
==> Linting .
[INFO] Chart.yaml: icon is recommended
1 chart(s) linted, 0 chart(s) failed
（basic.yaml／dind.yaml／job.yaml／persistent.yaml／windows.yaml 同結果）
EXIT=0
```

### ② helm-unittest

```
$ helm unittest .
 PASS  deployment.yaml（1.21 DoD：helm template 快照測試）	tests/deployment_test.yaml
 PASS  dind sidecar（1.23：runOptions.dockerSocket: true → 注入 dind，socket 走 emptyDir）	tests/dind_test.yaml
 PASS  hpa.yaml（1.21b：autoscaling/v2 HorizontalPodAutoscaler）	tests/hpa_test.yaml
 PASS  statefulset.yaml（persistent 卷 → StatefulSet＋volumeClaimTemplates＋volume-seed initContainer）	tests/statefulset_test.yaml
Charts:      1 passed, 1 total
Test Suites: 4 passed, 4 total
Tests:       20 passed, 20 total
Snapshot:    5 passed, 5 total
```

（初始 19 tests；本次新增 hostname 回規測試後 20。）

### ③ hostname bug 修正（集群 install 發現）

```
$ helm install basic . -n chart-pkg -f examples/basic.yaml ...
Error: INSTALLATION FAILED: server-side apply failed ... Deployment.apps "basic" is invalid:
spec.template.spec.hostname: Invalid value: "nginx-alice.apps.hwyuan.uk": must not contain dots
```

修正：`templates/_helpers.tpl` podSpec 移除 `hostname:` 渲染（該值為 IngressRoute Host 規則用）；`tests/deployment_test.yaml` 新增回規測試（set hostname → 快照比對，快照中無 `spec.hostname`）。修正後 lint／unittest 全過、install 成功。

### ④ OCI push（ECR）

```
$ aws --profile hwyuan ecr describe-repositories   # 原清單僅 hwyuan-portal-backend／frontend，無 charts
$ aws --profile hwyuan ecr create-repository --repository-name hwyuan-charts/generic-app
→ 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts/generic-app
$ aws --profile hwyuan ecr get-login-password --region us-west-2 | helm registry login ... -u AWS --password-stdin
Login Succeeded
$ helm package . && helm push generic-app-0.1.0.tgz oci://175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts
Pushed: 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts/generic-app:0.1.0
Digest: sha256:6a70bee12f6b7c22b3f431f11636022b06bd2153c679e1fd23a148022e534369
$ aws --profile hwyuan ecr list-images --repository-name hwyuan-charts/generic-app
0.1.0
```

**IAM 限制**：其後所有 ECR 操作（`ecr:BatchGetImage`、`ecr:ListImages`、`ecr:DescribeRepositories`、HEAD manifest）被 identity-based policy `arn:aws:iam::175827184138:policy/voc-cancel-cred` **explicit deny**（403）。因此：
- `helm pull` 讀回驗證做不了【不確定 pull 是否正常】。
- hostname 修正後的 chart **未能重 push**；registry 上的 0.1.0 是修正前版本。待 IAM 放行後需重 push（或升 version）。
- 另：第一次誤建的空 repo `hwyuan-charts`（無子路徑）已刪除（本次自建、無映像）。

### ⑤ 集群 install（ns chart-pkg）

```
$ kubectl create ns chart-pkg
namespace/chart-pkg created
$ helm install basic . -n chart-pkg -f examples/basic.yaml \
    --set image.repository=public.ecr.aws/nginx/nginx --set image.digest= --set image.tag=1.27-alpine
NAME: basic  STATUS: deployed  REVISION: 1   # HELM_EXIT=0
$ kubectl get pods,deploy,hpa,pdb,svc -n chart-pkg
pod/basic-5979bd8bd5-4qwdp   1/1  Running   0   32s
pod/basic-5979bd8bd5-vkcgw   1/1  Running   0   32s
deployment.apps/basic        2/2  2  2
hpa autoscaling/basic        cpu: <unknown>/70%  MINPODS 2  MAXPODS 5  REPLICAS 2
pdb policy/basic             MIN AVAILABLE N/A  MAX UNAVAILABLE 1  ALLOWED DISRUPTIONS 1
service/basic                ClusterIP  10.43.212.173  80/TCP
ingressroute.traefik.io/basic、serverstransport.traefik.io/basic-http  皆建立
```

- Pod 排到 ip-172-31-0-41／ip-172-31-30-184（健康節點）；ip-172-31-38-199 與 control-plane 節點 DiskPressure=True（集群既有狀態，非本包造成；img-compat ns 有 DiskPressure evicted pods）。
- HPA metrics `<unknown>/70%`：集群無 metrics.k8s.io（metrics-server 未裝），HPA 物件本身建立成功。
- readiness 探針（example 的 wget custom test）通過 → pods 1/1 Ready。
- image 用 public.ecr.aws/nginx/nginx:1.27-alpine 取代 example 的佔位 ECR 映像（example 內 repository／digest 為範例值，不可 pull）。

## 交付物

- `charts/generic-app/templates/_helpers.tpl`：移除 hostname → spec.hostname 渲染（bug fix）。
- `charts/generic-app/tests/deployment_test.yaml`＋`tests/__snapshot__/deployment_test.yaml.snap`：新增 hostname 回規測試與快照。
- `STATUS.md`：1.21 快照測試／OCI push、1.24 各項、未做彙總更新。
- 本文件 `docs/WORKPKG-H.md`。
- 集群：ns `chart-pkg`＋release `basic`（保留作為驗證環境；未動任何既有資源）。

## 未解決事項

1. **ECR pull／重 push 被 `voc-cancel-cred` explicit deny 擋住**：registry 上 0.1.0 為 hostname 修正前版本；IAM 放行後需重 push 修正版。【不確定 deny 何時解除】
2. **2.19 Windows 集群排程**：需 Windows 節點（R 包）；taint toleration／nodeSelector 是否入 chart 仍未定（STATUS-FOLLOWUP.md 已記）。
3. **HPA 實彈驗證**：集群無 metrics-server，只能確認 HPA 物件建立，無法確認擴縮行為。
4. **dind privileged**：`examples/dind` 未 install（privileged 在共享池的政策例外未定；且本集群無 dedicated 節點可測）。
5. **CI 管線**：helm lint／unittest 本機全綠，管線接線屬 P 包。
6. postgres 等首啟重啟、attach 互動、descheduler 搬移等需特定映像／平台的項目仍 `[待实测]`（原 STATUS.md 記載）。
