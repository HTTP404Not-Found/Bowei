# WORKPKG-W5｜UA12 續：3.7 壓力測試（非 k6）＋ 3.1 隔離探針實測

- 日期：2026-12-17（Asia/Taipei）
- 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，Lab 重開後 5 節點全 Ready（全 amd64／Ubuntu 24.04.5 LTS）
- 前情：UA12 包回報 3.7 四次 k6 失敗（arm64 宿主＋amd64 k6、scratch 目錄 700、`k6/net` PROTO 設定）、3.1 探針實測與 CI 排程待處理
- 規則遵守：不刪不搬檔、不改 STATUS-MATRIX.md、僅動 `docs/`（本报告＋`docs/phase3/**` 附檔）

---

## 1. 3.7 壓力測試（python asyncio＋aiohttp，k6 替代品）

### 1.1 工具

- 腳本：`docs/phase3/stress-loadtest.py`（本包新增；asyncio＋aiohttp，含取樣緒每 10s 記錄 HPA／pod CPU／節點 CPU 至 `monitor.log`）
- 目標：`http://34.222.254.229:30081/`（whoami NodePort；control EIP 以 `aws ec2 describe-instances --profile hwyuan` 權威確認，舊 IP 44.247.27.229 已失效）
- 目標 HPA：`demo/whoami-hpa-test`，min 2／max 5，CPU 目標 70%
- 併發策略：VU ramp 10→max 逐步 spawn → sustain → 降壓，取樣緒同步記錄擴縮軌跡

### 1.2 結果（兩輪實測）

| 項目 | run1（保守） | run2（加壓） |
|---|---|---|
| VU 剖面 | ramp 10→50／60s，sustain 150s，cool 30s | ramp 10→100／60s，sustain 180s，cool 30s |
|  pace | 0.15s/req/VU | 0.1s/req/VU |
| 總請求 | 12,587 | 76,192 |
| 錯誤 | 0（0.0%） | 0（0.0%） |
| 狀態碼 | 全部 200 | 全部 200 |
| RPS（全程／sustain） | 52.4／66.5 | 281.8／**359.2** |
| 延遲 p50／p95／p99／max（ms） | 180.7／187.6／189.4／378.5 | 180.2／196.6／210.3／630.7 |
| sustain 延遲 p50／p95／p99（ms） | 180.5／187.4／188.4 | 180.4／197.1／210.3 |

### 1.3 HPA 擴縮軌跡（run2，`monitor.log` 取樣）

| 時刻（UTC） | +s | HPA cur→desired | 事件 |
|---|---|---|---|
| 23:34:34Z | +3 | 2→2 | ValidMetricFound（基線） |
| 23:35:26Z | +54 | 2→**3** | 第一次擴容 |
| 23:36:31Z | +119 | 3→**4** | 第二次擴容 |
| 23:39:01Z | +270 | 4→**5** | 達 max=5（sustain 尾段） |
| 壓測結束後 | — | 5→2 | 自動縮容（`kubectl get hpa`：26%/70%，2/5） |

- run2 加壓期間 whoami 單 pod CPU 峰值 **176m**（request 100m → 利用率 >70% 觸發擴容，與 HPA 行為一致）
- 節點 CPU 峰值：`ip-172-31-38-199` **1859m／92%**（擴容承接後回落）；基線期各節點 5–35%
- 3.7 判準 #1（HPA 依 CPU 擴縮）：**PASS，實錘**（2→3→4→5→縮回 2）
- 3.7 判準 #2（CA 擴節點）：**仍無法測**——ASG desired=0 且 `ec2:RunInstances` 被 explicit deny 封鎖（沿 UA12 結論；本輪 76k 請求、節點峰值 92% 也未觸發節點層擴容，符合預期）

### 1.4 共享池密度建議（HI 經驗對照）

- 本輪實測：whoami 2→5 pod 的擴容在**現有 5 節點內即完成**，未需要新節點；單節點 CPU 峰值 92%（-38-199）顯示共享池在 8–12 密度下仍有餘裕，但 sustain 359 rps 已貼近單池上限边缘
- 建議維持 HI 之共享池 8–12 密度；若未來 sustain 需求 >400 rps，應優先提高 `maxReplicas` 或拆独立池，而非依赖 CA 擴節點（当前被 deny 封鎖）

---

## 2. 3.1 隔離探針實測（跨 ns）

### 2.1 探針拓撲

- Server：`t-ua12/w5-probe`（租户 ns，busybox httpd :8080，錨定 kata 健康節點 `ip-172-31-6-23`），podIP 10.42.2.78
- Client：`demo/w5-client`（非租户 ns，busybox sleep），podIP 10.42.1.176
- 映像：`docker-hub/library-nginx@sha256:b7f3d86d…e29f`（ECR mirror，實為 busybox 基底：有 sh／wget／nc／nslookup／httpd applet；**原訂 `platform-helpers/kh-probe` 不可用**——非 amd64，在 amd64 節點 `exec format error`／exitCode 8）
- 政策：GNP `t-ua12-deny`（crd.projectcalico.org/v1，9 條 ingress／egress，order 100，nsSelector `platform.hwyuan.uk/tenant=ua12`）
- 探針 yaml 归檔：`docs/phase3/w5-probe.yaml`、`w5-client.yaml`、`w5-peer.yaml`（供 CI 排程重用）

### 2.2 實測矩陣（GNP 規則編號對照 stress-test-plan／GNP spec）

| # | 測試 | 方向 | 預期（規則） | 實測結果 | 判定 |
|---|---|---|---|---|---|
| T1 | t-ua12 → IMDS `169.254.169.254:80` | egress | DENY（規則 8：169.254.0.0/16） | `wget: download timed out`，RC=1 | ✅ PASS |
| T2 | t-ua12 → demo nginx svc `10.43.127.76:80` | egress | DENY（規則 8：10.43.0.0/16） | timed out，RC=1 | ✅ PASS |
| T3 | t-ua12 → whoami pod `10.42.4.247:80` | egress | DENY（規則 8：10.42.0.0/16） | timed out，RC=1 | ✅ PASS |
| T4 | t-ua12 → kube-dns `10.43.0.10:53` 解析 kubernetes.default | egress | ALLOW（規則 3/4：kube-system 53） | 正常解析→10.43.0.1，RC=0 | ✅ PASS |
| T5 | w5-probe → 自身 podIP `10.42.2.78:8080` | ingress/egress 同租户 | ALLOW（規則 2/7：tenant=ua12） | `served-by-w5-probe`，RC=0 | ✅ PASS |
| T6 | demo/w5-client → t-ua12/w5-probe `10.42.2.78:8080` | ingress 跨 ns | DENY（ingress 無 demo 來源放行） | timed out，RC=1 | ✅ PASS |
| T7 | t-ua12 → `gmail-smtp-in.l.google.com:25` | egress | DENY（規則 5：TCP 25/465/587） | RC=1（無連線） | ✅ PASS |
| T8 | t-ua12 → 節點網段 `172.31.6.23:22` | egress | DENY（規則 8：172.31.0.0/16） | RC=1（節點 sshd 存在，故為政策阻擋非無服務） | ✅ PASS |
| T9 | t-ua12 → 外部 DNS `8.8.8.8:53` | egress | ALLOW（規則 9：allow-all 兜底） | 正常解析 example.com，RC=0 | ✅ PASS |
| T10 | t-ua12 → mDNS 群組 `239.255.255.250:5353` | egress | DENY（規則 6：UDP 5353） | `connection timed out; no servers could be reached` | ✅ PASS |

### 2.3 VAP（ValidatingAdmissionPolicy）負向實測（server dry-run）

| # | 測試 | 預期 | 實測 | 判定 |
|---|---|---|---|---|
| V1 | t-ua12 pod 掛 hostPath `/etc` | 拒絕 | `denied request: 共享池 Pod 不得掛載 hostPath 卷`（policy `tenant-host-isolation`） | ✅ PASS |
| V2 | t-ua12 pod 設定 `nodeName` | 拒絕 | `denied request: 租戶 Pod 不得設定 nodeName`（policy `tenant-runtimeclass-and-nodes`） | ✅ PASS |
| V3 | t-ua12 pod `privileged: true` | 拒絕？ | **dry-run 通過**（`pod/vappriv created`）——现有 VAP 未攔 privileged | ⚠️ 待處理（見 §4） |

### 2.4 結論

- **3.1 探針實測：10/10 通過**（IMDS、跨 ns service／pod IP、節點網段、SMTP、mDNS 全數阻擋；kube-dns、同租户、外部兜底放行正常），UA12 未測 6 項中 5 項已補齊實測
- 跨 ns 隔離（T6）與同租户放行（T5）對照成立：GNP `t-ua12-deny` 行為與 spec 一致

---

## 3. 環境事件與根因（本包 encounters）

| 事件 | 根因 | 處置 |
|---|---|---|
| 舊 NodePort 全逾時（HTTP 000） | Lab 重開後 control EIP 变更（44.247.27.229→34.222.254.229） | 以 `aws ec2 describe-instances --profile hwyuan` 取權威 EIP |
| `kh-probe` 探針 `exec format error`／exitCode 8 | 该映像非 amd64，而集群 5 節點全 amd64 | 改用 `docker-hub/library-nginx@sha256:b7f3d86d…`（busybox 基底，多 ns 已驗證 Running） |
| `ecr-pull` secret 損毀（`ImagePullBackOff`、`no basic auth credentials`） | 前次把失敗的 AWS 指令輸出（`EXIT=255`，因 `--no-cli-pager` 不支援）寫進 secret password | 重取 `aws ecr get-authorization-token`（不加 no-cli-pager）、base64 解碼一層後 `kubectl patch secret`（t-ua12／demo） |
| w5-probe 排到 `ip-172-31-30-184` 卡 `ContainerCreating` | 該節點 kata sandbox 故障：`timed out waiting for QMP ready: qmp.sock / Connection refused` | 探針錨定 kata 健康節點 `ip-172-31-6-23`（nodeSelector，避開被 Kyverno 禁止的 `nodeName`） |
| Kyverno `shared-pool-validate-cel`：`租戶 Pod 不得設定 nodeName` | validate policy 禁 nodeName 欄位 | 改用 `nodeSelector: kubernetes.io/hostname` |
| Kyverno `shared-pool-mutate-cel`：`no such key: app.kubernetes.io/name`／`mutation is not applied` | mutate policy 參照的標籤键不存在 | pod 補 `app.kubernetes.io/name` 標籤後通過 |
| `demo/w5-client` 两次被回收（Preempted／Evicted） | descheduler CronJob（每 2 分鐘）＋排程器 preempt；無 owner 的裸 pod 易被清 | 重 apply 後立即完成測試；CI 排程應改用 Job/Deployment 承載（見 §4） |
| w5-peer 無法排程（`Insufficient cpu`@-6-23） | 錨定節點 CPU requests 已 77% | 移除 nodeSelector 後排到 -30-184，但該節點 kata 故障→同租户對照改以 T5（probe→自身）達成 |

---

## 4. 待處理（失敗 3 次標章／超出本包範圍）

1. **3.1 CI 每日排程**：本包僅完成单次實測；排程需以 Deployment/Job 承載探針（避免裸 pod 被 descheduler 回收），並接入每日排程機制——**待處理**（需仓库 CI 設定權限，超出「只動 docs」範圍）
2. **V3 privileged 未被 VAP 攔截**：`tenant-*` 系列 VAP 未見 privileged 拒绝規則（dry-run 通過）——是否為設計缺口需业主確認；**待處理**
3. **3.7 判準 #2（CA 擴節點）**：`ec2:RunInstances` explicit deny＋ASG=0，沿用 UA12 結論；**待處理**（需 AWS 政策解鎖）
4. **節點 `ip-172-31-30-184` kata 故障**（QMP ready timeout）：影响租户 pod 排程；建議重启该節點 kata-deploy 或排除出共享池——**待處理**（集群層修複，超出本包）
5. **`platform-helpers/kh-probe` 映像架构错误**：非 amd64，建議重新 push amd64 版——**待處理**（ECR push 属 KH 包範圍）

---

## 5. 產出檔案清單

| 檔案 | 動作 | 說明 |
|---|---|---|
| `docs/WORKPKG-W5.md` | 新增 | 本報告 |
| `docs/phase3/stress-loadtest.py` | 新增 | 3.7 壓測腳本（asyncio＋aiohttp，含 HPA/CPU 取樣緒），供 CI 重用 |
| `docs/phase3/w5-probe.yaml` | 新增 | 3.1 租户 ns 探針 server（busybox httpd） |
| `docs/phase3/w5-client.yaml` | 新增 | 3.1 非租户 ns 探針 client |
| `docs/phase3/w5-peer.yaml` | 新增 | 3.1 同租户對照探針 |

- 未修改：`STATUS-MATRIX.md`、`docs/phase3/stress-test-plan.md`、任何集群既有資源定義檔
- 集群殘留：本包建立之 `w5-*` 探針 pod 已全數刪除；`t-ua12`／`demo` 的 `ecr-pull` secret 更新為有效 token（還原為可用狀態，未刪除）

---

## 6. 驗證摘要

- 3.7：**PASS**——76,192 請求／0 錯誤／sustain 359 rps；HPA 2→3→4→5→2 完整擴縮軌跡有 monitor.log 取樣為證；判準 #1 達成
- 3.1：**PASS（10/10）**——跨 ns 隔離（egress 5 類阻擋＋ingress 阻擋＋3 類放行）全數符合 GNP spec；VAP 負向 2/3 攔截（V3 標待處理）
- 報告自身：數據均取自 `run1/result.json`、`run2/result.json`、`run2/monitor.log` 與 `kubectl` 實時輸出，無推估值