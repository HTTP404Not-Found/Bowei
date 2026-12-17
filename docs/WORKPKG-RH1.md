# WORKPKG-RH1｜修 RB 探查出的叢集端問題

- 日期：2026-12-17（CST）
- 依據：`docs/WORKPKG-RB-RECOVERY.md` 根因①②③
- 環境：RKE2 5 nodes（us-west-2）、ArgoCD GitOps（git-source ns 之 in-cluster git daemon）、KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`（SSM tunnel）

## 結果摘要

| # | 問題 | 結果 |
|---|------|------|
| ① | whoami CrashLoop（sysbox drop-in 覆蓋 `enable_unprivileged_ports=false`） | ✅ 已修；2/2 pods Running 1/1 |
| ② | traefik 無憑證（自簽 TRAEFIK DEFAULT CERT） | ✅ Let's Encrypt `*.apps.hwyuan.uk` 已簽發並由 traefik 服務；`curl`（無 `-k`）→ HTTP 200 |
| ③ | NLB TG 只 2/4 healthy | ✅ 兩條 TG 均 4/4 healthy（traefik replicas 2→4） |

---

## ① whoami CrashLoop（sysbox drop-in）

### 根因確認
worker-kvm（ip-172-31-6-23）的 containerd drop-in
`/var/lib/rancher/rke2/agent/etc/containerd/config-v3.toml.d/10-sysbox.toml`
（WORKPKG-LD 裝 sysbox 時留下）把 `enable_unprivileged_ports`／`enable_unprivileged_icmp` 覆蓋成 `false`，
壓過 RKE2 主 config（`config.toml` 第 19–20 行預設 `true`，drop-in 經 `imports` 載入）。
pod netns 的 `ip_unprivileged_port_start` 因此留在 1024 → whoami 綁 :80 失敗（`bind: permission denied`）。

### 修復步驟
1. SSM 遠端指令（i-0eacd984ee9376403）：drop-in 內 `enable_unprivileged_ports = false → true`、`enable_unprivileged_icmp = false → true`（sysbox runtime handler 註冊保留不動）。
2. `systemctl restart rke2-agent`（連帶重啟 containerd）→ agent `active`。

### 關鍵發現（兩個）
- **既有 sandbox 不會因 containerd 重啟而重建**：重啟後實測 whoami sandbox netns 仍是 `ip_unprivileged_port_start=1024`（sysctl 在 sandbox 建立時寫入 netns）。必須讓 pod 重建（新 sandbox）才吃到新配置。
- **rollout deadlock**：whoami deployment 是 required `podAntiAffinity`（按 hostname）＋ `replicas: 2`，而 `node-restriction…/pool=shared` 只有 2 個節點（worker-3、worker-kvm）。預設 `maxSurge: 25%`（無條件進位→1）導致新 RS（rev5，含 BL-017 的 `runAsNonRoot: false`）的 surge pod 永遠被舊 RS pod 的 anti-affinity 擋死 → Pending 30+ 分鐘、rollout 卡住。

### GitOps 修復（解 deadlock＋讓 pod 重建）
`platform/test-app/deployment.yaml` 新增：

```yaml
strategy:
  type: RollingUpdate
  rollingUpdate:
    maxSurge: 0
    maxUnavailable: 1
```

ArgoCD（app `platform-test-app`，automated+selfHeal）sync 後：舊 RS pod 先退出 → 新 pod 排程到釋出的節點 → **新 sandbox 拿到 `port_start=0`** → :80 繫結成功。

### 驗證
- `whoami-dd9d86bdb-8plrm` Running 1/1 @ ip-172-31-6-23（worker-kvm，原本 crashloop 的節點）
- `whoami-dd9d86bdb-hfpjl` Running 1/1 @ ip-172-31-0-41（worker-3）
- deployment：`replicas=2 ready=2 updated=2 available=2`；endpoints 2 個；ArgoCD `platform-test-app` Synced＋Healthy
- CrashLoopBackOff pod（`whoami-58576d7457-4fzg5`）已隨 rollout 消失

---

## ② traefik TLS（`*.apps.hwyuan.uk`）

### DNS provider 決策（與任務敘述不同之處）
任務原定 Cloudflare DNS-01，但實測 `apps.hwyuan.uk` 已委派至 **Route 53**（NS＝`awsdns-*`；hosted zone `Z02622313PJERHS2R12NW`，與 RB 檔案一致）。Cloudflare token 對該子域無權威，故改用 **lego `--dns route53`**（憑據走 Vocareum 重新整理後的臨時 AWS 憑據，僅經環境變數傳遞、未落盤未列印）。

### 簽發
- 工具：lego v5.10.3（主機無 certbot/acme.sh；`~/letsencrypt/renewal/npm-*.conf` 為舊殘留、live 目錄不存在，不可復用）
- 命令：`lego run --domains apps.hwyuan.uk --domains '*.apps.hwyuan.uk' --dns route53 --accept-tos`
- 結果：Let's Encrypt 生產憑據，SAN＝`*.apps.hwyuan.uk`＋`apps.hwyuan.uk`，有效期至 **2027-03-16**
- 備份：`~/hwyuan/lab/tls/lego-apps/`（目錄 700、檔案 600，含 accounts＋certificates；金鑰內容未寫入任何檔案）

### Traefik 掛載方式（實測結論）
- 先把 secret 建在 `traefik` ns → **實測不會被服務**（仍自簽）：Traefik 只載入了被路由引用的憑據，不會自動把任意 `kubernetes.io/tls` secret 當 default cert。
- 正解：secret 建在 **IngressRoute 所在 ns（test-app）**＋IngressRoute 引用：
  - `kubectl -n test-app create secret tls apps-hwyuan-uk-tls …`（kubernetes.io/tls）
  - `platform/test-app/ingressroute.yaml` 的 whoami IngressRoute 新增 `spec.tls.secretName: apps-hwyuan-uk-tls`（GitOps commit）
  - traefik ns 內未被引用的那份 secret 已刪除（避免混淆）
- Traefik ClusterRole 已有 secrets get/list/watch 許可權，無需改動。

### 驗證
- `curl https://whoami.apps.hwyuan.uk/`（**無 `-k`**）→ `HTTP=200`、TLSv1.3/HTTP2
- 憑據：`subject: CN=*.apps.hwyuan.uk`、`issuer: Let's Encrypt`、SAN 匹配 `whoami.apps.hwyuan.uk`、expire 2027-03-16
- 響應體為 whoami pod（`Hostname: whoami-dd9d86bdb-8plrm`）→ 全鏈路 NLB→traefik→whoami 打通

### 續期（90 天）
```bash
# 需先重新整理有效 AWS 憑據（awslab-sync）；憑據/帳戶目錄在 ~/hwyuan/lab/tls/lego-apps
lego --path ~/hwyuan/lab/tls/lego-apps renew --domains apps.hwyuan.uk --domains '*.apps.hwyuan.uk' --dns route53
kubectl -n test-app create secret tls apps-hwyuan-uk-tls \
  --cert=~/hwyuan/lab/tls/lego-apps/certificates/apps.hwyuan.uk.crt \
  --key=~/hwyuan/lab/tls/lego-apps/certificates/apps.hwyuan.uk.key \
  --dry-run=client -o yaml | kubectl apply -f -
```

### 遺留（不在本包範圍）
- `grpc-example` IngressRouteTCP 仍 `tls: {}`（自簽）；萬用憑據已覆蓋 `grpc.apps.hwyuan.uk`，後續可改掛同一 secret。
- ACM 的 `*.apps.hwyuan.uk` 憑據仍是孤兒（NLB listener 為 TCP passthrough，未用 ACM 終結）；可刪除或留供後續 TLS 終結方案，未動。

---

## ③ NLB TG health（2/4 → 4/4）

### 決策：加 replicas 而非改 ETP=Cluster
`externalTrafficPolicy: Local` 是 **BL-013 的刻意設計**（搭配 NLB TG `preserve_client_ip=true` 保留客戶端 IP，values.yaml 內有 live-verified 記錄）。改 Cluster 會破壞客戶端 IP 保留。
改為 **traefik replicas 2→4**：deployment 已有 required podAntiAffinity（每節點 1 pod）＋ nodeAffinity 只排除 control-plane → 4 個 worker 節點各 1 pod → ETP=Local 下 4 個註冊節點 IP 全部透過健康檢查，**同時保留客戶端 IP**。

### GitOps 變更
- `platform/traefik/values.yaml`：`deployment.replicas: 2 → 4`（含注釋）
- `platform/traefik/manifests.yaml`：`spec.replicas: 2 → 4`（含注釋；此檔為 ArgoCD 實際套用來源）

### 驗證
- traefik deployment：`replicas=4 ready=4`，4 pod 分屬 4 個 worker（172.31.0.41／30.184／38.199／6.23）
- `hwyuan-traefik-443` TG：**4/4 healthy**（172.31.0.41、172.31.6.23、172.31.30.184、172.31.38.199）
- `hwyuan-traefik-80` TG：**4/4 healthy**
- ArgoCD `platform-traefik`：Synced；HEALTH=Progressing 僅來自 `Service/traefik`（LoadBalancer 形態、NLB 為外部資源非 CCM 管理，`status.loadBalancer` 不回填——既有現象，非本次變更造成）；`Deployment/traefik`=Healthy（4/4 ready/updated/available，obsGen=gen）
- 注：2 個 traefik pod 曾於 17:11 UTC（rke2-agent/containerd 重啟時）各 restart 1–3 次（exit 255/Unknown），其後無新增重啟

---

## 變更清單

### Git repo（git-source ns，bare repo，branch `main`）
| commit | 內容 |
|--------|------|
| `8503f4c` | traefik replicas 2→4（values.yaml＋manifests.yaml）；whoami strategy maxSurge=0/maxUnavailable=1（deployment.yaml） |
| `1f857ad` | whoami IngressRoute 加 `tls.secretName: apps-hwyuan-uk-tls`（ingressroute.yaml） |

注：git daemon 未開 receive-pack（git protocol 只讀），變更經 pod 內 `git clone /git/hwyuan-gitops.git → commit → push origin main` 完成；ArgoCD 以 sync operation 觸發（fetch-by-SHA 不受 daemon 支援，sync 用 branch HEAD）。
本地 mirror `~/hwyuan/hwyuan-gitops/` 已同步這 4 個檔。

### 節點（worker-kvm，經 SSM）
- `/var/lib/rancher/rke2/agent/etc/containerd/config-v3.toml.d/10-sysbox.toml`：`enable_unprivileged_ports`／`enable_unprivileged_icmp` `false → true`
- `systemctl restart rke2-agent`

### Kubernetes
- secret `test-app/apps-hwyuan-uk-tls`（kubernetes.io/tls，LE 憑據）

### 本機檔案
- `~/hwyuan/lab/tls/lego-apps/`：lego 帳戶＋憑據備份（700/600 許可權）
- `docs/WORKPKG-RH1.md`：本檔案
- 未改 `STATUS-MATRIX.md`；未寫入任何金鑰內容

---

## 驗證總表

| 專案 | 目標 | 實測 | 透過 |
|------|------|------|------|
| whoami pods | Running 1/1 | 2/2 Running 1/1（含 worker-kvm） | ✅ |
| whoami endpoints | 2 | `10.42.1.225:80, 10.42.2.233:80` | ✅ |
| ArgoCD test-app | Synced/Healthy | Synced/Healthy @ `1f857ad` | ✅ |
| HTTPS 憑據 | 有效（非自簽） | CN=`*.apps.hwyuan.uk`、issuer=Let's Encrypt、至 2027-03-16 | ✅ |
| `https://whoami.apps.hwyuan.uk/` | 200（無 `-k`） | HTTP=200、TLSv1.3 | ✅ |
| NLB TG 443 | 4/4 healthy | 4/4 healthy | ✅ |
| NLB TG 80 | 4/4 healthy | 4/4 healthy | ✅ |
| traefik replicas | 4/4 Ready | 4/4（每 worker 1 pod） | ✅ |

## 遺留／建議
1. **sysbox drop-in 保留**（只改兩個布林值）：sysbox runtime handler 註冊未動；若確認不再需要 sysbox，可整體移除該 drop-in 並再重啟 rke2-agent（建議先確認 WORKPKG-LD 相關用途）。
2. **whoami `maxSurge: 0`**：後續模板變更會先降 1 個 pod（test app 可接受）。若要零中斷＋2 replicas，需第 3 個 `pool=shared` 節點或把 anti-affinity 改 preferred。
3. **憑據續期**：2027-03-16 到期；建議納入既有 renew 機制（命令見②）。lego 帳戶目錄在 `~/hwyuan/lab/tls/lego-apps`，scratch 目錄裡的臨時副本可棄。
4. **traefik 4 replicas 資源**：container 無 requests/limits（`resources: null`），traefik 本體輕量，4 副本對 2CPU/8GB worker 無壓力；但若未來加 sidecar（如 otel）需重估。
5. git daemon 若需直接 push，可加 `--enable=receive-pack`（本次未改，走 pod 內 file push 已足夠）。