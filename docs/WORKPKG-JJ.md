# 工作包 JJ：3.11 — docs/runbooks 10 份逐份驗證（對 2026-12-16 Lab 現況）＋修正

> 日期：2026-12-16（臺北時間）
> 任務來源：`plan/docs/tasks.md` 3.11（Runbooks DoD）
> 範圍：`docs/runbooks/*.md`（10 份，就地修正＋升版 v1.2／v1.3）＋本檔。未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。
> 驗證方法：`kubectl`（kubeconfig `lab/kubeconfig.yaml`）、AWS CLI v1.46.1（profile `hwyuan`、region `us-west-2`、account `175827184138`）、SSM Run Command（控制節點 `i-089739bd5c907ece9`）、Route53／ECR／SNS／GuardDuty／EventBridge API 實查；並與 WORKPKG-BQ／BZ／JC／JN／JS／IO／JR／JT 等前包實測紀錄交叉比對。

## 一、結論

1. **10 份 runbook 全部完成對現況驗證**，共修正 **26 處**文件與 Lab 現況不符或指令不存在之處；全部就地修改並升版（9 份 v1.1→v1.2、etcd-restore v1.2→v1.3、ecr-pull-rebuild v1.0→v1.1）。
2. **最重大發現（推翻先前文件宣稱）**：
   - Lab **已啟用 etcd-s3 自動快照管線**（WORKPKG-IO 2026-12-16 17:00 CST 落地 6 欄位設定＋每小時 cron），etcd-restore／AG／BQ 舊敘述「Lab 未啟用」已過時。
   - **GuardDuty→EventBridge→SNS 偵測鏈路已存在且 ENABLED**（detector `88d13dd6…`、規則 `hwyuan-guardduty-abuse-to-sns`、topic `hwyuan-abuse-alerts` 含 email＋SQS 訂閱），abuse-handling「Lab 不可實測」判定降級為「部分可實測」。
   - **system-upgrade-controller 已部署**（推翻 AG「未部署」），但集群**尚無 Plan 物件**（manifest 在 `hwyuan-gitops/platform/system-upgrade-controller/`，WORKPKG-JR 2.2 修正過，未 apply）→ Plan 滾動升級仍不可測，理由改寫。
   - **SSM profile `learner-lab` 不存在**（實測錯誤：`The config profile (learner-lab) could not be found`；`~/.aws/config` 0 次命中）→ 全部改用 `hwyuan`。
   - `aws guardduty update-findings` **指令不存在**（CLI Invalid choice）→ 改 `archive-findings --detector-id … --finding-ids …`。
   - 節點上**無 `/var/lib/rancher/rke2/bin/etcdctl`**（SSM 實測 bin 目錄）→ control-node-replacement 驗證指令改 exec etcd static pod。
   - 節點 **providerID 全為 `rke2://ip-172-31-x-x`**（無外部 CCM，非 `aws:///<zone>/<instance-id>`）→ attestor／rke2-upgrade 的 instance-id 解析路徑加 Lab 對應法註記。
3. **指令存在性實測**：`rke2 token list` 有效（子指令 create／delete／generate／list／rotate）；`aws ecr describe-pull-through-cache-rules` 有效但**無 `--repository-name` 參數**（Lab 實回 3 條 rules，WORKPKG-JC 實建、5 條阻塞）；`aws events list-rules --name-prefix` 有效（`--names` 無效）。
4. **現況基線**：5 節點全 Ready（v1.37.3+rke2r1）、DiskPressure 全 False（推翻「3/4 節點 DiskPressure」舊記錄）、38 個 namespace、無 ASG、無 Windows 節點（selector 回 No resources found，windows runbook Phase 2 定位正確）、Argo CD 已部署但 500 個 Application 全 OutOfSync／Missing（推翻「Lab 尚未部署 Argo CD」）。
5. 無法在 Lab 實測者一律標 **【未在 Lab 實測】** 或 **【待實測】** 並附原因與回填時機（NLB `rke2-reg.internal.hwyuan.uk` 不解析、無 ASG、無 importer／attestor／billing-worker Deployment、etcd 每小時自動上傳首次觸發 18:00 CST 待觀察）。

## 二、證據

### 2.1 逐份修正清單（26 處）

| # | 檔案 | 修正處 | 內容摘要 |
|---|---|---|---|
| 1 | abuse-handling.md | 標頭判定 | 「不可實測」→「部分可實測」：GuardDuty detector ENABLED（5 findings，`Recon:EC2/PortProbeUnprotectedPort`）、EventBridge `hwyuan-guardduty-abuse-to-sns` ENABLED→SNS `hwyuan-abuse-alerts`（email＋SQS `hwyuan-abuse-alerts-queue` 訂閱）、Calico GNP CRD＋2 個實際物件（`t-fb-test-deny`、`t-hn-test-deny`）；abuse-worker 未部署為集群 Deployment（應用層全線已由 WORKPKG-JN 實測） |
| 2 | abuse-handling.md | 失敗處理 | `aws guardduty update-findings … --status ARCHIVED` → `archive-findings --detector-id <id> --finding-ids <id>`（原指令不存在，CLI 實測 Invalid choice） |
| 3 | etcd-restore.md | 標頭判定 | 「Lab 未啟用 etcd-s3」→ 已啟用（WORKPKG-IO 落地 6 欄位：`etcd-s3: true`、bucket `hwyuan-lab-artifacts-175827184138`、region us-west-2、folder `etcd/ip-172-31-8-178`、retention 24、cron `0 * * * *`）；Secrets Manager 仍無 server-token Secret（JJ 複驗 5 筆） |
| 4 | etcd-restore.md | 前置條件 | config.yaml「尚無任何 etcd-s3 欄位」→ 已啟用（SSM 實測值照錄） |
| 5 | etcd-restore.md | 快照選擇 | 「最新快照 1 小時內」→【待實測】：Lab 前綴僅 1 檔 `etcd-verify-ip-172-31-8-178-1797400995`（14:03 CST，WORKPKG-BA 手動上傳、WORKPKG-JS 驗完整性）；自動 cron 首次觸發 18:00 CST |
| 6 | etcd-restore.md | 正式 bucket | `hwyuan-rke2-etcd-snapshots` NoSuchBucket（JJ 複驗）；Lab 實際路徑照錄 |
| 7 | etcd-restore.md | 驗證段 | 工作節點經內部 NLB 自動重連 →【未在 Lab 實測】：`rke2-reg.internal.hwyuan.uk` 不解析（Route53 僅 tcp／node／apps 三個 public zone） |
| 8 | rke2-upgrade.md | 標頭判定 | 「未部署 system-upgrade-controller」→ 已部署（Deployment 1/1，3h38m）但集群無 Plan（`get plans` → No resources found）；Plan manifest 在 gitops（WORKPKG-JR）未 apply |
| 9 | rke2-upgrade.md | 前置檢查 | 「Lab 已知 3/4 節點 DiskPressure」→ 5 節點全 DiskPressure=False（舊記錄過時） |
| 10 | rke2-upgrade.md | 前置檢查 | `s3://hwyuan-rke2-etcd-snapshots/` → 加 Lab 實際路徑註記（`hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/`） |
| 11 | rke2-upgrade.md | 升級後檢查 | providerID 預期 `aws:///<zone>/<instance-id>` → Lab 實為 `rke2://ip-172-31-x-x`，改用私有 IP `--filters Name=private-ip-address` 對應 |
| 12 | rke2-upgrade.md | 升級後檢查 | etcd 快照上傳驗證加 Lab 路徑＋【待實測】（僅 1 份快照） |
| 13 | rke2-upgrade.md | CNI 註記 | 「Lab 用 rke2-canal 非 Calico」→ 精確化：CNI data plane 為 rke2-canal，Calico GNP CRD 已安裝且有實際物件 |
| 14 | attestor-reject-node.md | 標頭判定 | 「手動 4-node 部署」→ 5-node（1 控制＋4 工作）；SNS topic 實際名稱 `hwyuan-platform-alerts`／`hwyuan-abuse-alerts` |
| 15 | attestor-reject-node.md | 步驟 | providerID→instance-id 解析加 Lab 對應法註記（`rke2://` 格式） |
| 16 | attestor-reject-node.md | 清理殘留 token | `rke2 token list`【推定】→【已實測指令存在】（SSM：create／delete／generate／list／rotate；token 檔 `/var/lib/rancher/rke2/server/token` 存在 98B） |
| 17 | control-node-replacement.md | 標頭判定 | 「4-node」→ 5-node；`describe-auto-scaling-groups` 回空（無 ASG）；SSM profile `learner-lab`→`hwyuan` |
| 18 | control-node-replacement.md | 前置條件＋步驟 | 兩處 `--profile learner-lab` → `hwyuan`（learner-lab 不存在，實測錯誤訊息照錄） |
| 19 | control-node-replacement.md | etcd 驗證 | `/var/lib/rancher/rke2/bin/etcdctl`（不存在）→ `kubectl -n kube-system exec etcd-<node> -- etcdctl …`（static pod 內無 sh，不可用 sh -c） |
| 20 | control-node-replacement.md | 驗證段 | 「Lab 已知 DiskPressure」→ 全 False（JJ 複驗）；「Lab 尚未部署 Argo CD」→ 已部署但 500 Application 全 OutOfSync／Missing |
| 21 | control-node-replacement.md | 失敗處理×2 | 內部 NLB 兩處加【未在 Lab 實測】（域名不解析，NLB 屬 production 設計） |
| 22 | tenant-suspension.md | 標頭判定 | 「無 GlobalNetworkPolicy 資源可測」→ GNP CRD 已安裝、有 2 個實際物件，語法可測；data plane 仍 rke2-canal，強制效果以 WORKPKG-BZ 為準；無 abuse／billing／broker／attest／importer／reconciler Deployment（集群 grep 實測 EXIT=1） |
| 23 | image-import-failure.md | 標頭判定 | 「無 PTC 管線」→ 3 條 PTC rules 已實建（WORKPKG-JC，含實際拉取驗證；另 5 條阻塞：4 需 Secrets Manager 憑證、1 缺 registry host）；img-compat ns 存在但無 Job |
| 24 | image-import-failure.md | PTC 檢查×3 | 「8 條 rules」→ 設計 8、Lab 實建 3；`--repository-name` 旗標不存在 → `--registry-id`／`--ecr-repository-prefixes`；【未在 Lab 實測】→【已部分實測】 |
| 25 | ecr-pull-rebuild.md | 適用範圍 | 「RKE2 4 節點」→ 5 節點 |
| 26 | staging-env.md | 期望值＋JT 段 | `RESTARTS=0` 期望 → 加現況註記（實測 RESTARTS=1，一次性重啟）；JT 段簡體字回掃（节点→節點、于→於、归→歸、远→遠、时/后/检/个 等 5 處） |

另：windows-node-failure.md 經實測**無不符**（`kubectl get nodes -l kubernetes.io/os=windows` → No resources found，與「Phase 2 未上線、僅預演」定位一致），僅加註複驗證據；仍升版 v1.2 以記錄驗證日期。

### 2.2 現況基線證據（2026-12-16 實測）

- **節點**：5 台全 Ready，v1.37.3+rke2r1；DiskPressure 全 False；taints 僅控制節點 `node-role.kubernetes.io/control-plane:NoSchedule`（worker 全無殘留 taint）；providerID 全 `rke2://ip-172-31-{0-41,30-184,38-199,6-23,8-178}`。
- **EC2**：i-089739bd5c907ece9（control，t3.large，172.31.8.178／16.147.49.51）、i-0be8fe69d3ce5fab2、i-09ea8faaf36422b4e、i-0e7dea754142475b3（t3.large）、i-0eacd984ee9376403（worker-kvm，**m8i.large**）——與 BL-057 權威值一致。
- **etcd-s3（SSM 實測 config.yaml）**：6 欄位全值照錄（見修正 #3）；`rke2-server` 09:00:46 UTC 重啟後 healthy（WORKPKG-IO §2.3–2.4）。
- **S3 快照前綴**：`etcd/ip-172-31-8-178/` 僅 `etcd-verify-ip-172-31-8-178-1797400995`（179,626,016 B，14:03:19 CST）；17:52 CST 複驗仍僅此 1 檔（自動 cron 首觸發 18:00 CST）。
- **GuardDuty**：detector `88d13dd62ff72675ee4a503777faf6d6` Status=ENABLED；`list-findings` 5 筆（前 2 筆 Severity 2.0、`Recon:EC2/PortProbeUnprotectedPort`）。
- **EventBridge／SNS**：`hwyuan-guardduty-abuse-to-sns` ENABLED（desc：severity>=4 → hwyuan-abuse-alerts SNS，WORKPKG-HC／0.19b，design from WORKPKG-FX）；targets=`arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts`；訂閱：email＋SQS `hwyuan-abuse-alerts-queue`。
- **Calico GNP**：CRD 全組安裝於 2026-12-15T19:31:26Z；物件 `t-fb-test-deny`、`t-hn-test-deny`；CNI DS `rke2-canal` 5/5（無 tigera／calico pod）。
- **system-upgrade**：deploy＋pod 1/1 Running；`get plans` → No resources found；gitops 有 plan-server.yaml／plan-agent.yaml（未 apply）。
- **Argo CD**：argocd ns 4 controller 全 1/1（4h18m）；500 個 Application 統計全 OutOfSync／Missing。
- **ECR PTC**：`describe-pull-through-cache-rules --registry-id 175827184138` → 3 條（ecr-public→public.ecr.aws、quay→quay.io、k8s→registry.k8s.io）；`--repository-name` 旗標不存在。
- **ASG**：`describe-auto-scaling-groups` → 空。
- **Route53**：zones 僅 tcp／node／apps.hwyuan.uk（皆 public）；`rke2-reg.internal.hwyuan.uk` → No answer。
- **Secrets Manager**：5 筆，無 server-token 类 Secret。
- **AWS CLI**：v1.46.1（v1）——`list-profiles`、`events list-rules --names` 等 v2 語法不可用；profile 僅 default／lab／academy／hwyuan。
- **集群規模**：38 個 namespace；staging-nginx 1/1（RESTARTS=1，145m 前）；etcd static pod `etcd-ip-172-31-8-178` 1/1（93m）。
- **ix-wp9 排程證據**：events 末 5 筆為 `OutOfcpu`（`pod/la-trimaran-7487649fc8-*`，requested 100／used 1905／capacity 2000）——可作 image-import runbook「資源不足致排程失敗」的 Lab 側證。

### 2.3 金鑰檢查

本檔與 10 份 runbook 修正處皆未寫入任何 access key、token、密碼内容；SSM 指令僅引用路徑與存在性（token 檔 98B 僅記大小）；kubeconfig／credentials 内容未轉錄。

## 三、未解決事項

1. **etcd 每小時自動上傳待回填【待實測】**：WORKPKG-IO cron 首觸發 18:00 CST，本包驗證時（17:26–17:52 CST）前綴僅 BA 手動快照 1 檔；需於 18:00 CST 後（或隔小時）`aws s3 ls` 複驗並回填 etcd-restore.md L48 與 rke2-upgrade.md 升級後檢查項。
2. **Argo CD 500 Application 全 OutOfSync／Missing**：原因未查（未 prune／source 未部署／selector 誤判【推定】）；已如實記入 control-node-replacement.md 失敗處理段，根因调查不在本包範圍。
3. **GNP 強制效果未在 Lab 驗證**：CRD 與物件存在，但 data plane 為 rke2-canal，實際攔截效果以 WORKPKG-BZ 量測為準；tenant-suspension／abuse-handling 的 GNP 步骤维持【推定】标记。
4. **`docs/KUBECONFIG-AND-ACCESS.md` 仍引用失效 `--profile learner-lab`**（行 70／76／84／96／129）：不在本包範圍（scope 僅 docs/runbooks/＋本檔），建議下一整合包一併改為 `hwyuan`。
5. **NLB `rke2-reg.internal.hwyuan.uk` 架构**：Lab 不存在（域名不解析），production 上線時需一併建 private zone＋NLB；本包僅標記，不做任何變更。
6. **INDEX／STATUS 更新**：`docs/INDEX.md` runbooks 區標題與 WORKPKG 區已於本包補列 JJ（見下）；`docs/STATUS.md` 之 3.11 狀態勾稽不在本包範圍，由整合包回收。
7. **abuse-worker／node-attestor／node-broker／image-importer／reconciler 集群部署**：皆不存在（集群 grep 實測），完整流程 runbook 维持【未在 Lab 實測】；應用層 abuse 鏈路已由 WORKPKG-JN 實測（本包已引用）。
