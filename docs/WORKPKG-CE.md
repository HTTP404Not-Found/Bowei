# 工作包 CE：任務 2.29 三控制節點方案 — Terraform 骨架＋驗證計劃（WORKPKG-CE）

> 產生日期：2026-12-16。依據：`docs/evaluations/three-control-nodes.md`（WORKPKG-R 產出，v0.1）、`hwyuan-infra/terraform/lab-cluster/`（既有單控制節點模組）、`docs/WORK-BREAKDOWN-REMAIN.md`。
> 範圍聲明：本包**只寫** `hwyuan-infra/terraform/lab-cluster3/`（新目錄）與本檔；`lab-cluster/`（現有）完全未動。**不 apply、不 plan 遠端**（Learner Lab STS 憑證失效，見 `lab-cluster/main.tf` 標頭；觸發條件〔付費租戶／SLA〕未達，`decisions.md` 第 19 項）。
> 全域限制：本檔與 Terraform 碼不含任何金鑰、憑據、token 內容（`rke2_token` 為 sensitive 變數，正式環境由 Secrets Manager／SSM Parameter 注入）。

## 1. 結論

任務 2.29 的「三控制節點升級」已落地為可驗證的 Terraform 骨架：

- 新模組 `hwyuan-infra/terraform/lab-cluster3/`：3 控制節點（跨 3 AZ）＋3 worker、內部 NLB（9345 supervisor＋6443 kube-api）、每 AZ 一顆 etcd 專用 gp3 卷、控制／worker 兩組 ASG 與 Launch Template、bootstrap／加入自適應 userdata。
- `terraform init -backend=false`＋`terraform validate` **通過**（terraform v1.17.3，aws provider v5.100.0）。
- 未 apply：所有資源僅存在於程式碼；正式上線前須補安全群組資源定義（見 §5 缺口）。
- 與評估文件的對應：§2 目標架構全部有程式碼承載；§3 實施步驟 1–7 中，步驟 2–5 已由骨架覆蓋，步驟 1（etcd 備份驗證）與步驟 7（實測驗證）屬 execute 階段，見 §4 驗證計劃。

## 2. 交付清單（本包新增檔案）

```
hwyuan-infra/terraform/lab-cluster3/
├── versions.tf                        # terraform >=1.5、aws ~>5.0；S3 backend 註解保留（0.8 惯例）
├── variables.tf                       # 含 control_subnet_ids 恰 3 個、control_desired_capacity 1–3 的 validation
├── main.tf                            # NLB、TG×2、listener×2、ASG attachment×2、etcd 卷×3、
│                                      # control/worker Launch Template、control/worker ASG、outputs
├── templates/
│   ├── control-userdata.sh.tftpl      # etcd 卷（本 AZ 匹配）attach/mkfs/mount 冪等；bootstrap／加入自適應
│   └── worker-userdata.sh.tftpl       # rke2 agent，server 指向 NLB 9345
└── .terraform.lock.hcl                # init 產出（aws 5.100.0）
docs/WORKPKG-CE.md                     # 本檔
```

未修改任何既有檔案（`lab-cluster/`、`lab/`、評估文件均唯讀）。

## 3. 設計重點（與 lab-cluster/ 的差異及理由）

| # | 差異 | 理由 |
|---|------|------|
| 1 | 控制 ASG `min=max=desired=control_desired_capacity`（1–3），`vpc_zone_identifier` 跨 3 子網 | 每 AZ 1 台；min=max 防止容量漂移（沿用 0.23 自動復原設計） |
| 2 | etcd 卷 3 顆，命名 `<prefix>-etcd-data-<az>`，userdata 以「tag Name＋本實例 AZ」匹配 | lab-cluster 為單卷單 AZ；三節點跨 AZ 後，單卷會造成跨 AZ 掛載與誤認 |
| 3 | control userdata 探測 NLB 6443 `/readyz` 決定 bootstrap／加入模式 | three-control-nodes.md §3 步驟 2 要求區分「首台」與「加入節點」；ASG 動態實例無法預知順序，故自適應 |
| 4 | `instance_refresh` `min_healthy_percentage = 67` | 3 台容忍 1 台同時替換，quorum 2/3 仍成立（lab-cluster 單節點用 100） |
| 5 | NLB `subnets` 橫跨 3 個控制子網 | 內部 NLB 與 target 同 VPC、跨 AZ 提升可用性 |
| 6 | 卷 attach 不進 Terraform（userdata 冪等處理） | 沿用 lab-cluster 教訓：`aws_volume_attachment` 需 instance_id，與 ASG 動態實例有競態 |

**已知競態（明示）**：3 台控制節點若「同時」開機且集群尚未就緒，join 探測超時（約 20 分鐘）後全部 fallback 到 bootstrap → 多重孤立叢集。規避方式為 §4 的滾動逐步上線；此競態與 three-control-nodes.md §4「先加第 2 台、確認健康，再加第 3 台」同源。

## 4. 預期驗證步驟（未來 execute 階段；本包不執行）

前置：正式環境 VPC／3 個跨 AZ 子網／AMI／instance profile／安全群組（含 2379-2380 僅限控制節點 SG 互訪）就緒；`rke2_token` 經 SSM 注入。

1. **骨架驗證（本包已做）**：`terraform init -backend=false` → `terraform validate` → `terraform fmt`。結果見 §6。
2. **滾動上線**：`apply -var control_desired_capacity=1` → 首台 bootstrap，確認 `kubectl get nodes` 1 台 Ready、NLB target healthy → 改 2 → 確認 etcd 2 成員 → 改 3 → 確認 etcd 3 成員 healthy（quorum 2/3）。
3. **安全組驗證**（three-control-nodes.md §5 第 3 點）：從 worker／外部節點 `nc -zv <control-ip> 2379`、`2380` 應失敗；控制節點互連應成功。
4. **故障演練**（§5 第 4 點）：停 1 台控制節點，經 NLB 之 `kubectl` 與 API 不中斷；再停第 2 台，確認 API 中斷（quorum 丟失，預期行為）；重啟後 ASG 自動補替、etcd 卷冪等重掛。
5. **平台元件回歸**（§5 第 5、6 點）：portal-api、node-broker、attestor 的 endpoint 全部指向 NLB DNS（`internal_nlb_dns_name` output），演練期間功能正常；grep 確認無直連舊單節點的硬編碼。
6. **etcd 備份／恢復演練**（步驟 1 前置）：etcd-s3 備份＋還原到單節點狀態可用後，才允許執行第 2 步驟的擴容。

## 5. 缺口與未驗證事項（承接 three-control-nodes.md §6）

1. **安全群組資源未含在本骨架**：`security_group_ids` 為輸入變數（與 lab-cluster 同模式）；2379-2380 僅限控制節點 SG 互訪的規則需在既有 SG 模組或 execute 階段補上，本包無法在無 VPC 上下文下定義。
2. **rke2 多 server 經 NLB 加入的確切機制**【未實測】：bootstrap／加入探測邏輯為【推定】，以 rke2 官方文件為準。
3. **ASG 跨 3 子網分佈為 best-effort**【未實測】：上線前須以 `aws autoscaling describe-auto-scaling-instances` 確認 3 AZ 各 1 台；必要時改用 per-AZ 三個 ASG（骨架未做，避免過度設計）。
4. **NLB 9345 健康檢查對 rke2 supervisor 的相容性**【未實測】（three-control-nodes.md §6 第 4 點）。
5. **Learner Lab 配額**【未實測】：本骨架不在 Lab apply，配額問題留待觸發條件成立後確認。
6. **etcd 備份／恢復流程**【未実測】：擴容前的硬前置（§4 第 6 點）。

## 6. 驗證證據（實際輸出，2026-12-16）

```
$ terraform version
Terraform v1.17.3 on linux_arm64

$ cd hwyuan-infra/terraform/lab-cluster3 && terraform init -backend=false
- Finding hashicorp/aws versions matching "~> 5.0"...
- Installing hashicorp/aws v5.100.0...
- Installed hashicorp/aws v5.100.0 (signed by HashiCorp)
Terraform has been successfully initialized!

$ terraform validate
Success! The configuration is valid.

$ terraform fmt -check -recursive   # 通過（無輸出＝格式一致）
```

未執行 `terraform plan`／`apply`（無可用憑證＋任務限制不 apply）。

## 7. 與任務書 DoD 對照

| DoD（tasks.md 2.29） | 狀態 |
|---|---|
| AZ b、c 各加 1 台控制節點，經內部 NLB 9345 加入既有叢集 | 骨架覆蓋（§3 差異 1、3、4）；實測待 execute |
| etcd 3 個成員健康 | 骨架覆蓋（3 顆卷＋join 機制）；【未實測】 |
| 控制節點之間开放 2379-2380 | **缺口**：SG 為輸入變數，規則待補（§5 第 1 點） |
| 任一控制節點停機時 API 不中斷 | 驗證計劃已寫（§4 第 4 步）；未演練 |
| 平台元件改為跨三台分散 | 驗證計劃已寫（§4 第 5 點）；元件端變更不在本包範圍 |

任務 2.29 維持 `[待實測]`：本包完成的是「設計→可驗證程式骨架＋驗證計劃」，触發条件（付費租戶／SLA）成立前不升級狀態。