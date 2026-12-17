# WORKPKG-FZ：BL-041 velero CRD 計數口徑核對與文件修正

> 日期：2026-12-16（Asia/Taipei）／執行者：WORKPKG-FZ sub-agent
> 範圍：只寫 `docs/WORKPKG-FZ.md`（新檔）＋ `docs/WORKPKG-BS.md` 文末附註（原文不刪、不改）。未刪除或搬移任何檔案；未寫入任何金鑰。
> 對應：`docs/BACKLOG.md` BL-041｜上游：WORKPKG-BS（Velero 實測）、WORKPKG-EF（恢復後總檢查）、WORKPKG-Y（manifests 交付）、WORKPKG-FJ（矩陣註記）。

## 結論

1. **正確數字為 13 個 `*.velero.io` CRD，不是 14。** 四路來源一致：manifest 靜態檔、上游 chart 封裝、叢集實測、kustomize 渲染皆為 13。
2. **「是否含 VSL」的核對結果：13 個 CRD 本來就已包含 VSL 的 CRD（`volumesnapshotlocations.velero.io`，為 13 個中的第 13 個）**；若排除它只剩 12 個。因此「14＝13＋VSL」的說法不成立——VSL 的 CRD 已在 13 之內。
3. 唯一可能湊出 14 的算法是把 VSL 的**自訂資源實例**（`volumesnapshotlocation.velero.io/default`，叢集有 1 筆）也加進來；但那是 CR（Custom Resource）不是 CRD（CustomResourceDefinition），不應混入 CRD 計數。故 14 屬**計數誤差**，非口徑差異。
4. 已完成文件更正：於 `docs/WORKPKG-BS.md` 文末新增「WORKPKG-FZ 附註（BL-041）」，指明 §二.2 的「CRD 14 個」應為 13 個並載明依據；依規則保留原文不刪。
5. WORKPKG-FJ 先前已在 `STATUS-MATRIX.md` 2.1 列加註 13，但 `docs/WORKPKG-BS.md` 本文第 19 行仍寫 14；本包補上 BS 文末附註，完成「修正文件」這一半。

## 證據

### 1) `hwyuan-gitops/platform/velero/manifests.yaml`（2026-12-16 15:12，169,038 bytes）

```
$ grep -c "kind: CustomResourceDefinition" hwyuan-gitops/platform/velero/manifests.yaml
13
```

Python `yaml.safe_load_all` 解析：CRD 文件 13 個；版本分布 `v1` 11 個、`v2alpha1` 2 個（datadownloads、datauploads）。

| # | CRD 名稱 | Kind | 版本 |
|---|---|---|---|
| 1 | backuprepositories.velero.io | BackupRepository | v1 |
| 2 | backups.velero.io | Backup | v1 |
| 3 | backupstoragelocations.velero.io | BackupStorageLocation | v1 |
| 4 | datadownloads.velero.io | DataDownload | v2alpha1 |
| 5 | datauploads.velero.io | DataUpload | v2alpha1 |
| 6 | deletebackuprequests.velero.io | DeleteBackupRequest | v1 |
| 7 | downloadrequests.velero.io | DownloadRequest | v1 |
| 8 | podvolumebackups.velero.io | PodVolumeBackup | v1 |
| 9 | podvolumerestores.velero.io | PodVolumeRestore | v1 |
| 10 | restores.velero.io | Restore | v1 |
| 11 | schedules.velero.io | Schedule | v1 |
| 12 | serverstatusrequests.velero.io | ServerStatusRequest | v1 |
| 13 | volumesnapshotlocations.velero.io | VolumeSnapshotLocation | v1 |

### 2) 上游 chart 封裝（排除「渲染漏檔」的可能）

```
$ helm pull velero --repo https://vmware-tanzu.github.io/helm-charts --version 12.2.6 --untar
$ ls velero/crds/*.yaml | wc -l
13
```

`velero/crds/` 內 13 個檔：backuprepositories、backups、backupstoragelocations、datadownloads、datauploads、deletebackuprequests、downloadrequests、podvolumebackups、podvolumerestores、restores、schedules、serverstatusrequests、volumesnapshotlocations。上游 chart 12.2.6 本身即 13 個 CRD，與 manifest 一致。

### 3) 叢集實測（唯讀；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）

```
$ kubectl get crd -o name | grep -c '\.velero\.io$'
13
$ kubectl api-resources --api-group=velero.io --namespaced=true | tail -n +2 | wc -l
13
$ kubectl -n velero get volumesnapshotlocations.velero.io -o name
volumesnapshotlocation.velero.io/default
$ kubectl -n velero get backupstoragelocations.velero.io -o name
backupstoragelocation.velero.io/default
```

`kubectl get crd -o name | grep velero` 的 13 筆名稱與上表完全相同（含 `volumesnapshotlocations.velero.io`）。`*.velero.io` 之外無其他名稱含 velero 的 CRD。

### 4) kustomize 渲染

```
$ kubectl kustomize hwyuan-gitops/platform/velero
```

解析輸出：**CustomResourceDefinition 13 個**（其餘為 Deployment／DaemonSet／Service／ConfigMap／RBAC／Namespace／SA／BSL／VSL CR／Schedule／CronJob）。目前總資源數 29 係後續 BL-040 加入 `cred-refresh-cronjob.yaml` 所致（WORKPKG-Y 當時記 25，差值在非 CRD 資源；CRD 數不變）。

### 5) 14 的可能來源與判定

- 現存紀錄中，`docs/WORKPKG-BS.md` 第 19 行與 `lab/VELERO-TEST.md` 第 19 行均只留下摘要式敘述「CRD 14 個」，無原始 `kubectl apply`／`kubectl get crd` 逐行輸出，無法回溯是哪個指令多算。
- 可重現的計數皆為 13；唯一能湊出 14 的合理方式是把 VSL 的 CR 實例（1 筆）誤計入 CRD。判定為計數誤差。

### 6) 文件異動與限制遵守

- `docs/WORKPKG-FZ.md`：本檔（新檔）。
- `docs/WORKPKG-BS.md`：僅在文末新增「WORKPKG-FZ 附註（BL-041）」一節（新增 9 行）；原文 63 行全數保留，未刪未改——修改後前 63 行 sha256 仍為 `7cdea77b…4c8695e0`，與修改前一致。
- 本包僅執行唯讀查詢與上述兩檔寫入；未執行 `rm`／`mv`；未寫入任何金鑰；無同一流程連續失敗 3 次情事。

## 未解決事項

1. **`lab/VELERO-TEST.md` 第 19 行仍寫「14 個 CRD created」**：該檔不在本包可寫範圍（僅允許 FZ 新檔＋BS 文末附註），未修改；建議下一文件治理包以同一結論更正或文末加註。
2. **`docs/BACKLOG.md` BL-041 未標結案**：BACKLOG 不在本包可寫範圍，建議主 agent 或下一文件包標記並引用本檔。
3. **`docs/WORKPKG-EF.md` §三.5 仍記「差异未深查」**：該檔為 EF 當時執行紀錄，本包未改；本次已查清（13，含 VSL CRD），可於下一輪加註交叉引用。
4. **「14」的原始產生指令無法還原**：僅有摘要紀錄、無原始輸出，故只能判定為誤差，無法指出是哪一行指令出錯。
5. **時點性**：叢集數字量測於 2026-12-16 15:56 CST；若日後其他工作包升級 chart 或新增 CRD，須以當時 `kubectl get crd` 重測為準。
