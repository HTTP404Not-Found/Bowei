# WORKPKG-ND — hwyuan-operators（不含 compose-converter）10 項對照＋缺口補齊

- 日期：2026-12-16（Asia/Taipei）
- 範圍：STATUS-MATRIX 10 列（0.28、1.26、1.27、1.27a、1.28、1.30、1.36、1.36a、1.37、2.1a）×最新 WORKPKG 證據對照；有缺口才改（限 `hwyuan-operators/**`）
- 禁區遵守：**未碰 compose-converter**（仅唯讀跑其 go test）、**未碰 STATUS-MATRIX.md**（仅唯讀grep）；全程未讀取／寫入任何金鑰、密码、token
- 产出：本檔＋2 处元件缺口修正＋3 份元件 STATUS.md 回顾节

## §0 摘要（判定表）

| 項目 | 矩陣現況（第十版） | ND 判定 | 依據／剩餘 |
|---|---|---|---|
| 0.28 | 部分 | 维持部分 | 剩：attestor static pod 部署＋aws-sdk-go-v2 SDK 綁定＋IAM 綁定（部署／工程層，AE／KU 移交）；KU 5A/5B 跨語言整合實測 4/4 PASS、JJ providerID（`rke2://ip-…`）Lab 映射註記可回填列註 |
| 1.26 | 部分 | 维持部分（承 KJ/KU） | 程式層完備（mock＋真實 client 構造／前置檢查；LZ 已修 BotoSSMClient bug）；剩：真實 RunInstances（Lab 禁建 role，`iam:CreateRole` implicit deny）、端到端待租戶節點 |
| 1.27 | 部分 | 维持部分（承 KJ/KU） | SSM 通道 5/5 Success＋rke2 token 生命週期實測（KU）；TTL 雙層守（MA，72 tests）；LZ bug 修復已落地（本包驗證程式碼在檔）；剩：端到端交付待租戶節點、部署層 TTL enforcement |
| 1.27a | 部分 | 维持部分（承 KJ/KU） | 跨語言整合實測 4/4 PASS（KU）；剩：真實登錄表來源（S3／API）屬部署層 |
| 1.28 | 部分 | **建议升完成（邏輯層）** | JD：回收／EIP 例外邏輯補強（`set_sg_allowed_ports()`、`retire()` 釋放 EIP、`request_eip()` 同步核准埠）＋**EIP 真實 API 生命週期實測**（allocate→release）；剩 IAM 回收（Lab deny）與 EIP 綁定／unbind（無租戶節點）為 Lab 環境限制，註記待正式環境驗證。⚠️ 列註 stale：仍停 AE「真實 AWS EIP 未動」，JD 證據未回填 |
| 1.30 | 部分 | **建议升完成** | IS：真實 NLB 唯讀呼叫✅、`nc` 連通✅、Route53 等效驗證✅（集群無 external-dns）；**列註明記的 IS-1 缺陷（`create_target_group` 缺 `VpcId`）已由本包修正**（§2.1，33 passed）；剩：external-dns 部署、NodePort Service 操作／IRSA（部署層，BJ 移交） |
| 1.36 | **完成**（KJ 第十版已收 JA） | 已完成，無需動作 | JA：Kata Job `inspect-7f7d30b7fdd0` Complete 1/1（rc=kata、9 秒、microVM 隔離證明）；本包另完成 JA §7-2 元件端 docstring 修正（§2.2） |
| 1.36a | 部分 | 维持部分（承 KJ 第十版） | Kata Job 實跑已解除（JA `import-e4ee3e03ce8f` Complete 1/1）＋DO SSRF 修復落地；剩：registry 覆蓋驗證（nvcr.io／私有 Docker Hub／私有 GHCR／自架 registry／自簽 CA；MCR 已由 KH 覆蓋）——屬驗證覆蓋問題，非元件程式碼缺口 |
| 1.37 | 部分 | 维持部分（承 KJ 第十版明示判定） | HX：kubectl 路徑真派送达成（`dispatch-shared-01` 12 秒 Running、VM 內核 6.18.62、60 passed）；但 Argo 路徑 G1 未解（repo 非 git、ArgoCD 無 repositories／Applications）→ 矩陣維護者判定維持部分。若 DoD 採 HX「pod 或 Argo 二者其一」解讀可再評；G4 ResourceQuota 未接入 bridge 屬后续工程項 |
| 2.1a | 部分 | 维持部分 | JQ：真 E2E 21/21 PASS＋2 缺陷修正（InProgress phase、DBR 刪除路徑）＋65/65 tests＋live_smoke --check 9/9；剩：**備份下載實 E2E 未做（DoD 事項 3，待 S3／MinIO 凭据，包規禁寫入金鑰）**、計費依賴 1.44、RBAC manifest 未 apply。⚠️ 列註 stale：仍停 GH「帶 token E2E 仍受阻」，JQ 證據未回填；建議下載實測後再審 |

**結論：建议升完成 2 項（1.28、1.30）；1.36 已為完成；其余 7 項维持部分（均有实际剩餘缺口：部署層／Lab 政策限制／驗證覆蓋／依赖項）。**

## §1 逐項對照明細

### 0.28 node-attestor（控制節點與工作節點）
- 最新證據：AG（runbook 更新）、KU 5A/5B（`ku/go-attest-integ/` 跨語言整合 PASS 4/4，基線 go test ok／go vet 通過）、JJ（providerID 全為 `rke2://ip-…`，無外部 CCM → instance-id 解析路徑需 Lab 映射註記）。
- 列註現況停 AE：「SDK 綁定屬 static pod 實作」；集群無 node-attestor Deployment／static pod（JJ 確認）。
- 判定：维持部分。剩餘為部署＋工程層（aws-sdk-go-v2 綁定、static pod、IAM），超出本包「對照＋小缺口」範圍。

### 1.26 node-broker：建立節點
- 最新證據：KU（基線 55 passed→其時；集群恢復 5 節點 Ready；SSM 健康探測 5/5 Success）、LZ（BotoSSMClient 修法落地，本包驗證 `aws_ssm.py` L96-101 Session 寫法在檔）、MA（TTL 守衛，歸 1.27）。
- 判定：维持部分（承 KU 建議）。真實 RunInstances 因 Lab `iam:CreateRole` implicit deny 无法實測；端到端待租戶節點。

### 1.27 node-broker：token 交付與健康
- 最新證據：KU（SSM 通道＋rke2 token create/list/delete/歸零實測；證據指令 ID 見 WORKPKG-KU）、MA（TTL 雙層守：`validate_ttl_seconds`、`TokenTTLExceededError`、政策層驗證；72 passed）、LZ（bug 修復＋2 離線迴歸測試）。
- 本包驗證：LZ 修法已在 `node_broker/aws_ssm.py`；node-broker 重跑 **72 passed**（與 MA 報告一致）。
- 判定：维持部分。剩：端到端交付待租戶節點（集群無租戶節點）、部署層 TTL enforcement。⚠️ 列註未回填 MA／LZ。

### 1.27a node-attestor：專屬節點
- 最新證據：KU（dedicated 決策＋跨語言整合實測）、AE（registry.py 介面）。
- 判定：维持部分。剩：真實登錄表來源（S3／API）屬部署層。

### 1.28 node-broker：回收與 EIP 例外
- 最新證據：JD（`eip.py`／`ec2.py`／`broker.py` 補強＋`tests/test_retire_eip.py` 17 tests；EIP 真實 API allocate→release 生命週期實測；EIP 核准埠同步 SG）。
- 判定：**建议升完成（邏輯層）**。列註明記缺口「真實 AWS 未做」已由 JD 覆蓋（EIP 部分）；IAM 回收與 EIP 綁定實測為 Lab 環境限制（禁建角色／無租戶節點），如實註記「待正式環境驗證」。⚠️ 列註 stale（停 AE），JD 證據未回填。

### 1.30 tcp-gateway
- 最新證據：IS（真實 NLB `hwyuan-apps-nlb` 唯讀呼叫✅、listener 80/443、`nc` 連通✅、Route53 zone `tcp.hwyuan.uk` 等效驗證✅、清理還原確認；28 passed）；**IS-1 缺陷**：两 client `create_target_group` 缺 `VpcId` → 真實環境必失敗（IS 明示「修复＋测试回填留待主 agent」）。
- 本包修正（§2.1）：IS-1 已修＋5 新測試，**33 passed**。
- 判定：**建议升完成**。列註缺陷已解；剩 external-dns 部署（集群未部署，IS 以等效 Route53 記錄形態驗證）、NodePort Service 操作／IRSA（部署層，BJ 移交）如實註記。

### 1.36 image-inspector
- 矩陣已為**完成**（KJ 第十版收 JA：Kata Job 實跑 Complete 1/1）。
- 本包完成 JA §7-2 元件端文件修正（§2.2）；JA §7-3（CLI／Dockerfile 收编進元件）屬產品化工作包，非 DoD 缺口。
- 判定：无需動作。

### 1.36a image-importer
- 最新證據：JA（importer Kata Job `import-e4ee3e03ce8f` Complete 1/1、`overall: PASS`）、DO（`image_importer/ssrf.py`：私網黑名單＋DNS rebinding＋純數字格式拒絕＋測試）、KH（MCR 覆蓋）。
- 列註剩餘：MCR／nvcr.io／私有 Docker Hub／私有 GHCR／自架 registry 各一次＋自簽 CA 未完整覆蓋——屬對外 registry 驗證覆蓋，非元件程式碼缺口，本包無法（也不應）以網路實測补齐（超範圍）。
- 判定：维持部分（承 KJ 第十版）。image-importer 重跑 **105 passed**。

### 1.37 派送決策引擎
- 最新證據：HX（`cluster_bridge.py`＋8 tests → 60 passed；真派送 `dispatch-shared-01`（ns `dispatch-hx`、busybox:1.36、`runtimeClassName: kata`）於 `ip-172-31-6-23` 12 秒 Running，VM 內核 6.18.62 vs 宿主 7.0.0-1021-aws；測試資源已清理）；差距 G1–G6。
- 矩陣維護者（KJ 第十版）已明示判定：「kubectl 路徑真派送實測（非 Argo 路徑）；ArgoCD 無 repositories／Applications、repo 非 git repo → G1 缺口，**維持部分**」。ND 承此判定，不推翻。
- 备注：HX 解讀「任務允许 pod 或 Argo 二者其一」→ 若採此解讀可再評升等；G4（ResourceQuota 未接入 bridge）屬后续工程項，建议另开工作包。
- 本包已回填 `dispatch-engine/STATUS.md`（HX 当时未回填，60 tests 证据链補登）。
- 判定：维持部分（承矩陣）。dispatch-engine 重跑 **60 passed**。

### 2.1a 租戶自助備份
- 最新證據：JQ（真 E2E 21/21 PASS＋2 缺陷修正：InProgress phase、DBR 刪除路徑；65/65 tests；live_smoke --check 9/9 PASS；RBAC manifest 補 `deletebackuprequests`，未 apply）。
- 本包驗證：以 JQ 的 venv 重跑 **65 passed**（與 JQ 報告一致；注意系統默認 python3 無 fastapi，見 §3）。
- 判定：维持部分。剩：備份下載實 E2E（DoD 事項 3；待 S3／MinIO 凭据——包規禁寫入金鑰，属 owner／後續包）、計費依賴 1.44、RBAC manifest apply、delete 非同步語義文件。⚠️ 列註 stale（停 GH），JQ 證據未回填。

## §2 本包改動（僅 hwyuan-operators/**，未碰禁區）

### 2.1 IS-1 修正：tcp-gateway `create_target_group` 補 `VpcId`
- `tcp-gateway/tcp_gateway/nlb_real.py`：
  - `BotoNLBClient`：建構子新增 `vpc_id: str | None = None`；新增 `_resolve_vpc_id()`（顯式注入優先，否則 `describe_load_balancers(LoadBalancerArns=[arn])` 反查並記憶體快取，查無結果抛 `NLBCommandError`）；`create_target_group` 带 `VpcId=`。
  - `SubprocessNLBClient`：同語義（`aws elbv2 describe-load-balancers --load-balancer-arns`）；`create-target-group` argv 带 `--vpc-id`。
  - `make_boto_nlb_client`／`make_cli_nlb_client` 透傳 `vpc_id`；模組 docstring 補設計要點。
- `tcp-gateway/tests/test_nlb_real.py`：FakeELBv2 補 `describe_load_balancers`、FakeRunner 補 `describe-load-balancers` 分支；新增 5 測試（VpcId 帶入、顯式注入跳過反查、快取只反查一次、CLI argv 含 `--vpc-id`、顯式注入 CLI 路徑）→ **33 passed**（原 28＋5）。
- `tcp-gateway/STATUS.md`：補 ND 回顾节。

### 2.2 JA §7-2 修正：image-inspector `kata_job.py` docstring 契約
- `image-inspector/kata_job.py`：模組 docstring 明寫 CLI 契約（`inspector inspect --image <ref> --format json [--platform os/arch]`，ref 可帶 `@sha256:`）與「元件核心不含 CLI 入口」邊界（`inspector.inspect()` 為純本地解析入口；CLI 與 crane 抓取由映像建置端提供，實跑 glue 見 `lab/kata-ja-build/inspector/inspector_cli.py`；收编進元件屬產品化工作包 JA §7-3）。**僅文件改动、無行為變更**；重跑 57 passed。
- `image-inspector/STATUS.md`：補 ND 回顾节。

### 2.3 文件回填（無程式碼改动）
- `dispatch-engine/STATUS.md`：補 ND 回顾节，回填 HX 证据（`cluster_bridge.py`、60 passed、真派送實證）。

### 未改清单（如实）
- compose-converter（禁區；仅唯讀跑 go test）、STATUS-MATRIX.md（禁區；仅唯讀grep）、其余元件程式碼（無缺口或不屬本包範圍）。

## §3 測試重跑結果（2026-12-16，本包實測）

- `make test`（hwyuan-operators 根目录）：**11/12 元件 PASS**——image-inspector **57**、image-importer **105**、compose-normalizer **30**、tcp-gateway **33**（28＋5 新）、billing-worker **61**、node-broker **72**、dispatch-engine **60**、docker-run-parser **30**、abuse-worker **50**、app-reconciler **33**、plan-controller **38**（Python 合計 569）。
- tenant-backup-api：`make test` 下 FAIL——**環境依赖非程式回退**：系統默認 python3（hermes 工具鏈）無 `fastapi`；以 JQ 的 venv（`~/.hermes/profiles/mian/cache/scratch/tba-e2e-venv`，Python 3.14）重跑 **65 passed**（與 JQ 報告一致）。Python 總計 **634 passed**。
- `go test -count=1`：node-attestor **ok 0.007s**、compose-converter **ok 0.014s**（唯讀執行，未改檔）；`go vet ./node-attestor/` 通過（go1.27.1）。
- 金鑰处理：全程未讀取／寫入任何凭据；kubeconfig 仅由既有工具經檔案路徑使用，未轉录内容。

## §4 矩陣註記建議（留文件治理包／parent；本包未改矩陣）

1. **1.28 → 建议升完成（邏輯層）**：註記「JD 邏輯補強＋EIP 真實 API 生命週期實測；IAM 回收與 EIP 綁定待正式環境（Lab 政策限制）」。列註需補 JD（現停 AE「真實 AWS EIP 未動」，已过时）。
2. **1.30 → 建议升完成**：註記「IS 真實 NLB／nc／DNS 形態實測；IS-1（VpcId 缺漏）已由 ND 修正＋5 測試（33 總）；external-dns 部署與 IRSA 屬部署層」。列註的 IS-1「關鍵缺陷」描述已过時。
3. **1.27 列註補 MA／LZ**：TTL 雙層守（72 tests）與 BotoSSMClient bug 修復已落地，列註未反映。
4. **2.1a 列註補 JQ**：真 E2E 21/21 PASS＋2 缺陷修正＋65/65 tests；列註仍停 GH「帶 token E2E 仍受阻」。剩下載實 E2E（待凭据）為再審条件。
5. **1.36a 列註**：Kata Job 實跑已解除（JA），剩 registry 覆蓋驗證屬驗證包範圍——建议註明「非元件程式碼缺口」。
6. **驗證環境備註**：tenant-backup-api 测试需 JQ venv（系統默認 python3 無 fastapi），建议写入 VERIFY／runbook，避免 `make test` 誤报回归。

## §5 未解事項／移交（均屬另开工作包或 owner 決策）

1. 0.28：aws-sdk-go-v2 綁定＋static pod 部署＋IAM 綁定（工程／部署層）。
2. 1.26／1.27：真實 RunInstances 與端到端 token 交付——待租戶節點／Lab 政策解除。
3. 1.30：external-dns 部署、NodePort Service 操作／IRSA（部署層，BJ 移交）。
4. 1.36／1.36a：CLI／Dockerfile 收编進元件（JA §7-3 產品化包）；registry 覆蓋驗證（驗證包）。
5. 1.37：G1 Argo git 源（repo 非 git，環境）、G4 ResourceQuota 接入 bridge（工程強化，建议另开包）、G6 KVM 節點存廢（owner）。
6. 2.1a：備份下載實 E2E（待 S3／MinIO 凭据，owner 提供或後續包）、計費依賴 1.44、RBAC manifest apply。
7. 矩陣第十版後的新 WORKPKG（JD／MA／LZ／JQ 等）列註回填——文件治理包。
