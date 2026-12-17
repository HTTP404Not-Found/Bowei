# 評估：控制面 metrics 暴露（RKE2 controller-manager／scheduler 與 etcd 2381）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 版本：v0.1（2026-12-16）｜對應：BACKLOG BL-008、BL-009（連動 BL-010、BL-070）｜原案：`docs/WORKPKG-EV.md` §三
> 狀態標記：【未實測】＝未在環境中驗證；【推定】＝依文件／慣例推定，與實際不符時以實際為準。
> 範圍：唯讀查證＋方案評估。本文件**不改任何設定**。

## 1. 目的

- **BL-008**：RKE2 控制面元件 metrics 埠（kube-controller-manager 10257、kube-scheduler 10259、kube-etcd 2381）只綁 `127.0.0.1`，Prometheus 3 個 target 因此 down。WORKPKG-EV 已提出在控制節點 `/etc/rancher/rke2/config.yaml` 加設定，但當時判定「無節點存取路徑」而未下發。
- **BL-009**：etcd 2381 為無認證 HTTP，開放後暴露面大；任何修復須同步處理 Security Group（SG）。
- 本文件回答：① 現況風險；② 可選方案（SSM 改 bind address／kube-rbac-proxy／維持現狀）的效益與代價；③ 建議、驗證與回退。

## 2. 現況（2026-12-16 15:48–15:55 CST 唯讀查證）

| 項目 | 查證結果 | 來源 |
|---|---|---|
| 叢集 | RKE2 v1.37.3+rke2r1；4 節點（control-plane/etcd `172.31.8.178`＝`i-089739bd5c907ece9`，另 3 台 worker） | `kubectl get nodes -o wide` |
| 控制節點設定 | `/etc/rancher/rke2/config.yaml` 僅 `token`（已遮蔽）、`write-kubeconfig-mode`、`tls-san`、`kubelet-arg`；**沒有** `kube-controller-manager-arg`／`kube-scheduler-arg`／`etcd-expose-metrics` | SSM 唯讀（`aws ssm send-command`，Status=Success） |
| 監聽狀態 | `127.0.0.1:10257`（kube-controller）、`127.0.0.1:10259`（kube-scheduler）、`127.0.0.1:2381`（etcd） | 同上，`ss -tlnp` |
| Prometheus targets | 29 active、26 up、3 down（三個 target 皆 `connection refused`） | Prometheus API `/api/v1/targets` |
| 告警 | 11 firing，其中 **7 條由 3 個 down target 直接造成**：TargetDown×3、KubeControllerManagerInstanceUnreachable、KubeSchedulerInstanceUnreachable、etcdMembersDown、etcdInsufficientMembers（**critical**）；另 KubeProxyDown（critical，kube-proxy target 缺席）為相鄰問題，其餘為 CPUThrottlingHigh、Watchdog、InfoInhibitor | Prometheus API `/api/v1/alerts` |
| Alertmanager 路由 | 根 route 與子 route 的 receiver 皆 `"null"` → 告警目前不會送達任何真人管道 | Alertmanager API `/api/v2/status` |
| Security Group | 4 台節點共用 `sg-0a0ded879f15b2787`；ingress **無** 10257／10259／2381 規則；僅「同 SG 全部流量（-1）」自我參照規則涵蓋；0.0.0.0/0 規則只涵蓋 80／443／30080／30081／30082／30090（與本案埠無關） | `aws ec2 describe-security-groups` |
| 外部可達性 | 由本機（非叢集）連 `16.147.49.51:10257／10259／2381` 全部 timeout；`:6443` 有回應（401） | `curl -m 5` 實測 |
| 公有 IP | 目前 `16.147.49.51`（`config.yaml` 的 `tls-san` 與 kubeconfig 皆此值）；`kubectl get nodes` 顯示的 `44.247.27.229` 已是舊值 → BL-010 再現 | EC2 describe／kubeconfig 對照 |
| ServiceMonitor | controller-manager、scheduler：https＋Bearer token；etcd：http＋Bearer token（etcd 2381 不看認證，token 被忽略） | `kubectl -n monitoring get servicemonitor -o json` |
| SSM 可用性 | 對控制節點 `send-command` 成功 → BL-008 的「無節點 SSH 路徑」可用 SSM 取代，不需 SSH | 同上 |

## 3. 風險分析

### 3.1 現況（維持 3 個 target down）

| 面向 | 評估 |
|---|---|
| 服務可用性 | 無直接影響。apiserver、kubelet×12、node-exporter×4、kube-state-metrics、Prometheus 自身等 26 個 target 正常；metrics-server／HPA 不用 Prometheus【推定：metrics-server 為獨立元件，WORKPKG-EH 已確認有數據】 |
| 監控覆蓋 | 缺口限 controller-manager／scheduler／etcd 三個元件：對應 dashboard 面板空白，相關告警規則因缺 metrics 無法運作 |
| 告警品質 | **主要成本**。3 個 down target 造成 7 條 firing 告警，其中 `etcdInsufficientMembers` 為 **critical**、`etcdMembersDown` 為 warning——兩者都是「查不到 etcd metrics」的假陽性，與真實 quorum 故障無法區分；另有 `KubeProxyDown`（critical）為相鄰問題（無 kube-proxy target） |
| 告警送達 | Alertmanager receiver 目前是 `"null"`：假陽性不會通知任何人，但真故障同樣不會通知（既有告警鏈缺口，非本案新增） |

### 3.2 依 WORKPKG-EV §三開放（bind 0.0.0.0 ＋ etcd-expose-metrics）

| 面向 | 評估 |
|---|---|
| 10257／10259 | 已有 TLS＋Bearer token 認證（無 token 回 403，WORKPKG-EV §二.2 實測），SG 亦擋住外部（§2 外部探測）→ 風險低。但 `bind-address=0.0.0.0` 會讓同 SG 的 4 台節點（及可路由到節點 IP 的 pod）皆可達 |
| 2381（etcd） | **純 HTTP 無認證**（本機 curl 不帶 token 即 200）。任何能連到 `172.31.8.178:2381` 的程式可讀 etcd 運維指標（DB 大小、leader／raft 狀態、gRPC 錯誤、slow apply 等）；metrics 不含 key/value 內容，屬資訊揭露、非資料外洩或接管 |
| SG 能否限縮到「只有 Prometheus」 | **不能**：Prometheus 跑在 worker、與控制節點同一個共享 SG，同 SG 已是 -1 全放行。目前 SG 已是最小限縮（僅叢集內）；要再細分需拆 control／worker SG 或加主機防火牆，複雜度上升 |
| 額外副作用 | etcd 的 ServiceMonitor 是 `http` 且帶 `authorization: Bearer`（kube-prometheus-stack 預設）→ 開放後每次 scrape 都會把 Prometheus token 以**明文**送過叢集網路（etcd 不看 token，等於白送） |
| 變更風險 | 改 config 會重啟對應元件；單控制節點沒有 quorum 緩衝，etcd 重啟期間 API 可能短暫不可用【推定：依 RKE2 重啟行為】→ 需維護窗 |
| 持久性 | SSM 改的是運行中節點的 `config.yaml`；Lab 重建（新實例／userdata）會洗掉。本環境公有 IP 已數度變動（BL-010），重建確實會發生 → 未同步改 userdata／Launch Template 就會 drift |

### 3.3 kube-rbac-proxy 方案

- **controller-manager／scheduler**：兩埠原本就有 TLS＋token 認證，kube-rbac-proxy 不增加保護、也不解決 bind-address 問題 → 無效益。
- **etcd 2381**：可在前面加 kube-rbac-proxy 做 TokenReview／SubjectAccessReview，但需要：① hostNetwork pod（要碰 `127.0.0.1:2381`）＋nodeSelector／toleration 綁控制節點；② RBAC（TokenReview、SubjectAccessReview）；③ 另開埠（2381 已被 etcd 佔用）＋Service／ServiceMonitor 改寫；④ 自簽憑證。控制節點 CPU requests 已高（約 86–98%，見 WORKPKG-EA／CF），需先確認容量。
- 評價：是唯一能給 etcd metrics「加認證」的乾淨路徑，但元件數、維運與 repo 變更成本最高；以本 Lab（單控制節點、告警 receiver=null）效益不划算。

## 4. 選項比較

| 方案 | 內容 | 效果 | 風險／成本 | 持久性 |
|---|---|---|---|---|
| A｜SSM 全開（EV §三） | config.yaml 加兩個 bind-address ＋ `etcd-expose-metrics: true` | 29/29 up；7 條假陽性消失 | etcd 2381 無認證（叢集內）；單節點重啟；明文 token 副作用 | 未改 userdata 則重建即失效 |
| A'｜SSM 只開 controller-manager／scheduler | 只加 `kube-controller-manager-arg`／`kube-scheduler-arg`；etcd 不開 | 28/29 up；c-m／scheduler 5 條假陽性消失 | 兩埠已有 token 認證，風險低；etcd 誤報仍在（需靜音） | 同上 |
| B｜kube-rbac-proxy | 僅對 etcd：hostNetwork proxy＋RBAC＋新埠 | etcd 可加認證 | 元件／維運成本最高；不解決 bind；控制節點資源需評估 | 需 repo 化 |
| C｜維持現狀 | 不動 | 0 變更、0 新暴露 | 3 target down、7 條 firing（含 critical 假陽性）、面板空白 | — |
| C'｜維持現狀＋告警治理 | 靜音／抑制上述假陽性規則，文件化為已知限制 | 0 新暴露 | 少了（本來就失真的）告警；需 1 次 repo 變更 | 需 repo 化 |

## 5. 建議

1. **本次 Lab 建議採 C'（維持現狀＋告警治理）**：把「3 個控制面 target down」正式列為已知限制（對齊 BL-070），並處理目前 7 條假陽性（尤其 `etcdInsufficientMembers` critical）——停用或抑制該組規則，避免真故障被噪音淹沒。**不動 bind address、不開 2381。**
2. **若要補齊監控（建議走向，需 owner 投資）**：先做 **A'**（只開 controller-manager／scheduler；兩埠已有認證、SG 已擋外部）→ 28/29 up；**etcd 2381 現階段不建議開放**（無認證，效益僅 1 個 target＋etcd 面板）。
3. **若 owner 最終決定要 etcd metrics**，前置條件：① SG 確認無 0.0.0.0/0 覆蓋這三埠（目前成立）；② 處理明文 token 副作用（移除 etcd ServiceMonitor 的 authorization，或改走 kube-rbac-proxy）；③ 接受同 SG 內可達；④ 設定寫進 userdata。
4. **持久化是硬需求**：任何 A／A' 變更必須同步改控制節點 userdata／Launch Template（不得寫入 token 值）；只改 `config.yaml` 會在下次重建消失。
5. **不建議現在做 kube-rbac-proxy**：對 c-m／scheduler 無增益，對 etcd 成本高且無迫切性。
6. **存取路徑已釐清**：BL-008 的「無節點 SSH 路徑」不成立——SSM SendCommand 可用（本包實測成功），可作為未來下發變更的正式路徑（不需開 SSH）。

## 6. 驗證計畫（若採 A'）

1. 變更前快照：記下 `/api/v1/targets`（29/26/3）與 `/api/v1/alerts`（11 firing）。
2. 維護窗內經 SSM 在 `/etc/rancher/rke2/config.yaml` 追加：

```yaml
kube-controller-manager-arg:
  - "bind-address=0.0.0.0"
kube-scheduler-arg:
  - "bind-address=0.0.0.0"
```

   （`bind-address` 用控制節點私網 IP 亦可，但重建換私網 IP 時會失效，故建議 0.0.0.0＋SG 擋外部。）
3. 確認元件重啟完成：`ss -tlnp | grep -E ':(10257|10259)'` 應見 `0.0.0.0:10257/10259`【推定：實際位址以 RKE2 套用結果為準】。
4. Prometheus：預期 28/29 up（etcd 仍 down）；c-m／scheduler 的兩條 TargetDown 與兩條 InstanceUnreachable 告警消失。
5. 外部探測：由本機 curl `16.147.49.51:10257/10259` 仍 timeout（SG 擋住）。
6. 回退：移除兩個 arg → 重啟 rke2-server → 確認回到 26/29。

## 7. 未驗證事項

1. 改 config 後 RKE2 自動重啟的實際行為與停機秒數【未實測】。
2. `etcd-expose-metrics: true` 實際綁定的位址（0.0.0.0 或 [::]）與 args【推定：依 RKE2 文件】。
3. kube-rbac-proxy 於本叢集之 PoC（未做）。
4. 控制節點 userdata 的實際位置／是否由 Terraform 管理未查，持久化路徑未確認。
5. SG「目前無 0.0.0.0/0 覆蓋三埠」僅為當下狀態，尚未納入 gitops／drift 管控。
6. `KubeProxyDown`（critical）原因未查（相鄰問題，另案）。
7. 告警 receiver 為 `null` 的治理決策屬既有議題，本評估僅記載現況。

## 8. 結論狀態

本文件為**評估**，未執行任何設定變更；現況結論以 2026-12-16 15:48–15:55 CST 唯讀查證為準。建議：短期 C'、完整監控走 A' 並把 etcd 2381 排除在開放範圍外；BL-008／BL-009 可據此收斂為「已評估、維持現狀＋告警治理」。
