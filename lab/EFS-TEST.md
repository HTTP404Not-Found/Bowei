# EFS CSI 実測記錄（任務 2.10 / WORKPKG-CB）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16｜Cluster：hwyuan lab（RKE2 v1.37.3+rke2r1，4 節點，us-west-2）
> AWS：account 175827184138（AWS Academy VocLabs，`aws ec2/ebs/efs` API 均可用）
> 結果摘要：**EFS + EFS CSI driver + 靜態 PV/PVC + 跨節點讀寫全部實測成功**。

## 1. 建立資源（AWS 側）

| 資源 | ID | 狀態 |
|---|---|---|
| EFS filesystem（generalPurpose / bursting） | `fs-03c0dd792405db57b` | active（依指示**保留不刪**） |
| Mount target @ us-west-2c（subnet-02cd48578aac2156c） | `fsmt-090ab12c405e1719b` | available |
| Mount target @ us-west-2b（subnet-097dcbac56a9ec860） | `fsmt-075fb892b94c5fd73` | available |
| Mount target @ us-west-2a（subnet-0a098f23ce96bc55c） | `fsmt-0f99fe7fb2f3a23ba` | available |
| Security group（efs-cb-test-sg） | `sg-09a06c67c2ab55763` | 只入站 TCP 2049，來源＝`hwyuan-lab-sg`（sg-0a0ded879f15b2787）＋ VPC CIDR 172.31.0.0/16 |

VPC：default VPC `vpc-054b65e2735f9464e`。三個 mount target 覆蓋節點所在的全部 3 個 AZ。

## 2. EFS CSI driver 安裝（K8s 側）

- 來源：`helm template efs-csi efs-csi/aws-efs-csi-driver --version 5.0.0`（driver app `v4.0.0`），namespace `kube-system`，controller replicaCount=1。
- manifests 已存檔：`hwyuan-gitops/platform/efs-csi/manifests.yaml`（＋kustomization.yaml；static-pv-test.yaml 係測試資源，未列入 kustomization resources）。
- 套用後狀態：
  - `csidrivers.storage.k8s.io/efs.csi.aws.com` 已建立（ATTACHREQUIRED=false）。
  - `efs-csi-controller`：3/3 Running。
  - `efs-csi-node` DaemonSet：4/4 節點 3/3 Running。（套用初期 `ip-172-31-8-178`（control-plane）曾因短暫 `NotReady`（unreachable taint）而 Pending，其後該節點恢復 Ready，DaemonSet pod 自動補上；該 taint 事件與本次測試無關。）

## 3. StorageClass / PV / PVC（靜態 provision）

檔案：`hwyuan-gitops/platform/efs-csi/static-pv-test.yaml`

- StorageClass `efs-cb-sc`：provisioner `efs.csi.aws.com`，reclaimPolicy `Retain`，volumeBindingMode `Immediate`。
- **用靜態 PV**（`volumeHandle: fs-03c0dd792405db57b`）而唔係動態 provisioning，原因：
  - cluster 無 IRSA/pod-identity（EBS CSI 的 SA 都無 role-arn annotation）；
  - 節點用 `LabInstanceProfile`→`LabRole`，其 attached policies 係 VocLab policy，**無法確認**含 `elasticfilesystem:CreateAccessPoint`／`DescribeMountTargets` 等動態 provisioning 所需權限（VocLab 環境亦禁止建 IAM role）；
  - 靜態 PV 路徑完全唔使 provisioner 呼叫 AWS API，mount 只靠 NFS + mount target SG。
- PV `efs-cb-pv`（100Gi / RWX / Retain）→ PVC `efs-cb-test/efs-cb-pvc`：**Bound**。

## 4. 跨節點讀寫實測

| Pod | 節點 | 結果 |
|---|---|---|
| `efs-cb-writer`（busybox:1.36） | `ip-172-31-0-41`（us-west-2c） | Running；寫入 `/data/writer-from-nodeA.txt` 成功 |
| `efs-cb-reader`（busybox:1.36） | `ip-172-31-38-199`（us-west-2a） | Running；**讀到** nodeA 寫的檔（內容一致）；並寫入 `reader-from-nodeB.txt`，writer pod 再 `ls` 都見到（雙向 RWX 驗證） |

關鍵證據（kubectl 輸出節錄）：

```
$ kubectl get pvc -n efs-cb-test
NAME         STATUS   VOLUME      CAPACITY   ACCESS MODES   STORAGECLASS
efs-cb-pvc   Bound    efs-cb-pv   100Gi      RWX            efs-cb-sc

# writer pod（node ip-172-31-0-41）logs：
-rw-r--r-- 1 root root 47 Dec 16 06:58 writer-from-nodeA.txt
hello-efs-cb-test Wed Dec 16 06:58:10 UTC 2026

# reader pod（node ip-172-31-38-199）logs：
hello-efs-cb-test Wed Dec 16 06:58:10 UTC 2026   ← 跨節點讀到同一檔

# writer pod 再 ls /data：
reader-from-nodeB.txt   ← reader 寫的檔，writer 都見到（RWX 雙向）
```

## 5. 清理

- 已刪除測試 pod：`efs-cb-writer`、`efs-cb-reader`（namespace `efs-cb-test` 內的其他資源保留做證據；PVC/PV 維持 Bound，EFS 依指示保留）。
- 保留：EFS `fs-03c0dd792405db57b`＋3 個 mount target＋SG（**依任務指示不刪**）；EFS CSI driver（kube-system）；SC/PV/PVC。

## 6. 未驗證／限制

- 動態 provisioning（efs-ap provisioningMode）未測：無 IRSA、LabRole 權限【不確定】。
- Kata pod 內掛 EFS（docs/evaluations/efs.md §5.2）未測，屬另一工作包範圍。
- fio/dd 效能數據未量測（本工作包只驗可用性）。
- 節點 `ip-172-31-8-178` NotReady（unreachable taint）係實測前已存在的 cluster 問題，令嗰個節點的 efs-csi-node Pending；不影響上述結論（3 個可用節點已足夠驗證跨 AZ/跨節點）。
- EFS 費用：依用量計費（本次測試寫入量極細，接近 $0；mount target 每個約 $0.08/hr×3，**保留期間會持續計費**）。
