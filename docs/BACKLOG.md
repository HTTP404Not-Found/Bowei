# BACKLOG — 近 20 份 WORKPKG 未解決事項集中清單

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 產生：2026-12-16（Asia/Taipei）｜工作包 EY（`docs/WORKPKG-EY.md`）
> 選源：依檔案修改時序取最近 20 份 WORKPKG（DW、GAPS、EV、DN、FA、FD、EX、EN、DZ、EM、EF、EL、DV、EA、EI、EG、EE、CD、EB、EC），並納入同日相近日報（EJ、EH、CP、ED、DX、DQ）作為補充來源；共 26 份。
> 規則：本檔只整理、不改動任何來源檔；未刪除或搬移任何檔案；未寫入任何金鑰、密码或权杖。
> 標記沿用來源包慣例：【推定】【不確定】【待查】【待人工】。
> 16:21（WORKPKG-GP）：新增 §五 結案標記——34 條 ✅ 已結案、11 條 ◐ 部分結案（引用来源工作包）；主表「事項」欄已加 inline 標記，快照內容未改動。
> 17:35（WORKPKG-KL）：本輪 54 份新工作包（16:25–17:28）複核——BL-034／BL-065／BL-068 升 ✅；BL-020／BL-029／BL-037 新標 ◐、BL-033 加進展註記（未結案）；新增未解事項 BL-079～BL-098（20 條）；詳見 §六。

## 一、統計摘要

- 總條數：**98**（BL-001～BL-098，無缺號；KL 本輪新增 BL-079～BL-098 共 20 條），達 ≥30 條驗收。
- 阻塞類型分佈（以主類型計，複合標記歸主類）：
  - 範圍外（需另立工作包）：16
  - 文件同步／索引落後：10
  - 待 owner／使用者拍板：11
  - 量測未做／佐證不足：10
  - 環境限制（Lab session／節點存取／憑證輪替）：10
  - 程式碼／chart 缺陷（未修）：9
  - 待人工操作（確認信、浏览器、账号、報價）：5
  - AWS／infra 資源設定＋安全暴露面：5
  - 集群維運／缺陷：4
  - 待確認（非阻塞性問題）：2
  - 注：部分條目為複合類型（如「待 owner 拍板＋程式碼缺陷」），此分佈表以 GP 版加總 78 為準；KL 新增 20 條（BL-079～BL-098）之類型分佈為：範圍外 6、待 owner 拍板 4、環境限制 4、程式碼／chart 缺陷 3、文件同步 2、集群維運 1、量測未做 1（見 §六）。
- 已由其他包resolved、不再列入者見 §三。
- 結案進度（GP 標記，2026-12-16）：**34 條 ✅ 已結案、11 條 ◐ 部分結案**；BL-068／BL-037／BL-020 僅加進展註記（未結案）；詳見 §五。
- 結案進度（KL 複核，2026-12-16 17:35）：本輪 54 份新包（16:25–17:28）後——**37 條 ✅ 已結案**（新增 BL-034·HC／ID、BL-065·GY、BL-068·HG）、**12 條 ◐ 部分結案**（新增 BL-020·JX、BL-029·HO、BL-037·HQ）；BL-033 僅加進展註記（ID 已驗證 SNS→SQS 投递，email 路徑仍阻塞於 BL-032）；另新增未解事項 **BL-079～BL-098（20 條）**；詳見 §六。

## 二、Backlog 總表

| 編號 | 來源包 | 事項 | 阻塞類型 | 建議下一步 |
|---|---|---|---|---|
| BL-001 | DW | 【✅已結案·FJ】`docs/STATUS.md`「本機無法」vs `STATUS-MATRIX.md`「部分」雙標註不一致 | 文件同步 | 整合包一併修，加檔首時點標注 |
| BL-002 | DW | 【✅已結案·FJ】矩陣列內新舊敘事并存（2.9「無文件」舊句、helm-unittest QA F6 舊附註） | 文件同步 | 整合包加「已推翻／時點差異」標記 |
| BL-003 | DW | 【✅已結案·FL】SUC `versions-configmap.yaml` 回填 v1.37.3 屬程式碼變更，未做 | 範圍外 | 留實作包處理 |
| BL-004 | DW | GitHub vs Gitea 平台歸屬矛盾（`hwyuan-infra/STATUS-1.25.md` 記 Gitea；矩陣 0.7 記 GitHub） | 待 owner 拍板 | 裁決歸屬並統一兩處記載 |
| BL-005 | DW | 【✅已結案·FK】PostgreSQL 快取 migration 是否已套用到運行中後端，缺 runtime 佐證 | 量測未做 | 於 runtime 環境查 migration 狀態 |
| BL-006 | DW | 【✅已結案·FK】HPA scale-down 收斂觀察未記（AW 包僅記 scale-up 1→3） | 量測未做 | 下次集群視窗補測縮回行為 |
| BL-007 | DW | 【✅已結案·FK】NodePort 外部可達性未在本環境直接複驗（依 AX 重跑全 OPEN 推定） | 環境限制 | 從外部網路（非集群 internal IP）複驗 30080／30090 |
| BL-008 | EV | 【✅已結案·GI】RKE2 controller-manager／scheduler `bind-address=127.0.0.1`，Prometheus 3 target down；修復設定未實際下發 | 環境限制（無節點 SSH 路徑） | 經 AWS SSM／userdata 在控制節點 `/etc/rancher/rke2/config.yaml` 套用 EV §三方案，驗證 29/29 up |
| BL-009 | EV | 【✅已結案·GI】etcd 2381 若開放為無認證 HTTP，暴露面大 | 安全／AWS 資源 | 任何修復同步補 SG 規則，僅允許叢集內网段 |
| BL-010 | EV | 控制節點公有 IP 每次 Lab 重建浮動（已三變） | 環境限制 | 存取與 SG 規則改用 private IP／SG 內部來源，不硬編碼 IP |
| BL-011 | EV | 【✅已結案·FJ】背景引用 `docs/WORKPKG-BL.md` 不存在 | 文件同步 | 確認係整併或尚未建立，補註記 |
| BL-012 | DN | 【◐部分結案·FK/FU】HTTP→HTTPS 導向實測 308，任務文字寫 301（RFC 7538 語意差異） | 待 owner 拍板 | 確認接受 308；如需字面 301 另評 RedirectRegex |
| BL-013 | DN | 【◐部分結案·FO/FT】ETP=Local＋TG `preserve_client_ip=true` 僅 live 狀態，未入版控；Lab 重設或重 apply 即遺失 | 範圍外（gitops） | 持久化到 values.yaml／manifests，並處理 drift（連動 BL-017） |
| BL-014 | DN | 【◐部分結案·FT】Traefik 容量 2/3：172.31.38.199 无 pod → TG unhealthy | 集群維運 | podAntiAffinity 或 DaemonSet 硬化 |
| BL-015 | DN | 15:10–15:20 全連不通、~15:24 自行恢復，根因【不確定】 | 量測未做 | 若復現，收集憑證／session 更新與網路日誌 |
| BL-016 | DN | 【✅已結案·FU】ACME HTTP-01 與 redirect catch-all 交互未實測（308 是否攔截 `/.well-known/`） | 量測未做 | 走 DNS-01 可免；若走 HTTP-01 先實測並補 path 排除 |
| BL-017 | DN | 【✅已結案·FO】repo 既存不一致：values.yaml vs manifests.yaml 落差、test-app `runAsNonRoot` bug、grpc-example 無效規則 | 程式碼缺陷 | 另立修復包（DN 範圍外） |
| BL-018 | FD | OWNER-ACTIONS／pending-decisions 之 D1–D6 全部待使用者拍板 | 待 owner 拍板 | 拍板後回填【待確認】標記與 pending-decisions.md |
| BL-019 | FD | 藍新／TapPay 費率【待查】（官方費率頁擋爬） | 待人工操作 | 簽約前直接向業者索取報價 |
| BL-020 | FD | 【◐部分結案·JX】`docs/OWNER-ACTIONS.md` 為快照，與 pending-decisions 易脱節 | 文件同步 | 主 agent 每有新「需使用者」事項即回填 §二 blockers 表 |
| BL-021 | EX | 【✅已結案·GP】DELIVERABLES 統計截止第七版矩陣（15:20），其後產出未計入 | 文件同步 | 派第八版矩陣重算包（有 DB 前例） |
| BL-022 | EX | 【✅已結案·FJ】`docs/INDEX.md` 未收錄 DELIVERABLES.md 與 WORKPKG-EX.md | 文件同步 | 下一文件治理包一併補索引 |
| BL-023 | EX | FINAL-URLS 公網 IP 属 Lab 重置後新值，session 到期即失效 | 環境限制 | 對外 demo 前重跑 WORKPKG-EC 量測程序 |
| BL-024 | EX | 公網暴露（console ALB／apps NLB／DNS）之「使用者確認」追溯問題未解 | 待 owner 拍板 | owner 確認暴露風險或正式接受 |
| BL-025 | EN | 【✅已結案·FN】plan-controller 缺陷 A：execute stdin 路径未修（`apply_namespace()`） | 程式碼缺陷 | 修 `plan_controller.py`，補「真叢集 execute」測試 |
| BL-026 | EN | 【✅已結案·FN】缺陷 B：strategic-merge 降級殘留舊資源鍵（如 GPU 鍵） | 程式碼缺陷 | 降級改用 `kubectl replace` 或先 delete 再 apply |
| BL-027 | EN | `--discover` 前綴 `t-` vs `tenant-` 未定案；找不到目標時靜默無警告 | 待 owner 拍板＋程式碼缺陷 | owner 定案前綴；起碼印「發現 0 個 namespace」 |
| BL-028 | EN | 降級時現用量檢查（ops §6.4）未實作 | 範圍外 | 下一輪實作包處理 |
| BL-029 | EN | 【◐部分結案·HO】配額數值仍為【推定】，合理性未驗——HO 已依 GL §2.8 修訂 `plans.yaml` 六方案配額＋`plans-and-quotas.md` v0.2 §9 對照表；惟新配額（0.5／2／4 vCPU）待 owner 核准、價格未回填 | 量測未做 | 待 owner 核准配額＋benchmark 複核＋3.10 成本模型驗證 |
| BL-030 | DZ | `ecr-secret-refresh` CronJob 依赖節點 LabRole（IMDS）；Lab 重啟致 IAM／网络變化時刷新失敗；LabRole 有效期機制【不確定】 | 環境限制 | 監看 CronJob Failed（history 3）；gitops 上線後評估 IRSA |
| BL-031 | DZ | `hwyuan-gitops` 无 `.git`、ArgoCD 无 application，CronJob 為直接 apply | 範圍外 | 日後纳管 `platform/ecr-secret-refresh/` 時避免双重生效 |
| BL-032 | EM | abuse-alerts topic 之 email 訂閱 PendingConfirmation | 待人工操作 | 收件匣點 AWS Notification 確認信（與 platform-alerts 兩封獨立） |
| BL-033 | EM | 確認後未補跑送達驗證——【進展·ID】publish→topic→SQS 投递已實測 ×3（含 queue policy 坑记录）；email 路徑仍待 BL-032 確認信 | 待人工操作 | 兩 topic 各 publish 測試信，≥20 分鐘後查 CloudWatch `AWS/SNS`（NumberOfNotificationsFailed 應 0） |
| BL-034 | EM | 【✅已結案·HC/ID】abuse-alerts 无 producer（無 EventBridge rule 指向）——HC 已建 `hwyuan-guardduty-abuse-to-sns` rule（ENABLED＋target 實測）；ID 端到端投递驗證（GuardDuty 形態訊息 publish→topic→SQS 收到完整 payload ×3） | 範圍外 | Terraform 收編見 BL-035（HC 已寫程式碼、未 apply） |
| BL-035 | EM | 【◐部分結案·FX】Terraform 未同步：CLI 直建 topic，`lab/main.tf` 之 `sns_alerts_abuse` 未 enable/import | 範圍外（IaC） | `var.enable_abuse_alerts=true` 後 apply／import，避免 drift |
| BL-036 | EM | Learner Lab 角色信箱 `112021004@live.asia.edu.tw` 長期可收信性【不確定】 | 環境限制 | 收不到確認信即改用其他信箱 |
| BL-037 | EF | 【◐部分結案·HQ】loki-gateway 缩零（replicas 0/0），经 gateway 的查詢路徑不存在——HQ 已實測 gateway push＋query_range 逐 namespace 查詢全數 success（含租戶隔離 401／空結果）；惟 values.yaml 仍 `replicas: 0`，helm 重渲染歸零風險仍在（FS 未解 1） | 待確認 | 確認縮零是否刻意；收集代理（promtail）未部署見 BL-094 |
| BL-038 | EF | SUC 骨架已裝但無 upgrade Plan；CI gate／server→agent 順序控制未實作 | 範圍外 | 另立 SUC Plan 工作包（與 WORKPKG-Q 結論一致） |
| BL-039 | EF | alb-controller 未安裝 → traefik LoadBalancer svc 永遠 pending | 待 owner 拍板 | 三選一：裝 LBC＋OIDC／IRSA、維持原生 ELBv2 API、或 NodePort＋既有 ALB |
| BL-040 | EF | 【✅已結案·FY】velero `cloud-credentials` 為 voclabs 临时凭証，session 逾期後 `daily-backup` 必失敗 | 環境限制 | 逾期前更新 secret，或改 IRSA／长效凭証 |
| BL-041 | EF | 【✅已結案·FJ】velero CRD 計數差異：BS 文件記 14、實測 13 | 文件同步 | 核對計數口径（是否含 VSL）並修正文件 |
| BL-042 | EL | 【◐部分結案·FV】定案之 `node-taint`（0.26）尚未實際施加（`spec.taints` 空）；需先評估對无 toleration DaemonSet／metrics-server 的影響 | 範圍外 | 另開 taint 工作包：評估影響後施加 NoSchedule |
| BL-043 | EL | 【✅已結案·FV】`RKE2-FINAL-DECISION.md` §6「控制平面節點加 taint」描述未更新現況 | 文件同步 | taint 包定案後一併更新 §6 |
| BL-044 | DV | 【✅已結案·FW】api-guide.md 各表僅涵蓋舊版 28 路徑 curl 範例；23 條新路由無完整範例 | 範圍外 | 另立文件包補範例 |
| BL-045 | DV | 【✅已結案·FW】`hwyuan-portal/backend/openapi.json` 未重新 dump（backend 唯讀範圍限制） | 範圍外 | CO 結束後依 api-reference.md「更新本文件」程序更新 |
| BL-046 | EI | tenant-backup-api 真實 K8s／S3 端到端未測（凭証撤销 `voc-cancel-cred` 期間不可行） | 環境限制 | 凭証恢复後重跑 live smoke（骨架邏輯已以替身驗證無缺陷） |
| BL-047 | EI | namespace 约定冲突：`tenant-<tenant_id>`（backend k8s_exec.py）vs `t-*`（Argo AppProject／CJ） | 待 owner 拍板 | 接入前統一约定（骨架以 resolver 注入規避） |
| BL-048 | EI | 排程 labelSelector `hwyuan.uk/backup: "true"` 命中层级語意未實測 | 量測未做 | 真叢集驗證每日排程納入口徑 |
| BL-049 | EI | 费用金额分摊依赖 1.44 OpenCost（未开始） | 範圍外 | 跟 OpenCost 包進度 |
| BL-050 | EI | 【✅已結案·ER/GR】`hwyuan-operators/README.md` 元件清单未更新；CI 未加 `live_smoke.py --check` | 文件同步 | owner 回填 README；CI matrix 補验证命令 |
| BL-051 | EG | ALB→node:30091 健康檢查 Target.Timeout：node SG 30091 inbound 仅allow NLB SG，未含 ALB SG | AWS／infra 資源 | 執行 EG §交接之 `authorize-security-group-ingress`（node SG 加 ALB SG source）；未修前登入後 forward 回 503 |
| BL-052 | EG | 【◐部分結案·GH】登入端到端未測（需真實浏览器＋有效 Cognito 账号） | 待人工操作 | 安排账号後瀏覽器實測完整鏈路 |
| BL-053 | EG | confidential client 无 secret 之 code exchange【不確定】 | 待確認 | 若回調失敗，改 public client 或另案 |
| BL-054 | EE | 【✅已結案·GA】3.1 DoD 連線層隔離未達成：1.19a deny-all GNP 未部署至租戶 ns | 範圍外 | 部署 GNP 後重測（BX/BZ 已證机制可行） |
| BL-055 | EE | 6443/9345「真正外部不可達」未自證（掃描源出口 IP 在 SG /32 允許清單內） | 量測未做 | 從清單外 IP（如手機熱點）複掃 |
| BL-056 | EE | 節點 public IP 短時間兩輪全變（EIP 未固定），硬編碼 IP 之腳本／文件皆失效 | 環境限制 | 改用 EIP／DNS 記錄；掃描脚本改動態查詢 |
| BL-057 | EE＋DQ | 【✅已結案·FJ】`kubectl` 節點物件 EXTERNAL-IP annotation 與 AWS 實況不符（殘留舊 IP） | 文件同步 | 引用節點位址時以 `aws ec2 describe-instances` 為準 |
| BL-058 | CD | 【✅已結案·FK】缺陷 A：chart `globalnetworkpolicy.yaml` apiVersion `projectcalico.org/v3` 與集群 `crd.projectcalico.org/v1` 不符 | 程式碼缺陷 | apiVersion 改可配置 value 或探測（ED 已做 chart 側机制；見 BL-061） |
| BL-059 | CD | 缺陷 B：chart `limitrange.yaml` 巢狀結構錯誤（應扁平）；helm unittest 捕捉不到 | 程式碼缺陷 | 扁平化；加 `helm template \| kubectl apply --dry-run=server` 验证環節 |
| BL-060 | CD | 【✅已結案·GB】缺陷 C：`tenant-images` ValidatingPolicy 之 ECR 佔位符未替換 → t-* ns 內无法跑任何 workload | 程式碼缺陷／AWS 資源 | ECR mirror 端（1.17／1.18）替換佔位符；替換前租戶 ns 部署類工作皆被擋 |
| BL-061 | CD＋ED | 【✅已結案·GC】dedicated tier 集群實測 BLOCKED；真 Calico 集群未實測（v3 僅算繪【推定】）；portal-api 侧 apiGroup 探测／注入未實作 | 範圍外 | portal-api 注入包＋dedicated 集群量測包 |
| BL-062 | CD | 【◐部分結案·GF】Kyverno legacy 政策未 enforcement；WORKPKG-AD 對 Kyverno 側 tier 錨定之依赖需重評 | 待 owner 拍板 | 裁決 Kyverno enforcement 策略後重評 AD |
| BL-063 | EB | `img-compat` ns 删除（NEXT-ACTIONS #2 P0）未執行：ns 內仍有 Running 负载，可能有其他包引用 | 待 owner 拍板 | 由 NEXT-ACTIONS #2 责任包執行，或 WAI 確認无引用後删除 |
| BL-064 | EB | 【◐部分結案·GG】`cert-demo` 缩零殘留（deployment 0/0＋svc＋2 舊 RS），属平台 ns 非測試殘留授权範圍 | 集群維運 | 如需清理由平台包处理 |
| BL-065 | EC | 【✅已結案·GY】`https://console.hwyuan.uk/api/` 308 導向 `/api` 後本體 404、`/healthz` 亦 404——GY 已重建並部署 frontend 映像（FQ rewrites 上線），實測 `/api` 200（後端 `/health` JSON）、`/api/v1/apps` 401（FastAPI 而非 Next 404）、UI 頁全 200 | 程式碼缺陷 | WebSocket 不代理見 BL-079；`BACKEND_URL` build-time 見 BL-080 |
| BL-066 | EJ | 【✅已結案·GD】terraform dns import 後首次 plan 是否完全乾淨【不確定】（zone 無 tags、NS 記錄順序） | 量測未做 | 實際跑 `import.sh --execute`＋`terraform plan` 確認 |
| BL-067 | EJ | 【✅已結案·GD】`aws_acm_certificate_validation` 收編可行性【不確定】（`validation_record_fqdns` 為 computed） | 量測未做 | 以實測為準，必要時排除該資源 |
| BL-068 | EJ | 【✅已結案·HG】Cloudflare NS 委派 12 筆＋ACM 驗證 CNAME 未納入 import.sh——HG 已修 `import.sh`（`-var-file` 參數序複驗、排除不支援 import 的 `aws_acm_certificate_validation` 2 條、Cloudflare 段 12 NS＋2 ACM CNAME 指令 key 與 main.tf static key 對齊），dry-run 復驗通過；main.tf for_each 問題已修（GQ 前包） | 範圍外 | 實際 apply／import 執行屬後續 IaC 收編包（連動 BL-035、BL-089） |
| BL-069 | EJ | 兩張憑證在 us-east-1；若最終 ALB 不在 us-east-1，收編後仍需在 ALB 區域另建憑證 | AWS／infra 資源 | 確認 ALB 目標區域後決定 |
| BL-070 | EH | 【✅已結案·GI】Prometheus 3 個 down target（controller-manager／scheduler／etcd 埠），判為 RKE2 部署型态预期 | 範圍外 | 如_need 完整控制面監控，建 ServiceMonitor 指向 RKE2 内嵌端點（連動 BL-008） |
| BL-071 | EH | 【✅已結案·GE】OpenCost 1h window 仅 1 列且成本极低，代表性不足 | 量測未做 | 拉长 window（如 24h）复核 |
| BL-072 | CP | 【✅已結案·GH】未做带 token 端到端测试（SSE 串流、日誌 WS、terminal WS 需有效 JWT） | 待人工操作 | 取得有效 Cognito／开发模式 JWT 後验收实际行为 |
| BL-073 | CP | 【✅已結案·GJ】`ecr-pull` 凭証随 voclabs 轮替失效（12h），任何 pod 重排／新节点拉取都可能再遇到 ErrImagePull | 環境限制 | 改 IRSA／长效凭証，或把「重建 ecr-pull」纳入 standard runbook（`lab/FRONTEND-REDEPLOY.md`） |
| BL-074 | DX | 【✅已結案·FP】`lab/control-userdata.sh`／`worker-userdata.sh` 硬編碼 token 本體仍在檔內（仅靠 .gitignore 雙重覆蓋保護） | 安全／程式碼缺陷 | 仿 `hwyuan-infra` 模板改 `$RKE2_TOKEN` 注入（CZ §5#2 建議） |
| BL-075 | DX | 【◐部分結案·GK】所有目錄仍無 `.git/`；git init 前需覆核 ignore 生效範圍（根層纳 6 子 repo 時需 submodule／排除策略） | 範圍外 | 實作 git 初始化包，先 `git status --ignored` 覆核 |
| BL-076 | FA | 【✅已結案·EP/FS】`logging/loki-gateway` CrashLoopBackOff（新出現）：nginx `[emerg] host not found in resolver "kube-dns..."`，已重啟 4 次；属 DNS resolver 配置／啟動時序問題 | 集群缺陷 | 另立工作包：修 resolver 配置或啟動时序（連動 BL-037） |
| BL-077 | GAPS | AC、DW 属「已派工但報告檔未產出」（AC 任務已由 F／AX 覆蓋；DW 成果已直接回填） | 待 owner 拍板 | WAI 決定補產報告檔或註記結案 |
| BL-078 | GAPS | AL、AT「規劃了但从未派工」；CO、CR 从未見派工紀錄（現行真缺口 22 號含 DR、DS、DT、DU、DY、EK、EO–EW、EY、EZ 纯跳號） | 待 owner 拍板 | 確認无残留缺口則永久除號；仍需要者重新派工，不沿用舊號 |
| BL-079 | GY | WebSocket 不經 Next rewrites 代理——`/v1/apps/{id}/logs`、`/terminal` 之 WS upgrade 不通，需另案（ALB path rule 直達後端、獨立 api 網域或自訂 server；同 FQ 未解 2） | 範圍外 | 另立 WS 代理方案包 |
| BL-080 | GY | `BACKEND_URL` 為 build-time——後端 Service 位址若變需重建映像或 `--build-arg` 注入；`/api/:path*` 等於把後端 `/v1/*` 全部映射到 console 網域（JWT 授權仍在，實測未帶 token 401） | 範圍外 | 評估收斂為明確清單或獨立 api 網域 |
| BL-081 | HB | 告警送達通道未定——SNS email 訂閱確認（連動 BL-032）與 Lambda 橋接或 SMTP／Slack 通道之擇定；決定後需補 Alertmanager config 並驗證送信 | 待 owner 拍板 | owner 定通道→包補 config＋驗證 |
| BL-082 | HB | 控制面修復未持久化——`bind-address=127.0.0.1`、`etcd-expose-metrics`、kube-proxy `metrics-bind-address` 未寫入 userdata／Launch Template，節點重建後可能失效（與 FM §四.2 同一問題；BL-008 修法之持久化缺口） | 環境限制 | 與 BL-013 drift 處理合併為 userdata／LT 持久化包 |
| BL-083 | HB | admin-tg 2/3 targets unhealthy（172.31.0.41、172.31.30.184 timeout）影響 admin 與 grafana 冗餘；grafana.hwyuan.uk 無 ACM 憑證（瀏覽器警告）；Cognito code exchange 未驗證（ALB-AUTH-TEST2 遺留） | 集群維運 | 查 TG target 節點＋簽發 grafana 憑證；先驗證 Cognito exchange 再評估 authenticate-cognito |
| BL-084 | HI | 控制面 requests 98.4% 飽和——首次 apply 僅落地 34/44 Pod（kyverno vpol webhook failurePolicy=Fail 瞬間故障）；承諾密度 SLA 前需擴 control-plane／降平台 requests／修 webhook 穩定性；平台 requests 構成拆解與單節點飽和測試未做 | 量測未做 | 另立控制面容量包（3.3.1 槓桿前提） |
| BL-085 | HE/HS | Kyverno CEL 迁移僅 repo＋CLI 測試就緒、未部署集群；CI 釘 v1.19.2 而 MutatingPolicy 需 v1.20.0；VAP 雙軌重疊（`dedicated-validate-cel` vs `tenant-runtimeclass-and-nodes`）——連動 BL-062 | 待 owner 拍板 | BL-062 裁決後部署 CEL 版＋升 CI 版本矩陣 |
| BL-086 | IG | GitOps 管線未接入——`hwyuan-gitops` 無 `.git`、ArgoCD 0 Applications（bootstrap repoURL 為 `REPLACE_OWNER` placeholder、Gitea 匿名搜尋 0 repo）；2.11 壓測前置未就緒——連動 BL-031、BL-075 | 範圍外 | IG-1 包：建 Gitea repo→push→替換 placeholder→apply root-app（預估 ≥50 呼叫） |
| BL-087 | JC | ECR pull-through 4 條需上游憑證 secret（dockerhub／ghcr／gitlab／chainguard，憑證來源未定）；azurecr 第 8 條需實際 ACR host；Lab 生命週期：rules 隨账号撤销消失 | 待 owner 拍板 | owner 定憑證來源；Terraform／CLI 一致性留 IaC 收編包 |
| BL-088 | JB | Terraform state backend 未启用（`versions.tf` backend 區塊為註解）；state init→import→plan 收斂未執行（bucket 已建就緒）；Lab session 回收風險；bucket 內 2 個 verify 物件保留待cleanup 評估 | 環境限制 | 依 WORKPKG-A 順序執行 state 初始化包（連動 BL-035、BL-089） |
| BL-089 | HC | IaC 收編未做——CLI 直建資源（abuse rule＋target、topic、ECR rules、EventBridge）與 Terraform 狀態未對齊，apply 前須先 import；`enable_abuse_alerts` apply 未執行——連動 BL-035、BL-068、BL-088 | 範圍外（IaC） | 另立 IaC 收編包：import→plan 收斂→apply |
| BL-090 | HO | 定價未決——`price_cents` 全數 `null`；`pricing.md` 引用舊配額需重核；專屬方案機型綁定【推定】（低價與高配額不可並存，需調價或再降配額）；共享方案新配額（0.5／2／4 vCPU）待 owner 核准——連動 BL-018 | 待 owner 拍板 | OWNER-ACTIONS D1–D6 批量拍板→回填 pricing.md／plans.yaml |
| BL-091 | IF/HD | 集群資料層未productionize——sqlite `/tmp/dev.db` 為 pod 本體暫存（pod 重建即丟資料，含 JM 種子資料）；WS 路徑 `?token=` 进 uvicorn access log（需 reverse proxy 清除或改短效 ticket）；operator 路徑（`/v1/admin/*`）未測（租戶池無 operator 使用者） | 程式碼缺陷 | 另立資料层 productionize 包（連動 RDS PostgreSQL） |
| BL-092 | JM | rebalance 叢集側 executor 未接線——`execute` 只寫 audit＋SSE、不實際搬移 Pod；Node 資料無自動同步（人工種子、pod 重啟即失）；cordon／drain 僅改 portal DB 狀態；ASG CA 採用未驗（Lab 無真實 ASG） | 範圍外 | 另立 cluster→portal sync＋executor 包（1.55 驗收前提） |
| BL-093 | JS | etcd 還原 runbook／腳本 4 處錯誤未修（`docs/runbooks/etcd-restore.md`、`phase3-dr-etcd-restore.sh`：bucket 名稱、token 路徑、restore-path 語法、TF_DIR）；正式 cluster-reset 還原演練未執行（破壞性、需雙重確認）；快照無客戶端加密（僅 SSE-S3、含 K8s Secrets） | 文件同步 | 先修 runbook；演練待窗口＋營運者與使用者雙重確認 |
| BL-094 | HQ | Loki 收集代理未部署——全叢集無 promtail／fluent-bit DaemonSet（1.10 DoD「收集代理」未達）；多租戶 org ID 策略未定（gateway 僅要求任意 `X-Scope-OrgID`、未對接租戶名單）；gateway svc port 命名誤導（`http-metrics`） | 範圍外 | 另立收集代理部署包＋org ID 綁定設計 |
| BL-095 | IE | generic-app chart BUG-IE-1～6 未修（本輪以 values workaround 驗證，模板級修復需 owner 裁決）；`examples/job.yaml` 實測失敗、`dind.yaml` 在 Kata 下不通；OCI `helm pull` 讀回維持 BLOCKED（IAM explicit deny）；IngressRoute 端到端 HTTP 未測 | 程式碼缺陷 | chart 修復包（owner 裁決後）＋補回規 unittest |
| BL-096 | IK/HT | 混沌演練殘留——真實停機 RTO（3.5 判準 #2–#4）未驗證（任務限制不得真停 EC2，需雙重確認）；`chaos-tests.md` §3.5 實測記錄與 `chaos-control-node.sh` 内建 IP 已失效未回填；portal 維護頁未測（1.5／1.6 未部署）；新節點 `ip-172-31-6-23` 疑即 `hwyuan-worker-kvm` 未以名稱／標籤實測證實——連動 BL-057 | 環境限制 | 文件回填包＋演練待窗口；節點身分以 `aws ec2 describe-instances` 實測證實 |
| BL-097 | JD | node-broker 真實 IAM 回收未測（Lab `iam:CreateRole` implicit deny）；EIP 綁定／解綁執行個体實測待集群 DiskPressure 解除；drain 的真實 k8s 動作（cordon＋evict）僅離集群邏輯驗證 | 環境限制 | 正式帳號／集群恢復後補測 |
| BL-098 | HA | 文件衛生——`scripts/link-check-ignore.txt` 約 90 條需維護（對應檔建立時移除條目、免遮蔽真死鏈）；計劃檔仍未建立（`WORKPKG-FR.md`、`compose-converter/STATUS.md`、`_aws-preflight.md`）；`hwyuan-ol` repo 不存在（路徑待提供）；`plan_controller.py` 残留簡體用字——連動 BL-022 | 文件同步 | 下一文件治理包一併處理 |

## 三、已解決／已被后续包吸收之項目（僅供追溯，不入 backlog）

| 原事項 | 来源 | 結案依据 |
|---|---|---|
| Completed pods 殘留（54 個：demo 15、hwyuan-portal 10、img-compat 8、descheduler 3、kyverno 3、site-demo 3 等） | CP#3、EC、EA#4 | WORKPKG-FA（15:36–15:38）全數清除，0 殘留 |
| `default/ebs-csi-driver-test` Pending pod | EA#1、EF#6 | EA 已删除（helm test hook 永久排不進根因已記）；EF  observes 為删除前記錄 |
| `cd-ctl-net` Terminating ns | EH#4 | EB 盤點確認已由其他代理完成删除，无殘留 |
| gnp-bz-test／bs-restore-demo／bs-restore-src 測試 ns | BZ／BS 移交 | EB 已删除 |
| WORKPKG-BR 未解決事項 #2（`tests/logs/`） | BR | DX 已以 .gitignore 補強覆盖 |
| console 404→200（frontend 新映像上線） | CP | 2.5 驗證通過（15:26） |

## 四、使用規則

1. 新工作包參照本表時，以「編號」引用（BL-xxx），避免重新敘述。
2. 同一事項被兩包提及者已整併（如 BL-037／BL-076、BL-057、BL-058／BL-061、BL-008／BL-070）；整併時保留全部来源包標注。
3. 【不確定】【推定】【待查】標記為来源包原文判定，引用時不得升级為定論。
4. 拍板类（BL-004、012、018、024、027、039、047、062、063、077、078）建議主 agent 汇总進 `docs/OWNER-ACTIONS.md`／`pending-decisions.md` 一次性請示。
5. 本檔為快照；来源包后续更新時由下一文件治理包同步（連動 BL-020、BL-021）。

## 五、結案標記（WORKPKG-GP，2026-12-16 16:21）

> 判定原則：僅「来源包自述已修且驗證」或「本包可核對之實測證據」方標 ✅；来源包原文含【不確定】【推定】、或修復未部署／未 apply／待 owner 拍板者，僅標 ◐（部分結案）——依 §四.3 不得升級為定論。主表快照未改動，標記同步見主表「事項」欄。

### 五-1 ✅ 已結案（34 條）

| BL | 結案依據 | 證據摘要 |
|---|---|---|
| BL-001 | WORKPKG-FJ | `docs/STATUS.md` 0.4 列已加 17:24 UTC 時點註記 |
| BL-002 | WORKPKG-FJ | `STATUS-MATRIX.md` §4.3 已加註（舊 IP 為 Lab session 暫值） |
| BL-003 | WORKPKG-FL | SUC versions-configmap 回填（v1.37.3）驗證已到位，无需再動作 |
| BL-005 | WORKPKG-FK | 實測：runtime 為 SQLite、PostgresTTLCache 迁移未落地（問題已答） |
| BL-006 | WORKPKG-FK | HPA scale-down 全週期實測完成 |
| BL-007 | WORKPKG-FK | 外部可達性重測 8/8 200 |
| BL-008 | WORKPKG-FM 評估＋WORKPKG-GI 實施 | SSM 改 bind-address＋重啟 rke2-server；Prometheus targets 29/29 up |
| BL-009 | WORKPKG-FM 評估＋WORKPKG-GI 實施 | etcd 2381 綁定節點私有 IP；SG 確認無 0.0.0.0/0 暴露 |
| BL-011 | WORKPKG-FJ | velero values 存在於 gitops repo 已驗證 |
| BL-016 | WORKPKG-FU | 實測：ACME HTTP-01 被 catch-all redirect 攔截；結論＋替代方案（DNS-01／cert-manager）已記錄 |
| BL-017 | WORKPKG-FO | 三處 repo 不一致全數修復（traefik values／manifests、test-app runAsNonRoot、grpc-example） |
| BL-021 | WORKPKG-ET＋本包 GP | 矩陣第八版（21／135／7／3）；`DELIVERABLES.md` 本包同步；`STATUS.md` 已同步 |
| BL-022 | WORKPKG-FJ 驗證＋WORKPKG-FE 收錄 | `DELIVERABLES.md` 與 `WORKPKG-EX.md` 已入 INDEX |
| BL-025 | WORKPKG-FN | 缺陷 A 已修；pytest 38 passed（原 32） |
| BL-026 | WORKPKG-FN | 缺陷 B 已修（同上） |
| BL-040 | WORKPKG-FY | Velero 臨時憑證自動刷新 CronJob 實作＋驗證（仿 ecr-secret-refresh） |
| BL-041 | WORKPKG-FJ＋WORKPKG-FZ | velero CRD 計數實測 13；`WORKPKG-BS.md` 文末加附註（FZ，sha256 保留） |
| BL-043 | WORKPKG-FV | control-plane taint 評估完成（§6 現況已同步；結論：暫不施加） |
| BL-044 | WORKPKG-FW | `api-guide.md` 補 28 條新路由 curl 範例 |
| BL-045 | WORKPKG-FW | `openapi.json` 重新 dump（56 路徑／71 操作） |
| BL-050 | WORKPKG-ER＋WORKPKG-GR | README 補齊（14 元件／581 測試）；CI 加 live_smoke --check；GR 確認兩項閉合 |
| BL-054 | WORKPKG-GA | deny-all tenant GNP 部署 t-* 測試 ns＋3.1 連接層隔離重測成立 |
| BL-057 | WORKPKG-FJ | 矩陣節點位址註記已加；GG 另備妥其余 24 份文件統一註記文字（未套用） |
| BL-058 | WORKPKG-FK | whoami 外部重測 200 |
| BL-060 | WORKPKG-GB | 真實 ECR 值已填入＋Kyverno 政策測試（註：tenants/* repo 尚未建立，屬另行發現） |
| BL-061 | WORKPKG-GC | portal-api GNP apiGroup 探測／注入已實作（`tenant_chart.py`） |
| BL-066 | WORKPKG-GD | 3 zone＋2 ACM 憑證收編入 state；terraform plan exit 0（18 add／5 change／0 destroy） |
| BL-067 | WORKPKG-GD | 實測：`aws_acm_certificate_validation` 不支援 import（provider 5.100.0），應排除於收編清單 |
| BL-070 | WORKPKG-GI | Prometheus 3 個 down targets（controller-manager／scheduler／etcd）轉 up |
| BL-071 | WORKPKG-GE | 24h window 複核：原「1h 單列」不復現（149–151 列）；24h 待資料累積後再驗 |
| BL-072 | WORKPKG-GH | 真 Cognito JWT（SRP）＋本機 production 模式 E2E＋WS 協定驗證 |
| BL-073 | WORKPKG-GJ | `runbooks/ecr-pull-rebuild.md` 納入 docs/runbooks＋INDEX |
| BL-074 | WORKPKG-FP | userdata 硬編碼 token 改 `$RKE2_TOKEN` 注入 |
| BL-076 | WORKPKG-EP＋WORKPKG-FS | loki-gateway svc 無 endpoints／CrashLoop 修復（15:59 驗證） |

### 五-2 ◐ 部分結案（11 條）

| BL | 已有進展 | 残留 |
|---|---|---|
| BL-012 | FK／FU 量測：GET→301、HEAD／POST→308（方法相依） | 是否改 redirect 行為仍待 owner 拍板 |
| BL-013 | FO／FT：repo 層持久化（ETP＝Local＋NLB TG preserve_client_ip） | 雲端側 TG 屬性需 Lab 重設後 manual 重跑（FT 未解 2） |
| BL-014 | FT：podAntiAffinity 硬化完成（repo 層） | 未 apply 集群 |
| BL-034 | FX：abuse-alerts producer 設計完成（EventBridge rule） | 程式碼未實作 |
| BL-035 | FX：Terraform `enable_abuse_alerts` 對齊 true＋validate 通過 | 未 apply |
| BL-042 | FV：taint 影響評估完成（結論：暫不施加） | 若未來施加需另立工作包 |
| BL-052 | GH：真 Cognito JWT E2E 完成（API 層） | 浏览器级登入鏈路未覆蓋 |
| BL-062 | GF：排查完成——Kyverno v1.20 無 legacy 開關、根因確認 | 處置（改寫 VAP 或退役）待 owner 拍板 |
| BL-064 | GG：cert-demo 殘留盤點＋清理建議完成（10 物件） | 未刪除：待 owner 核准 |
| BL-065 | FQ：源碼修復（`next.config.mjs` rewrites＋`API_BASE` 注入）＋本機驗證（308→200） | **映像未重建、对外 404 未解**——需部署工作包 |
| BL-075 | GK：`git-strategy.md` 策略定案 | repo 未實際 git init |

### 五-3 進展註記（未結案）

| BL | 註記 |
|---|---|
| BL-068 | GD 實測收編 3 Route 53 zone＋2 ACM 憑證、首次 plan 通過（BL-066／067 已結案）；惟 `import.sh` 參數順序缺陷與模組 for_each 問題未修、Cloudflare 委派記錄覆蓋未確認——見 `docs/WORKPKG-GD.md` 未解事項 |
| BL-037 | EP／FS 已修 loki-gateway CrashLoop（BL-076 結案）；values.yaml 仍 `replicas: 0`，helm 重渲染歸零風險仍在（FS 未解 1） |
| BL-020 | FJ 明確未修（超出其範圍）；OWNER-ACTIONS 快照落差待主 agent 處理 |
| BL-010 | GG／GA：集群新增第 5 節點、公網 IP 再浮動（44.247.27.229→16.147.49.51 等）——維持未結案 |

## 六、KL 複核記錄（2026-12-16 17:35，WORKPKG-KL）

> 範圍：本輪 54 份新工作包（16:25–17:28 產出，清單見 `docs/WORKPKG-KL.md` §二）逐包複核其「未解決事項」，與既有 78 條交叉比對。
> 慣例：只改本檔主表「事項」欄之 inline 標記與統計；§五 為 GP 快照、內容未改動；未刪除或搬移任何檔案；未寫入任何金鑰。

### 六-1 結案狀態變更（6 條）

| BL | 變更 | 依據（來源包實測） |
|---|---|---|
| BL-034 | ◐（FX）→ **✅·HC/ID** | HC 建 `hwyuan-guardduty-abuse-to-sns` EventBridge rule（ENABLED＋target 實測）；ID 端到端投递驗證：GuardDuty 形態訊息 publish→SNS topic→SQS 收到完整 payload ×3 |
| BL-065 | ◐（FQ）→ **✅·GY** | GY 重建並部署 frontend 映像（FQ rewrites 上線）；實測 `/api` 200、`/api/v1/apps` 401（FastAPI 回應而非 Next 404）、UI 頁全 200 |
| BL-068 | （GD 進展註記）→ **✅·HG** | HG 修 `import.sh`：`-var-file` 參數序複驗、排除不支援 import 之 `aws_acm_certificate_validation` 2 條、Cloudflare 段 12 NS＋2 ACM CNAME key 與 main.tf static key 對齊；dry-run 復驗通過。實際 apply／import 另立包（BL-089） |
| BL-020 | （FJ 未修註記）→ **◐·JX** | JX 已將 `decisions.md` 與 OWNER-ACTIONS D1–D6 對齊；快照脱節風險降為部分結案 |
| BL-029 | 未結案 → **◐·HO** | HO 依 GL §2.8 修訂 `plans.yaml` 六方案配額＋`plans-and-quotas.md` v0.2 §9 對照表；新配額待 owner 核准、價格未回填（轉列 BL-090） |
| BL-037 | 未結案 → **◐·HQ** | HQ 實測 loki-gateway push＋query_range 逐 namespace 查詢全數 success（含租戶隔離 401／空結果）；values.yaml 仍 `replicas: 0`，helm 重渲染歸零風險仍在 |

另：BL-033 加進展註記（ID 已驗證 SNS→SQS 投递 ×3 並记录 queue policy 坑）；email 路徑仍阻塞於 BL-032（確認信），**不結案**。

### 六-2 新增未解事項 BL-079～BL-098（20 條，主表已列入）

| BL | 來源包 | 主旨 | 類型 |
|---|---|---|---|
| BL-079 | GY | WebSocket 不經 Next rewrites 代理，WS upgrade 不通 | 範圍外 |
| BL-080 | GY | `BACKEND_URL` build-time；`/api/:path*` 全映射暴露面 | 範圍外 |
| BL-081 | HB | 告警送達通道未定（SNS email／Lambda／Slack） | 待 owner 拍板 |
| BL-082 | HB | 控制面修復未持久化至 userdata／LT | 環境限制 |
| BL-083 | HB | admin-tg 2/3 unhealthy＋grafana 無憑證＋Cognito exchange 未驗 | 集群維運 |
| BL-084 | HI | 控制面 requests 98.4% 飽和；密度 SLA 前提未達 | 量測未做 |
| BL-085 | HE/HS | Kyverno CEL 未部署集群；CI v1.19.2 釘版；VAP 雙軌重疊 | 待 owner 拍板 |
| BL-086 | IG | GitOps 管線未接入（無 `.git`、ArgoCD 0 Apps、placeholder） | 範圍外 |
| BL-087 | JC | ECR pull-through 上游憑證来源未定；Lab 生命週期風險 | 待 owner 拍板 |
| BL-088 | JB | Terraform state backend 未启用；init/import 未執行 | 環境限制 |
| BL-089 | HC | IaC 收編未做（CLI 直建資源與 TF 狀態未對齊） | 範圍外 |
| BL-090 | HO | 定價未決（`price_cents` 全 null）；機型綁定【推定】 | 待 owner 拍板 |
| BL-091 | IF/HD | 集群資料層未 productionize（sqlite 暫存、token 进 log） | 程式碼缺陷 |
| BL-092 | JM | rebalance executor 未接線；Node 資料無自動同步 | 範圍外 |
| BL-093 | JS | etcd 還原 runbook 4 處錯誤；演練未做；快照無客戶端加密 | 文件同步 |
| BL-094 | HQ | Loki 收集代理未部署；org ID 策略未定 | 範圍外 |
| BL-095 | IE | generic-app chart BUG-IE-1～6 未修；OCI 讀回 BLOCKED | 程式碼缺陷 |
| BL-096 | IK/HT | 混沌演練 RTO 未驗證；文件 IP 失效未回填 | 環境限制 |
| BL-097 | JD | node-broker 真實 IAM 回收／EIP／drain 未測（Lab 限制） | 環境限制 |
| BL-098 | HA | 文件衛生：link-check-ignore ~90 條、計劃檔未建、簡體残留 | 文件同步 |

### 六-3 未動者說明

- 其餘 66 條（BL-001～BL-078 中未上列者）：本輪新包未提出足以結案或降級之實測證據，維持 GP 版狀態；若後續包有實測進展，由下一輪複核包更新。
- §三（已 resolved 追溯）、§四（來源包索引）、§五（GP 結案快照）：未改動。
