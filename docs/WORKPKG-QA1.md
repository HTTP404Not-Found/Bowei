# WORKPKG-QA1｜集群清理優化（執行報告）

日期：2026-12-18｜執行者：QA1 sub-agent｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`

## 結果摘要

| 項目 | 動作 | 結果 |
|---|---|---|
| A. Completed pods | 删除 10 個（任務列 9 個＋多搵到 1 個 `pod-cleanup-29959500-6zzgh`） | ✅ 即場 0 個；新產 Completed 全部有 TTL 自動清 |
| A. CronJob TTL | gitops 5 個 CronJob 加 `ttlSecondsAfterFinished: 3600`＋1 個 live patch | ✅ 全部 live 確認 =3600 |
| B. kata-deploy DS | nodeSelector 加 `kvm: "true"`（gitops） | ✅ 5 pod → 2 pod（只係 KVM 兩台），慳 3×75m=225m CPU requests |
| C. img-compat ns | 無 ArgoCD app／無 owner → 删 ns | ✅ ns 已消失（9 pods 360m 釋放） |
| D. cluster-autoscaler | gitops 管（`platform-cluster-autoscaler` app）→ replicas 1→0 | ✅ live replicas=0（集群 0 ASG，autoscaler 無用途） |
| E. demo ns | 無 ArgoCD app／無 ownerReferences → 删 ns | ✅ ns 已消失（4 pods 50m＋僵嘅 HPA `whoami-hpa-test` 一併清走） |
| E. t-test ns | **有主人**：4 個 ArgoCD tenant apps（`test--by1-porttest`、`test--cc1-e2e-161023`、`test--cc1-stack-161023-web`、`test--cf1-n8n-bad`、`test--rz-pvc-check`），ns 由 Helm tenant chart 管理 | ⏸️ 保留，只報告 |
| F. rke2-traefik | 流量驗證完成（見下）→ **停手，未禁用** | ⚠️ 列未解決事項 |

## 改了哪些檔（git commit `a1eff77`，已 push origin/main，ArgoCD 已 sync 至该 revision）

repo：`/home/ubuntu/hwyuan/hwyuan-gitops`

1. `platform/kata-deploy/manifests/kata-deploy.yaml` — DS nodeSelector 加 `node-restriction.kubernetes.io/kvm: "true"`（保留 pool=shared）
2. `platform/pod-cleanup/cronjob.yaml` — ttl 3600
3. `platform/ecr-secret-refresh/cronjob.yaml` — ttl 3600
4. `platform/retention-purge/cronjob.yaml` — ttl 3600
5. `platform/velero/cred-refresh-cronjob.yaml` — ttl 3600
6. `platform/descheduler/manifests.yaml` — ttl 3600（helm-rendered 檔直接補；**helm re-render 會遺失**，chart values 無此選項，檔內已加註）
7. `platform/cluster-autoscaler/manifests.yaml` — `replicas: 0`＋註解（保留 manifests 以便日后接入 ASG）

Live-only patch（非 gitops）：
- `kube-system/cronjob rke2-security-responder` — ttl 3600（rke2 內建 CronJob，唔在 gitops；rke2 升級/重啟可能 revert，到時需喺 node config 處理）

## 验証（全部通過）

- **Pod 總數**：148 → 129（工作期間 CronJob 新產咗若干 pod；目前 4 個 Completed 全部自带 TTL，1 小時內自動消失）
- **kata-deploy**：2 pod，1/1 Running，正係兩台 KVM 節點 `ip-172-31-10-44`、`ip-172-31-6-23`；RuntimeClass `kata`／`kata-qemu-runtime-rs` 正常存在
- **CronJob TTL live 確認**：pod-cleanup／ecr-secret-refresh／retention-purge（三個都喺 `hwyuan-portal` ns）／velero-cred-refresh／descheduler 全部 =3600；`site-demo/hwyuan-status-check` 本身已有 ttl=600（非 gitops 管理，唔需要改）
- **ns 删除**：`img-compat`、`demo` 均 NotFound
- **Tenant app 不受影響**：`https://console.hwyuan.uk/` → **200**、`https://cloud.hwyuan.uk/` → **200**、`https://cloud.hwyuan.uk/status` → **200**、`https://admin.hwyuan.uk/` → 302（正常登入 redirect）
- **Node allocated（此後）**：0-41 cpu 57%／30-184 42%／38-199 55%（各慳 75m kata）；10-44 84%、6-23 80%（KVM 節點保留 kata-deploy）；全集群 requests ≈ 10.45 CPU / 11.8GB mem
- **ArgoCD**：7 個相關 app 全部 Synced 至 `a1eff77`（`platform-velero` 顯示 OutOfSync，但**喺改動前基線已经係 OutOfSync**，且 target revision = live revision = a1eff77，cred-refresh ttl 已生效；屬既存状况，非本次造成）

## F. rke2-traefik 流量驗證證據（點解确认 traefik ns 係主力）

- **公開流量路徑全部行 traefik ns**：
  - `console.hwyuan.uk`／`admin.hwyuan.uk` → ALB `hwyuan-console-alb` → TG 節點 NodePort **30091** → traefik ns pod
  - `cloud.hwyuan.uk`／`*.apps.hwyuan.uk` → NLB `hwyuan-apps-nlb` → TG 節點 NodePort **30091/30879** → traefik ns pod
  - NodePort 30091/30879 屬於 `traefik/traefik` LoadBalancer svc（selector `instance=traefik-traefik`）→ 只去 traefik ns pod
- **rke2-traefik（kube-system DS）**：svc 係 ClusterIP、無任何 external LB 指向佢；佢嘅 hostPort 80/443 冇任何 LB target 用到
- ALB 有一個 TG `hwyuan-admin-traefik-tg` 直打 `172.31.8.178:8443` — 呢部係 **traefik-admin pod（hostNetwork）喺 control-plane 節點**，唔係 rke2-traefik
- 兩套 controller 都 watch IngressRoute/Ingress（dual-control），但实际入口淨係 traefik ns

## 未解決事項（F 停手原因＋其他發現）

1. **F 冇執行**（`disable: [rke2-traefik]`）：虽然證據确认 traefik ns 係主力，但：
   - 禁用需要改 6 個節點 `/etc/rancher/rke2/config.yaml` ＋重啟 rke2；**control-plane 得 1 台**（ip-172-31-8-178），重啟嗰下 API server 會短暫不可用
   - 集群有平行包正在跑（kata-deploy manifest 註解話「平行包正在 kata 實測」），重啟節點可能打斷佢哋
   - rke2-traefik hostPort 80/443 有冇集群內部直連節點 IP 嘅消費者，無法完全排除
   - 收益極低：6 pod 全部 0 CPU requests
   - **建議**：喺沒有平行任務嘅窗口，逐台節點（先 agent 後 server）加 `disable: [rke2-traefik]` ＋重啟，每步後 curl console/cloud 验证
2. **既存异常（非本次造成，建议跟進）**：
   - `k8s-traefik-traefik-c783491c35` ELB（traefik ns LoadBalancer 自動建嘅）4 個 target **全部 unhealthy**——DNS 冇用佢，屬死咗嘅 LB，可考慮删 svc 或修健康檢查
   - ALB TG `hwyuan-console-tg-http`（節點 30090）4 個 target 全部 unhealthy，30090 冇 svc 對應——疑遺留配置
   - `ip-172-31-30-184` 喺 NLB/ALB 兩個 TG 都 unhealthy（42% cpu，節點本身 Ready）
   - `platform-velero` ArgoCD app 基線已 OutOfSync
   - 集群 0 ASG → 而家冇 autoscaling；`ip-172-31-8-178`（CP）cpu requests 98%、`ip-172-31-10-44` memory requests 102%（超訂），容量要留意
3. **velero `kopia-maintain`**：係 Velero Schedule 产生嘅 Job（唔係 CronJob），Velero Schedule 唔支援 ttl——嗰個 Completed pod 已手動删，未来会持續積存，需喺 Velero schedule 層面處理（或靠 pod-cleanup CronJob 清）
4. **descheduler ttl 註**：喺 helm-rendered `manifests.yaml` 直接補咗 ttl；下次用 helm template 重渲染時會遺失，要补返（檔內已加註）

## 不做（按要求，另需問）

logging／EFS／velero node-agent／descheduler（descheduler 只加咗 ttl，冇郁佢嘅配置）