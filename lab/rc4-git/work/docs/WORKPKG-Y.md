# WORKPKG-Y：Velero 與 system-upgrade-controller manifests 落地

- 日期：2026-12-16
- 對應：`plan/docs/tasks.md` Phase 2 任務 2.1／2.1a／2.1b／2.2
- 範圍：`platform/velero/`、`platform/system-upgrade-controller/`、本檔
- 環境限制：AWS Learner Lab 憑証已撤、叢集 API  unreachable——本工作包所有驗證均以 `kubectl kustomize`（純靜態渲染，不需叢集）與 `helm template` 完成；**未對叢集或 AWS 做任何操作**。

## 任務狀態總表

| 任務 | 先前狀態 | 現在狀態 | 依據 |
|---|---|---|---|
| 2.1 Velero | 未完成（只有 kustomization／namespace／values，無 manifests） | **部分** | `manifests.yaml` 由官方 chart vmware-tanzu/velero 12.2.6（appVersion v1.18.2）渲染，含 13 個 CRD；`kubectl kustomize platform/velero` build 成功（exit=0，25 個資源）。IRSA 參數就緒（`credentials.useSecret: *** Secret 渲染；build 輸出掃描 AKIA／aws_access_key／aws_secret 皆 0 筆、無 Secret 資源）。但 DoD「還原單一租戶 namespace 成功」需實際叢集演練，本工作包無法驗證。 |
| 2.1a 租戶自助備份 | 未完成 | **未變更（機制就緒，未驗證）** | `schedule.yaml` 既有租戶機制（`labelSelector.matchLabels: hwyuan.uk/backup: "true"`）；manifests 現已可 build。快照／還原／下載／費用計入帳單等 DoD 項目皆需叢集與 AWS 憑証，未驗證。 |
| 2.1b 跨帳號／跨 Region 備份複製 | 未完成 | **未變更** | 需備份帳號、第二 Region、跨帳號信任設定；repo 內無對應資源，本工作包亦未做（無憑証、範圍外）。 |
| 2.2 system-upgrade-controller | 未完成（只有 kustomization／namespace／plan／values，無 manifests） | **部分** | `manifests.yaml` 由上游官方 GitHub release manifest v0.14.2 交付（含 Plan CRD＋最小授权 RBAC）；`kubectl kustomize platform/system-upgrade-controller` build 成功（exit=0，14 個資源）。版本鎖一致性已驗證（RKE2 v1.37.3+rke2r1 ×5 處、SUC v0.14.2 ×2 處）。但 DoD「CI 檢查只能逐 minor 往上升、不得降版」repo 內無對應 CI 實作、`AMI 同步更新` 需 AWS 憑証——此兩項未完成。 |

## ① Velero（platform/velero/）

### 檔案變更
| 檔案 | 狀態 | 說明 |
|---|---|---|
| `manifests.yaml` | **新增**（169,045 bytes，22 個文件） | `helm template` 渲染，含 13 個 Velero CRD（`--include-crds`）＋9 個控制器資源；檔頭記載 chart 版本與渲染指令 |
| `values.yaml` | 改寫 | 由「骨架」改為渲染所用之實際 values（chart 12.2.6 鍵名），含逐項決策註解 |
| `kustomization.yaml` | 更新 | `resources:` 加入 `manifests.yaml` |
| `namespace.yaml` | 未動 | ns `velero`＋SA `velero`（IRSA `eks.amazonaws.com/role-arn` 保持註解佔位符） |
| `schedule.yaml` | 未動 | 每日備份排程（含 2.1a 租戶標籤 selector） |
| `restore-example.yaml` | 未動 | 還原範例，未纳入 `resources:`（演練時再取消註解） |

### 渲染指令
```bash
export PATH=$HOME/.local/bin:$PATH
helm template velero vmware-tanzu/velero --version 12.2.6 \
  -n velero -f platform/velero/values.yaml --include-crds \
  > platform/velero/manifests.yaml
```
（chart repo：`https://vmware-tanzu.github.io/helm-charts`；helm v4.3.3+gcd79a89）

### 關鍵決策與依據
1. **Chart 12.2.6（appVersion v1.18.2）**：`helm search repo vmware-tanzu/velero` 最新 stable（2026-12-16）。velero 上游另有 v1.19.0 release，但官方 chart 落後，採 chart 版本以維持上游支援矩陣一致。
2. **`velero/velero-plugin-for-aws:v1.14.5`**：官方 plugin README「Compatibility」表：v1.14.x ↔ Velero v1.18.x；最新 release v1.14.5（2026-11-30）。chart values 範例的 `v1.13.1` 依同一表對應 Velero v1.17.x，**不採用**。
3. **不加 velero-plugin-for-csi**：官方 README 明示「Since Velero v1.14, this plugin is integrated into Velero and should not be added manually」（原 values 骨架的【推定】已過時）。
4. **IRSA**：`credentials.useSecret: false` → chart `templates/secret.yaml` 的 gate（`and .Values.credentials.useSecret (not .Values.credentials.existingSecret)`）不成立 → 不渲染任何雲端授權 Secret；BSL／VSL 亦不设 `credential.name/key`。build 輸出扫描：0 筆 Secret、0 筆 AKIA／aws_access_key／aws_secret 樣式。
5. **`schedules: {}`**：排程由手工資源 `schedule.yaml` 交付（含 2.1a 租戶 selector），避免 chart 重複渲染。
6. **`deployNodeAgent: true`**：`schedule.yaml` 使用 `defaultVolumesToFsBackup: true`（FSB）→ 必須有 node-agent DaemonSet（chart 預設 false）。
7. **`upgradeCRDs: false`**：CRD 已隨 manifests.yaml 交付；GitOps 不需要 pre-upgrade hook Job（chart 預設 true 會渲染 hook 資源）。`cleanUpCRDs` 維持 chart 預設 false（pre-delete 破壞性 hook 不啟用）。
8. **`serviceAccount.server.create: false`＋`name: velero`**：使用 `namespace.yaml` 建立之 SA `velero`（含 IRSA 佔位符註解），避免 chart 另建 `velero-server` 造成雙軌 SA／IRSA 註解落錯物件。build 輸出確認 Deployment 與 DaemonSet 皆 `serviceAccountName: velero`。
9. **replicas**：chart `templates/deployment.yaml` 第 23 行硬編碼 `replicas: 1`，無對應 values key——原 values 骨架的 `deployment.replicas` 僅文件性質，新 values 已移除此無效鍵。
10. **bucket／region**：`hwyuan-lab-artifacts-175827184138`／`us-west-2`（2026-12-16 `aws s3 ls` 與 `docs/INSTALL.md` 驗證之實際值；原【推定】`hwyuan-lab-artifacts`／ap-northeast-1 已被推翻，保留於 values 註解）。

### 資源統計（`kubectl kustomize platform/velero` 輸出，共 25 個）
| Kind | 數量 |
|---|---|
| CustomResourceDefinition | 13 |
| Namespace／ServiceAccount／Service／ConfigMap／Role／RoleBinding／ClusterRoleBinding／Deployment／DaemonSet／BackupStorageLocation／VolumeSnapshotLocation／Schedule | 各 1 |

映像：Deployment 與 DaemonSet 皆 `docker.io/velero/velero:v1.18.2`；initContainer `velero/velero-plugin-for-aws:v1.14.5`。BSL／VSL 名皆 `default`。

## ② system-upgrade-controller（platform/system-upgrade-controller/）

### 檔案變更
| 檔案 | 狀態 | 說明 |
|---|---|---|
| `manifests.yaml` | **新增**（31,027 bytes，10 個文件） | 上游官方 GitHub release manifest v0.14.2（`system-upgrade-controller.yaml`＋`crd.yaml`）；移除上游 Namespace 文件（改由本目錄 `namespace.yaml` 管理）；檔頭記載來源 URL 與 sha256 |
| `kustomization.yaml` | 更新 | `resources:` 加入 `manifests.yaml` |
| `namespace.yaml` | 更新 | 加入 `pod-security.kubernetes.io/enforce: privileged`（對齊上游官方 Namespace 的標籤） |
| `plan-server.yaml` | 更新 | `serviceAccountName:` `system-upgrade-controller` → `system-upgrade`（對齊官方 manifest 實際建立之 SA）；`secrets: rke2-server-plan` 註解掉（repo 未提供該 Secret，見未解決事項 5） |
| `plan-agent.yaml` | 更新 | 同上 SA 對齊 |
| `values.yaml` | 改寫 | 註明僅供文件參考（未用於渲染）；SA 名修正為 `system-upgrade`；image tag v0.14.2 與 manifests 對齊 |
| `versions-configmap.yaml` | 未動 | `RKE2_VERSION: "v1.37.3+rke2r1"` |

### 來源與來源指紋
```
https://github.com/rancher/system-upgrade-controller/releases/download/v0.14.2/system-upgrade-controller.yaml
https://github.com/rancher/system-upgrade-controller/releases/download/v0.14.2/crd.yaml
sha256(system-upgrade-controller.yaml) = 79ee8321953f7193b9f39204d9e464807fb27cfaf19d943ea44f096afbab0ad2
sha256(crd.yaml)                       = 2cf264bec30fcc2b03c946cd209a2da27f72956483189c69ae0cd96fe8b46b9a
```

### 為何不用 rancher/system-upgrade-controller Helm chart（任務步驟 3 允許「官方 chart 或 GitHub release manifest」，採後者）
- chart（105.0.1=v0.14.2、111.0.2=v0.21.1）模板**全部硬編碼 `cattle-system` 命名空間**，與本 repo 的 `system-upgrade` 命名空間及既有 plan 衝突；
- chart 的 ClusterRoleBinding 綁定 **cluster-admin**（過度授權）；官方 release manifest 的 RBAC 按最小授权 scoped，另含 drainer 专用 ClusterRole；
- chart **不含 Plan CRD**（`plans.upgrade.cattle.io`），仍需另找來源；
- 官方 release manifest 的控制器映像即 `rancher/system-upgrade-controller:v0.14.2`，與 plan-server 的 `CATTLE_SYSTEM_UPGRADE_CONTROLLER_VERSION: v0.14.2` 版本鎖一致。

### 版本一致性驗證（任務步驟 3）
| 項目 | 位置 | 值 | 結果 |
|---|---|---|---|
| RKE2 版本 | `versions-configmap.yaml` `RKE2_VERSION`；`plan-server.yaml` `version`＋env `INSTALL_RKE2_VERSION`；`plan-agent.yaml` `version`＋env `INSTALL_RKE2_VERSION` | v1.37.3+rke2r1 ×5 處 | 一致 ✓ |
| SUC 版本 | `plan-server.yaml` env `CATTLE_SYSTEM_UPGRADE_CONTROLLER_VERSION`；`manifests.yaml` Deployment image | v0.14.2 ×2 處 | 一致 ✓ |

### 資源統計（`kubectl kustomize platform/system-upgrade-controller` 輸出，共 14 個）
| Kind | 數量 | 備註 |
|---|---|---|
| CustomResourceDefinition | 1 | `plans.upgrade.cattle.io`（Plan CRD） |
| Plan | 2 | `rke2-server`（concurrency 1＝DoD「一次一台」）、`rke2-agent` |
| ConfigMap | 2 | `default-controller-env`（上游）、`rke2-version-lock`（版本鎖） |
| ClusterRole／ClusterRoleBinding | 各 2 | `system-upgrade-controller`＋`system-upgrade-controller-drainer` |
| Role／RoleBinding | 各 1 | `system-upgrade-controller`（ns 內 jobs／secrets） |
| ServiceAccount | 1 | `system-upgrade`（plans 的 `serviceAccountName` 已對齊） |
| Namespace | 1 | `system-upgrade`（PSA enforce=privileged） |
| Deployment | 1 | `rancher/system-upgrade-controller:v0.14.2` |

## ③ 驗證輸出（2026-12-16）
```
$ export PATH=$HOME/.local/bin:$PATH
$ helm template velero vmware-tanzu/velero --version 12.2.6 -n velero \
    -f platform/velero/values.yaml --include-crds   # exit=0，3893 行
$ kubectl kustomize platform/velero                 # exit=0（25 個資源，見①統計）
$ kubectl kustomize platform/system-upgrade-controller  # exit=0（14 個資源，見②統計）
$ grep -icE 'AKIA|aws_access_key|aws_secret' <两份 build 輸出>   # 0 / 0（無金鑰）
```
两目录 `kustomization.yaml` 均通過 CI（`.github/workflows/validate.yml` 的 yq＋kubectl kustomize 检查路径）。

## 未解決事項
1. **2.1 DoD「還原單一租戶 namespace 成功」**：需實際叢集演練；Lab 憑証已撤、API timeout，本工作包無法驗證（`restore-example.yaml` 已備妥，未纳入 resources）。
2. **2.1a／2.1b**：租戶備份演練、跨帳號／跨 Region 複製皆需叢集＋AWS 憑証，無進展；2.1b 在 repo 內尚無任何對應資源。
3. **2.2 DoD「CI 檢查只能逐 minor 往上升、不得降版」**：`.github/workflows/validate.yml` 現有 yq／kustomize／kyverno／kyverno-legacy 四個 job（kyverno 雙版本口徑見 WORKPKG-LO，2026-12-16），repo 內仍查無「逐 minor 上升、不得降版」之 CI 檢查實作——不確定其規劃位置；本工作包未實作（超出可寫範圍）。
4. **2.2 DoD「AMI 同步更新」**：未做（需 AWS 憑証）。
5. **plan-server 的 `secrets: rke2-server-plan` 已註解**：repo 未提供該 Secret；Lab 無私有 registry 憑証故註解之。若未来需要，啟用前須先建立 Secret；缺失時 SUC Job 的實際行為**不確定、未驗證**。
6. **`SYSTEM_UPGRADE_JOB_KUBECTL_IMAGE: rancher/kubectl:v1.30.3`**（上游 ConfigMap `default-controller-env` 預設值，原樣保留）：與 RKE2 v1.37.3+rke2r1 的 Kubernetes 版本差距是否構成 skew 問題——**不確定**，未驗證。
7. **Velero IRSA role ARN**：`namespace.yaml` 的 `eks.amazonaws.com/role-arn` 保持註解佔位符；待 Lab 憑証恢復後填入實際 ARN 再啟用（本工作包依規則不提交敏感值、不做對外動作）。
8. **velero chart 的 `repositoryMaintenanceJob`**：chart 12.2.6 預設渲染 ConfigMap `velero-repo-maintenance`（build 輸出中 1 個 ConfigMap 即此）；该功能在 v1.18.2 的實際行為未驗證。
