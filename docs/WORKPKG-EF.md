# 工作包 EF：恢復後元件健康總檢查（全 12 元件 pod／CRD／endpoint）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16 15:20–15:30（CST）
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`），kernel `7.0.0-1021-aws`；control-plane 1 台（ip-172-31-8-178）＋worker 3 台，全節點 Ready
- KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
- 前置／關聯工作包：BL、BS（velero）、BZ、BW（nvidia／GNP）、BM（ESO／argocd CRD）、AU（ebs-csi／metrics-server／kyverno／argocd 安裝）、BF（kyverno 副本修復）、AZ（opencost／descheduler）
- 範圍：只寫本檔（新檔）＋`lab/POST-RECOVERY-HEALTH.md`（新檔）
- 限制遵守：**全程唯讀**（get／describe／logs／top／`--raw='/readyz'`）；未刪除或搬移任何檔案；未修改任何資源；同一步驟失敗 3 次即停手（本次無任何步驟失敗）；所有輸出不含任何金鑰或 token

## 一、結論摘要

| 項 | 結果 |
|---|---|
| 12 元件全數健在 | **PASS**：monitoring、loki、opencost、velero、kyverno、argocd、SUC、kata-deploy、nvidia、ESO、descheduler、traefik 的 pod／endpoint／CRD 三層全數檢查通過，節點重啟後无一丢失 |
| alb-controller | **从未安装**（⚪ 非故障）：cluster 無 LBC pod、無 `elbv2.k8s.aws` CRD；repo `platform/alb-controller/manifests.yaml` 存在但未 apply，WORKPKG-BH 已決策改用原生 ELBv2 API 建 ALB |
| API server 健康 | `readyz check passed`（verbose 輸出無任何 failure 項） |
| 節點健康 | 4/4 Ready；`kubectl top nodes` CPU 22–45%、Mem 39–61% |
| 重啟後穩定度 | 所有元件 pod 於 15:22 CST 前後完成最後一次 restart（恢复瞬间），之後無新 restart、无 CrashLoopBackOff |
| 注意項（🟡） | ① SUC 僅骨架（Plan 資源 0 筆）② loki-gateway deploy 缩零（replicas 0/0）③ traefik LoadBalancer svc EXTERNAL-IP pending（無 LBC 認領，属 #alb-controller 未安裝的連帶現象）④ velero `daily-backup` schedule 建立後尚未到 03:00 UTC 触发时间（lastBackup 空，屬預期） |

總表全文見 `lab/POST-RECOVERY-HEALTH.md`（本檔為工作包執行記錄，該檔為交付總表）。

## 二、執行步驟與證據

### 2.1 底層狀態（步驟 1–2）

```
$ kubectl get nodes -o wide
4 節點全 Ready；AGE 11h（物件建立 2026-12-15T19:30–19:31Z）；kernel 7.0.0-1021-aws（新 kernel，即重啟/重建後）
$ kubectl get --raw='/readyz?verbose'
readyz check passed
$ kubectl top nodes
4 節點皆有數據（CPU 22–45%／Mem 39–61%）→ metrics-server 链路正常
```

### 2.2 全叢集 pod 盤點（步驟 3）

- 非 Running／Completed 的 pod 僅 3 個，皆不屬 12 元件：
  - `default/ebs-csi-driver-test` Pending（135m 前舊測試殘留）
  - `hwyuan-portal/frontend-*` ImagePullBackOff（檢查當下他包正在部署，3m 前新建）
  - `kube-system/rke2-coredns-*-autoscaler-*` Error → 已被取代，新 pod 1/1 Running（Deployment 1/1 available）
- 12 元件所有 pod 狀態：全 Running（明细見總表）。

### 2.3 逐元件三層檢查（步驟 4–8）

| 元件 | Pod | Endpoint | CRD |
|---|---|---|---|
| monitoring | prometheus sts 1/1（pod 2/2）、alertmanager 1/1、grafana 1/1（pod 3/3）、operator、kube-state-metrics、node-exporter DS 4/4 全 Running | prometheus `10.42.1.254:9090`、grafana `:3000`、alertmanager `:9093`、ksm、operator、node-exporter×4 全非空 | `monitoring.coreos.com` 全套；48 條 rules/smon/pmon |
| loki | sts `loki` 1/1、pod `loki-0` 2/2 Running（chart loki-7.7.0／app 3.6.11） | loki `10.42.3.242:3100,9095` 非空；**loki-gateway `<none>`（deploy replicas=0/0，缩零屬現況設定）** | 無自有 CRD |
| opencost | deploy 1/1、pod 2/2 Running；helm `opencost` rev3 deployed（2.5.36／1.121.5） | `10.42.3.222:8081,9003,9090` 非空 | 無 |
| velero | server 1/1；node-agent DS **4/4**；BSL `default` **Available**（last validated 15s 前）；VSL 存在；schedule `daily-backup` Enabled；`bs-demo-backup`／`bs-src-backup` 皆 Completed（06:41–06:43Z） | velero `10.42.4.11:8085` 非空 | `*.velero.io` 實測 **13 個**（BS 文件記 14，以本次實測為準） |
| kyverno | admission **2/2**、background 1/1、cleanup 1/1、reports 1/1 全 Running（BF 修復維持）；3 個 hook pod Completed | `kyverno-svc` **2 IP 非空**；webhook configurations 14 個 | `*.kyverno.io` 全套；policies 6 條 |
| argocd | 7 pods 全 Running（server／repo-server／application-controller sts／applicationset-controller／dex／redis／notifications） | 隨 pod Running 非空 | `applications/applicationsets/appprojects.argoproj.io` 存在；Application 0 筆（bootstrap 未跑，已知狀態） |
| SUC | deploy 1/1 Running（`rancher/system-upgrade-controller:v0.14.2`） | controller svc 隨 pod 非空 | `plans.upgrade.cattle.io` 存在；**Plan 0 筆（骨架）** |
| kata-deploy | DS `kata-deploy` **4/4 Ready**（kube-system） | —（DS 無 svc） | RuntimeClass `kata`、`kata-qemu-runtime-rs` 存在 |
| nvidia | DS `nvidia-device-plugin-daemonset` 存在，DESIRED=0（nodeSelector `hwyuan.uk/node-class=gpu`，無 GPU 節點屬預期，與 BW 結論一致） | — | RuntimeClass `nvidia`、`nvidia-experimental` 存在 |
| ESO | controller／webhook／cert-controller 各 1/1 Running | webhook `10.42.1.248:10250` 非空 | `*.external-secrets.io` **25 個**；ES／SecretStore CR 0 筆 |
| descheduler | CronJob（`*/2 * * * *`）Active、last schedule 16s 前；近期 3 job 全 Completed | — | 無 |
| traefik | deploy 2/2 Running（chart 43.3.0／image v3.8.2）；kube-system `rke2-traefik` DS 4/4（RKE2 內建） | `traefik` svc endpoints 非空；IngressRoute 4 條 | `*.traefik.io` ＋ Traefik Hub CRDs 全套 |
| alb-controller | **無 pod** | — | **無 `elbv2.k8s.aws` CRD** → 从未安装 |

### 2.4 交叉查證（步驟 9）

- **helm release 盤點**：`opencost`（rev3 deployed）與全套 `rke2-*`（canal／coredns／metrics-server／runtimeclasses／security-responder／snapshot-controller／traefik×2／gateway-api-crd）皆 deployed；loki 與 traefik（自建）以 kustomize/manifest 方式部署（labels 帶 helm 資訊但無同名 release），不影響存活判斷。
- **velero 凭証**：恢复後（06:41Z）两個 backup 仍 Completed → voclabs 臨時凭証当时有效；`daily-backup` 排程 03:00 UTC 尚未到下一次触发时间。node-agent 07:20Z 曾有 `no matches for velero.io/v1`／API timeout warning（恢复初期 CRD 尚未就緒的瞬時現象），近 5 分鐘日誌乾淨。
- **traefik LB pending 根因**：svc annotation `aws-load-balancer-type: external`＋`aws-load-balancer-nlb-target-type: ip` 是給 AWS LBC 的訊號，但 LBC 未安裝（與 WORKPKG-BH/DJ 記載一致：`platform/alb-controller/` 未 apply、無 OIDC provider → IRSA 不可用）。 Events 無 sync failure（無 controller 認領，故無事件）。
- **webhook 鎖死風險**：kyverno（failurePolicy=Fail 之 webhook 正常服務，endpoints 非空）與 ESO（3 個 validating webhook，endpoints 非空）皆未造成寫入锁死；本包所有唯讀指令正常，且他包正在成功部署（hwyuan-portal pod 新建中）。

## 三、未解決事項

1. **loki-gateway 缩零**（replicas 0/0）：不影響 loki 主體（sts 1/1 Running），但经 gateway 的查詢路徑不存在；若非刻意設定需確認來源（属其他工作包決策范围，本包不改）。
2. **SUC 無 Plan**：骨架已裝但無 upgrade 計畫，CI gate／server→agent 順序控制未實作（與 WORKPKG-Q 結論一致，留待后续工作包）。
3. **alb-controller 未安裝**：traefik LoadBalancer svc 因此永遠 pending；若需外部入口，需決策（裝 LBC＋OIDC／IRSA，或維持原生 ELBv2 API 路线，或改 NodePort＋既有 ALB）。
4. **velero 临时凭証逾期風險**：voclabs session 凭証逾期後 `daily-backup` 會失敗，需更新 `cloud-credentials` secret（BS 已記，本包確認排程尚未触发過）。
5. **velero CRD 計數差异**：BS 文件記 14 個，本次實測 13 個 `*.velero.io` CRD——差异未深查（可能為文件筆數誤或含 VSL 相關計數方式不同），不影響可用性。
   - 【WORKPKG-GT 加註（2026-12-16）】已查清：實測為 **13** 個 `*.velero.io` CRD（含 VSL CRD），「14」為文件筆數誤差；核對過程與結論詳見 `WORKPKG-FZ.md`（BL-041）。`lab/VELERO-TEST.md` 已同步更正為 13。
6. **旧殘留**：`default/ebs-csi-driver-test` Pending pod（135m）属他人測試資源，依「不得刪除」規則未動。
