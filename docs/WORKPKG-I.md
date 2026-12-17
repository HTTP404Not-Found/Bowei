# 工作包 I：hwyuan-operators node-broker／attestor（7 項、25h）

> 2026-12-16 交付（工作包 I 收尾）。來源：`WORK-BREAKDOWN-REMAIN.md`「## I」節。
> 限制：本輪**不用集群**（控制節點 DiskPressure）；Lab 禁建 IAM role（`iam:CreateRole` implicitDeny）。
> 驗收：本檔列 7 項；既有測試仍過（node-broker 22 passed、node-attestor 12 passed、gitops 新目錄 kustomize 可 build）。

## 七項任務現況與處置

| # | 任務 | 估時 | 原狀態 | 本輪處置 | 剩餘缺口 |
|---|---|---|---|---|---|
| 1 | **0.28 node-attestor**（控制／工作節點認證） | 4h | 部分 | 新增 `node-attestor/STATUS.md`（原僅散見上層 STATUS）；決策邏輯＋12 測試確認仍過 | static pod 實際部署、專屬 kubeconfig／IAM 綁定（部署層）；manifest image 佔位 |
| 2 | **1.26 node-broker：建立節點** | 4h | 部分 | `node-broker/STATUS.md` 補工作包 I 更新節；22 測試確認仍過 | 真實 boto3 client；`tenant-<租戶>` 角色＋permissions boundary **只能 mock＋文件交付**（Lab 禁建 role）→ 標「正式環境驗證」 |
| 3 | **1.27 node-broker：token 交付與健康** | 4h | 部分 | 同上；TTL 900s 上限、SSM 交付、Node 出現後撤銷、健康替換邏輯完整 | 真實 SSM Run Command＋`rke2 token create` 可在 Lab 4 節點實測（不需建 role）——**留待 DiskPressure 解除**（集群禁用） |
| 4 | **1.27a node-attestor：專屬節點** | 3h | 部分 | 登錄表介面（`node_broker/registry.py`）＋attestor 比對已完成並確認；STATUS 補記 | 部署與真實集群整合 |
| 5 | **1.27b 專屬節點憑證盤點與攻擊面測試** | 4h | 未開始 | **本輪缺口補齊（文件層）**：`node-broker/CREDENTIAL-INVENTORY-1.27b.md`——7 類憑證盤點（kubelet、rke2 agent、DS SA token、IMDS 角色、containerd、CNI、控制平面凭證不適用）、必要 DaemonSet 清單與排除方式、唯讀掃描指令、VXLAN 偽造來源攻擊面測試程序（WireGuard 開／關）、R13 判定基準 | 實測 3a／3b（需集群＋0.25 CNI 決策）；boundary 真驗證屬正式環境；結論回填 risks-status R13／OPEN-QUESTIONS #38 |
| 6 | **1.28 node-broker：回收與 EIP 例外** | 3h | 部分 | 回收流程（drain→終止→刪登錄／SG／IAM 角色）＋EIP 營運者核准例外邏輯＋測試確認仍過 | 真實 AWS／external-dns |
| 7 | **0.19 IAM 節點角色** | 3h | 本機無法 | 確認阻塞（Lab implicitDeny）；以 mock（`node_broker/iam.py` boundary 模擬）＋文件交付，STATUS 明列「正式環境任務」 | 正式環境 apply＋真驗證（與 0.9／1.2a 同批） |

## 關聯盤點項（任務指示盤點 1.29／2.18）

- **1.29 NVIDIA device plugin（P 包，3h）**：本輪補 **gitops 層 manifest 骨架** →
  `hwyuan-gitops/platform/nvidia-device-plugin/`（kustomization＋Namespace＋RuntimeClass `nvidia`＋DaemonSet＋RBAC＋CUDA 範例 Job placeholder；
  `kubectl kustomize` 可 build，ApplicationSet `platform/*` 會自動收編）。
  DoD 實測（`nvidia.com/gpu` 曝光、`runtimeClassName: nvidia` CUDA 範例）需 GPU 節點——Lab g4dn／g5 explicit deny → 標正式環境。
- **2.18 broker／attestor Windows 支援（R 包，4h）**：盤點結論——broker `SUPPORTED_OS` 已含 `windows`（OS 參數化、租戶 LT、有測試）；
  attestor 標記邏輯不分 OS，Windows 節點經同一登錄表／LT 流程；EIP 流程 OS 无關；授權費計費屬 billing-worker（K 包）。
  真集群 Windows 節點實測屬 R 包（Lab 無 Windows 節點）。詳見 `node-attestor/STATUS.md` 關聯節。

## 測試證據（2026-12-16，本機）

| 項目 | 指令 | 結果 |
|---|---|---|
| node-broker | `python3 -m pytest tests/` | **22 passed** |
| node-attestor | `go test -count=1 ./node-attestor/` | **ok（12 tests）** |
| gitops 1.29 骨架 | `kubectl kustomize hwyuan-gitops/platform/nvidia-device-plugin/` | build 成功（見 VERIFY 備註） |

## 本輪改動檔案

- 新增：`hwyuan-operators/node-broker/CREDENTIAL-INVENTORY-1.27b.md`
- 新增：`hwyuan-operators/node-attestor/STATUS.md`
- 新增：`hwyuan-gitops/platform/nvidia-device-plugin/kustomization.yaml`、`nvidia-device-plugin.yaml`
- 修改：`hwyuan-operators/node-broker/STATUS.md`（工作包 I 更新節＋未做清單補項）
- 新增：`docs/WORKPKG-I.md`（本檔）

## 後續建議（依順序）

1. 集群 DiskPressure 解除後：1.27 真實 SSM＋token 流程 Lab 實測（4 節點、不需建 role）→ 1.27b 3a 實測。
2. 0.25 CNI 決策定案後：1.27b 3b（WireGuard）實測，結論回填 R13。
3. 正式環境批次：0.19／1.26 boundary／1.2a IRSA／1.29 GPU 實測。
