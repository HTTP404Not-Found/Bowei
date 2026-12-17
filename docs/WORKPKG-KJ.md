# WORKPKG-KJ：STATUS-MATRIX 第十版整合（16:24 後 WORKPKG 併入）

- **執行時間**：2026-12-16（台北）
- **範圍**：只改 `STATUS-MATRIX.md`、新增本檔 `docs/WORKPKG-KJ.md`；未刪除、未搬移任何檔案。
- **輸入**：16:22–17:55 產出之 100 份 WORKPKG（GX 預留＋FR／HY／HZ／GX–JT 及後續 KA–LP），比對基準為 `plan/docs/tasks.md` 之 DoD 原文、矩陣現況列、各包結論／判定行。
- **升等紀律**：沿用第九版——「未 push／未 apply 的骨架不算完成」；owner 待決事項（定價拍板、email 確認、Quiet window）不升等；缺陷未解者（缺 VpcId、policy no-op、apply 未執行）不升等。

---

## 一、結論

1. **第十版整合完成**：100 份 WORKPKG 之一手證據已逐列併入 `STATUS-MATRIX.md`；統計表與逐列狀態同步，加總 **166**。
2. **升等 14 項**（部分／未開始→完成）：`0.17、1.13、1.13a、1.13d、1.19、1.21、1.33、1.36、1.39、1.42、1.52、2.13、2.27、2.28`。
3. **未開始→部分 3 項**：`1.13b、1.14、1.15`（JU 行為層實測完成，但矩陣回填／owner 拍板未做）。
4. **註記更新 83 列**：每列末補【WORKPKG-KJ 第十版】證據註記（含來源包號），未改寫原有註記系統。
5. **統計（第十版）**：完成 **37**、部分 **124**、未開始 **2**（`0.5、0.6a`）、本機無法 **3**，合計 **166**。
   - 前值（第九版逐列實測）：完成 23、部分 133、未開始 7、本機無法 3。
   - 統計表原落後 1 項（表 22 vs 逐列 23，源於 JE 17:54 升等 `1.37a` 晚於 JZ 17:35 重算），本輪一併校正。
6. **矩陣結構**：檔首第 17 列插入【WORKPKG-KJ 第十版更新】註記；檔尾第 387 列起新增「第十輪彙整（WORKPKG-KJ）」章節。

## 二、證據

### 2.1 升等明細（DoD 逐項核對後升等）

| ID | 升等依據（一手實測） | 來源 |
|---|---|---|
| 0.17 | Multi-AZ 轉換實測通過（MultiAZ=true、8 分 41 秒、端點不變）＋Terraform apply 落地；私有子網路／自動備份／Secrets Manager 證據已備齊 | IH、IU |
| 1.13 | privileged_without_host_devices=true 行為驗證完成（privileged Pod 看不到宿主 /dev 區塊裝置） | JU |
| 1.13a | EBS PVC、emptyDir、Memory emptyDir、ConfigMap／Secret 於 Kata 內行為記錄完成 | JU |
| 1.13d | Kata Pod 額外記憶體與 CPU 量測完成，overhead 結論＝維持官方值 | JU |
| 1.19 | tenant chart 集群 5/5 DoD 全 PASS（含 A/B 因果對照）；IMDS 與 CIDR 被擋 | HN |
| 1.21 | 真 helm install 集群實測（ie-basic 2/2 跨 2 節點）、安全渲染、ephemeral-storage、自訂 readiness 全過；OCI 0.1.0 已推 ECR | IE |
| 1.33 | 本機 E2E 23/23＋集群端真 Cognito JWT E2E 20/20＋真 JWT E2E 8/8；GW BL-072 阻塞解除 | KC、HV |
| 1.36 | image-inspector Kata Job 實跑 Complete 1/1（guest kernel 6.18.62 證 microVM 隔離）；解析＋SSRF 45 測試通過 | JA |
| 1.39 | boto3 真 client＋真 AWS create→verify→delete 寫入驗證（測試記錄已清理） | JL |
| 1.42 | 步驟 4 docker run 參數解析修正；五步驟精靈完成；tsc／next build exit 0 | IL |
| 1.52 | topologySpreadConstraints、PDB、搬移標籤、滾動更新五項全達；集群實測 3 副本三節點各 1 | JF |
| 2.13 | servercore＋nanoserver 實際從 MCR 匯入 ECR mirror-public／，digest 完整保留 | KH |
| 2.27 | In-Place Pod Resize 實測通過（runc＋Kata 原地生效）；Argo CD 同步策略＝Git 寫回 | IX |
| 2.28 | 排程方案評估＋實測完成（LoadAwareScheduler 不可用→建議 descheduler＋right-sizing） | IX |

### 2.2 未開始→部分明細

| ID | 依據 | 未升等原因 |
|---|---|---|
| 1.13b | JU 行為層實測（fuse／tun／386／max_map_count／cgroup v2／ulimit） | project-brief 相容性矩陣回填未做 |
| 1.14 | JU runc vs Kata 比較表實測 | 定價係數 K＝1.2 待 owner 拍板（LP） |
| 1.15 | Kata 掛 EBS PVC、NetworkPolicy／GNP、IMDS 阻擋實測 | DoD 其餘項未全達 |

### 2.3 關鍵维持部分之判定（否決升等）

- **0.8**（JB）：bucket＋lock table＋兩法 init+apply 已實測，但「並發 apply 鎖競爭」未單獨測試→維持部分。
- **0.16**（JH）：三 bucket 已建（CLI），但 Terraform state 收編未做→依「未 apply 不算完成」維持部分。
- **0.24**（IO＋JS）：etcd-s3 落地、快照準時上傳 S3、完整性三方一致——但 DoD 之每日 EBS 快照、跨區 token、24 份保留未證→維持部分（第 57 行「僅 repo 層」記載已由 IO／JS 推翻並更新註記）。
- **1.3／1.8**（IY）：全生命週期實測完成，但集群無 IRSA（無 OIDC provider），DoD 明列 irsa-ebs-csi／irsa-eso→維持部分。
- **1.21b／1.22／1.23**（IE）：chart 端通過，集群端負載驅動 HPA 未實測、BUG-IE-1～6 未解→維持部分。
- **1.30**（IS）：寫入路徑部分成功，但 create_target_group 缺 VpcId→真實環境必失敗→維持部分。
- **1.36a**（JA）：Kata Job 實跑完成，但多 registry 各一次＋自簽 CA 未完整覆蓋→維持部分。
- **1.37／1.38**（HX／IU）：kubectl 路徑實測，但 ArgoCD 無 repositories／Applications→維持部分。
- **1.40**（HD／IA）：WS Bearer 修正，attach interactive 仍 501→維持部分。
- **1.43**（IL）：attach／重啟／執行 job 仍「尚未支援」→維持部分（IL 建議升等與 DoD 衝突，採 DoD）。
- **1.48／1.49**（JN／ID／IM）：全線投遞實測通過，email 確認待 owner、前端表單連動未證→維持部分。
- **1.51**（KE）：實測發現 repo policy 為 no-op→維持部分。
- **1.54**（JM）：API＋狀態機＋稽核達成，集群層實際搬移未達成→維持部分。
- **2.11**（KX）：500 App 壓測完成，但 DoD 之 2,000 App＋ServiceMonitor 未接入→維持部分。
- **2.12**（JT）：Terraform 變數化 staging 未實作→維持部分。
- **2.22**（HO／KD）：六方案真 apply＋升降級驗證，但 LimitRange／映像大小上限／tier／連接埠數未逐項核→維持部分。
- **3.5**（IK）：cordon 10 分 07 秒零失敗，但屬非破壞性代理演練，DoD 強度判準未驗證→維持部分。
- **3.6**（JI）：真 AZ 故障演練未做→維持部分。
- **3.7**（HI）：壓測數據完整（8–12 密度假設），但 DoD 原文未取得→維持部分＋註記。
- **3.8**（LI）：DRY_RUN 全程 RC=0，真重建未執行→維持部分。
- **0.1**（JX／LK）：26 項 status 對齊完成，拍板需使用者確認→維持部分。

### 2.4 寫入驗證（工具實測輸出）

- 逐列重算：`rows: 166`、`counts: 完成 37／部分 124／未開始 2／本機無法 3`、`sum: 166`。
- 統計表（第 18–24 列）已同步為 37／124／2／3／**166**。
- `ids not found in matrix: none`、`rows missing status cell: none`——83 條註記全部命中實際列。
- 檔首註記插入第 17 列（JZ 註記之後）；檔尾「第十輪彙整」章節第 387 列起。
- 檔案大小：118,284 → 135,297 bytes。
- 殘留未開始：`0.5、0.6a`（16:24 後無任何 WORKPKG 主張完成此二項）。

## 三、未解決事項

1. **owner 待決**：1.48 email 確認、1.14 定價係數 K＝1.2 拍板、1.16 升等路徑（Quiet window）、2.25 SLA 數字拍板。
2. **環境阻塞**：1.29 NVIDIA GPU（Lab explicit deny）、1.65 CloudFront（Lab 拒絕）、1.3／1.8／1.10 無 IRSA（無 OIDC provider）、2.9 Spot Fleet（IamFleetRole invalid＋不能建 IAM role）、2.14 Image Builder／IAM role（AccessDenied）。
3. **代碼缺陷待修**：1.30 create_target_group 缺 VpcId（真實環境必失敗）、1.51 descheduler repo policy no-op（需上游修正）、1.21 hostname 修正版 OCI 重推受阻、1.40 attach interactive 501。
4. **未執行之實測**：0.8 並發 apply 鎖競爭、2.11 之 2,000 App＋ServiceMonitor、2.12 Terraform 變數化 staging、3.5 真實停機、3.6 真 AZ 故障、3.8 真重建、0.24 每日 EBS 快照／跨區 token／24 份保留、1.36a 多 registry＋自簽 CA。
5. **GitOps 缺口**：1.37／1.38 ArgoCD 無 repositories／Applications（hwyuan-operators／hwyuan-gitops 非 git repo）；1.2 root app automated sync 未驗。
6. **殘留未開始**：`0.5、0.6a`——本輪無證據，留待後續工作包。
7. **未及深抽之包**：KB、HE、JY、IR（結論遭壓缩）、IV、KZ 等僅做列級註記或未併入；其內部明細如需升等判定，應由後續輪次補抽。
8. **統計表落舊問題**：本輪已校正（JE 之 1.37a）；建議後續任何升等作業同步重算統計表，避免再落後。

---
*本檔為 WORKPKG-KJ 交付報告；矩陣變更詳見 STATUS-MATRIX.md 檔首【WORKPKG-KJ 第十版更新】註記與檔尾「第十輪彙整」章節。*
