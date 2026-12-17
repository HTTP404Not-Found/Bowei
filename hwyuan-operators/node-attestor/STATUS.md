# node-attestor（任務 0.28、1.27a；關聯 2.18）STATUS

> 2026-12-16 新增（工作包 I 盤點產出）。元件總覽與跨元件整合見上層 `../STATUS.md`。

## 狀態：決策邏輯＋單元測試完成 ✅（20 tests）

- `attestor.go`：`ParseProviderID`（`aws:///<zone>/<instance-id>`）＋`Attest`（providerID→EC2 實例存在且
  running、AZ 一致；專屬節點比對 node-broker 登錄表 `Config.Dedicated`；共享／控制節點比對 ASG；
  Launch Template ID／版本、AMI ID 全符合才設 `node-restriction.kubernetes.io/pool`／`tenant` 受限標籤並移除
  startup taint；任一不符→保留 taint＋SNS Alert）。純標準函式庫、不連 AWS／K8s。
- `attestor_test.go`：12 個單元測試；`aws_client_test.go`：8 個測試（工作包 AE）；共 **20 tests** 全過（`go test -count=1 ./node-attestor/`，Go 1.27.1 linux/arm64）。

## DoD 對照摘要

- **0.28**：控制 ASG → `pool=control`；providerID／ASG／LT／AMI 全符合才標記並移除 startup taint；
  ASG 外手動加入的 EC2 → `manual-join` 告警、不標記。
- **1.27a**：登錄表（`../node-broker/node_broker/registry.py`）→ `pool=dedicated`＋`tenant=<租戶>`；
  未登錄／租戶不符 → 保留 taint＋告警；kubelet 無法自行設定 `node-restriction.kubernetes.io/` 前綴標籤（NodeRestriction）。

## 關聯任務 2.18（Windows 支援，R 包）現況盤點

- attestor 的標記邏輯**不分 OS**：Windows 專屬節點同樣經 node-broker 登錄表＋租戶 Launch Template（OS 為參數）
  完成比對與標記；OS 差異由 Launch Template／AMI／taint 承載，attestor 無需變更。
- Windows 授權費計費屬 billing-worker（K 包）；EIP 流程 OS 無關（`node_broker/eip.py` 已完成）。
- 真集群 Windows 節點實測屬 R 包（Lab 無 Windows 節點、xlarge 限制）。

## 2026-12-16 更新（工作包 AE）

- **AWS client 介面層落地**（0.28／1.27a 缺口縮小）：新增 `aws_client.go`——
  - `EC2Describer`（`ec2:DescribeInstances` 最小介面）、`SNSAlerter`（告警送出）、`RegistrationStore`（node-broker 登錄表讀取，DoD 1.27a）三個介面；
  - `AttestOrchestrator`：「解析 providerID → 查 EC2 → 取登錄表 → `Attest` 決策 → 不符即送 SNS」的可注入串接流程；登錄表讀取失敗採 fail-closed（拒絕並告警）；SNS 送出失敗不改變決策、僅在 Reason 留軌跡；
  - Fakes：`FakeEC2Describer`／`FakeSNSAlerter`／`FakeRegistrationStore`（記錄呼叫軌跡）。
- **測試**：新增 `aws_client_test.go` 8 tests（專屬節點全鏈路、租戶不符告警、手動加入告警、providerID 無效、EC2 查詢失敗、登錄表失敗 fail-closed、SNS 送出失敗軌跡、共享節點全鏈路）。
- 測試現況：`go test -count=1 ./node-attestor/` **ok（20 tests：原 12＋新 8）**；`go vet` 通過。

## 未做

- 實際部署 static pod（`../manifests/node-attestor.yaml` 為範例、image 佔位、未 apply）。
- 專屬 kubeconfig／IAM 綁定（rke2-server 的 `ec2:DescribeInstances` 權限）屬部署層。
- 真實 AWS SDK 綁定（aws-sdk-go-v2 的 `ec2:DescribeInstances`、`sns:Publish` 呼叫）：本輪僅交付介面＋fake（不呼叫真實 AWS API）；SDK 實作屬部署層，於 static pod 實作時接入。
- VAP 准入政策（1.17a）聯動：F 包。

## 2026-12-17 工作包 UA6 — manifest apply 尝试（⏸ 待處理）

- **尝试 apply `manifests/node-attestor.yaml`**：切割出 RBAC 三件
  （ServiceAccount／ClusterRole／ClusterRoleBinding；static pod 因 image 佔位
  `<ECRRegistry>/hwyuan/node-attestor:<tag>` 且本元件**無 `func main`／Dockerfile**
  而排除）。切割邏輯实測正確（物件清單 `['ServiceAccount','ClusterRole','ClusterRoleBinding','Pod']`）。
- **失败 3 次→待處理**：2026-12-17 Lab session 遭撤銷（identity-based policy
  `voc-cancel-cred` 對 ec2／s3／ecr／ssm／iam 顯式拒絕；`awslab-sync` 重同步後仍拒絕；
  SSM tunnel `ssm:StartSession` denied → kube API 不通）。恢复需經 AWS Academy
  入口手動重啟 Lab session。
- **即使 Lab 恢復，static pod 仍阻塞**：需先補 `func main`＋Dockerfile＋建 image push ECR；
  `AWS_REGION=ap-northeast-1` 与 Lab（us-west-2）不符；us-west-2 實測 0 個 ASG →
  `pool=control` 比對必然走「不符→保留 taint＋告警」。RBAC 三件可先单独 apply
  （指令已備於 `../../docs/WORKPKG-UA6.md`）。
- 離線測試回归：`go test -count=1 ./node-attestor/` **ok（20 tests）**，未改任何程式碼。

## 2026-12-17 工作包 W2 — 0.28 static pod 真實部署 ✅（Lab 重開後完成）

- **補齊部署層**（UA6 缺口全數补齐）：
  - `cmd/node-attestor/main.go`（452 行，`func main`）：aws-sdk-go-v2（ec2／sns／s3）真實綁定；
    flags `--api-server`／`--token-file`／`--ca-file`（預設 in-cluster 路徑
    `/var/run/secrets/kubernetes.io/serviceaccount/`）；`--interval=60s` 常駐迴圈。
  - `Dockerfile`：alpine certs stage → scratch、`USER 65534:65534`（nonroot）；
    本機 `GOOS=linux GOARCH=amd64 CGO_ENABLED=0` 交叉編譯＋`docker build --platform linux/amd64`。
  - **ECR**：`hwyuan/node-attestor:w2`，digest `sha256:4e01337ee9ec…f102dd`（push 成功）。
- **集群側資源**（kube-system）：RBAC 三件（SA／ClusterRole／ClusterRoleBinding
  `node-attestor`，只能讀寫 Node）＋ secret `node-attestor-token`
  （service-account-token，SA UID `5321c63d-38df-4a15-b744-1308c78e2d6d`）。
- **static pod 兩個 kubelet 硬限制（實測踩坑，manifest v3→v4 修正）**：
  1. `serviceAccountName` 被拒（`static pods may not reference serviceaccounts`）；
  2. secret volumes **與 imagePullSecrets** 被拒（`static pods may not reference secrets`）。
  → 解法：凭據改 hostPath `/etc/node-attestor/`（`config.yaml`＋`sa/token`＋`sa/ca.crt`，
  由 secret 預置、`chown 65534:65534`、`chmod 600`）；映像改節點預拉
  （`docker save` → S3 `hwyuan-node-broker/tmp/` → presigned URL → `ctr -n k8s.io images import`，
  digest 比对通過）＋ `imagePullPolicy: IfNotPresent`。
- **實測結果**（控制節點 `i-089739bd5c907ece9`，RKE2 v1.37.3-rke2r1）：
  - mirror pod `node-attestor-ip-172-31-8-178` **Running 1/1**，每 60s 一輪；
  - 5 節點（providerID 全為 `rke2://`，不符 `aws:///<zone>/<instance-id>`）全數拒絕、
    **未被標記**（`kubectl get nodes -L` 標籤維持原狀：控制 none、worker shared）；
  - **SNS 告警實收**：SQS 訂閱（queue policy 需顯式 Allow `sns:SendMessage`，CLI 訂閱不會自动加）
    收到真实訊息 `Subject: node-attestor invalid-provider-id ip-172-31-0-41`、
    `Severity=critical`（00:19:04Z）；
  - **1.27a 聯動實證**：日誌「登錄表：hwyuan-node-broker/registrations.json」＝真實讀取
    S3 持久化登錄表（見 `../node-broker/STATUS.md`）。
- **殘留（待處理）**：正向路徑（ASG＋LT 全符合→標記通過）未實測——需真實 ASG／Launch
  Template 與登錄表條目，屬 1.26 範疇（IAM 建角被拒，見 `../../docs/WORKPKG-W2.md`）。
- 測試回归：`go test ./node-attestor/... -count=1` **ok**；`go vet` 通過。
