# 工作包 AE：node-broker／node-attestor 真實 AWS／SSM client 介面實作

> 2026-12-16 交付。目的：把 WORKPKG-I 標記的「真實 SSM 流程未做」缺口（1.27／1.27a／1.28／0.28）
> 縮小為「真實 client 介面＋可注入 fake 測試已落地」；**本包不呼叫真實 AWS API**（僅介面與 mock 測試）。
> 限制遵守：未改其他 operators 元件、未改 STATUS-MATRIX.md；未寫入任何金鑰。

## 交付內容

### node-broker（Python）

| 檔案 | 內容 |
|---|---|
| `node_broker/ssm.py`（修改） | 新增 `SSMClientProtocol`（`typing.Protocol`、runtime_checkable）：node-broker 對 SSM client 的最小需求；`MockSSMClient` 滿足且簽名不變 |
| `node_broker/aws_ssm.py`（新增） | `BotoSSMClient`：boto3 `ssm.send_command` 薄封裝（`Parameters` 值自動轉字串清單、profile／region 可指定）；boto3 未安裝時拋 `SsmUnavailableError`，模組 import 不炸。`AwsCliSSMClient`：subprocess 呼叫 `aws ssm send-command` 的替代路徑，runner 可注入；找不到 aws CLI 拋 `SsmUnavailableError`。兩者皆保留「目標無租戶節點 tag 即拒」本地預檢 |
| `node_broker/errors.py`（修改） | 新增 `SsmUnavailableError` |
| `node_broker/token.py`／`broker.py`（修改） | `TokenService.ssm`／`NodeBroker.ssm` 型別改為 `SSMClientProtocol`（依賴反轉：mock 與真實 client 可互換注入，行為不變） |
| `tests/test_aws_ssm.py`（新增） | 16 個測試，全部注入 fake（`FakeBotoSSM`／`FakeRunner`），不連 AWS |

### 三流程真實 client 串接測試（DoD 1.27）

1. **token TTL 900s**：真實 client 路徑下 `TOKEN_TTL_SECONDS == 900`、`rke2 token create --ttl 15m`、超過 900s 拒絕建立（`ValueError`）。
2. **SSM 交付**：`send_command` 送達正確 `InstanceIds`、`DocumentName=AWS-RunShellScript`、`Parameters.commands` 含 token-file 寫入與 `systemctl restart rke2-agent`；`tok.delivered_via` 記錄 SSM command id。
3. **Node 出現即撤銷**：`on_node_appear` 後 token `revoked=True`；撤銷後再交付拋 `TokenExpiredError`；撤銷不產生新的 AWS 呼叫。

### node-attestor（Go）

| 檔案 | 內容 |
|---|---|
| `aws_client.go`（新增） | `EC2Describer`（`ec2:DescribeInstances` 最小介面，DoD 0.28 static pod 以 rke2-server 權限呼叫）、`SNSAlerter`（告警送出）、`RegistrationStore`（node-broker 登錄表讀取，DoD 1.27a）；`AttestOrchestrator`：解析 providerID → 查 EC2 → 取登錄表 → `Attest` 決策 → 不符送 SNS 的可注入串接流程；Fakes：`FakeEC2Describer`／`FakeSNSAlerter`／`FakeRegistrationStore` |
| `aws_client_test.go`（新增） | 8 個測試（純標準函式庫、不連 AWS／K8s） |

 Orchestrator 關鍵行為（都有測試）：

- 專屬節點全鏈路：EC2 查詢＋登錄表比對 → `pool=dedicated`＋`tenant=<租戶>`＋移除 startup taint、無告警。
- 租戶 tag 與登錄表不符 → `tenant-mismatch` 拒絕＋SNS 告警（DoD 1.27a）。
- 不在登錄表且非 ASG 成員（手動加入）→ `manual-join` 告警、不標記（DoD 0.28）。
- providerID 無效 → 不查 EC2、直接拒絕。
- EC2 查詢失敗 → `describe-failed` 拒絕＋告警，不 panic。
- 登錄表讀取失敗 → `registry-unavailable` 拒絕（**fail-closed**：讀不到登錄表就不標記）。
- SNS 送出失敗 → 不改變決策，Reason 留軌跡（供營運端重試）。
- 共享節點全鏈路 → `pool=shared`。

## 測試證據（2026-12-16，本機）

| 項目 | 指令 | 結果 |
|---|---|---|
| node-broker | `python3 -m pytest tests/` | **38 passed**（原 22＋新 16） |
| node-attestor | `go test -count=1 ./node-attestor/` | **ok（20 tests：原 12＋新 8）** |
| node-attestor vet | `go vet ./node-attestor/` | 通過 |

新測試合計 **24 ≥ 10**（驗收標準）。

## 本輪改動檔案

- 新增：`hwyuan-operators/node-broker/node_broker/aws_ssm.py`
- 新增：`hwyuan-operators/node-broker/tests/test_aws_ssm.py`
- 新增：`hwyuan-operators/node-attestor/aws_client.go`
- 新增：`hwyuan-operators/node-attestor/aws_client_test.go`
- 修改：`node_broker/ssm.py`（Protocol）、`errors.py`（SsmUnavailableError）、`token.py`／`broker.py`／`__init__.py`（型別與匯出）、`node-broker/STATUS.md`、`node-attestor/STATUS.md`
- 新增：`docs/WORKPKG-AE.md`（本檔）

## 對 DoD 缺口的影響

| 任務 | 原缺口（WORKPKG-I） | 本包後 |
|---|---|---|
| 1.27 | 真實 SSM Run Command 未做 | SSM client 介面（boto3／CLI 兩路徑）＋三流程 fake 串接測試完成；**端到端實測**（真 instance、SSM agent 在線）仍待 Lab |
| 1.27a | attestor 比對邏輯完成、無 client 介面 | `RegistrationStore` 介面＋orchestrator 串接＋fail-closed 測試完成；真實登錄表來源（S3／API）屬部署層 |
| 1.28 | 回收邏輯完成、無真實 AWS | 回收流程不變；EIP 真實 AWS 仍屬部署層（本包未動） |
| 0.28 | 決策邏輯完成、無 AWS client | `EC2Describer`／`SNSAlerter` 介面＋fake 測試完成；SDK 綁定屬 static pod 實作（部署層） |

## 未解決事項／後續建議

1. 【不確定】正式環境的 SSM Run Command 交付延遲與 `get_command_invocation` 輪詢策略（本包只到 send-command，未做結果輪詢）——留待 Lab 實測時決定。
2. boto3 路徑的 IAM 權限（`ssm:SendCommand` 限租戶節點 tag、`ec2:DescribeInstances`）需在正式環境 policy 文件落地（1.27b 盤點已列）。
3. node-attestor 的 aws-sdk-go-v2 実作與 static pod 部署（image、kubeconfig）屬部署層任務。
4. `RegistrationStore` 的真實實作（node-broker 登錄表如何暴露給 attestor：S3 物件／HTTP API）需架構決策。
