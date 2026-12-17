# WORKPKG-CB：任務 2.10 EFS CSI 実測

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行日期：2026-12-16｜執行者：Hermes sub-agent（工作包 CB）
> 詳細記錄與證據：`lab/EFS-TEST.md`

## 結論

**成功。** EFS CSI 在 hwyuan lab cluster 完整跑通：建 EFS（3 AZ mount target）→ 裝 EFS CSI driver（helm chart 5.0.0 / driver v4.0.0）→ StorageClass＋靜態 PV → PVC Bound → pod 跨節點（us-west-2c 寫、us-west-2a 讀）雙向讀寫驗證通過。驗收条件「EFS 與 PVC 至少一個 Running/Bound」達成（兩者皆成立）。

## 證據

1. **EFS 建立**：`fs-03c0dd792405db57b`（generalPurpose/bursting，default VPC `vpc-054b65e2735f9464e`），3 個 mount target 全 available：
   - `fsmt-090ab12c405e1719b`（us-west-2c）、`fsmt-075fb892b94c5fd73`（us-west-2b）、`fsmt-0f99fe7fb2f3a23ba`（us-west-2a）
   - SG `sg-09a06c67c2ab55763`（efs-cb-test-sg）：僅入站 TCP 2049，來源＝`hwyuan-lab-sg`＋VPC CIDR
2. **CSI driver**：`csidrivers/efs.csi.aws.com` 已建立；`efs-csi-controller` 3/3 Running；`efs-csi-node` DaemonSet 4/4 節點 3/3 Running（control-plane 節點套用初期曾因短暫 unreachable taint 而 Pending，其後節點恢復 Ready、pod 自動補上，非本次問題）
3. **PVC**：`efs-cb-test/efs-cb-pvc` → `efs-cb-pv`（RWX/100Gi/Retain，`volumeHandle: fs-03c0dd792405db57b`）＝ **Bound**
4. **跨節點讀寫**：
   - `efs-cb-writer`（node `ip-172-31-0-41`）寫入 `/data/writer-from-nodeA.txt`，內容 `hello-efs-cb-test Wed Dec 16 06:58:10 UTC 2026`
   - `efs-cb-reader`（node `ip-172-31-38-199`，**不同節點/不同 AZ**）讀到同一檔且內容一致；再寫入 `reader-from-nodeB.txt`，writer 端 `ls /data` 都見到 → RWX 雙向成立
5. **产出檔案**（全部新建，無刪除/搬移）：
   - `hwyuan-gitops/platform/efs-csi/manifests.yaml`（helm template 輸出）＋`kustomization.yaml`＋`static-pv-test.yaml`
   - `lab/EFS-TEST.md`、`docs/WORKPKG-CB.md`（本檔）
   - K8s 叢集：kube-system 的 EFS CSI driver、`efs-cb-sc` SC、PV/PVC、`efs-cb-test` ns

## 未解決事項

1. **動態 provisioning 未測**：cluster 無 IRSA/pod-identity webhook；節點用 `LabRole`（VocLab policies），無法確認是否含 `elasticfilesystem:CreateAccessPoint` 等動態 provisioning 所需權限，且 VocLab 環境禁止自建 IAM role【不確定】。故改用靜態 PV（功能上等價，繞開 AWS API 依賴）。
2. **Kata pod 內掛 EFS 未測**：`docs/evaluations/efs.md` §5.2 的核心問題（Kata VM 內 NFS mount），屬另一工作包範圍。
3. **效能未量測**：未跑 fio/dd（本工作包範圍僅可用性）。
4. **費用提示**：EFS 依用量計費；3 個 mount target 保留期間約 $0.08/hr×3 持續計費。依任務指示 EFS **保留不刪**。
5. **control-plane 節點曾短暫 NotReady**（`ip-172-31-8-178`，unreachable taint）：已自行恢復 Ready，efs-csi-node 4/4 Running；如再復發需另行檢查。
6. **清理状态**：測試 pod（writer/reader）已刪除；namespace `efs-cb-test`、SC、PV、PVC、EFS、CSI driver 依指示保留。若后续要清，PV 係 `Retain`，刪 PVC 後需手動處理 PV finalizer/狀態。
