# WORKPKG-MC：已完成項目抽檢（獨立審核）

> 日期：2026-12-16（CST）｜範圍：只寫本檔；未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。
> 方法：從 `STATUS-MATRIX.md`「完成」列（實測 23 列，見未解決事項 #1）抽 8 項跨 repo 樣本：**0.26、1.5、1.9、1.24、1.43a、1.46、1.56、2.10**。逐項核對：(a) 證據檔存在；(b) `plan/docs/tasks.md` DoD 逐條對得上；(c) 無矛盾。抽樣期間集群可達（5 節點 Ready、v1.37.3+rke2r1、session ~14h），故除文件比對外另做 live 重驗（kubectl／helm／pytest／aws cli／curl）。

## 一、結論

| # | 任務 | 矩陣狀態 | 抽檢裁決 | 一句話理由 |
|---|---|---|---|---|
| 1 | 0.26 控制節點資源保護 | 完成 | **有條件維持**（建議補偏差註） | kubelet 參數實套有證據；DoD 之 pool=control 選擇器與壓測兩子項未做；taint 文件敘述與当前 live 不符（drift） |
| 2 | 1.5 Traefik 與公網 NLB | 完成 | **主鏈路維持**（建議補偏差清單） | NLB→DNS→HTTPS→redirect→客戶端 IP 全鏈路 live 復驗通過；ACM@NLB、proxy protocol、DaemonSet/Argo CD、entrypoint  port 編號、RBAC 等 DoD 子項未達或有替代實作 |
| 3 | 1.9 基礎監控 | 完成 | **❌ 矛盾**（建議降「部分」或明示未達項） | 監控棧部署與 33/33 targets up 屬實；但 DoD「Alertmanager 經 SNS 通知」live 实為 receivers=null、「CloudWatch→SNS 控制節點停機告警」live alarms=0，兩子項未做 |
| 4 | 1.24 generic-app chart | 完成 | **✅ 維持（通過）** | helm lint 0 failed、unittest 50/50 通過（本抽檢实跑）；schema/NetworkPolicy/ServersTransport/windows/無 tpl 全部对应；CI workflow 在 repo |
| 5 | 1.43a 前端擴縮與資源分頁 | 完成 | **✅ 維持（通過）** | AutoScalingPanel／:preview 費用 delta＋配額檢查／cpu+memory 輸入皆在程式碼；tsc --noEmit exit 0；列註記停在 BI、未含最終補強包 IL（輕微滯後） |
| 6 | 1.46 欠費停機與恢復 | 完成 | **✅ 維持（小註記）** | 真集群演練脚本＋輸出 ALL PASS、61 測試通過（实跑）；「通知」僅狀態機語意、5 分鐘時限未實測、断言數 12 vs 13 口径差异 |
| 7 | 1.56 compose-normalizer | 完成 | **✅ 維持（通過）** | STATUS DoD 對照表逐條 ✅ 且有實作位置；pytest 30 passed（实跑）；矩陣「26 測試」為舊數字（只增不減，非矛盾） |
| 8 | 2.10 EFS 跨 AZ 共享卷評估 | 完成 | **❌ 矛盾**（建議降「部分」或補偏差註） | CB 跨 AZ E2E 属实；但 DoD 核心「Kata 內可用性與效能」未實測，且 `docs/evaluations/efs.md` §7 自述「維持未完成状態」，與矩陣「完成」直接矛盾 |

**總評**：8 項中 4 項乾淨通過（1.24、1.43a、1.46、1.56）、2 項主鏈路成立但有多個已記錄偏差（0.26、1.5）、**2 項「完成」與 DoD／文件自述矛盾（1.9、2.10）**。矛盾項均非證據造假——證據檔全部存在且內容屬实——而是「完成」門檻採納過宽：把「部署成功／主鏈路打通」當成整個 DoD 完成，未達子項散落在各 WORKPKG 的未解決事項與 BACKLOG 中，矩陣列未反映。

## 二、證據（逐項）

### 1. 0.26 控制節點資源保護與平台元件放置
- **證據檔存在**：`docs/RKE2-FINAL-DECISION.md` §7（含 EL 修正註）、`docs/WORKPKG-CF.md`、`docs/WORKPKG-EL.md`、`docs/WORKPKG-GW.md`、`docs/WORKPKG-FV.md`（taint 評估）✅
- **DoD 對照**：
  - kubelet `kube-reserved`／`system-reserved` 生效 → ✅ CF 經 SSM 实套 `kubelet-arg` 四項（含修正後之 `nodefs.available<1Gi`、`pod-max-pids=4096`）、restart 後 4/4 Ready、Allocatable 縮小有 before/after 表。
  - 平台元件 values 統一 `pool=control` 選擇器／toleration／requests／limits／PriorityClass → ❌ 未落實：gitops repo 全目录無 `pool=control`（僅 kata `pool=shared`）；且 WORKPKG-BL 反向把監控元件全改排 worker（control-plane CPU 飽和）；§7 文件自述「Lab 現況未落实→[待實測]」。PriorityClass 部分：platform manifests 多處有 `priorityClassName` ✅（半個子項）。
  - 壓測時 etcd 延遲與 API 回應正常 [待實測] → ❌ 未做（BL-084 亦記「單節點飽和測試未做」）。
  - taint：EL/FV 文件記「实測 `spec.taints` 為空、暫不施加」；**本抽檢 live 重驗当前 session 控制節點已有 `node-role.kubernetes.io/control-plane:NoSchedule` taint** → 文件敘述落後於集群現況（新 session drift），方向有利於 DoD 但矩陣／文件未同步。
- **矛盾**：無硬矛盾；屬「完成」門檻過宽＋文件 drift。

### 2. 1.5 Traefik 與公網 NLB
- **證據檔存在**：`docs/WORKPKG-BN.md`、`docs/WORKPKG-DN.md`、`hwyuan-gitops/docs/WORKPKG-BL.md`、WORKPKG-FO／FT（BL-017／BL-013 修復與持久化，見 `docs/BACKLOG.md` 結案表）、`hwyuan-gitops/platform/traefik/`（values.yaml、manifests.yaml、redirect-https.yaml）✅
- **live 重驗（本抽檢，集群可達）**：
  - `aws elbv2 describe-load-balancers`：`hwyuan-apps-nlb`、`hwyuan-console-alb` 存在 ✅
  - `curl https://whoami.apps.hwyuan.uk/` → **200**；`http://` → **301**（HTTP→HTTPS 生效）✅
  - whoami 回應 `X-Forwarded-For: 140.245.120.154`（真實客戶端公網 IP，與 DN 實測值一致）→ 「客戶端 IP 正確出現在存取日誌」✅
  - repo `values.yaml` 含 `externalTrafficPolicy: Local`＋`preserve_client_ip.enabled=true` annotation＋podAntiAffinity（BL-013/014 持久化）✅
- **DoD 未達／偏差子項**（均有文件記錄，但矩陣列未列明）：
  - 「NLB TLS 443 使用 ACM 萬用憑證、ALPN HTTP2Preferred、proxy protocol v2」→ ❌ ACM 未接 NLB（passthrough、Traefik 自簽憑證，BN 未解項 2；DN §4.2 建議短期維持現狀）；proxy protocol v2＋trustedIPs 未採，改以 preserve_client_ip 達成同结果。
  - 「Argo CD 以 DaemonSet 在工作節點安裝 Traefik」→ 部分：live 為 `traefik` ns Deployment×2（worker，nodeAffinity 排除 control-plane）＋`kube-system/rke2-traefik` DaemonSet×5（**含控制節點**）；Argo CD Application 未註冊（BL 擋點 3，手動 kubectl apply）。
  - 「租戶 entrypoint 30080/30443、console entrypoint 30090」→ ❌ 未見此 port 編號：repo values 為 80/443，live NodePort 30879/30091。
  - 「RBAC 不能讀 Secret」→ 無驗證證據。
  - 301 vs 308 文字（BL-012 待 owner 拍板；当前 live 顯示 301）。

### 3. 1.9 基礎監控
- **證據檔存在**：`hwyuan-gitops/docs/WORKPKG-BL.md`、`docs/WORKPKG-BG.md`、`docs/WORKPKG-EV.md`、`docs/WORKPKG-GW.md`（BL-070/008/009）、`hwyuan-gitops/platform/kube-prometheus-stack/` ✅
- **live 重驗**：`monitoring` ns 10 pods Running（prometheus/alertmanager/grafana/operator/node-exporter×5）✅；port-forward 查 Prometheus API → **targets 33/33 全 up**（與 BL-070 主張一致，EV 三個 down target 結案属实）✅
- **DoD 對照**：
  - 「跑在控制節點並設本機保留期與磁碟上限」→ 保留期/上限 ✅（BL：retention 5d、retentionSize 10GB、PVC 20Gi gp3）；** placement 偏差**：BL 明記「移除所有 control-plane nodeSelector/toleration，監控元件全部改排 worker」，與 DoD「跑在控制節點」相反（已記錄之偏差，live 证实 prometheus 排 worker）。
  - Grafana 儀表板 → ✅ 部署（persistence 关闭、僅 ClusterIP，外部存取未建——BL 擋點 6）。
  - 「Alertmanager 經 SNS 通知」→ ❌ **未做**：live 解 `alertmanager-kube-prometheus-stack-generated` secret，config 之 receivers 僅 `null`；BL 擋點 5、WORKPKG-HB §2、BL-081、WORKPKG-CL（「SNS 無訂閱者」）皆 corroborate「通道未定、未串接」。
  - 「控制節點停機告警另由 CloudWatch 告警經 SNS」→ ❌ **不存在**：live `aws cloudwatch describe-alarms` → **0**；WORKPKG-EZ 資源盤點「alarms 皆 0」corroborate；CONTROL-RECOVERY §4.3 僅為設計提案。
- **矛盾**：**「完成」與 DoD 四項中兩項未做、一項 placement 相反直接矛盾**。建議降「部分」，或維持但列明未達子項與偏差。

### 4. 1.24 generic-app chart
- **證據檔存在**：`hwyuan-charts/STATUS.md`、`hwyuan-charts/charts/generic-app/STATUS-FOLLOWUP.md`（矩陣寫「STATUS-FOLLOWUP.md」為路徑縮寫，檔在 chart 目錄下，非缺失）、WORKPKG-H、WORKPKG-AM ✅
- **live 重驗（本抽檢实跑）**：
  - `helm lint charts/generic-app` → **0 failed** ✅
  - `helm unittest charts/generic-app` → **13 suites／50 tests／5 snapshots 全 PASS**（含 network_test、ingress_test、windows_test——即 AM 補齊之缺口）✅
  - `values.schema.json`、`templates/serverstransport.yaml`、`templates/networkpolicy.yaml`、`tests/windows_test.yaml` 存在 ✅
  - 租戶字串無 `tpl`（templates 僅 `_helpers.tpl` 標準 helper，`grep '{{ tpl'` 0 命中）✅
  - CI：`.github/workflows/helm.yml` 含 helm lint＋helm-unittest 1.3.0 ✅
- **註**：repo 未建／未 push（0.7 同樣限制），CI 僅在 repo 層就緒、未在 GitHub 实跑過；本抽檢以本機 helm 实跑取代驗證。
- **矛盾**：無。**通過**。

### 5. 1.43a 前端：擴縮與資源分頁
- **證據檔存在**：`hwyuan-portal/frontend/STATUS.md`（1.43a 節：❌→已修正，WORKPKG-IL 回填）、WORKPKG-M、WORKPKG-BI、WORKPKG-IL、`plan/docs/ui-plan.md` ✅
- **live 重驗**：`app/apps/[id]/page.tsx` 含 `AutoScalingPanel`（HPA 開關／最少／最多副本，IL 已接線可編輯送出）、`previewAppChange`（`POST /v1/apps/{id}:preview` 費用 delta＋配額檢查）、配額上限顯示（`GET /v1/quotas/limits`，註明「畫面 2-B」）、`cpu_millicores`／`memory_mb` 手動輸入、`CostPreview.tsx` 元件存在 ✅；`npx tsc --noEmit` → **exit 0** ✅
- **DoD 對照**：手動副本數＋每副本 CPU／記憶體 ✅、自動擴縮設定 ✅、自動搬移開關 ✅、送出前費用變化與配額檢查 ✅（经 :preview）、「依 ui-plan.md 畫面 2-B」→ ui-plan.md 存在、程式碼引用畫面 2-B ✅（版面逐像素對照未做，屬可接受）。
- **矛盾**：無硬矛盾；矩陣列註記止於 BI（「AutoScalingPanel（唯讀）」），未含 IL 之可編輯化與補強——**列註記滯後**，建議補註 IL。

### 6. 1.46 欠費停機與恢復
- **證據檔存在**：`hwyuan-operators/billing-worker/STATUS.md`、WORKPKG-K／BJ／IC、`scripts/ic146_rehearsal.py`＋`ic146_rehearsal_output.txt` ✅
- **live 重驗**：`pytest`（billing-worker）→ **61 passed** ✅（矩陣列「13 測試通過」為早期數字，後續包累增，非矛盾）；演練輸出 ALL PASS：web(2)/api(3) 缩 0、pod 全終止、HTTPRoute 撤除、topup 後快照還原＋路由重建、冪等 check、9 次 kubectl 呼叫清单逐條在案 ✅
- **DoD 對照**：餘額不足→宽限期→缩 0＋撤路由→儲值恢復 ✅（状态机 LOW_BALANCE→GRACE_PERIOD→SUSPENDED→ACTIVE 全鏈路，真 runner 非 fake）。
- **小註記**：(a) 輸出實有 **13 條 [PASS]**，文件記「12 項断言／12/12 PASS」——計數口径差异（可能未計冪等項），建议對齐；(b) DoD「通知」僅為狀態機語意（`state.py`：LOW_BALANCE「已通知租戶」），**無實際送達通道證據**（与 1.9 之 Alertmanager/SNS 缺口同源）；(c)「宽限期後 5 分鐘内」之時限未実測（演練以時間壓縮推进 73h）；(d) AWS Budgets 未設定（列內已註明）。
- **矛盾**：無硬矛盾。**維持**（带上述註記）。

### 7. 1.56 compose-normalizer
- **證據檔存在**：`hwyuan-operators/compose-normalizer/STATUS.md`（DoD 對照表逐條 ✅ 附實作位置）、`VERIFY.md`、`compose_normalizer/`（limits.py、safe_extract.py、yaml_safe.py 等）、`tests/` ✅
- **live 重驗**：`pytest tests/ -q` → **30 passed** ✅（矩陣列「26 測試」為舊數字，只增不減，非矛盾）
- **DoD 對照**：大小上限（compose 256KiB、壓縮檔 10MiB）✅、解壓拒绝对路径/`..`/符號連結 ✅、`docker compose config --format json` 实跑（VERIFY.md smoke，docker 29.1.3＋compose v2.40.3）✅、遠端 include/extends 拒 ✅、YAML 別名展開上限＋執行時間上限 ✅、缺少變數清单回傳 ✅
- **註**：部分上限值（`.env` 256KiB、檔案數 256、未壓縮 64MiB、alias 100k、timeout 30s）為【推定】，文件已如实標注；硬連結不適用（ZIP 無硬連結概念）已説明。
- **矛盾**：無。**通過**。

### 8. 2.10 EFS 跨 AZ 共享卷評估
- **證據檔存在**：`docs/evaluations/efs.md`（55 行）、`docs/WORKPKG-CB.md`、`lab/EFS-TEST.md`、`hwyuan-gitops/platform/efs-csi/` ✅
- **CB 實測属实**：fs-03c0dd792405db57b（3 AZ mount target 全 available）、EFS CSI driver（controller 3/3、node DS）、PVC Bound、跨節點跨 AZ 双向读写（writer@172-31-0-41／reader@172-31-38-199）、测畢清理 ✅
- **矛盾（三处）**：
  1. `docs/evaluations/efs.md` §7 **自述**：「本文件为评估设计，无实测数据；任務 2.10 标记 `[待実測]`，**維持未完成状態**，待 §5 驗證計画執行後回填」——评估文件从未依 CB 结果回填更新，與矩陣「完成」直接矛盾。
  2. DoD 核心為「EFS CSI **在 Kata 內**的可用性與效能」：CB 未解決事項 2 明記「Kata pod 內掛 EFS 未測……属另一工作包範圍」；且 Kata 在 Lab 根本不可行（t3.large 無 KVM，1.12 偏差、1.13／1.13a 未開始）——DoD 核心子項**未實測且在 Lab 不可實測**。
  3. CB 的 E2E 僅覆蓋「AZ 故障時資料仍可用」之方案选项側（跨 AZ 挂载读写），未含 Kata、未含效能数据（fio/dd）、未含 AZ 故障模拟。
- **裁決**：「完成」不成立；建議降「部分」，或維持但列明：Kata 子項受阻（硬件限制）、评估文件 §7 需同步 CB 结果、效能／故障模拟未做。

## 三、未解決事項

1. **矩陣統計表與列不一致（新發現）**：`STATUS-MATRIX.md` 統計表記「完成 22／部分 134／未開始 7／本機無法 3」，但逐列扫描 166 列实得「完成 **23**／部分 **133**／未開始 7／本機無法 3」（合計 166 不變）。JZ 註記称已同步為 22/134，其後應有一列升等未回写統計表。本包範圍僅寫本檔、不改矩陣，移交下一版矩陣回收包裁決。
2. **1.9 與 2.10 之「完成」矛盾**（見上）：需 owner／parent 裁決降等或補偏差註；1.9 另連動 BL-081（告警通道待 owner 拍板）——若 owner 选定通道，1.9 之 SNS 子項方可閉環。
3. **0.26 文件 drift**：EL/FV 記「taint 未施加」，当前集群 live 已有 control-plane NoSchedule taint；§6／§7 與矩陣列需同步，並确认 taint 是谁／何时施加（新 session 部署自帶？）。
4. **0.26 之 pool=control 選擇器與壓測**、**1.5 之 ACM@NLB／entrypoint port 編號／RBAC Secret 驗證／Argo CD 安裝方式**：均為已記錄但未閉環之 DoD 子項，建议下一輪把「完成」列的偏差子項汇总成 BACKLOG 條目逐一追蹤。
5. **斷言計數口径**：1.46 演練輸出 13 條 [PASS] vs 文件「12 項断言」；建议對齐（不影響结论）。
6. **路徑縮寫**：矩陣「STATUS-FOLLOWUP.md」「WORKPKG-BL.md」為縮寫（实際在 `hwyuan-charts/charts/generic-app/` 与 `hwyuan-gitops/docs/`），檔皆存在；建议矩陣补全路徑避免誤判缺失。
7. **測試數字時效**：1.46（13→61）、1.56（26→30）矩陣列數字落後於实跑；属快照時點差异，非矛盾，但建议矩阵回收時刷新。
8. **抽樣限制**：本包僅抽 8／23 完成列（未抽：1.7、1.17、1.18、1.20、1.32、1.34、1.35、1.37a、1.43b、1.43d、1.44、1.45、1.50、1.63、2.1）；已抽樣中 1.9／2.10 出現矛盾，**未抽樣列存在同類矛盾之風險**（尤其同属告警鏈之 0.19a、同属前端之 1.43b／1.43d），建议后续批次覆蓋其余 15 列。

## 附：本抽檢之 live 驗證指令摘要（可重跑）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get nodes                                    # 5 節點 Ready（含 control-plane）
kubectl get pods -n monitoring -o wide               # 監控棧 10 pods Running
# Prometheus targets：port-forward svc/kube-prometheus-stack-prometheus → /api/v1/targets → 33/33 up
kubectl get secret alertmanager-kube-prometheus-stack-generated -n monitoring \
  -o jsonpath='{.data.alertmanager\.yaml\.gz}' | base64 -d | gunzip   # receivers 僅 "null"
kubectl get node <control> -o jsonpath='{.spec.taints}'               # control-plane:NoSchedule 存在（與 EL/FV 文件不符）
aws elbv2 describe-load-balancers --profile hwyuan --region us-west-2 # hwyuan-apps-nlb、hwyuan-console-alb
aws cloudwatch describe-alarms --profile hwyuan --region us-west-2 --query 'length(MetricAlarms)'  # 0
curl -sk -o /dev/null -w '%{http_code}' https://whoami.apps.hwyuan.uk/  # 200；http → 301；XFF=真实公網 IP
cd hwyuan-charts && helm lint charts/generic-app && helm unittest charts/generic-app  # 0 failed；50/50 PASS
cd hwyuan-operators/compose-normalizer && python3 -m pytest tests/ -q   # 30 passed
cd hwyuan-operators/billing-worker && python3 -m pytest -q               # 61 passed
cd hwyuan-portal/frontend && npx tsc --noEmit                            # exit 0
```
