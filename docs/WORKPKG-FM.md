# WORKPKG-FM — BL-008／BL-009 控制面 metrics 與 etcd 2381 暴露評估

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（15:45–16:0x CST）｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 範圍：唯讀查證＋新增兩檔（`docs/WORKPKG-FM.md`、`docs/evaluations/control-plane-metrics-security.md`）；**不改任何設定**；未刪除或搬移任何既有檔案
> 背景：BACKLOG BL-008（RKE2 controller-manager／scheduler `bind-address=127.0.0.1` 使 Prometheus 3 target down）、BL-009（etcd 2381 無認證暴露）；連動 BL-010、BL-070；原案 `docs/WORKPKG-EV.md`

## 一、結論

**評估完成。建議短期「維持現狀＋告警治理」（C'）；若要補齊監控走「只開 controller-manager／scheduler」（A'）；etcd 2381 現階段不開放。**

| # | 項目 | 結果 |
|---|---|---|
| 1 | 現況根因 | 確認：控制節點 `config.yaml` 沒有三項設定；三埠只聽 `127.0.0.1`；修復未下發（與 BL-008 一致） |
| 2 | 現況影響（新發現） | 3 個 down target 造成 **7 條 firing 告警**，含 `etcdInsufficientMembers`（critical）假陽性；targets 29/26/3 與 WORKPKG-EV 一致 |
| 3 | 暴露面 | SG `sg-0a0ded879f15b2787`（4 節點共用）沒有 10257／10259／2381 的 ingress；外部實測 timeout → 開放後只會「同 SG 叢集內」可達，非公網 |
| 4 | 存取路徑 | **SSM 可用**（對控制節點 send-command 成功）→ BL-008 的「無節點 SSH 路徑」不再成立 |
| 5 | 方案 | C'／A'；kube-rbac-proxy 現階段不建議（詳評估文件 §3.3、§4、§5） |
| 6 | 產出 | `docs/evaluations/control-plane-metrics-security.md`（新檔）＋本檔 |

## 二、證據

### 1. 本包實測（2026-12-16 15:48–15:55 CST，全程唯讀）

| 查證 | 方法 | 結果 |
|---|---|---|
| 控制節點設定 | SSM `send-command` 讀 `/etc/rancher/rke2/config.yaml`（token 已遮蔽） | 僅 `token`、`write-kubeconfig-mode`、`tls-san: 16.147.49.51`、`kubelet-arg`；無 controller-manager／scheduler／etcd 設定 |
| 監聽 | 同上 `ss -tlnp` | `127.0.0.1:10257` kube-controller、`127.0.0.1:10259` kube-scheduler、`127.0.0.1:2381` etcd |
| Targets | port-forward Prometheus `/api/v1/targets` | 29 active／26 up／3 down（皆 connection refused） |
| 告警 | Prometheus `/api/v1/alerts` | 11 firing：7 條由 3 個 down target 造成（TargetDown×3、KubeControllerManagerInstanceUnreachable、KubeSchedulerInstanceUnreachable、etcdMembersDown、etcdInsufficientMembers critical）；另 KubeProxyDown（critical，相鄰）、CPUThrottlingHigh、Watchdog、InfoInhibitor |
| Alertmanager 路由 | `/api/v2/status` | 根 route／子 route receiver 皆 `"null"` → 目前告警不外送 |
| SG | `aws ec2 describe-security-groups --group-ids sg-0a0ded879f15b2787` | 4 節點共用；無 10257／10259／2381 ingress；-1 同 SG 全放行；0.0.0.0/0 僅 80／443／30080／30081／30082／30090 |
| 外部探測 | 本機 `curl -m 5 https://16.147.49.51:{10257,10259,2381}/metrics` | 三者皆 timeout；`:6443` 回 401 |
| ServiceMonitor | `kubectl -n monitoring get servicemonitor -o json` | c-m／scheduler：https＋Bearer；etcd：http＋Bearer（etcd 不驗） |
| 節點 IP | `kubectl get nodes -o wide`／EC2 describe／kubeconfig | 控制節點私網 `172.31.8.178`；公有目前 `16.147.49.51`（`kubectl` 顯示的 `44.247.27.229` 為舊值 → BL-010 再現） |

### 2. 沿用證據（未重複量測）

- WORKPKG-EV §二：targets 錯誤字串、`ss -tlnp`、curl 403／200、ServiceMonitor 內容、SSH 22 timeout。
- WORKPKG-EH §二：29 targets／26 up／3 down 首次抽樣。
- BACKLOG BL-008、BL-009、BL-070。

## 三、產出檔案

| 檔案 | 類型 | 內容 |
|---|---|---|
| `docs/evaluations/control-plane-metrics-security.md` | 新增 | 現況風險、四種方案（SSM 全開／只開 c-m＋scheduler／kube-rbac-proxy／維持現狀）、比較表、建議、驗證計畫、未驗證事項 |
| `docs/WORKPKG-FM.md` | 新增 | 本檔 |

無修改任何既有檔案；無設定變更；無金鑰寫入。

## 四、未解決事項

1. 評估文件建議（C'／A'）待 owner 拍板；若採 A'，實際下發（SSM）不在本包範圍（本包不得改設定）。
2. 控制節點 userdata／Launch Template 的持久化位置未查；任何設定變更需同步該處（否則重建即失效）。
3. SG 為 4 節點共用、含多條 0.0.0.0/0 規則且無 gitops／drift 管控——屬既有基線缺口（SECURITY-BASELINE #19）。
4. `KubeProxyDown`（critical）原因未查，屬相鄰問題（另案）。
5. 告警 receiver 為 `null`（SECURITY-BASELINE #16 已載 SNS 無訂閱者）——本案未處理。
6. 評估文件列出的【未實測】項（RKE2 重啟行為、`etcd-expose-metrics` 實際綁位、kube-rbac-proxy PoC）未驗。

## 五、驗收自對照

- [x] 評估文件（新檔）：`docs/evaluations/control-plane-metrics-security.md`
- [x] `docs/WORKPKG-FM.md`（新檔）
- [x] 未改任何設定（全程唯讀；未執行 SSM 變更指令）
- [x] 未刪除／搬移任何既有檔案
- [x] 繁體中文台灣用字；未寫入金鑰
