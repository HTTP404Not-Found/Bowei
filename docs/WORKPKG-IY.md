# WORKPKG-IY：任務 1.3 EBS CSI 実測＋1.8 ESO 実測（SecretStore／ExternalSecret）

> 執行日期：2026-12-16｜執行者：Hermes sub-agent（工作包 IY）
> 環境：hwyuan lab cluster（rke2 v1.37.3，5 節點，us-west-2）、KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`
> 测试 manifests：`lab/k8s/iy/`（ebs-pvc.yaml、ebs-pod.yaml、eso-test.yaml，全部新建）
> 关联：matrix 1.3／1.8 列、`lab/ARGO-ESO-TEST.md`（WORKPKG-BM，ESO 安裝記錄）、`docs/WORKPKG-CB.md`（EFS 実測先例）、`docs/WORKPKG-AU.md`（EBS CSI 部署）

## 結論

**兩項皆成功，全鏈路真集群實測通過。**

1. **1.3 EBS CSI**：gp3 StorageClass（WaitForFirstConsumer＋Delete reclaim）動態 provisioning 完整生命週跑通：建 ns→PVC→自動建 EBS 卷→Bound→Pod 掛載→寫入→讀回→追加寫→刪 Pod→刪 PVC→**AWS 端 EBS 卷確認被回收刪除**。動態 provisioning 成功同時證明節點 IAM role（LabRole）具備 EBS 卷建立／刪除權限。
2. **1.8 ESO**：SecretStore（AWS Secrets Manager，**無 auth 區塊**）＋ExternalSecret 建於測試 ns，`SecretSynced`／Ready，target Secret 成功同步 Secrets Manager 內容（2 個 key 值正確）。**關鍵發現：本 rke2 集群無 IRSA（無 OIDC provider），ESO 走 AWS SDK 預設憑證鏈→節點 IMDS（LabRole）即可讀 Secrets Manager**——這补齐了 `lab/ARGO-ESO-TEST.md` §1.5 标记「節點 IAM role 權限未實測」的不確定項，結論為**具備讀取權限**。

## 證據

### 1.3 EBS CSI 実測（ns `ebs-iy-test`）

| 步驟 | 指令結果 |
|---|---|
| PVC 動態建立 | `ebs-iy-pvc`（1Gi/RWO/gp3）→ **Bound** 至 `pvc-01594ee4-281d-48df-a624-f36a910716ac`，8 秒內完成（WaitForFirstConsumer 因 Pod 同時創建而觸發） |
| Pod 掛載 | `ebs-iy-writer`（busybox:1.36）1/1 Running，掛載 `/data` |
| AWS 端卷確認 | `aws ec2 describe-volumes`（tag `kubernetes.io/created-for/pvc/name=ebs-iy-pvc`）→ `vol-07c6adafb794881a7`、**in-use**、1Gi、us-west-2c |
| 寫入＋讀回 | `cat /data/marker.txt` 讀回寫入內容；追加寫 `append-Wed Dec 16 09:06:51 UTC 2026` 成功，`ls -la /data` 見 marker.txt（60 bytes）＋lost+found |
| 刪除回收 | 刪 Pod→刪 PVC（Delete reclaim）；20 秒後 `describe-volumes` 同 tag 查詢回傳**空**→EBS 卷已隨 PVC 刪除一併回收 |

測試後 `kubectl -n ebs-iy-test get pvc` → No resources found（PVC／Pod 已清；ns 保留供 1.8 使用）。

### 1.8 ESO 実測（ns `ebs-iy-test`）

前置：Secrets Manager（us-west-2）建測試 secret `hwyuan/eso-iy-test`（ARN `…:secret:hwyuan/eso-iy-test-TqeGEE`，內容為啞值 `{"app":"eso-iy-demo","env":"test"}`，**非真實金鑰**）。

| 步驟 | 指令結果 |
|---|---|
| SecretStore | `aws-secretsmanager-iy`（provider.aws：SecretsManager／us-west-2，**無 auth 區塊**）→ **Valid**、Capabilities=ReadWrite、READY=True |
| ExternalSecret | `eso-iy-test`（refreshInterval=1h、target `eso-iy-synced`、creationPolicy=Owner、2 個 data 映射 app／env）→ **SecretSynced**、READY=True，Event：`secret created` |
| 同步內容驗證 | `kubectl get secret eso-iy-synced -o jsonpath='{.data}'` 解碼→`{'app': 'eso-iy-demo', 'env': 'test'}`，與 SM 端一致；annotation 見 `reconcile.external-secrets.io/data-hash` |

憑證鏈說明：ESO manifest 无 IRSA annotation（本集群非 EKS、`aws iam list-open-id-connect-providers` 為空），SecretStore 未給 auth 區塊時 ESO 落入 AWS SDK 預設鏈→EC2 IMDS→節點 `LabRole`（LabInstanceProfile）。實測結果证明 LabRole 對 Secrets Manager 具讀取權限（VocLabPolicy 範圍內）。

### 產出檔案（全部新建，無刪除／搬移）

- `docs/WORKPKG-IY.md`（本檔）
- `lab/k8s/iy/ebs-pvc.yaml`、`lab/k8s/iy/ebs-pod.yaml`、`lab/k8s/iy/eso-test.yaml`
- K8s 叢集殘留（依慣例保留作證據）：ns `ebs-iy-test`＋SecretStore＋ExternalSecret＋synced Secret `eso-iy-synced`；SM 測試 secret `hwyuan/eso-iy-test`（哑值，可隨時刪）

## 未解決事項

1. **EBS 跨節點重掛未測**：RWO 卷採單 Pod 寫讀即刪；「刪 Pod 後於另一節點重掛並讀回同一資料」未測（需保留 PVC 第二轮，本包依驗收要求已完整刪除）。
2. **ESO 進階情境未測**：secret 輪替後的自動 refresh、`ECRAuthorizationToken`、ClusterSecretStore、pushSecret／generator 系列均未測（本包範圍僅 SecretStore＋ExternalSecret 基本鏈路）。
3. **IRSA 不可行為環境限制**：VocLab 禁 `iam:CreateRole`／無 OIDC provider，ESO 與 EBS CSI 均依賴節點 LabRole；若未来需要最小權限隔离，需另尋機制（本包記錄偏差，不阻塞）。
4. **效能未量測**：未跑 fio／dd（與 CB 包同范围限制，僅可用性驗證）。
5. **費用提示**：SM 測試 secret 保留計費极微（$0.40/月/secret 級）；EBS 卷已隨 PVC 刪除，無持續計費。
6. **matrix 1.3／1.8 升等判定**：1.3 先前已由【WORKPKG-AW】實測 Bound＋WFC 觸發，本包补齐「寫讀＋刪除回收」全生命週；1.8 先前「ECS 實際 Sync 未測」已由本包补齐。是否升「完成」由矩陣回收輪裁決，本包不改 STATUS-MATRIX.md。