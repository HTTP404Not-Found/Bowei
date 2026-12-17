# WORKPKG-BS — 任務 2.1 Velero 實測：實裝＋backup/restore 驗證

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 執行：2026-12-16｜範圍：apply `hwyuan-gitops/platform/velero/` 到 Lab 叢集、S3 存储、backup/restore 實測、本檔與 `lab/VELERO-TEST.md`。
> 未寫入任何金鑰到 repo 檔案；未刪除或搬移任何檔案；未 teardown。

## 一、結論

| 項目 | 狀態 | 證據 |
|---|---|---|
| 2.1 Velero 實裝 | 🟢 完成 | `velero` ns：deployment `velero` 1/1 Running、DaemonSet `node-agent` 4/4 Running（每節點一個）、BSL/VSL `Available`、Schedule `daily-backup` Enabled |
| 2.1 backup 實測 | 🟢 完成 | `bs-demo-backup`（ns `demo`）phase=**Completed**，67/67 items；`bs-src-backup`（ns `bs-restore-src`）Completed 4/4 |
| 2.1 restore 實測 | 🟢 完成 | `bs-restore-src-clean` phase=**Completed**：刪除 ns 後從 backup 重建 ns＋ConfigMap（`bs-marker` data 驗收正確）；`bs-restore-demo`（demo→bs-restore-demo 映射）50/50 items restored，工作负载全部 Running（2 個 nodePort 衝突見 §四） |
| 2.1a 租戶自助備份 | ⚪ 未做（不在本包範圍） | schedule.yaml 已預留 `hwyuan.uk/backup: "true"` labelSelector；自助流程／配額未做 |
| 2.1b AWS Backup 跨帳號跨 Region | ⚪ 未做 | 單帳號 Lab 無法實測（與 WORKPKG-Q 盤點結論一致） |

## 二、執行步驟與結果

1. **讀 manifests**：`platform/velero/`＝kustomization（namespace＋manifests＋schedule）＋ `values.yaml`（chart vmware-tanzu/velero 12.2.6、appVersion v1.18.2 渲染）＋namespace.yaml（SA `velero`，IRSA 註解為佔位符）＋schedule.yaml（每日 03:00 UTC、FSB、租戶 label selector）＋restore-example.yaml（未納入 resources）。
2. **apply**：`kubectl apply -k platform/velero/` 第一次因 CRD 尚未註冊完成，BSL/VSL/Schedule 三個 CR 失敗；重跑第二次全部成功（CRD 14 個、Deployment、DaemonSet、Service、RBAC、ConfigMap）。
3. **credentials secret**：因 Lab 環境不可建 IAM role（IRSA 不可用），改用 `cloud-credentials` secret（chart values `credentials.useSecret: false` 表示 chart 不渲染 secret，但 Velero server 預設仍會讀取 ns 內同名 secret，故手工建立）：
   - `kubectl -n velero create secret generic cloud-credentials --from-literal=cloud=aws --from-literal=credentials=<AWS shared-credentials 格式>`
   - 來源：`~/.aws/credentials` profile `hwyuan`（voclabs 臨時憑証，含 session token）。**僅存在於 k8s secret，未寫入任何 repo 檔案。**
   - ⚠️ 臨時憑証會逾期（voclabs session）；逾期後 Velero 備份會失敗，需更新 secret（見 §四）。
4. **BSL 问题與處理**：values.yaml 指定 bucket `hwyuan-lab-artifacts-175827184138`，但 Velero 驗證失敗：`Backup store contains invalid top-level directories: [etcd]`——該 bucket 頂層已有其他工作包的 `etcd/`、`ip-172-31-8-178/` 目錄（etcd 快照測試産物），Velero 要求備份桶頂层只能有它自己的 `backups/`、`restores/`。因規則不得刪除／搬移他人檔案，改為：
   - 新建專用 bucket **`hwyuan-velero-175827184138`**（us-west-2，與 Lab 同區；`aws s3api create-bucket` 成功）。
   - `kubectl -n velero patch bsl default` 改 `spec.objectStorage.bucket`（注意：BSL 的 `spec.objectStorage` 欄位會覆写 `spec.config`，只改 config 無效——實測踩坑）。BSL 轉為 `Available`。
5. **backup**：對 ns `demo`（nginx＋whoami＋whoami-loadgen，含 Completed pod）建 Backup CR `bs-demo-backup`（`snapshotVolumes: false`、`defaultVolumesToFsBackup: false`、ttl 24h）→ **Completed**，67/67 items，産物落 S3 `backups/bs-demo-backup/`（tar.gz＋metadata，`aws s3 ls` 驗證）。
6. **restore**：
   - 映射還原：`velero restore create bs-restore-demo --from-backup bs-demo-backup --namespace-mappings demo:bs-restore-demo` → 50/50 items restored、phase=PartiallyFailed（僅 2 個 error：demo 原 ns 的 Service 仍占 nodePort 30080/30081，映射 ns 的 Service 無法重用同 port——**預期行爲**，非 Velero 故障）；所有 Deployment/Pod 在新 ns `bs-restore-demo` 全部 Running（3/3 nginx、2/2 whoami、1/1 loadgen）。
   - 干净重建：建 ns `bs-restore-src`＋ConfigMap → backup `bs-src-backup`（Completed 4/4）→ **刪除整個 ns** → `velero restore create bs-restore-src-clean --from-backup bs-src-backup` → **Completed**；ns 重建、`bs-marker` ConfigMap data `velero restore test 2.1` 驗收正確。
7. **CLI**：安裝 velero CLI v1.18.2（`/usr/local/bin/velero`，與 server 同版）到操作機；CLI 使用與 server 相同的臨時憑証（env 注入，不落盤）。

## 三、與 gitops manifests 的 drift（建議 owner 回填，本包未改檔）

| 檔 | 现況 | 建議 |
|---|---|---|
| `values.yaml` backupStorageLocation.bucket | `hwyuan-lab-artifacts-175827184138` | 改 `hwyuan-velero-175827184138`（专用桶；原桶頂层有 etcd 快照目錄，Velero 拒绝） |
| `namespace.yaml` SA IRSA 註解 | placeholder | Lab 不可建 IAM role；正式環境再填。当前以 `cloud-credentials` secret 替代（不提交敏感值） |
| `credentials.useSecret` | false | 若走 secret 路线可改 true 讓 chart 渲染（值用外部 secret 注入，勿提交） |

## 四、未解決事項／已知限制

1. **臨時憑証逾期**：voclabs session 憑証逾期後 Velero 備份會失敗（BSL 轉 Unavailable）。需重跑 §二.3 的 secret 更新程序；正式環境應改 IRSA 或長期 IAM 憑証【待正式環境】。
2. **nodePort 冲突**：映射還原時若原 ns 仍在，Service nodePort 會撞（30080/30081）。還原到空 ns 或加 `--preserve-node-port-namespaces=false` 可解；本次以「干净重建」測試補足 Completed 驗證。
3. **schedule 未觸發實測**：`daily-backup` 排程 03:00 UTC 執行；本包以手工 Backup CR 驗證同等路徑（同 BSL、同 server）。排程的 `defaultVolumesToFsBackup: true` 路徑（node-agent FSB）未含在手工測試中（本次備份關閉了 volume 備份）。【不確定】FSB 路径在無 CSI snapshot 能力（EBS CSI 未裝）下是否需 volumesnapshotlocation 調整——節點為 gp3 EBS，FSB 不依賴 CSI snapshot，理論可行但未實測。
4. **2.1a／2.1b**：不在本包範圍（2.1a 需自助流程＋配額設計；2.1b 需跨帳號，單帳號 Lab 做不了）。

## 五、重建指令摘要（可重現）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl apply -k hwyuan-gitops/platform/velero/          # 若 CRD 剛建，需跑兩次
# secret（不落盤；憑証來自 ~/.aws/credentials profile hwyuan）
kubectl -n velero create secret generic cloud-credentials \
  --from-literal=cloud=aws --from-literal=credentials="$(aws configure ... 格式)"
kubectl -n velero patch bsl default --type=merge \
  -p '{"spec":{"objectStorage":{"bucket":"hwyuan-velero-175827184138"}}}'
# backup / restore
kubectl apply -f backup-cr.yaml   # 或 velero CLI
velero restore create NAME --from-backup bs-demo-backup --namespace-mappings demo:bs-restore-demo
```

详细操作记录与验收输出见 `lab/VELERO-TEST.md`。

---

## 附註（WORKPKG-FZ，2026-12-16）：CRD 計數更正（BL-041）

- 本文 §二.2「CRD 14 個」為計數誤差，正確為 **13 個** `*.velero.io` CRD；原文保留不刪，僅以此附註更正。
- 依據：`hwyuan-gitops/platform/velero/manifests.yaml` 實有 13 個 `kind: CustomResourceDefinition`；上游 chart vmware-tanzu/velero 12.2.6 的 `crds/` 目錄亦為 13 檔；叢集 `kubectl get crd` 實測 `*.velero.io` 為 13 個。
- 口徑：13 個已包含 `volumesnapshotlocations.velero.io`（VSL 的 CRD，為第 13 個）；`VolumeSnapshotLocation/default` 是 CR（實例）不是 CRD，若誤計入會得到 14，但非 CRD 數。
- 完整清單、指令與證據見 `docs/WORKPKG-FZ.md`。
