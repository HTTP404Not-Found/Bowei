# WORKPKG-KN：1.29 NVIDIA GPU 機型再試（dry-run）

日期：2026-12-16（Asia/Taipei）
執行者：sub-agent KN
範圍：只寫本檔；未建立、修改或刪除任何其他檔案。

## 結論摘要

1. **再試結果：全數仍被 Lab explicit deny，1.29 維持「標正式環境」不變。**
   以 `aws ec2 run-instances --dry-run`（us-west-2、profile `hwyuan`、account 175827184138）
   逐機型探測 11 個 GPU／ML 機型，全部回應
   `UnauthorizedOperation ... explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/Pvoclabs2`。
   與前次（matrix 1.29 列、WORKPKG-I／P.md）記錄一致，**deny 未解除**。
2. **對照組證明方法有效**：同批次 `t3.large`、`t3.medium` 回應 `DryRunOperation`（allowed），
   排除「憑證失效」或「dry-run 語法錯誤」造成的假 deny。
3. **排除 AMI 因素**：g4dn.xlarge 分別用 AL2023 x86_64 AMI（`ami-0d8b9c31ac1c908f3`）與
   AL2 x86_64 AMI（`ami-0483f15ea4376a43e`）各試一次，兩者同樣被 explicit deny——
   deny  keyed on 機型（instance type），與映像檔無關。
4. **機型在該区域存在**：`describe-instance-type-offerings` 確認 `g4dn.xlarge`、`g5.xlarge`、
   `inf1.xlarge` 在 us-west-2 均有 offering——被拒是**政策問題，不是區域供貨問題**。
5. 無法解碼完整 deny 細節：`sts:DecodeAuthorizationMessage` 在 voclabs 账号本身被拒
   （`no identity-based policy allows the sts:DecodeAuthorizationMessage`），
   但錯誤訊息已含政策 ARN（`Pvoclabs2`），足以定性。

## 證據（dry-run 矩陣，2026-12-16，us-west-2）

| 機型 | 家族 | 結果 |
|---|---|---|
| g4dn.xlarge | T4 GPU | DENIED（explicit deny Pvoclabs2） |
| g4dn.2xlarge | T4 GPU | DENIED（explicit deny Pvoclabs2） |
| g4dn.4xlarge | T4 GPU | DENIED（explicit deny Pvoclabs2） |
| g5.xlarge | A10G GPU | DENIED（explicit deny Pvoclabs2） |
| g5.2xlarge | A10G GPU | DENIED（explicit deny Pvoclabs2） |
| g6.xlarge | L4 GPU | DENIED（explicit deny Pvoclabs2） |
| g6e.xlarge | L4S GPU | DENIED（explicit deny Pvoclabs2） |
| p2.xlarge | K80 GPU | DENIED（explicit deny Pvoclabs2） |
| p3.2xlarge | V100 GPU | DENIED（explicit deny Pvoclabs2） |
| p4d.24xlarge | A100 GPU | DENIED（explicit deny Pvoclabs2） |
| inf1.xlarge | Inferentia | DENIED（explicit deny Pvoclabs2） |
| t3.large | 控制組 | **ALLOWED（DryRunOperation）** |
| t3.medium | 控制組 | **ALLOWED（DryRunOperation）** |

指令範本（可重跑）：

```bash
export AWS_PROFILE=hwyuan AWS_PAGER=''
aws ec2 run-instances --region us-west-2 --dry-run \
  --image-id ami-0d8b9c31ac1c908f3 \
  --instance-type g4dn.xlarge --count 1
# 判讀：DryRunOperation＝allowed；UnauthorizedOperation＋explicit deny＝政策封鎖
```

其他探測：

- `sts get-caller-identity` → `assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw`（session 有效，非憑證過期）。
- `ec2 describe-availability-zones` → us-west-2a/b/c/d 四 AZ 可用。
- `ec2 describe-instance-type-offerings`（g4dn.xlarge／g5.xlarge／p3.2xlarge／inf1.xlarge）→ 前三者中 g4dn.xlarge、g5.xlarge、inf1.xlarge 有回；p3.2xlarge 未回（该區不供貨，但 dry-run 仍以 explicit deny 被拒，deny 先於供貨檢查）。
- `sts decode-authorization-message` → `AccessDenied`（voclabs 不允許此 API）。

## 對 1.29（NVIDIA device plugin）的影響

- WORKPKG-I 已補 gitops 骨架（`hwyuan-gitops/platform/nvidia-device-plugin/`），
  WORKPKG-BW 已實 apply（DaemonSet DESIRED=0、CUDA placeholder Job Pending 屬預期）。
- 本包再試確認：**Lab 內無任何路徑可建 GPU 節點**（g4dn／g5／g6／g6e／p2／p3／p4d／inf1 全拒），
  故 1.29 的 DoD 實測項（`nvidia.com/gpu` 曝光、`runtimeClassName: nvidia` CUDA pod）
  **只能留待正式環境**，維持 matrix 1.29 列「部分」狀態與【WORKPKG-I/P】交接註記。
- 集群端既有準備（nvidia RuntimeClass、device plugin DaemonSet、nodeSelector
  `hwyuan.uk/node-class=gpu`）無需改動；正式環境建成 GPU 節點後即可直接驗證，
  路徑已打通、只差節點。

## 未解決事項

1. **GPU 節點實測**（1.29 DoD 剩餘項）：需正式環境（非 voclabs account）建 g4dn.xlarge 或同級機型，
   裝 NVIDIA 驅動＋container toolkit，再跑 device plugin／CUDA 驗證。属 WORKPKG-I 後續建議第 3 項。
2. **Pvoclabs2 deny 條件細節**：無法用 `DecodeAuthorizationMessage` 解碼（API 被拒），
   僅能從錯誤訊息知道政策 ARN；若正式環境沿用同一課程政策，預期同樣被封。
3. **本包未動 STATUS-MATRIX.md**：1.29 列狀態不變（仍為「部分」），僅以本檔補充再試證據；
   若父任務要回填矩陣，可引用本檔日期與表格。