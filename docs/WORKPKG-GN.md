# WORKPKG-GN：收拾 FH 未解事項——phase0-baseline NV 敘述更正＋kata RuntimeClass handler 衝突收尾

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜執行者：WORKPKG-GN sub-agent
> 上游：`docs/WORKPKG-FH.md`（未解事項 1、2）、`docs/KATA-KVM-DECISION.md` §五-4/5、`docs/WORKPKG-CX.md` §2.4、`lab/KATA-KVM-OPTIONS.md` §3.4、`docs/WORKPKG-BE.md`（結論 3：kata.yaml 已刪除）、`docs/WORKPKG-AV.md`。
> 範圍：`docs/phase0-baseline.md`（修改）、`hwyuan-gitops/docs/kata-runtimeclass.md`（修改）、`hwyuan-gitops/platform/kata-deploy/README.md`（修改）、本檔（新增）。**未刪除、未搬移任何檔案**。

## 一、結論

FH 移交的兩項未解事项全部結案：

1. **phase0-baseline.md §0.2 NV 敘述已更正為實測版本**。原敘述「t3、m5、m6i、m7i、m8i 世代均支援巢狀虛擬化」有誤；依 `describe-instance-types` 目錄實測（WORKPKG-CX §2.2，2026-12-16 憑證撤銷前取得）：**t3、m5、c5、m6i 不支援 NV**（`SupportedFeatures` 為空），僅 **m7i、m8i**（及 c7i／c8i／r7i／r8i／i7i／x8i 機群）支援；Lab ≤large 尺寸內共 18 型 NV 支援，僅 m7i.large／m8i.large 有 DryRun ALLOWED 記錄。**DryRun 通過 ≠ 支援 NV**（t3.large 實機無 `/dev/kvm`）。同時更正 §0.2 待補事項中「m6i.large 開機驗證 vmx」的錯誤前提（m6i 不支援 NV，改為 m7i／m8i＋`NestedVirtualization=enabled`），並在總結表補記更正。
2. **kata RuntimeClass handler 衝突已消除（repo 端＋集群端＋文檔端三面查證）**。集群實測 RC `kata` 的 handler 為 `kata-qemu-runtime-rs`（kata-deploy 4.4.0 chart 渲染、含 overhead 320Mi/250m），與containerd containerd 實際註冊一致；`platform/runtimeclasses/kata.yaml`（3.x 假設 handler `kata`）已由 WORKPKG-BE 刪除，RC `kata` 單一來源為 `platform/kata-deploy/`；集群無任何 Argo Application，無同步互打。本包補修的是**文檔端殘留**：`hwyuan-gitops/docs/kata-runtimeclass.md` 原仍描述已刪除的 kata.yaml 並指示 `kubectl apply -f platform/runtimeclasses/kata.yaml`（會失敗且與集群現況矛盾），`platform/kata-deploy/README.md` 原仍標「需回填修正、留給 2.17／E 包」——兩檔均已改寫為現況。

## 二、逐項變更

| 檔案 | 變更 |
|---|---|
| `docs/phase0-baseline.md` | §0.2 NV 條目改寫為實測更正版（引 CX／KATA-KVM-OPTIONS 證據、DryRun≠NV、18 型矩陣、僅 m7i／m8i DryRun ALLOWED）；待補事項「m6i.large 開機驗證」改為「m7i.large 或 m8i.large＋NV 參數」；總結表 0.2 列補記更正 |
| `hwyuan-gitops/docs/kata-runtimeclass.md` | 全檔改寫為現況：標注 kata.yaml 已刪除（WORKPKG-BE）、handler 正名 `kata-qemu-runtime-rs`、overhead 已落地（320Mi/250m 為校準起點）、部署方式改為隨 kata-deploy、驗證記錄換成集群實測輸出；頂部加「重要更正」註記保留原描述脈絡 |
| `hwyuan-gitops/platform/kata-deploy/README.md` | 「RuntimeClass 命名注意」節：舊 kata.yaml 條目改為「已處理（WORKPKG-BE）」＋刪除線；移除「留給 2.17／E 包」的過時建議（該建議已執行） |
| `docs/WORKPKG-GN.md` | 新增（本檔） |

## 三、驗證證據

| 項 | 指令／方式 | 結果 |
|---|---|---|
| 集群 RC handler | `kubectl get runtimeclass kata -o jsonpath='{.handler}'` | `kata-qemu-runtime-rs`（非 3.x 的 `kata`）✅ |
| 集群 RC 全表 | `kubectl get runtimeclass` | `kata`、`kata-qemu-runtime-rs` 均 handler `kata-qemu-runtime-rs`；另有 crun／nvidia／nvidia-experimental，無同名互打 ✅ |
| RC `kata` 內容 | `kubectl get runtimeclass kata -o yaml` | overhead `podFixed 320Mi/250m`、nodeSelector 含 `katacontainers.io/kata-runtime`＋`kata-deploy.katacontainers.io/default`＋`node-restriction.kubernetes.io/pool: shared`，與 `platform/kata-deploy/manifests/kata-deploy.yaml` L253–283 渲染一致 ✅ |
| 無 GitOps 互打 | `kubectl get applications.argoproj.io -A` | 空（無任何 Application）✅ |
| runtimeclasses 目錄 | `ls platform/runtimeclasses/`＋`kubectl kustomize platform/runtimeclasses/` | 僅 `windows-2022.yaml`＋kustomization＋README；build OK、只渲染 Windows RC ✅ |
| kata-deploy 渲染 | `kubectl kustomize platform/kata-deploy/` | build OK ✅ |
| repo 端無殘留衝突源 | `grep -rn "handler: kata$" platform/`；`grep -rn "apply -f platform/runtimeclasses/kata.yaml"` | 零命中（舊手寫 kata RC 與過時 apply 指示已全數清除）✅ |
| containerd標記 | `kubectl get nodes -L katacontainers.io/kata-runtime -L node-restriction.kubernetes.io/pool` | 5 節點（4 舊＋1 新，us-west-2）全 `kata-runtime=true`；`pool=shared` 已標 2 節點 ✅ |
| NV 更正依據 | `docs/WORKPKG-CX.md` §2.2、`lab/KATA-KVM-OPTIONS.md` §3.1（`describe-instance-types` 實測，憑證撤銷前快照） | t3／m5／c5／m6i SupportedFeatures 空；m7i／m8i 含 `nested-virtualization` ✅（既有實測記錄，本包未重跑 AWS API——Lab 憑證仍撤銷中） |

## 四、未解决事项（移交）

1. **NV 更正為「文檔層」结案**：m7i／m8i＋`NestedVirtualization=enabled` 的**開機實測**（`vmx`／`/dev/kvm`）仍未執行——Lab 憑證撤銷中（KATA-KVM-DECISION §五-1），解鎖後依 CX §四序列執行。
2. **集群多了一台新containerd**（`ip-172-31-6-23`，14m 前加入、已標 `pool=shared`、`kata-runtime=true`）——非本包所為，其機型與 NV 狀態【不確定】；若為 NV 試點節點，1.13 系列實測可能已解鎖，建議主 agent 向集群操作方確認。
3. **`docs/phase1-coverage.md` L27** 仍稱 1.12 交付物為 `platform/runtimeclasses/kata.yaml`（已刪除的舊檔）——屬歷史覆蓋記錄，未在本包範圍；建議後續文档包同步。
4. **hwyuan-gitops 非 git repository**（BE 未解 7 同款）：本包變更無法 commit 留存，僅能靠文件互引追溯。
5. Windows RC `windows-2022.yaml` 的 handler `windows` 仍【未實測】（原標記保留，非本包範圍）。

—— 工作包 GN 完（2026-12-16）。產出：修改 `docs/phase0-baseline.md`、`hwyuan-gitops/docs/kata-runtimeclass.md`、`hwyuan-gitops/platform/kata-deploy/README.md`；新增本檔。未刪除、未搬移任何檔案；未寫入任何金鑰。