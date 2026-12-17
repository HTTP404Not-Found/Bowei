# generic-app chart 狀態（任務 1.21–1.22a、1.24 部分）

文件版本基準：hwyuan-cloud-plan v0.11（2026-12-16），DoD 原文取自 `docs/tasks.md` 第 160–173 行。
chart 位置：`charts/generic-app/`。驗證方式與實際輸出見 `VERIFY.md`。

## 1.21 generic-app chart：基本資源

DoD：Deployment、Service、IngressRoute、PDB；`enableServiceLinks: false`、`automountServiceAccountToken: false`；ephemeral-storage；`helm template` 快照測試；chart 以 OCI 推到 ECR

| 項目 | 狀態 | 說明 |
|---|---|---|
| Deployment | ✅ 已實作 | `templates/deployment.yaml`（service／interactive 且無 persistent 卷） |
| Service | ✅ 已實作 | `templates/service.yaml`（ClusterIP；StatefulSet 時另建 headless Service） |
| IngressRoute | ✅ 已實作 | `templates/ingressroute.yaml`（`traefik.io/v1alpha1`，Host 規則；需 `hostname` ＋ 任一 `expose: http` 埠） |
| PDB | ✅ 已實作 | `templates/pdb.yaml`（有效副本 ≥2 時 `maxUnavailable: 1`） |
| `enableServiceLinks: false` | ✅ 已實作 | `templates/_helpers.tpl` 的 `podSpec`，所有 workload 一律注入；`helm template` 產出已 grep 確認 |
| `automountServiceAccountToken: false` | ✅ 已實作 | 同上 |
| ephemeral-storage | ✅ 已實作 | `generic-app.resources` helper：values 未填時注入 requests 1Gi／limits 4Gi |
| `helm template` 快照測試 | ✅ 已實作 | helm-unittest 4 測試檔（deployment／statefulset／hpa／dind），20 tests／5 snapshots 全過（見 `WORKPKG-H.md`）；examples 實測退出碼 0 見 VERIFY.md |
| chart 以 OCI 推到 ECR | ✅ 已實作（push） | `oci://175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-charts/generic-app:0.1.0` push 成功（digest `sha256:6a70bee1…`，`ecr list-images` 確認 tag 0.1.0）；`helm pull` 讀回被 IAM explicit deny（`voc-cancel-cred` 擋 `ecr:BatchGetImage`）擋住，屬 Lab 憑證限制【不確定 pull 是否正常】 |

## 1.21a generic-app chart：values 擴充與健康檢查

DoD：`command`、`args`、`workingDir`、`user`、`stdin`、`tty`、`restartPolicy`、`stopSignal`、`terminationGracePeriodSeconds`；HEALTHCHECK → readiness（含 CMD 與 CMD-SHELL 兩種）、預設不設 liveness；沒有 HEALTHCHECK 時不設探針；多埠、UDP、沒有 EXPOSE 的映像都能部署

| 項目 | 狀態 | 說明 |
|---|---|---|
| `command`／`args`／`workingDir` | ✅ 已實作 | `generic-app.appContainer` |
| `user` | ✅ 已實作 | 只接受 `uid` 或 `uid:gid`（schema pattern 限制）→ `runAsUser`／`runAsGroup`；用户名转 UID 由上游 image-inspector 處理（architecture.md〈docker run 參數對應〉標 `[待實測]`） |
| `stdin`／`tty` | ✅ 已實作 | interactive 模式強制 true |
| `restartPolicy` | ✅ 已實作 | Deployment／StatefulSet 不由 values 控制（K8s 固定 Always）；Job／CronJob 由 values 控制，`Always` 自動改 `OnFailure`（K8s 不合法值） |
| `stopSignal` | ⚠️ 部分 | 僅記錄於 values，未渲染。K8s PodSpec 無 stopSignal 欄位（architecture.md〈docker run 參數對應〉表亦未列 Kubernetes 對應）；不確定新版 K8s 是否已支援，未猜測渲染 |
| `terminationGracePeriodSeconds` | ✅ 已實作 | podSpec 一律渲染（預設 30） |
| HEALTHCHECK → readinessProbe（CMD） | ✅ 已實作 | `test[0]=CMD` → `exec.command`＝test 其餘元素；已实测 |
| HEALTHCHECK → readinessProbe（CMD-SHELL） | ✅ 已實作 | → `exec: [/bin/sh, -c, <joined>]`；已实测 |
| 預設不設 liveness | ✅ 已實作 | 全部模板無 livenessProbe；`grep -c livenessProbe` ＝ 0 |
| 沒有 HEALTHCHECK 不設探針 | ✅ 已實作 | `source: none` 或 `test` 空 → 不渲染 readiness／startup；已实测 |
| start-period → startupProbe | ✅ 已實作 | `startPeriodSeconds > 0` 時渲染 startupProbe |
| 多埠 | ✅ 已實作 | `ports[]` → containerPort＋Service |
| UDP | ✅ 已實作 | `protocol: UDP` 传递到 container 與 Service（已用 `--set` 实测 Service protocol） |
| 沒有 EXPOSE 的映像 | ✅ 已實作 | `ports: []` 時不渲染 containerPort 與 Service；job example（無 ports）已实测 |

## 1.21b generic-app chart：HPA

DoD：`autoscaling.enabled` 產生 HPA；Argo CD `ignoreDifferences` 忽略 replicas；擴縮不被 selfHeal 拉回

| 項目 | 狀態 | 說明 |
|---|---|---|
| `autoscaling.enabled` → HPA | ✅ 已實作 | `templates/hpa.yaml`（`autoscaling/v2`，CPU Utilization，可選 memory）；basic example 已实测出現 HPA |
| Argo CD `ignoreDifferences` | ❌ 未做（超出 chart 範圍） | 屬 platform 側 Argo CD Application 範本（architecture.md〈App Application 範例〉已含 `ignoreDifferences: /spec/replicas`）；generic-app chart 本身無法設定 |
| 擴縮不被 selfHeal 拉回 | ❌ 未做（同上） | 依賴上一項的 Application 設定；chart 侧 PDB 已考慮 `autoscaling.min` 作有效副本數 |

## 1.22 generic-app chart：持久化與 Job

DoD：映像 VOLUME 預設 emptyDir；`persistent` 卷產生 StatefulSet＋PVC＋volume-seed initContainer＋`fsGroup`；postgres、mysql、mariadb、mongo、jenkins 首次啟動成功且重啟後資料仍在；`mode: job` 產生 Job

| 項目 | 狀態 | 說明 |
|---|---|---|
| 映像 VOLUME → emptyDir | ✅ 已實作 | `type: emptyDir` 卷渲染 emptyDir（image-inspector 负责把 VOLUME 轉成此型；chart 侧已渲染，已用 basic example 实测） |
| persistent → StatefulSet | ✅ 已實作 | `templates/statefulset.yaml`＋headless Service；persistent example 已实测 |
| persistent → PVC | ✅ 已實作 | StatefulSet 用 `volumeClaimTemplates`（`ebs-gp3` 預設、ReadWriteOnce）；job／cronjob 模式用獨立 PVC（`templates/pvc.yaml`）；两者皆已实测 |
| volume-seed initContainer | ✅ 已實作 | `generic-app.seedInitContainers`：同映像 `cp -a <path>/. /seed-target/`；persistent example 已实测出現 `seed-var-lib-postgresql-data` |
| `fsGroup` | ✅ 已實作 | `podSecurityContext.fsGroup`；persistent example 已实测（999） |
| postgres 等 5 映像實測 | ❌ 未做 | 需要實際 Kubernetes 叢集（本環境只有 helm CLI，無 cluster）；模板層已就緒，標 `[待實測]` 性質 |
| `mode: job` → Job | ✅ 已實作 | `templates/job.yaml`；job example 已实测（restartPolicy: Never、PVC claimName: test-backup） |

## 1.22a generic-app chart：cronjob 與 interactive

DoD：`mode: cronjob` 產生 CronJob；`mode: interactive` 開啟 stdin／tty，可經 attach 互動

| 項目 | 狀態 | 說明 |
|---|---|---|
| `mode: cronjob` → CronJob | ✅ 已實作 | `templates/cronjob.yaml`；`schedule` 必填（`required` 函數）；已用 `--set mode=cronjob --set schedule='0 3 * * *'` 实测 |
| `mode: interactive` → stdin／tty | ✅ 已實作 | 强制 `stdin: true`、`tty: true`、replicas 1；已用 `--set mode=interactive` 实测 |
| 可經 attach 互動 | ❌ 未做 | 需要實際叢集驗證 attach；模板层 stdin／tty 已就緒 |

## 1.24 相關（本任务范围内已做部分）

DoD（1.24）：`expose: tcp/udp` 產生 ClusterIP Service 與入站 NetworkPolicy；`backendProtocol`（https 用 ServersTransport）與 `timeouts`；`os: windows` 產生 `spec.os.name` 與 RuntimeClass；`values.schema.json`；CI 跑 helm lint 與 unittest；不對租戶字串使用 `tpl`

| 項目 | 狀態 | 說明 |
|---|---|---|
| `values.schema.json` | ✅ 已實作 | 全部頂層欄位＋enum／pattern 約束；`helm lint` 與 3 組 examples 均通過 schema 驗證 |
| `expose: tcp/udp` → ClusterIP Service | ✅ 已實作 | `ports[].protocol` 传递到 Service；Service 一律 ClusterIP（符合准入政策：租戶不得建 NodePort／LoadBalancer） |
| `expose: tcp/udp` → 入站 NetworkPolicy | ✅ 已實作 | `templates/networkpolicy.yaml`（有 tcp/udp 埠時渲染；来源預設不限制，可用 `networkPolicy.from` 收緊；見 STATUS-FOLLOWUP.md／VERIFY-FOLLOWUP.md） |
| `backendProtocol` https → ServersTransport | ✅ 已實作 | `templates/serverstransport.yaml`（`traefik.io/v1alpha1`，集群已確認 CRD 存在且 install 成功建立） |
| `timeouts` | ✅ 已實作 | `ports[].timeouts.read/.idle` → `forwardingTimeouts.readTimeout/.idleConnTimeout` |
| `os: windows` → `spec.os.name`＋RuntimeClass | ✅ 已實作 | podSpec 渲染 `os.name: windows`＋`runtimeClassName`（默认 `windows-2022`）；`privileged: true` 防呆 fail；集群排程驗證待 Windows 節點（R 包） |
| CI helm lint／unittest | ✅ 已建（DW 2026-12-16 回填） | ~~CI 管線本身未建~~ → `.github/workflows/helm.yml` 已存在：`lint-and-template` job，matrix 三 chart（generic-app／tenant／stack），含 `helm lint`、helm-unittest 1.3.0 安裝＋`helm unittest`、`helm template`（BE 修補，WORKPKG-BE.md 第 5 項；AM 未解第 1 點已補）。本機另有 helm lint 退出碼 0（chart＋5 examples）、helm-unittest 測試檔與快照全過 |
| 不对租户字符串使用 `tpl` | ✅ 已實作 | 全部模板无 `tpl` 调用（grep 确认） |

## 未做／待確認彙總

1. ~~CI 管線 — 未建~~ → **已建**（DW 2026-12-16 回填）：`.github/workflows/helm.yml`（lint＋helm-unittest＋template，matrix 三 chart）。
2. 需要实际集群的验证项：postgres/mysql/mariadb/mongo/jenkins 首次启动与重启数据、attach 互动、descheduler 搬移 — 标 `[待实测]`。（examples/basic 已於 chart-pkg ns 實測 install 成功，見 `WORKPKG-H.md`）
3. `stopSignal` — K8s PodSpec 无对应栏位，仅记录于 values；是否渲染待确认。
4. `os: windows` 集群排程驗證（taint toleration／nodeSelector、Windows 節點）— 待 R 包 Windows 節點就緒。
5. ~~helm-unittest 快照测试档~~ — 已建（4 檔、20 tests、5 snapshots）。
6. ECR `helm pull` 讀回驗證 — 被 IAM explicit deny（`voc-cancel-cred`）擋住【不確定】。