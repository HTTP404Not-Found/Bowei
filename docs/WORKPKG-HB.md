# WORKPKG-HB：告警與監控清理

- 日期：2026-12-16
- 承接：`docs/WORKPKG-FM.md`（BL-008/009 控制面 metrics）、`docs/WORKPKG-EV.md`
- 範圍：cluster（monitoring ns）＋ Grafana 入口（ingress/ALB/DNS）＋ 本檔案
- 環境：RKE2 v1.37.3+rke2r1 × 5 節點、kube-prometheus-stack chart 96.2.2（kustomize/manifests 部署，無 helm release、無 ArgoCD）

## 一、結論

| # | 目標 | 結果 |
|---|---|---|
| 1 | KubeProxyDown 為何 firing | **假陽性（監控配置錯）**，kube-proxy 本體健康。已移除該規則（live＋gitops），告警消除 |
| 2 | Alertmanager receiver | **目前無法設定能送的 receiver**（SES 無權限、SNS email 未確認、無 webhook/Lambda）。已查明原因＋給出解鎖路徑（§三） |
| 3 | Grafana 入口 | 原本只能 port-forward。**已建 ingress＋ALB 規則＋DNS CNAME**，`https://grafana.hwyuan.uk` 可達，auth＝Grafana 原生登入（§四） |
| 4 | FM 11 條 firing 逐條判定 | 7 條已隨控制面修復消失；KubeProxyDown 假陽性已處理；其餘 3 條（CPUThrottlingHigh/Watchdog/InfoInhibitor）屬設計行為（§五） |

## 二、KubeProxyDown 查證

**判定：假陽性。三重根因，kube-proxy 本身正常（5 pods 全 Running）。**

1. **Service selector 不符**：`kube-system/kube-prometheus-stack-kube-proxy`（headless，10249/TCP）selector 為 `k8s-app: kube-proxy`；但 RKE2 kube-proxy pod 實際標籤為 `component: kube-proxy, tier: control-plane`（**無 k8s-app**）→ endpoints 永遠為空。
2. **metrics 只綁 loopback**：SSM 於控制節點 `i-089739bd5c907ece9` 執行 `ss -tlnp` 實測：`127.0.0.1:10249` kube-proxy（pid 57242）。即使修好 selector，Prometheus 經 nodeIP:10249 抓取仍會 connection refused。
3. **規則語義**：`KubeProxyDown = absent(up{job="kube-proxy"}) for 15m (critical)`。job 無任何 target → `up` series 不存在 → `absent()` 永真。對照組 `KubeProxyInstanceUnreachable = up{job="kube-proxy"} == 0`（warning）因無 series 反而不觸發——這正是「配置錯」而非「真故障」的特徵。

**處置（本次已做，in-scope）**：

- Live：`kubectl -n monitoring patch prometheusrule kube-prometheus-stack-kubernetes-system-kube-proxy --type=json -p '[{"op":"remove","path":"/spec/groups/0/rules/0"}]'` → 僅保留 `KubeProxyInstanceUnreachable`。驗證：`/api/v1/rules` 已無 KubeProxyDown、`/api/v1/alerts` 不再 firing。
- GitOps：`hwyuan-gitops/platform/kube-prometheus-stack/manifests.yaml` 同位置移除該規則並留注記；`values.yaml` `defaultRules` 段加註記（重新 render 時保持移除）。
- 新增檔：`lab/manifests/grafana-ingress.yaml`（見§四，與本項無關但同批產出）。

**正解建議（未做，需節點層變更，超出 monitoring ns 範圍）**：

1. 各節點 `/etc/rancher/rke2/config.yaml` 加 `kube-proxy-arg: ["--metrics-bind-address=0.0.0.0:10249"]`（經 SSM 下發；**持久化需同步 userdata/Launch Template**，FM §四.2 同一問題）。
2. 修 Service selector：`k8s-app: kube-proxy` → `component: kube-proxy`（kube-system）。
3. 重啟 kube-proxy 後重建規則（或還原 chart 預設）。SG 無需變更（叢集內抓取，同 SG -1 全放行）。
4. 若暫不修：現狀（無 target、無告警）可接受，但 kube-proxy 監控盲區應記入 BACKLOG。

## 三、Alertmanager receiver：為何現在設不了

**現況**：`monitoring/alertmanager-kube-prometheus-stack` secret 內 config 只有 `name: "null"` receiver；根 route 與 Watchdog 子 route 皆指向 null → 告警只留在 Prometheus/AM UI，不外送。

**逐條查證（全部實測）**：

| 通道 | 結果 | 證據 |
|---|---|---|
| Email（SMTP/SES） | ✗ 無權限 | `aws ses get-account`、`aws ses list-email-identities` 皆 `AccessDeniedException`（角色 voclabs） |
| SNS→Email | ✗ 未確認 | 兩 topic（`hwyuan-abuse-alerts`、`hwyuan-platform-alerts`）訂閱 `112021004@live.asia.edu.tw` 皆 **PendingConfirmation**；`aws sns publish` 測試成功（MessageId `39a7f109-…`）但確認前送不進郵箱 |
| Webhook | ✗ 無端點 | repo grep 無任何 alert webhook；cluster 內無可收告警的服務 |
| Lambda 橋接 | ✗ 未建 | `aws lambda list-functions` 空；values.yaml 註明「webhook/lambda 待辦」 |
| Slack/Telegram/PagerDuty 等 | ✗ 無 token | repo/cluster 無任何對應設定；gog CLI 需 `GOG_KEYRING_PASSWORD`（非互動環境不可用，且 Alertmanager 也無法呼叫本機 CLI） |

**結論：不是沒設，是 currently 沒有任何可送達通道。** 解鎖路徑（依省事程度）：

1. **最短**：請 owner 到 `112021004@live.asia.edu.tw` 信箱點確認連結（兩 topic 各一則），SNS 即通。但注意 **Alertmanager 無原生 SNS receiver**，仍需第 2 步的橋接才能全自動。
2. **完整**：建一個小 Lambda（Function URL 或 APIGW）收 Alertmanager webhook → `sns:Publish`；Alertmanager config 加 webhook receiver 指向該 URL。需確認 lab 角色可建 Lambda/ IAM role（先前 `create-user-pool-domain` 曾被 SCP `o-j299z53bua/p-pxy0frpr` explicit deny，Lambda 權限未驗證——`simulate-principal-policy` 因 ARN 格式問題未跑通）。
3. **替代**：owner 提供 SMTP 憑據（SES 之外的任何 relay）→ Alertmanager `email_configs` 直送；或提供 Slack incoming webhook → `slack_configs`。

**本次未改 Alertmanager config**：放一個送不出去的 receiver（如指向不存在 endpoint 的 webhook）只會製造 AM 錯誤日誌，比 null 更差。維持 null ＋ 本檔案記錄。

## 四、Grafana 入口

**原本**：svc `kube-prometheus-stack-grafana` 為 ClusterIP（10.43.183.160:80），無 ingress/NodePort/LB → 只能 `kubectl -n monitoring port-forward`。

**本次已建（三段式）**：

1. **Ingress**（monitoring ns，新檔 `lab/manifests/grafana-ingress.yaml`，已 apply）：host `grafana.hwyuan.uk` → svc grafana:80，class traefik，entrypoints `websecure`（比照 admin ingress 模式）。
2. **ALB 規則**：`hwyuan-console-alb` 443 listener 新增 priority 2：host `grafana.hwyuan.uk` → forward `hwyuan-admin-tg`（HTTPS:30091 → traefik）。RuleArn `…/listener-rule/…/22df75bd727102e8`。未加 authenticate-cognito（Cognito 流程本身尚未驗證可完成登入；Grafana 原生登入已足夠作為 auth，見下）。
3. **DNS**：Cloudflare `hwyuan.uk` zone 新增 CNAME `grafana` → `hwyuan-console-alb-696415712.us-west-2.elb.amazonaws.com`（ttl 60、DNS-only，比照 admin 記錄；RecordId `5eb344c5e6bb4eede689d71d71d52224`）。公開 DNS（1.1.1.1）已解析正常。

**驗證（實測）**：

- `curl --resolve grafana.hwyuan.uk:443:<ALB IP> https://grafana.hwyuan.uk/api/health` → `{"database":"ok","version":"13.4.0",…}`；`/login` → HTTP 200（63KB Grafana 登入頁）；`/` → 302 → `/login`。
- 注意：本機 resolver 對新建記錄有負快取（plain curl 仍 000），外部使用者不受影響；稍後或 `resolvectl flush-caches` 即恢復。

**Auth 說明**：

- 保護層＝**Grafana 原生登入**（未登入者 302 → /login）。admin 賬號密碼在 secret `kube-prometheus-stack-grafana`（admin-user=`admin`，密碼為 chart 預產 random secret）；owner 取用：`kubectl -n monitoring get secret kube-prometheus-stack-grafana -o jsonpath='{.data.admin-password}' | base64 -d`。**本檔案不寫密碼**（符合 values.yaml「不寫任何密碼/金鑰」約束）。
- 可選加強：ALB 規則加 `authenticate-cognito`（比照 admin.hwyuan.uk，client_id `78pnhqbog7fsfcla5aqpkcou9p`）——但 Cognito code exchange 是否可完成尚未驗證（ALB-AUTH-TEST2 遺留），建議先驗證 admin 登入成功再套用到 grafana。

**已知限制**：ALB 443 listener 憑證僅 `console.hwyuan.uk`/`apps.hwyuan.uk`（ACM 無 `grafana.hwyuan.uk` 憑證）→ 瀏覽器會有憑證名稱不匹配警告（與現有 admin.hwyuan.uk 情況相同）。解法：簽發 ACM 憑證（DNS validation 需 Cloudflare 加 CNAME）＋ listener 加 SNI 憑證。

## 五、FM 11 條 firing 逐條判定＋現況

FM 當時 11 條＝7 條控制面 down-target 系＋KubeProxyDown＋CPUThrottlingHigh＋Watchdog＋InfoInhibitor。**叢集重建後控制面修復已下發**（SSM 實讀 `/etc/rancher/rke2/config.yaml`：`kube-controller-manager-arg bind-address=0.0.0.0`、`kube-scheduler-arg bind-address=0.0.0.0`、`etcd-expose-metrics: true`；`ss` 實聽 `*:10257`、`*:10259`、`172.31.8.178:2381`；targets 33/33 up）。

| # | 告警 | 判定 | 現況 | 處置/建議 |
|---|---|---|---|---|
| 1 | TargetDown（kube-controller-manager） | 真（BL-008，配置錯） | ✅ 已消失 | 修復已生效；確認 userdata/LT 持久化 |
| 2 | TargetDown（kube-scheduler） | 真（BL-008） | ✅ 已消失 | 同上 |
| 3 | TargetDown（kube-etcd 2381） | 真（BL-009） | ✅ 已消失 | `etcd-expose-metrics: true` 使 2381 綁 nodeIP；SG 未對外開 2381，風險可控 |
| 4 | KubeControllerManagerInstanceUnreachable | 真（同 1） | ✅ 已消失 | — |
| 5 | KubeSchedulerInstanceUnreachable | 真（同 2） | ✅ 已消失 | — |
| 6 | etcdMembersDown | 真（同 3，假性） | ✅ 已消失 | — |
| 7 | etcdInsufficientMembers | 真（同 3，假性連鎖） | ✅ 已消失 | — |
| 8 | **KubeProxyDown** | **假陽性（配置錯）** | ✅ 規則已移除 | §二；正解＝節點層 metrics bind＋selector 修復 |
| 9 | CPUThrottlingHigh（demo/whoami-loadgen） | 真但**設計行為** | firing（info） | 負載產生器 limits cpu 200m、95% throttling 屬預期；info 級＋InfoInhibitor 抑制中。建議：接受，或調高 loadgen limits/改 severity 門檻 |
| 10 | Watchdog | 設計行為 | 常 firing | Prometheus 心跳保命訊號，永不應消失。勿處理 |
| 11 | InfoInhibitor | 設計行為 | firing | 元告警：demo ns 有 info 告警且無更 sever 時觸發。隨 #9 存在，屬預期 |

**本次觀察到的新告警（非 FM 清單，叢集共享環境其他工作包產生）**：

- `KubeJobFailed`（velero/`fy-cred-refresh-test`，warning）：**真**——job BackoffLimitExceeded（failed:3）；同類 `fy-cred-refresh-test2`、`velero-cred-refresh-29956800` 均 Complete → 疑似一次性測試 job 殘留。建議：owner 於 velero ns 檢查後清理或重跑（velero ns 超出本包範圍，未動）。
- `KubePodNotReady`×4／`KubeContainerWaiting`×4（hn-peer、t-hn-test）：pending，其他工作包測試負載 churning 之瞬態，非監控問題。
- `NodeSystemSaturation`（monitoring）：pending。expr＝`node_load1/cores>2`；實測分母＝2（非 collapse 成 1），load1 全 <1 → 未達門檻，觀察即可。
- `KubeCPUOvercommit`：先前 pending 時實值 0.743（<0.9 門檻），已自行消退。

**當前 firing 總數：4–5 條浮動**（KubeJobFailed、Watchdog、CPUThrottlingHigh-info、InfoInhibitor×N——InfoInhibitor 為元告警，隨各 ns 的 info 告警增減，寫入文件時為 demo＋chart-ie 兩條）；FM 時點 11 → 改善 7 條＋處理 1 條＋3 條屬設計行為。

## 六、本次變更清單

| 標的 | 型別 | 內容 |
|---|---|---|
| `monitoring/prometheusrule …kubernetes-system-kube-proxy` | live patch | 移除 rules[0] KubeProxyDown |
| `hwyuan-gitops/…/manifests.yaml` | 編輯 | 同位置移除＋註記（未刪檔、未搬移） |
| `hwyuan-gitops/…/values.yaml` | 編輯 | defaultRules 段加註記 |
| `monitoring/ingress/grafana` | 新增 | host grafana.hwyuan.uk → grafana:80（檔：`lab/manifests/grafana-ingress.yaml`） |
| ALB listener rule（priority 2） | 新增 | grafana.hwyuan.uk → hwyuan-admin-tg |
| Cloudflare DNS record | 新增 | CNAME grafana → console ALB |
| `docs/WORKPKG-HB.md` | 新增 | 本檔案 |

（hwyuan-gitops 非 git checkout、原地編輯；live 變更與 gitops 檔已同步一致。）

## 七、未解決事項／建議

1. **告警送達**：等 owner 確認 SNS email 訂閱＋決定 Lambda 橋接或 SMTP/Slack 通道（§三）。確認後我可以把 Alertmanager config 補上並驗證送信。
2. **kube-proxy 監控盲區**：正解需節點層 `kube-proxy-arg --metrics-bind-address=0.0.0.0:10249`＋selector 修復＋userdata/LT 持久化（§二）。建議另開工作包（與 FM §四.2 持久化問題合併處理）。
3. **grafana.hwyuan.uk ACM 憑證**：瀏覽器憑證警告；如需消除，簽發憑證＋listener SNI（§四）。
4. **Cognito 登入可用性**：admin.hwyuan.uk 302 → Cognito 正常，但 code exchange 未驗證；驗證後可為 grafana 加 authenticate-cognito 雙層 auth。
5. **admin-tg 2/3 targets unhealthy**（172.31.0.41、172.31.30.184 timeout）：影響 admin 與（共用 TG 的）grafana 之可用冗餘；屬 CA/HH 範圍，本包未動。
6. **velero `fy-cred-refresh-test` 失敗 job**：建議 owner 清理（§五）。
7. 控制面修復（bind-address/etcd-expose-metrics）是否已寫入 userdata/LT 未確認——節點重建後可能失效（FM §四.2 同一問題）。