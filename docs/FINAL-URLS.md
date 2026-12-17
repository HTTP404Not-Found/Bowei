# FINAL-URLS — 對外端點健康總表

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

> 〔WORKPKG-MP 註記（2026-12-16）〕本檔主體為 **traefik（podAntiAffinity＋nodeAffinity 排除 control-plane、control-plane taint）、frontend 重建、backend v5、admin/console TG 注册 6-23** 等變更後之再量測（WORKPKG-MP，18:05–18:12 CST）。前次 WORKPKG-EC 量測（15:20–15:28）保留於文末歷史紀錄節。NodePort 因第 5 節點加入由 4×4＝16 組扩為 **5×4＝20 組**；端點檢查總數由 23 項扩為 **27 項**（5 網域＋20 NodePort＋2 LB 直連），另加辅助診斷（TLS／:6443／Cognito／TG 健康）。

> 量測時間：2026-12-16 18:05–18:12 CST（Asia/Taipei，本輪变更后再量測）
> 量測方式：`curl -sk -o /dev/null -w "%{http_code}"`（--connect-timeout 5～6、--max-time 15～20）＋ TCP `/dev/tcp` 探測＋`kubectl get nodes`＋`aws elbv2 describe-target-health`（唯讀）。
> 工作包：`docs/WORKPKG-MP.md`（前次：`docs/WORKPKG-EC.md`、離線量測 `docs/WORKPKG-DH.md`，見文末歷史紀錄）。
> 節點公網 IP（5 台，`aws ec2 describe-instances` 權威值）：control 16.147.49.51、worker-1 54.184.57.55、worker-2 34.212.27.127、worker-3 44.243.159.68、worker-kvm 184.35.219.188。

## 結論（一句話）

**变更後全數端點健康**：console/admin/whoami.apps 三個網域端點全部正常回應（200/302/308/301 如設計），且 **backend v5 生效——`/api`（308 導向後）與 `/healthz` 由前次之 404 改為 200 JSON**（`{"status":"ok","version":"0.1.0"}`）；5 節點 × 4 NodePort 共 20 組全 HTTP 200（含新節點 worker-kvm）；ALB/NLB 直連如設計；5 節點全 Ready；TLS 憑證有效至 2027-07-02；4 個 TG 全含 6-23 且 healthy 數符合 ETP=Local 預期。

## 1. DNS 解析

| 網域 | 解析結果 |
|---|---|
| console.hwyuan.uk | CNAME → `hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`（54.188.96.136、100.20.9.34、32.191.238.79） |
| admin.hwyuan.uk | CNAME → 同一顆 ALB |
| whoami.apps.hwyuan.uk | A → NLB（**現為 2 個 IP**：32.184.216.21、54.149.126.20；前次快照之 54.188.250.23 已不在，NLB IP 會變動，屬正常） |

- `apps.hwyuan.uk` 無 DNS 記錄（解析失敗）——既有狀態，非本輪引入（WORKPKG-JW §2.4 同結論）。

## 2. HTTPS／HTTP 網域端點（5 項＋1 輔助）

| # | URL | 結果 | 備註 |
|---|---|---|---|
| 1 | `https://console.hwyuan.uk/` | **200** | ALB 存活、後端健康；TLS 憑證 CN=console.hwyuan.uk，notAfter 2027-07-02 |
| 2 | `https://console.hwyuan.uk/api/` | **308** →（follow 後 **200**） | 308 導向 `/api`（無尾斜線）；**backend v5 生效：`/api` 本體由前次 404 改為 200 JSON `{"status":"ok","version":"0.1.0"}`** |
| 3 | `https://admin.hwyuan.uk/` | **302** | 導向 Cognito OAuth（`hwyuan-operators.auth.us-west-2.amazoncognito.com`），符合 WORKPKG-BH 設計；Cognito 端點本身回 200 |
| 4 | `https://whoami.apps.hwyuan.uk/` | **200** | NLB 兩個 IP :443 皆可達（54.149.126.20 实测 `--resolve` 亦 200） |
| 5 | `http://whoami.apps.hwyuan.uk/` | **301** | 導向 `https://whoami.apps.hwyuan.uk/`（HTTP→HTTPS 轉址如設計） |
| 附 | `https://console.hwyuan.uk/healthz` | **200** | 辅助诊断：backend v5 生效（前次 404），回 200 JSON |

## 3. NodePort（5 節點 × 4 連接埠，HTTP，共 20 組）

| 節點 | 公網 IP | :30080 (demo/nginx) | :30081 (demo/whoami) | :30082 (site-demo/hwyuan-site) | :30090 (hwyuan-portal/frontend) |
|---|---|---|---|---|---|
| control | 16.147.49.51 | 200 | 200 | 200 | 200 |
| worker-1 | 54.184.57.55 | 200 | 200 | 200 | 200 |
| worker-2 | 34.212.27.127 | 200 | 200 | 200 | 200 |
| worker-3 | 44.243.159.68 | 200 | 200 | 200 | 200 |
| worker-kvm | 184.35.219.188 | 200 | 200 | 200 | 200 |

- **20 個 NodePort 全 HTTP 200**（新增 worker-kvm 4 組；與 WORKPKG-GX／JW 叢集內 20/20 結果一致，本輪為公網侧复驗）。
- control :6443（kube-apiserver）**TCP OPEN**；`kubectl get nodes` → **5 節點全 Ready**（v1.37.3+rke2r1）。

## 4. 負載平衡器 DNS 直連（2 項）

| # | URL | 結果 | 備註 |
|---|---|---|---|
| 26 | `https://hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com/` | **200** | ALB 本體存活、後端健康 |
| 27 | `https://hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com/` | **404** | NLB 可達（TCP 層通）；404 属無 SNI/Host 匹配之預設回應，經網域名稱存取（#4）為 200 |

## 5. Target Group 健康（本輪 admin/console TG 注册 6-23 之验証，唯讀）

| TG | healthy | 明細 |
|---|---|---|
| `hwyuan-admin-tg`（:30091） | **2/4** | 38-199、6-23 healthy；0-41、30-184 unhealthy（Target.Timeout）——ETP=Local 下無本地 traefik pod 之預期狀態（WORKPKG-JW 決策保留） |
| `hwyuan-console-tg-http`（:30090） | **4/4** | 全 healthy（含 6-23，JW 注册継続生效） |
| `hwyuan-traefik-80`（:30879→30091 路径见 JW） | **2/4** | 6-23、38-199 healthy；0-41、30-184 unhealthy（Target.FailedHealthChecks）——同上預期 |
| `hwyuan-traefik-443` | **2/4** | 同上 |

- 4 個 TG 全部含 `172.31.6.23`（JW 兩筆注册＋GU 兩筆注册均継続生效）。

## 6. 關聯環境狀態（診斷證據）

- `kubectl get nodes` → ip-172-31-0-41／-30-184／-38-199／-6-23／-8-178 **5 節點全 Ready**（v1.37.3+rke2r1）；control-plane 節點（8-178）带 `node-role.kubernetes.io/control-plane:NoSchedule` taint，4 台 worker 无 taint。
- **traefik 本轮变更验証**：`traefik` deployment（replicas=2、available=2）具 `podAntiAffinity`（requiredDuringScheduling、topologyKey=hostname）＋ `nodeAffinity`（排除 control-plane）；兩 pod 分別於 6-23 与 38-199（`traefik-7d89667969-9sw9h`／`-mgwm5`，各 Running、0 重啟）；Service `traefik` LoadBalancer、ETP=Local。
- **backend v5 验証**：`hwyuan-portal/backend`（gen=8、1/1 Ready、pod 16:23 CST 起、0 重啟）；`/api` 与 `/healthz` 回 200 JSON（前次 EC 量測時均 404）——**路由层問題已修复**。frontend 重建後 `frontend-86855d99c9-4nzc6` Running、0 重啟。
- Cognito（admin 登入端）→ 200。
- 本機對外出口正常，排除量測端問題。
- 量測时程：18:05–18:12 CST，晚於 JW TG 注册（~17:30）与 backend/frontend 重建（16:23／16:34 CST 起）。

## 判定

| 端點群組 | 狀態 |
|---|---|
| console ALB（含憑證） | 🟢 200 健康 |
| admin ALB → Cognito 302 | 🟢 如設計 |
| apps NLB＋whoami.apps | 🟢 200／301 如設計 |
| console `/api`、`/healthz` | 🟢 **200（backend v5 修复，前次为 404）** |
| 5 節點 NodePort（20 組） | 🟢 全 200 |
| kube-apiserver :6443 | 🟢 可達、5 節點 Ready |
| 4 個 TG（含 6-23） | 🟢 healthy 數符合 ETP=Local 預期 |

**備註**：#27 NLB 直連回 404 為無 Host 匹配之預期行為，不影響端點健康判定；admin/traefik TG 之 0-41／30-184 unhealthy 属 ETP=Local 預期（無本地 traefik pod），保留注册、pod 排回即自動恢复（JW 決策）。

---

## 歷史紀錄：2026-12-16 15:20–15:28 恢复後量測（WORKPKG-EC，已被上方 MP 再量測取代）

前次（EC）量測時 Lab 刚恢复、尚為 4 節點：console/admin/whoami.apps 三個網域端點全部正常回應（200/302/308 如設計），4 節點 × 4 NodePort 共 16 組全 HTTP 200，kube-apiserver :6443 可達、4 節點全 Ready，TLS 憑證有效至 2027-07-02。當時 `https://console.hwyuan.uk/api/` 308 導向 `/api`（無尾斜線）後本體回 404、`/healthz` 亦 404（属路由層行為，非 ALB 故障）；NLB DNS 直連回 404（TCP 通、無 Host 匹配之預期回應）。当时 whoami.apps 解析为 3 個 NLB IP（32.184.216.21、54.188.250.23、54.149.126.20）。详细过程见 `docs/WORKPKG-EC.md`。

EC 時之節點公網 IP：control 16.147.49.51、worker-1 54.184.57.55、worker-2 34.212.27.127、worker-3 44.243.159.68（worker-kvm 184.35.219.188 其時刚加入、未列入 NodePort 表）。

## 歷史紀錄：2026-12-16 15:05–15:12 離線量測（WORKPKG-DH，已被上方恢复後量測取代）

前次量測時 Lab 帳號憑證遭撤銷（`voc-cancel-cred`）、4 節點舊公網 IP（44.251.163.29 等）全部 NodePort FILTERED、NLB 不可達、僅 console ALB 存活但後端 502/504、admin 回 403 佔位。Lab 重置後新環境之完整量測見本文件上方各節；詳細重建過程見 `lab/RECOVERY.md`、`lab/RECOVERY2.md` 與 `docs/WORKPKG-DQ.md`。
