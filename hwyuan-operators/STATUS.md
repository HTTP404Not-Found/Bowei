# STATUS.md — hwyuan-operators 實作狀態

本 repo 範圍：hwyuan 平台中「可獨立實作與測試」的決策／轉換／策略元件。
來源計畫：`plan/docs/tasks.md` 與 `plan/docs/architecture.md`。
語言：Go 1.27.1（node-attestor、compose-converter，純標準函式庫）與 Python 3.14（其餘元件），皆以單元測試離線驗證（mock，不連真實 AWS／K8s）。

> 測試數基準：2026-12-16 全元件重跑驗證（乾淨 shell、Python 3.14.9／pytest 9.2.0、Go 1.27.1 linux/arm64，全部 0 失敗）。以 DC `docs/TEST-RUN-final.md`（15:05–15:10）為對照基準；其後 WORKPKG-DO 為 image-importer 增補 66 個 SSRF 測試（39→105），而 image-inspector（57）與 tenant-backup-api（47）不在 DC 九元件範圍內，本表一併回填至最新。回填明細與差異說明見 `docs/WORKPKG-DY.md`。WORKPKG-GM 再更新（2026-12-16）：補入 plan-controller（2.22，38 tests；原 WORKPKG-ER 記 32，其後 WORKPKG-FN 修缺陷並新增 6 個回歸測試），Go 段改以實測 47 個頂層測試計，總表為 14 元件／**587**（Python 540＋Go 47）；明細見 `docs/WORKPKG-GM.md`。

## 一、元件目錄總表

| 元件目錄 | 對應任務 | 測試數 | 狀態 |
|---|---|---|---|
| `node-attestor/` | 0.28、1.27a（控制／專屬節點認證） | 20 | ✅ 完成（Go；含 `manifests/node-attestor.yaml` 範例，未 apply） |
| `compose-converter/` | 1.57（compose → generic-app values 轉換報告）、1.64（相容性測試 Go 端） | 42 | ✅ 完成（Go；含 `testdata/demo-stack.json` 端到端 fixture＋`testdata/compat/` 10 fixture 相容性測試） |
| `compose-normalizer/` | 1.56（compose 正規化：大小上限、安全解壓、變數插值、缺變數清單） | 30 | ✅ 完成（Python；本機 docker compose v2 已實際跑通 smoke test） |
| `image-inspector/` | 1.36（manifest 解析、SSRF 守衛、Schema 1 拒絕、平台選擇） | 57 | ✅ 完成（Python；純本地邏輯＋fixture） |
| `image-importer/` | 1.36a（ECR mirror 路徑規劃、digest 去重、crane 命令產生） | 109 | ✅ 完成（Python；命令字串測試，不執行 crane） |
| `dispatch-engine/` | 1.37（映像取得與派送決策：共享／dedicated-gpu／dedicated-x86／arm64／windows-2022） | 60 | ✅ 完成（Python） |
| `docker-run-parser/` | 1.37a（`docker run` 參數解析，介面定義 4） | 30 | ✅ 完成（Python；輸出直接喂 dispatch-engine 做整合測試） |
| `node-broker/` | 1.26、1.27、1.28（專屬節點建立、token 交付、健康替換、回收、EIP） | 72 | ✅ 完成（Python；MockIAM/EC2/SSM，IRSA 政策模擬） |
| `tcp-gateway/` | 1.30（TCP 路由：NLB listener 容量公式、NodePort 分配、DNS 名稱） | 33 | ✅ 完成（Python；MockNLB） |
| `billing-worker/` | 1.45（計費：費率預估、OpenCost 對帳多退少補、餘額狀態機） | 61 | ✅ 完成（Python；Decimal 計費、MockOpenCost） |
| `abuse-worker/` | 1.48、1.49（GuardDuty finding 處置、信任狀態機、檢舉分流） | 50 | ✅ 完成（Python；hook 注入模式） |
| `app-reconciler/` | 1.38（desired vs Argo CD actual 差異比對與矯正動作） | 33 | ✅ 完成（Python；missing／orphan／drift） |
| `plan-controller/` | 2.22（讀 `plans.yaml` → 租戶 namespace 的 ResourceQuota＋LimitRange：render／patch／apply） | 38 | ✅ 完成（Python；純函式＋可注入 runner，`--execute` 才呼叫 kubectl） |
| `tenant-backup-api/` | 2.1a（租戶持久卷備份／還原／下載） | 65 | 🟡 骨架完成（Python；未連 Lab 實測） |
| **合計** | — | **700** | 14 個元件測試全數通過（0 失敗；Python 638＋Go 62；WORKPKG-NY 2026-12-16 實測回填） |

各元件的詳細 DoD 對照見其子目錄 `STATUS.md`（compose-converter、plan-controller 尚無子目錄 `STATUS.md`，見 `docs/WORKPKG-DY.md`／`docs/WORKPKG-GM.md` 未解決事項）；實際測試輸出見各子目錄 `VERIFY.md`（plan-controller、tenant-backup-api 尚無，見 `docs/WORKPKG-GM.md`）。

## 二、跨元件整合點

- `docker-run-parser` → `dispatch-engine`：parser 的 `host_level`／`dedicated_reasons`／`gpu_required` 直接作為 dispatch 輸入（已做整合測試）。
- `compose-normalizer` → `compose-converter`：normalizer 產生「已正規化」compose JSON，converter 的輸入契約即此格式。
- `image-inspector` → `image-importer` → `dispatch-engine`：inspector 解析 digest／platform，importer 規劃 crane 匯入命令，dispatch 依映像屬性改派節點池。
- `node-broker` → `node-attestor`：broker 的登錄表（`registry.py`）填充 attestor 的 `Config.Dedicated` 比對介面（1.27a）。
- `billing-worker` ↔ `app-reconciler`／`tcp-gateway`：停機 hook（縮到 0、撤路由）為呼叫端注入介面。
- `plan-controller` ← `hwyuan-portal/backend/data/plans.yaml`：唯讀方案定義；`render`／`patch`／`apply` 三模式，預設 dry-run，`--execute` 才呼叫 kubectl。
- `tenant-backup-api` → Velero：封裝 `velero` namespace 的 Backup／Restore CR（`manifests/tenant-backup-rbac.yaml` 未 apply）。

## 三、未做清單

以下任務不在本 repo 範圍或尚未實作：

- **1.58–1.63**：compose 堆疊部署管線下游（stack chart、堆疊卷與網路、namespace、API、前端）。1.64 已完成（見 `docs/WORKPKG-J.md` 與 `compose-converter/compat_test.go`）。
- **0.27** aws-cloud-controller-manager、**1.4** Cluster Autoscaler 等叢集設定類任務。
- 各元件的「真實環境串接」部分（皆超出離線元件範圍，詳見子目錄 STATUS.md 的未做節）：
  - node-attestor：實際部署 static pod、IAM 綁定、VAP 准入政策（1.17a）。
  - node-broker：真實 AWS client、portal DB 持久化。
  - tcp-gateway：真實 NLB client、external-dns、NodePort Service 操作、`nc` 連通性實測。
  - billing-worker：真實 OpenCost HTTP client、Cognito／DB、通知 sending、cron 排程器；費率數值為示例。
  - abuse-worker：真實 SNS subscription／SQS consumer、Calico GlobalNetworkPolicy 下發、app 停用 API；信任分級門檻為示例值。
  - image-importer：租戶自簽 CA 待 Kata Job 實測；各 registry 來源成功各一次屬執行層驗證。
  - image-inspector：Kata Job 執行、上游 tag → digest 解析屬 orchestration 層。
  - dispatch-engine：windows-2022 需 Phase 2 就緒旗標（`windows_phase2_ready`）。
- compose-converter 未涵蓋欄位：`links`、`jobs`／`pre_start`／`post_start`（1.58 範圍）、遠端 `include`／`extends`（1.56 normalizer 範圍）、部分 docker run 小欄位、`os: windows`、`platform` 派送細節。
- **1.64 發現（已記錄）**：`x-hwyuan` 擴充欄位經 `docker compose config --format json` 正規化後遭上游丟棄，converter 收不到 → wordpress-mysql 的 x-hwyuan plan/subdomain 預期「已對應」條目不存在（相容性測試以 notWant 斷言現況，缺陷單見 `docs/WORKPKG-J.md`）。另：`deploy.resources` 的 `cpus` 等欄位 compose config 輸出為 JSON number，converter 已改 `flexString` 容忍（原缺陷會 unmarshal 失敗）。

## 四、檔案清單

```
hwyuan-operators/
├── go.mod                       ← Go 元件（node-attestor、compose-converter）
├── STATUS.md                    ← 本檔（總覽）
├── VERIFY.md                    ← Go 元件實際測試輸出（Go 合計 47 tests）
├── manifests/
│   └── node-attestor.yaml       ← static pod＋RBAC 範例（未 apply）
├── node-attestor/               ← 0.28、1.27a（Go，20 tests）
├── compose-converter/           ← 1.57、1.64（Go，27 tests）
├── compose-normalizer/          ← 1.56（Python，30 tests）
├── image-inspector/             ← 1.36（Python，57 tests）
├── image-importer/              ← 1.36a（Python，105 tests）
├── dispatch-engine/             ← 1.37（Python，52 tests）
├── docker-run-parser/           ← 1.37a（Python，30 tests）
├── node-broker/                 ← 1.26–1.28（Python，38 tests）
├── tcp-gateway/                 ← 1.30（Python，28 tests）
├── billing-worker/              ← 1.45（Python，51 tests）
├── abuse-worker/                ← 1.48、1.49（Python，50 tests）
├── app-reconciler/              ← 1.38（Python，14 tests）
├── plan-controller/             ← 2.22（Python，38 tests）
├── tenant-backup-api/           ← 2.1a（Python，47 tests；骨架，未連 Lab）
└── tests/                       ← 整合／chaos shell 腳本（cluster 層，非本 repo 邏輯測試）
    ├── isolation-test.sh、exposure-scan.sh、chaos-control-node.sh
    └── phase3-chaos-az.sh、phase3-dr-cluster-rebuild.sh、phase3-dr-etcd-restore.sh
```

## 五、測試方式摘要

| 元件 | 測試指令 | 結果 |
|---|---|---|
| node-attestor＋compose-converter | `go test -count=1 -v ./...`（repo 根目錄） | 47 passed |
| compose-normalizer | `python3 -m pytest tests/` | 30 passed |
| image-inspector | `python3 -m pytest`（test_inspector.py＋test_kata_job.py） | 57 passed |
| image-importer | `python3 -m pytest tests/` | 105 passed |
| dispatch-engine | `python3 -m pytest`（test_engine.py＋test_matrix.py） | 52 passed |
| docker-run-parser | `python3 -m pytest test_parser.py` | 30 passed |
| node-broker | `python3 -m pytest tests/` | 38 passed |
| tcp-gateway | `python3 -m pytest tests/` | 28 passed |
| billing-worker | `python3 -m pytest tests/` | 51 passed |
| abuse-worker | `python3 -m pytest tests/` | 50 passed |
| app-reconciler | `python3 -m pytest tests/` | 14 passed |
| plan-controller | `python3 -m pytest tests/` | 38 passed |
| tenant-backup-api | `python3 -m pytest tests/` | 47 passed |
| **Python 合計（12 個元件）** | 各元件目錄內 `python3 -m pytest -q`（亦可用 repo 根 `make test-py`／`scripts/run-all-tests.sh py`） | **540 passed** |

Python 元件環境：Python 3.14.9、pytest 9.2.0；Go 元件環境：Go 1.27.1 linux/arm64。`make test`／`scripts/run-all-tests.sh` 的 Python 清單為上述 12 個元件（2026-12-16 WORKPKG-GM 補入 plan-controller、tenant-backup-api）。

## 六、0.28／1.27a／1.57 的 DoD 對照摘要

完整逐欄 DoD 對照保留在各子目錄；此處僅列關鍵結論：

- **0.28 node-attestor**：控制 ASG → `pool=control`；providerID／ASG／LT／AMI 全符合才設 pool 並移除 startup taint；ASG 外手動加入的 EC2 → `manual-join` 告警、不標記（20 tests）。
- **1.27a 專屬節點**：比對 node-broker 登錄表 → `pool=dedicated`＋`tenant=<租戶>`；未登錄／租戶不符 → 保留 taint＋告警；NodeRestriction 保證 kubelet 無法自行設定受限標籤。
- **1.57 compose-converter**：逐欄位轉 generic-app values；報告分「已對應／已調整／提醒／阻擋」；ports 依常見埠推測 http／tcp／udp，`x-hwyuan` 可覆寫；fixture 端到端 mapped=12 adjusted=7 noted=2 blocked=0。

## 七、已知限制

- 本 repo 只有決策／轉換／策略邏輯與測試，**不含**任何叢集連線、AWS API 呼叫、k8s client；實際 controller 與 IAM 部署屬後續叢集任務。
- `manifests/node-attestor.yaml` 為範例，image 欄位是佔位符；未 apply 到任何 cluster（遵守任務範圍限制）。
- compose-converter 的輸入契約是 `docker compose config --format json` 的正規化輸出；短語法 volumes 與字串式 depends_on 有容忍處理，但未對所有 compose 變體測試。
- 費率、信任分級門檻、部分資源上限為示例／推定值，正式值待確認。