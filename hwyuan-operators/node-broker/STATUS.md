# node-broker（任務 1.26、1.27、1.28）STATUS

## 狀態：核心邏輯與單元測試完成 ✅

實作內容（Python 3.14，純記憶體 mock，不連 AWS、無真實網路呼叫）：

| 檔案 | 內容 |
|---|---|
| `node_broker/policy.py` | `irsa-node-broker` 政策模擬（architecture.md §9）：`iam:CreateRole` 必須帶指定 permissions boundary；`iam:PassRole` 只限 `/tenant-nodes/*` 且只能傳給 ec2；user-data 不含 token |
| `node_broker/iam.py` | `MockIAMClient`：建立／刪除 `tenant-<租戶>` 角色（路徑 `tenant-nodes/`），boundary 不符即拋 `BoundaryRequiredError`（等同真實 IAM 拒絕） |
| `node_broker/ec2.py` | `MockEC2Client`：Launch Template 註冊（租戶＋OS）、安全群組、`run_instances`（只能用租戶 LT、角色必須是該租戶角色、user-data 不含 token）、終止、掛 EIP |
| `node_broker/ssm.py` | `MockSSMClient`：Run Command 交付，`ssm:SendCommand` 限有租戶節點 tag 的實例 |
| `node_broker/token.py` | `TokenService`：`rke2 token create --ttl 15m`（TTL 上限 900 秒）、經 SSM 寫入 token-file 並啟動 agent、Node 出現後立即撤銷、過期拒絕交付 |
| `node_broker/registry.py` | 登錄表（DoD 1.27a 介面）：啟動前登錄實例 ID 與租戶，供 node-attestor 比對 |
| `node_broker/eip.py` | `ApprovalStore`＋`EipAllocator`：營運者核准紀錄、無核准即拒、`<應用>-<用戶>.node.hwyuan.uk` DNS 記錄 |
| `node_broker/broker.py` | `NodeBroker` orchestrator：建立節點 → token 交付 → 健康替換 → 回收 → EIP 例外 |
| `tests/test_node_broker.py` | 22 個單元測試全過 |

## DoD 對照

### 1.26 建立節點
- 以 `irsa-node-broker` 執行（`operator_role` 不符即拋 `WrongOperatorRoleError`）。
- 建立 `tenant-<租戶>` 角色：必須帶 permissions boundary，缺少或錯誤即 `BoundaryRequiredError`。
- 建立租戶專屬安全群組；RunInstances 只能用租戶 Launch Template（跨租戶或不存在的 LT 均拒）。
- 嘗試傳遞其他角色（如 `rke2-server`）或非 ec2 服務 → `RoleNotAllowedError`。
- OS 為參數（linux／windows，各對應租戶 LT）；user-data 不含 token。

### 1.27 token 交付與健康
- 實例 running 後 `rke2 token create --ttl 15m`（TTL 固定 900 秒，超過即拒）。
- 經 SSM Run Command 寫入 token-file 並啟動 agent（限租戶節點 tag）。
- Node 出現後立即刪除 token；不在登錄表或租戶不符則拒絕。
- 健康檢查失敗自動替換：回收舊實例 → 建新實例 → 交付新 token。

### 1.28 回收與 EIP 例外
- 退租：drain → 終止 → 刪登錄 → 刪 SG → 刪 IAM 角色（租戶還有其他節點時保留角色）。
- EIP 只有營運者核准紀錄存在時才配置（放專用公開子網路、external-dns 建 `<應用>-<用戶>.node.hwyuan.uk`）；無核准即 `EipNotApprovedError`。

## 2026-12-16 更新（工作包 I）

- **1.27b**：憑證盤點與攻擊面測試計畫已交付 → `CREDENTIAL-INVENTORY-1.27b.md`（本目錄）。
  實測（VXLAN 偽造来源、WireGuard 開／關）`[待實測]`：集群 DiskPressure 禁用＋0.25 CNI 未定案；結論回填 R13。
- **1.29**（關聯，P 包）：NVIDIA device plugin manifest 骨架已建 → `../../hwyuan-gitops/platform/nvidia-device-plugin/`
  （gitops 層；GPU 機型 Lab explicit deny，`nvidia.com/gpu` 實測留待正式環境）。
- **2.18**（關聯，R 包）：Windows 支援盤點——本元件 `SUPPORTED_OS` 已含 `windows`（OS 為參數、租戶 LT 對應、
  有單元測試）；attestor 標記不分 OS（見 `../node-attestor/STATUS.md`）；授權費計費屬 billing-worker（K 包）；
  真集群 Windows 節點實測屬 R 包。
- 測試現況：`python3 -m pytest tests/` 22 passed（與前輪一致）。

## 2026-12-16 更新（工作包 AE）

- **真實 SSM client 介面落地**（1.27 缺口縮小）：新增 `node_broker/aws_ssm.py`——
  - `SSMClientProtocol`（`ssm.py`）：結構性介面；`MockSSMClient`、`BotoSSMClient`、`AwsCliSSMClient` 皆滿足，`TokenService`／`NodeBroker` 改為依賴此介面（依賴反轉，mock 與真實實作可互換注入）。
  - `BotoSSMClient`：boto3 `ssm.send_command` 薄封裝（`Parameters` 值自動轉字串清單）；boto3 未安裝時拋 `SsmUnavailableError`，**模組 import 不炸**。
  - `AwsCliSSMClient`：subprocess 呼叫 `aws ssm send-command` 的替代路徑；runner 可注入；找不到 aws CLI 拋 `SsmUnavailableError`。
  - 兩者皆保留「目標無租戶節點 tag 即拒」的本地預檢（與 mock 一致；真實環境由 IAM 在伺服器端強制）。
- **三流程真實 client 串接測試**（`tests/test_aws_ssm.py`，16 tests，全部注入 fake、不呼叫真實 AWS API）：
  token TTL 900s、SSM Run Command 交付（document／instance／參數正確）、Node 出現即撤銷（撤銷後再交付即拒、不產生新 AWS 呼叫）；另含 Protocol 對齊、錯誤路徑（缺 tag、boto3 缺失、CLI 失敗、SNS 類錯誤傳遞）。
- 測試現況：`python3 -m pytest tests/` **38 passed**（原 22＋新 16）。

## 未做（超出本任務範圍）

- Kubernetes client（DoD 為離叢集邏輯驗證；實際部署屬整合測試）。
- 真實 boto3／CLI client 的**端到端實測**（本輪僅介面＋fake 測試，未呼叫真實 AWS API；IAM 權限 `ssm:SendCommand`、目標 instance 之 SSM agent 在線等屬 Lab 實測，留待集群DiskPressure 解除）。
- IRSA（`irsa-node-broker`）與 permissions boundary 政策文件本身為部署層（Terraform／IAM）設定。
- node-attestor 的比對邏輯在 `node-attestor/attestor.go`（已完成）；本元件只提供其輸入的登錄表介面。
- 1.27 真實 SSM Run Command＋`rke2 token create` 在 Lab 4 節點實測（不需建 role）：留待集群DiskPressure 解除後。
- 0.19 IAM 節點角色：Lab `iam:CreateRole` implicitDeny，正式環境任務（mock＋文件交付，見 WORKPKG-I.md）。

## 2026-12-16 更新（工作包 JD：1.28 回收與 EIP 例外補強＋Lab 實測）

- **修補兩個回收／EIP 缺口**：
  - `retire()` 現在會釋放已綁定的 EIP（`EipAllocator.release()`＋`MockEC2Client.clear_eip()`，
    移除 external-dns 記錄；核准軌跡保留供稽核）——真實環境終止實例後 EIP 會持續計費，此為必要回收動作。
    回收順序：drain → terminate → unregister → delete-sg → release-eip（若有）→ delete-role → 撤銷殘留 token。
  - `request_eip()` 現在把核准連接埠同步到節點安全群組（`set_sg_allowed_ports()`，DoD 1.28「只開核准的埠」）。
- **新增 `tests/test_retire_eip.py`（17 tests）**：drain 狀態機邊界、回收順序（含 EIP 釋放插入點）、
  多節點租戶角色刪除時機、殘留 token 撤銷、EIP 跨租戶／跨應用拒絕、SG 埠同步、release 冪等。
- **Lab 真實 EIP 實測**（us-east-1、voclabs role）：`allocate-address`（帶 tenant tag）→
  `describe-addresses`（PublicIp、tag 正確）→ `release-address`（exit 0）→ 殘留歸零確認。
  全部可逆、無費用殘留；綁定執行個體待集群恢復後補測。詳見 `../../docs/WORKPKG-JD.md`。
- 測試現況：`python3 -m pytest tests/` **55 passed**（原 38＋新 17）。

## 2026-12-17 工作包 UA6 — 1.27 真 SSM 端到端（撤銷前實測）

- **修正 `node_broker/token.py`（`deliver()` SSM commands，兩處真缺陷）**：
  1. `AWS-RunShellScript` 在 Ubuntu 節點以 `/bin/sh`（dash）執行，原 `<<<` here-string
     為 bash 語法 → 實測拋 `Syntax error: redirection unexpected`、token 从未寫入；
     改用 POSIX 相容 `printf '%s\n' … > /etc/rke2/token-file && chmod 600 …`。
  2. 實測 Worker 節點 `/etc/rke2` 目錄不存在（RKE2 組態在 `/etc/rancher/rke2`）→
     前置 `mkdir -p /etc/rke2 &&`。
- **真 SSM E2E 全通**（worker-3 `i-0e7dea754142475b3`，command `d4f9a3a7-61a4-45c1-b89f-9c54a43858b1`）：
  deliver → Success；節上 token-file 內容==secret、perm `600`、`rke2-agent active`；
  revoke 後再交付被拒（`TokenExpiredError`）；測後清理 token-file、還原 instance tags。
- 測試：`python3 -m pytest tests/` **72 passed**（回归）。
- **1.27a 待處理**：登錄表持久化需 S3（bucket 不存在＋2026-12-17 Lab session 遭撤銷
  `voc-cancel-cred` explicit deny）；`broker.py` 注入插槽已就緒。詳見 `../../docs/WORKPKG-UA6.md`。

## 2026-12-17 工作包 W2 — 1.27a 登錄表 S3 持久化 ✅（Lab 重開後完成）

- **新增 `node_broker/registry_s3.py`**：`S3RegistrationStore`——與 `registry.py`
  （記憶體版）結構性同介面（`get_registration`／`register`／`unregister`／`all_registrations`），
  直接走 `broker.py` 既有 `registry` 注入插槽（零侵入）；单一 JSON 物件
  `s3://<bucket>/<key>`、read-modify-write＋`threading.Lock`（single-writer 模型）；
  boto3 延遲建立＋`S3UnavailableError`（與 `aws_ssm.py` 模式一致，import 不炸）。
- **資源**：bucket `hwyuan-node-broker`（`s3:CreateBucket` allowed）；正式 key
  `registrations.json`＝`{"registrations": []}`（22 bytes，空表供 0.28 attestor 執行期讀取）。
- **E2E 實測**（`scripts/s3_registry_e2e.py`，真 boto3、獨立 key
  `registrations-e2e.json`、測後清場）：**RESULT: PASS**——register→讀回一致→
  unregister→空表→正式 key 未受污染。
- **集群聯動實證**：0.28 node-attestor static pod（W2）每輪真实讀取
  `s3://hwyuan-node-broker/registrations.json`（pod 日誌「登錄表：hwyuan-node-broker/registrations.json」）。
- 測試：`python3 -m pytest tests/` **82 passed**（原 72＋新 10）。
- **殘留（待處理）**：强一致多寫者需 DynamoDB（single-writer 假設已於 docstring 標明）；
  真 node-broker 常駐部署（無 CLI／`main` 實例化點，屬部署層缺口）。