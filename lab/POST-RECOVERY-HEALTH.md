# 恢復後全面健康檢查（POST-RECOVERY HEALTH）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16 15:20–15:30（CST）
- 執行者：sub-agent（工作包 EF）
- KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- 關聯工作包：BL、BS、BZ、BW、BM、AU、BF、AZ（來源元件安裝記錄）
- 限制遵守：全程唯讀探查（get/describe/logs/top/--raw），未刪除或搬移任何檔案，未改任何資源；所有輸出不含任何金鑰。

## 一、叢集底層狀態

| 項 | 結果 |
|---|---|
| 節點 | 4/4 Ready（control-plane `ip-172-31-8-178` ＋ 3 worker），`v1.37.3+rke2r1`，kernel `7.0.0-1021-aws`（新 kernel，節點物件建立時間 2026-12-15T19:31Z，即本次重啟/重建約 20 小時前） |
| API server | `kubectl get --raw='/readyz?verbose'` → **readyz check passed**（無任何 failure） |
| 資源水位 | `kubectl top nodes`：CPU 22–45%、Mem 39–61%，4 節點皆有數據（metrics-server 正常） |
| 重啟後穩定度 | 所有元件 pod 於 ~07:22Z（15:22 CST）前後完成最後一次 restart，之後 ~7 分鐘無新 restart、無 CrashLoop |
| CNI／coredns | `rke2-canal` DS 4/4；`rke2-coredns` 2/2 Running；autoscaler 舊 Error pod 已被取代，新 pod 1/1 Running |

## 二、12＋1 元件健康總表

圖示：🟢 健康｜🟡 健康但有注意項｜⚪ 未安裝（設計決策，非故障）

| # | 元件 | Namespace | Pod／Workload | Endpoint | CRD | 判定 |
|---|---|---|---|---|---|---|
| 1 | monitoring（kube-prometheus-stack） | `monitoring` | prometheus sts 1/1（pod 2/2）、alertmanager 1/1（pod 2/2）、grafana 1/1（pod 3/3）、operator、kube-state-metrics 全 Running；node-exporter DS 4/4 | 全部 service endpoints 非空（prometheus `10.42.1.254:9090`、grafana `:3000`、alertmanager `:9093` 等） | `monitoring.coreos.com` 全套（prometheuses/alertmanagers/grafanas…）存在；48 條 prometheusrules/servicemonitors/podmonitors | 🟢 |
| 2 | loki | `logging` | loki sts 1/1、pod `loki-0` 2/2 Running（chart loki-7.7.0／app 3.6.11）；**loki-gateway deploy replicas=0/0**（被缩零，endpoint `<none>` 屬預期） | loki `10.42.3.242:3100,9095` 非空 | 無自有 CRD（grafana datasource 整合） | 🟢（gateway 缩零為現況，見未解決事項） |
| 3 | opencost | `opencost` | deploy 1/1、pod 2/2 Running；helm release `opencost` rev3 deployed（chart 2.5.36／app 1.121.5） | `10.42.3.222:8081,9003,9090` 非空 | 無 | 🟢 |
| 4 | velero | `velero` | server deploy 1/1；node-agent DS **4/4**（每節點一 pod，全 Running）；BSL `default` **Available**（last validated 15s 前）；VSL `default` 存在；schedule `daily-backup` Enabled（03:00 UTC，建立後尚未到觸發時間，lastBackup 空屬預期）；歷史 backup `bs-demo-backup`、`bs-src-backup` 皆 **Completed**（06:41–06:43Z，恢复後凭証仍有效） | velero `10.42.4.11:8085` 非空 | `*.velero.io` 實測 **13 個**（先前文件記 14，以實測為準） | 🟢 |
| 5 | kyverno | `kyverno` | admission-controller **2/2**、background 1/1、cleanup 1/1、reports 1/1 全 Running（BF 修復後的副本數維持）；3 個 install hook pod Completed | `kyverno-svc` endpoints **2 IP 非空**；webhook configurations 共 14 個（validating＋mutating） | `*.kyverno.io` 全套存在；clusterpolicies/policies 共 6 條 | 🟢 |
| 6 | argocd | `argocd` | 7 pods 全 Running（server/repo-server/application-controller sts 1/1/applicationset-controller/dex/redis/notifications） | 各 svc endpoints 隨 pod Running 非空 | `applications/applicationsets/appprojects.argoproj.io` 存在；Application 資源 **0 筆**（bootstrap 未跑，屬已知狀態非故障） | 🟢 |
| 7 | SUC（system-upgrade-controller） | `system-upgrade` | deploy 1/1 Running（image `rancher/system-upgrade-controller:v0.14.2`） | controller svc endpoints 存在 | `plans.upgrade.cattle.io` 存在；**Plan 資源 0 筆**（僅骨架，無upgrade 計畫） | 🟡（本體健康；無 Plan 屬未完成項，與 WORKPKG-Q 結論一致） |
| 8 | kata-deploy | `kube-system` | DS `kata-deploy` **4/4 Ready** | —（DS 無 svc） | RuntimeClass `kata`、`kata-qemu-runtime-rs` 存在 | 🟢 |
| 9 | nvidia device plugin | `nvidia-device-plugin` | DS `nvidia-device-plugin-daemonset` 存在，**DESIRED=0**（nodeSelector `hwyuan.uk/node-class=gpu`，無 GPU 節點，屬預期） | — | RuntimeClass `nvidia`、`nvidia-experimental` 存在（rke2-runtimeclasses） | 🟢（無 GPU 節點屬預期） |
| 10 | ESO（external-secrets） | `external-secrets` | controller/webhook/cert-controller 3 deploy 各 1/1 全 Running | webhook endpoints `10.42.1.248:10250` 非空 | `*.external-secrets.io` **25 個** CRD 存在；ExternalSecret/SecretStore CR 0 筆（尚未設定任何 secret 來源） | 🟢 |
| 11 | descheduler | `descheduler` | CronJob `descheduler`（`*/2 * * * *`）Active，last schedule 16s 前；近期 3 個 job 全 **Completed** | — | 無（batch/v1 CronJob） | 🟢 |
| 12 | traefik（自建 helm） | `traefik` | deploy 2/2 Running（chart traefik 43.3.0／image v3.8.2）；另有 kube-system `rke2-traefik` DS 4/4（RKE2 內建，無 LB） | `traefik` svc endpoints 非空（2 pod × 8000/8080/8443）；IngressRoute 4 條存在 | `*.traefik.io` 全套（ingressroutes/middlewares/tlsstores…）＋ Traefik Hub CRDs 存在 | 🟡（svc type=LoadBalancer 但 **EXTERNAL-IP pending**：annotation `aws-load-balancer-type: external` 需 AWS LBC，而 LBC 未安裝——見 #13） |
| 13 | alb-controller（AWS Load Balancer Controller） | — | **未安裝**：無 LBC pod、無 `elbv2.k8s.aws` CRD | — | 無 | ⚪（repo `platform/alb-controller/manifests.yaml` 存在但未 apply；WORKPKG-BH 決策改用原生 ELBv2 API 建 ALB，非遺漏故障） |

## 三、其他觀測（非本包範圍，僅記錄）

| 項 | 狀態 |
|---|---|
| ebs-csi | controller 2/2、node DS 4/4 正常；`default/ebs-csi-driver-test` 舊測試 pod 仍 Pending（135m， FailedScheduling 類殘留） |
| efs-csi | controller 1/1、node DS 4/4 正常（新元件，順帶確認） |
| metrics-server | endpoints 非空，`kubectl top` 正常 |
| hwyuan-portal | `frontend-*` pod **ImagePullBackOff**（檢查當下 ~3 分钟前，另有 `ecr-probe-*` ContainerCreating）——他包正在部署中，非恢復失敗 |
| cert-demo | deploy 0/0（被缩零） |
| velero node-agent 日誌 | 07:20Z 曾有 API timeout／`no matches for velero.io/v1` warning（恢復初期 CRD 尚未就绪的瞬時現象）；近 5 分鐘日誌乾淨，pod 全 Running |

## 四、結論

1. **12 個先前安裝元件全數健在**：pod、endpoint、CRD 三層皆通過；无任何元件在節點重啟後丢失（helm release、kustomize 資源、CRD 皆隨 etcd 持久化存活）。
2. ** alb-controller 从未安装**（repo 有 manifests、cluster 無資源、無 CRD）——屬 WORKPKG-BH 的決策結果，不列入故障；其連帶影響是 traefik LoadBalancer svc 永遠 pending（無 LBC 認領 annotation）。
3. 兩個 🟡 注意項：SUC 無 Plan 資源（骨架）、loki-gateway 缩零；皆為既有狀態延续，非重啟造成。
4. API server readyz 全過、4 節點 Ready、資源水位健康。

詳細工作包記錄見 `docs/WORKPKG-EF.md`。
