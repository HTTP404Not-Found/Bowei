# WORKPKG-JW：5 節點 TG／健康／容量收尾＋WORKPKG-JW.md

> 日期：2026-12-16（Asia/Taipei）
> 執行者：Hermes subagent（工作包 JW）
> 上游參考：`docs/WORKPKG-GV.md`（TG 未含 6-23 預警）、`docs/WORKPKG-GU.md`（已注册 6-23 至 traefik-80/443）、`docs/WORKPKG-GX.md`（NodePort 20/20、taint）、`docs/WORKPKG-HT.md`（13 檔 5 節點註記）、`docs/WORKPKG-GL.md`（容量估算基準）、`docs/COST-ESTIMATE-CURRENT.md`（4 台成本基準）
> 範圍：NLB／ALB Target Group（AWS CLI 註冊 6-23）、唯讀健康驗証（TG／NodePort／網域端點／節點容量）、本檔。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗 3 次即停手（本次零步驟失敗）；模型呼叫 ≤60。

## 一、結論

1. **TG 未註冊 6-23 的問題已收尾（GV 未解事項 2 部分解除）**：
   - `hwyuan-traefik-80`／`hwyuan-traefik-443`：GU 已注册 `172.31.6.23`，本次實測兩 TG 各 **2/4 healthy**（6-23＋38-199）；0-41／30-184 仍 unhealthy（`Target.FailedHealthChecks`）——屬 **ETP=Local 下無本地 traefik pod 的預期狀態**，GU 已決策保留注册（pod 排回即自動恢复），本包未動。
   - `hwyuan-admin-tg`（console-alb 443 listener host-header rule → admin.hwyuan.uk）：先前**未含 6-23**，而 6-23 上有一個 traefik pod（ETP=Local，NodePort 30091）→ admin 入口實質只剩 38-199 單點。**本包已注册 `172.31.6.23:30091`（AZ us-west-2c）**→ 由 1/3 healthy 升為 **2/4 healthy**（6-23＋38-199）；0-41／30-184 unhealthy 同 traefik TG 邏輯（無本地 traefik pod），保留不动。
   - `hwyuan-console-tg-http`（console-alb 443 default → console.hwyuan.uk，NodePort 30090）：先前未含 6-23（3/3 healthy 但無 6-23 冗餘）。**本包已注册 `172.31.6.23:30090`**→ 現在 **4/4 healthy**（含 6-23），console 入口失去单一節點點亦不會中斷。
   - 至此 **4 個 TG 全部含 172.31.6.23**；所有 TG 的 healthy target 數皆 ≥2 或覆盖所有有 pod 的節點。
2. **NodePort 20/20 复驗通過**：丛集內 curl pod（排於 control 節點）實測 5 節點 × 4 埠（30080 demo/nginx、30081 demo/whoami、30082 site-demo/hwyuan-site、30090 hwyuan-portal/frontend）＝**20 組全 HTTP 200**（與 GX 驗証一致，含新節點 6-23）。測完已刪除測試 pod。
3. **網域端點驗証**：`https://console.hwyuan.uk/` → **200**；`https://admin.hwyuan.uk/` → **302**（導向 Cognito，如設計）；`https://whoami.apps.hwyuan.uk/` → **200**；NLB IP 直連 `:80` → **301**（redirect-to-https 正常）。`apps.hwyuan.uk` 無 DNS 記錄（解析失敗 000）——**既有狀態，非本包引入**（GX 報告亦以 whoami.apps 為準）。
4. **節點狀態**：5 節點全 Ready；control-plane taint（GX）在。观察：本包執行期間 `ip-172-31-30-184` 一度顯示 `SchedulingDisabled`（cordon），數分鐘後复驗已恢复 `Ready`、`Unschedulable=false`——**cordon 來源不明（疑似其他并行工作包所為），已自行恢复，本包未干預**。
5. **容量估算更新（5 節點）**：
   - 總容量：**10 vCPU／550 pods**；worker 可調度容量 **8 vCPU／~30.5 GiB RAM／440 pods**（4 worker：3×t3.large 各 8003776Ki＋6-23 m8i.large 7962840Ki；control 節點 allocatable 僅 1600m CPU／6979776Ki，受系統保留影響）。
   - 6-23（m8i.large、NV enabled）贡献 +2 vCPU／+~7.6 GiB／+110 pods；`shared` pool 節點 2 台（0-41、6-23）。
   - **實際用量壓力**：`kubectl top nodes` 顯示 30-184／38-199 CPU 使用 15–23%，但 `kubectl describe nodes` 的 **CPU requests 已超賣**（2650–2800m／2000m，132–140%）——主因 `ix-wp9` namespace 负载測試（la-baseline／la-trimaran）持续產生 `OutOfcpu` 排程事件；**容量頭部目前被測試負載佔用**，租戶密度估算（GL §2.7：3 worker 基準僅餘 2.595 vCPU）在 4 worker 下約 +2 vCPU，但需先清測試负载才具參考價值。
   - **成本估算更新**（730 hr/月；m8i.large 單價 $0.10584/hr 來自 Vantage 公開牌價【推定】，未含 Lab 折扣）：
     - EC2：4×t3.large $242.944＋1×m8i.large $77.263 ＝ **$320.21/月**（舊基准 $242.94，**delta +$77.26/月**）。
     - EBS（實測 8 顆 gp3 共 **187 GB**，全未加密）：$14.96/月（舊估算假設 64 GB→$5.12；實際遠超假設，含 control 30GB root、worker 30GB×3、6-23 40GB root、資料碟 2/5/20GB）。
     - RDS $14.71＋S3/ECR ~$0.22 沿用舊值。
     - **新合計 ≈ $350.1/月 ≈ $11.7/日**（舊 ≈$263/月 ≈$8.65/日）。
6. **docs 的 4 節點表述盤點**：HT 已在 13 檔插入〔WORKPKG-HT 註記〕＋`docs/INDEX.md` 收錄（grep 命中 15 檔，含本檔前狀態）；原「4 節點／4 台」文字依「只插入、不刪改」限制保留原樣。本包确认：**成本／容量类文件（`COST-ESTIMATE-CURRENT.md`、`cost-model.md`、`RESOURCE-INVENTORY.md`）的數字仍以 4×t3.large 為基准**——5 節點更新數字以本檔 §一.5 為準；改寫這些原檔超出本包範圍（見未解事項 2）。

## 二、證據

### 2.1 TG 注册与健康（AWS CLI 實測）

```console
# 注册（本包变更，全部可回滾：deregister-targets 即可）
$ aws elbv2 register-targets --target-group-arn <hwyuan-admin-tg>      --targets Id=172.31.6.23,Port=30091,AvailabilityZone=us-west-2c   # ADMIN-OK
$ aws elbv2 register-targets --target-group-arn <hwyuan-console-tg-http> --targets Id=172.31.6.23,Port=30090,AvailabilityZone=us-west-2c  # CONSOLE-OK

# 注册後 ~45s describe-target-health：
hwyuan-admin-tg       ：38-199 healthy、6-23 healthy、0-41 unhealthy(Target.Timeout)、30-184 unhealthy(Target.Timeout)  → 2/4 healthy
hwyuan-console-tg-http：38-199／0-41／30-184／6-23 全 healthy                                                        → 4/4 healthy
hwyuan-traefik-80     ：6-23 healthy、38-199 healthy、0-41／30-184 unhealthy(Target.FailedHealthChecks)              → 2/4 healthy（GU 注册継続生效）
hwyuan-traefik-443    ：同上                                                                                          → 2/4 healthy
```

- listener 映射實測：`hwyuan-apps-nlb` 80→traefik-80（:30879）、443→traefik-443（:30091）；`hwyuan-console-alb` 443 default→console-tg-http（:30090）、rule priority 2（host-header）→admin-tg（:30091）。
- traefik pod 分佈：`traefik-7d89667969-9sw9h`→6-23、`traefik-7d89667969-mgwm5`→38-199（各 Running、0 重啟）；Service ETP=Local。
- admin-tg 的 0-41／30-184 unhealthy 原因：targets 為 traefik NodePort 30091，該兩節點無 traefik pod（ETP=Local）→ 與 traefik TG 同邏輯，**預期狀態**，保留注册（GU 決策先例）。
- traefik-80/443 的 `preserve_client_ip.enabled=true` 属性仍在（未動）。

### 2.2 NodePort 20/20（丛集內實測）

```console
$ kubectl apply -f <curl pod 排於 ip-172-31-8-178，toleration control-plane>   # condition met
# 5 節點 × 4 埠全 HTTP 200：
172.31.8.178 : 30080/30081/30082/30090 → 200/200/200/200
172.31.0.41  : 同上 → 200×4
172.31.30.184: 同上 → 200×4
172.31.38.199: 同上 → 200×4
172.31.6.23  : 同上 → 200×4        # 20/20 PASS
$ kubectl delete pod np-test-jw    # 測完清理
```

### 2.3 節點與容量（唯讀實測）

```console
$ kubectl get nodes -o wide        # 5 節點全 Ready（30-184 一度 SchedulingDisabled，复驗恢复）
$ kubectl get nodes -o json        # capacity：各節點 cpu=2、pods=110；mem 8003776Ki×4＋7962840Ki(6-23)
                                   # control allocatable：cpu=1600m、mem=6979776Ki（系統保留）
$ kubectl top nodes                # 0-41 28%/30%、30-184 15%/33%、38-199 23%/32%、6-23 13%/22%、8-178 47%/70%
$ kubectl describe nodes | grep -A6 'Allocated resources'
                                   # CPU requests：30-184 140%、38-199 132%、0-41 140%（ix-wp9 负载測試超賣）
$ kubectl get events -A            # ix-wp9 大量 OutOfcpu（la-trimaran pod，requested 100m, capacity 2000m）
$ aws ec2 describe-instances       # 5 台 running：control/worker-1/2/3 t3.large＋worker-kvm m8i.large（i-0eacd984ee9376403）
$ aws ec2 describe-volumes         # 8 顆 gp3 共 187GB，Encrypted=False 全部（含 6-23 的 40GB root）
```

### 2.4 網域端點

```console
https://console.hwyuan.uk/   → 200
https://admin.hwyuan.uk/     → 302（Cognito 導向）
https://whoami.apps.hwyuan.uk/ → 200
http://<NLB IP>/ (Host: apps.hwyuan.uk) → 301
apps.hwyuan.uk               → 無 DNS 記錄（既有狀態）
```

### 2.5 成本計算（Python 驗算，730 hr/月）

```text
EC2：4×$0.0832×730 = $242.944；＋1×$0.10584×730 = $77.263 → $320.207/月
EBS：187 GB × $0.08 = $14.96/月（實測卷量）
RDS：$14.710/月（沿用）；S3+ECR：~$0.223/月（沿用）
合計 ≈ $350.10/月 ≈ $0.4797/hr ≈ $11.67/日
舊基准（COST-ESTIMATE-CURRENT.md）≈ $263/月 → delta ≈ +$87/月（EC2 +$77.3、儲存假設修正 +$9.8）
```

### 2.6 docs 4 節點表述現況

```console
$ grep -rl 'WORKPKG-HT 註記' STATUS-MATRIX.md docs lab --include='*.md' | wc -l   # 15（13 檔＋INDEX＋HT 本檔）
$ grep -n 'WORKPKG-HT' docs/INDEX.md                                              # 第 375 行已收錄
```

原「4 節點」文字未改寫（HT 限制下僅註記）；`COST-ESTIMATE-CURRENT.md` 表內仍為「EC2 t3.large 4 台、合計 ≈$263」——**5 節點數字以本檔 §一.5／§2.5 為準**。

## 三、變更清單（全部可回滾）

| # | 變更 | 回滾方式 |
|---|---|---|
| 1 | `hwyuan-admin-tg` 注册 `172.31.6.23:30091`（us-west-2c） | `aws elbv2 deregister-targets --target-group-arn <admin-tg-arn> --targets Id=172.31.6.23,Port=30091` |
| 2 | `hwyuan-console-tg-http` 注册 `172.31.6.23:30090`（us-west-2c） | 同上（port 30090、console-tg-arn） |
| 3 | 新增本檔 `docs/WORKPKG-JW.md` | 删除本檔（無其他檔案改動） |

丛集內測試 pod `default/np-test-jw` 已删除；無其他 kubectl 寫入操作。

## 四、未解決事項／移交

1. **TG 仍為 CLI 手工管理（延续 GU 未解項 2／FT 未解項 2-3）**：4 個 TG 的 targets 非 IaC／LBC 納管；traefik 重排、節點增減或 Lab 重設後需重跑注册指令（本包两筆＋GU 兩筆），`preserve_client_ip` 属性亦需重套。根本解為安裝 AWS Load Balancer Controller 或以 terraform 管理（BL-031／BL-075 方向）。
2. **成本／容量原檔未改寫**：`COST-ESTIMATE-CURRENT.md`（$263 基准）、`cost-model.md`（4×t3.large）、`RESOURCE-INVENTORY.md`（EC2 數量 4）仍為舊數字；本包範圍限「可改 TG＋寫本檔」，5 節點更新數字已於 §一.5 完整给出，**建議文件治理包（HT 延伸）或 owner 授权後改寫原檔**。
3. **m8i.large 單價【推定】**：$0.10584/hr 來自 Vantage 公開牌價（us-east-1 量級），未線上查證 us-west-2 實價、未含 Lab 環境折扣；改寫成本檔前應查證。
4. **6-23 根碟 40GB 未加密、不在 terraform（延续 GV 未解項 3/4）**：Lab 重設後消失風險；去留待 owner 拍板。
5. **`ix-wp9` 负载測試佔用容量**：CPU requests 超賣（132–140%）＋持续 OutOfcpu 事件，属其他工作包活动；容量头部估算需待其清理後重測。
6. **30-184 短暂 cordon 来源不明**：本包观察到的 `SchedulingDisabled` 已自行恢复，未干預；若為其他并行包所為，應由其记载。
7. **`docs/INDEX.md` 未收錄本檔**：INDEX 更新不在本包範圍（僅 HT 收錄其自身列）；建議主流程補收 `WORKPKG-JW.md` 列。
8. **apps.hwyuan.uk 無 DNS 記錄**：既有狀態（NLB 存在但網域未指向），非本包引入；是否補記錄待 owner 決策。

## 驗收對照

- [x] TG targets healthy：4 個 TG 全含 172.31.6.23；admin-tg 2/4、console-tg-http 4/4、traefik-80/443 各 2/4 healthy（unhealthy 者為 ETP=Local 無 pod 節點，預期、保留）
- [x] NodePort 20/20 全 200（丛集內實測，测完清理）
- [x] docs 4 節點表述盤點（HT 註記 15 檔命中確認；原檔數字未改寫之限制與替代方案已记载）
- [x] 容量估算更新：5 節點 10 vCPU/550 pods、worker 8 vCPU/~30.5GiB/440 pods；成本 ≈$350/月（Python 驗算）
- [x] `docs/WORKPKG-JW.md` 已寫入
- [x] 未刪除／搬移檔案；未寫金鑰；零步驟失敗；模型呼叫 ≤60