# WORKPKG-EQ：2.2 SUC — 測試 Plan CR 行為驗證（不真升級）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（测试时间 07:39–07:47 UTC／15:39–15:47 台北）
範圍：健康叢集（1 控制＋3 工作，RKE2 v1.37.3+rke2r1）、system-upgrade-controller v0.14.2（已裝，見 WORKPKG-BA.md）。
限制遵守：**未升級任何節點**（全部節點全程 v1.37.3+rke2r1、Ready、未 cordon/drain/重啟）；只建／刪自己建立的測試 Plan CR；未刪除或搬移任何檔案；未寫入任何金鑰。本包唯一新增檔案＝本檔。

## 結論摘要

| 問題 | 答案（實測＋原始碼雙重驗證） |
|---|---|
| ClusterPlan CR 能不能建？ | **不能**——v0.14.2 只有 namespaced `Plan`（`plans.upgrade.cattle.io`），無 ClusterPlan CRD（`kubectl api-resources` 實測，與 WORKPKG-BA 結論一致） |
| 不指定版本的 Plan 會被接受嗎？ | **會**（CRD 只要求 `spec.upgrade`）；但 controller 標記 `LatestResolved=False`、message「cannot resolve plan: missing channel and version」，**永遠不會建 Job** |
| 只指同版（v1.37.3+rke2r1）的 Plan 會被接受嗎？ | **會**，正常解析（`latestVersion=v1.37.3-rke2r1`，`+`→`-`） |
| 同版 Plan 會不會建 Job？ | **會！**——只要 selector 匹配到節點且 `concurrency≥1`，SUC **立即建 Job 並執行**（實測 C＋原始碼確認：SUC **完全不比對節點目前版本**）。WORKPKG-BA「版本鎖相同就不會產 Job」的假設**錯誤**，本包修正之 |
| 什麼情況下不建 Job？ | ① 無 version 且無 channel；② selector 匹配 0 節點；③ `concurrency` 未設（預設 0，`SelectConcurrentNodes` 不選任何節點） |
| `drain: true`（boolean）？ | **API server 拒絕**（重現 repo bug）：`spec.drain: Invalid value: "boolean": ... must be of type object`；`cordon: true`（boolean）合法 |
| 刪 Plan 後 Job 會留著嗎？ | 不會——SUC 偵測 plan 消失即刪其 Job（實測：刪 Plan 後 ~10 秒內 Job 消失，遠早於 TTL 900s） |

**重要營運警示**：repo 的 `plan-server.yaml`／`plan-agent.yaml`（同版、concurrency: 1、selector 匹配全部節點、cordon+drain）是「**上膛**」的——目前因 drain schema bug 而 apply 會被拒（意外成為安全門）；**一旦修好 drain bug 並被 Argo CD sync，SUC 會立刻逐台 cordon＋drain 所有節點並執行 `rancher/rke2-upgrade`，即使版本根本沒變**。建議見下文「對 repo 的影響」。

---

## 一、測試環境與基線（2026-12-16 07:39 UTC）

- 節點：4/4 Ready，全部 `v1.37.3+rke2r1`（control `ip-172-31-8-178`、worker `ip-172-31-0-41`／`ip-172-31-30-184`／`ip-172-31-38-199`）。
- SUC：`rancher/system-upgrade-controller:v0.14.2`，namespace `system-upgrade`，controller 1/1 Running。
- CRD：`plans.upgrade.cattle.io`（Namespaced、v1、storage）；**無 ClusterPlan**；`spec` required＝`["upgrade"]`；`drain` 為 object、`cordon` 為 boolean、`concurrency` 為 integer **無預設值**；有 status subresource（conditions／latestVersion／latestHash／applying）。
- ConfigMap `rke2-version-lock`：`RKE2_VERSION=v1.37.3+rke2r1`。
- ConfigMap `default-controller-env`：`DEBUG=false`、`THREADS=2`、`JOB_ACTIVE_DEADLINE_SECONDS=900`、`JOB_BACKOFF_LIMIT=99`、`JOB_IMAGE_PULL_POLICY=Always`、`JOB_KUBECTL_IMAGE=rancher/kubectl:v1.30.3`、`JOB_PRIVILEGED=true`、`JOB_TTL_SECONDS_AFTER_FINISH=900`、`PLAN_POLLING_INTERVAL=15m`。
- 基線：0 個 Plan、0 個 Job；所有節點無任何 `upgrade.cattle.io`／`plan.upgrade.cattle.io` 標籤。
- 節點**沒有** `rke2.rke.io/version` 標籤（`--show-labels` 實測）——SUC 本来也不用它（見原始碼分析）。

## 二、測試矩陣與結果

所有測試 Plan 建於 `system-upgrade` namespace、標註 `hwyuan.uk/task: "EQ"`；YAML 存於本機 scratch（未入 repo）。為確保「不真升級」，**所有測試 Plan 的 upgrade image 一律用無害的 `busybox:1.36`＋`echo`**（不用 `rancher/rke2-upgrade`，避免任何實際安裝／重啟動作）；Job 建立行為與映像內容無關（原始碼確認 Job 組裝只讀 plan spec）。

| # | Plan 名稱 | 關鍵差異 | 結果 |
|---|---|---|---|
| A | `eq-suc-test-a-no-version` | 無 version、無 channel；selector 匹配 worker-1；concurrency: 1 | ✅ 建立成功；`Validated=True`、`LatestResolved=False`（reason `Error`，message「cannot resolve plan: missing channel and version」）；**0 Job** |
| B | `eq-suc-test-b-no-match` | version `v1.37.3+rke2r1`；selector 用不存在標籤（匹配 0 節點） | ✅ 建立成功；`LatestResolved=True`（reason `Version`）；`latestVersion=v1.37.3-rke2r1`、`latestHash=6812fd9b…d1e5`；`Complete=True`、applying 空；**0 Job** |
| C | `eq-suc-test-c-same-version` | version 同現版；selector 匹配 worker-1（`kubernetes.io/hostname=ip-172-31-38-199`）；concurrency: 1；busybox echo；無 cordon/drain/prepare | ✅ **SUC 立即建 Job 並執行完成**（詳見下方證據） |
| D | `eq-suc-test-d-drain-bool` | `drain: true`（boolean） | ❌ **API server 拒絕**，資源未建立（錯誤原文見結論摘要）；對照：`cordon: true` 合法 |
| E | `eq-suc-test-e-no-concurrency` | 同 C 但**不設 concurrency** | ✅ 建立成功、正常解析（`latestVersion=v1.37.3-rke2r1`）、`Complete=True`；**0 Job**（concurrency 預設 0 → 不選節點） |

### 測試 C 完整證據（核心發現：同版 Plan 也會建 Job）

- apply 後數秒內出现 Job：`apply-eq-suc-test-c-same-version-on-ip-172-31-38-199-with-573ff`（namespace `system-upgrade`）。
- Job/Pod 標籤（實測）：`upgrade.cattle.io/controller=system-upgrade-controller`、`upgrade.cattle.io/node=ip-172-31-38-199`、`upgrade.cattle.io/plan=eq-suc-test-c-same-version`、`upgrade.cattle.io/version=v1.37.3-rke2r1`、`upgrade.cattle.io/exclusive=false`、`plan.upgrade.cattle.io/eq-suc-test-c-same-version=6812fd9b…d1e5`（＝plan 的 latestHash）、`objectset.rio.cattle.io/hash=9a3b46ef…`。
- Pod spec（實測）：image `busybox:1.36`、SA `system-upgrade`、`hostPID=true`、`privileged=true`、activeDeadlineSeconds 900、TTL 900、backoffLimit 99、**無 initContainers**（因無 prepare／cordon／drain）。
- Pod 日志：`eq-suc-test-c: same-version plan, harmless job, no upgrade performed`；07:40:31Z 開始、07:40:35Z 完成（`succeeded=1`、condition `Complete=True`）。
- Job 完成後，節點 `ip-172-31-38-199` 被 SUC 打上標籤 `plan.upgrade.cattle.io/eq-suc-test-c-same-version=6812fd9b…d1e5`（此後該節點對同一 hash 不再建 Job）；Plan 的 `status.applying` 清空、`Complete=True`。
- **全程節點無 cordon／drain／重啟，版本不變**（busybox 只 echo）。

### 附帶觀察

- B 與 C 兩個不同 Plan 的 `latestHash` **相同**（`6812fd9b…`）：hash 由 latestVersion＋serviceAccountName（＋digest 註解）計算，與 plan 名稱無關；節點標籤鍵含 plan 名稱，故不冲突。
- Plan 無 version 也無 channel 時不會報 apply 錯誤，而是停在 `LatestResolved=False` 的「_error 状态_」——GitOps 工具看不出來，需檢查 `status.conditions`。
- `rancher/rke2-upgrade` 影像存在 `v1.37.3-rke2r1` tag（Docker Hub API 實測 200）；repo plan 寫不帶 tag 的 `rancher/rke2-upgrade`，SUC 會自動補上 munge 後的版本 tag（`WithLatestTag`）。

## 三、原始碼行為分析（v0.14.2，與在跑影像同版；GitHub tag v0.14.2）

- `pkg/upgrade/handle_upgrade.go`：status handler 先 `Validate`（drain 欄位冲突檢查）；`version=="" && channel==""` → 設 `ErrPlanUnresolvable`（「cannot resolve plan: missing channel and version」）→ resolving handler 因 `PlanLatestResolved` 非 True **直接返回、不建 Job**；有 version → `latestVersion=MungeVersion(version)`（`+`→`-`）。
- `pkg/upgrade/plan/plan.go` `SelectConcurrentNodes`：候選＝`spec.nodeSelector` ＋ `kubernetes.io/hostname` Exists ＋ 節點標籤 `plan.upgrade.cattle.io/<plan名>` **NotIn** `[disabled, latestHash]`；再按 `spec.concurrency` 取前 N 個。**完全没有「節點目前版本 vs plan 版本」的比對**——這是「同版也建 Job」的根本原因。同時確認：`concurrency` 未設＝0 → 候選 0 個。
- `pkg/upgrade/job/job.go`：Job 名 `apply-<plan>-on-<shortnode>-with-<hash>`；initContainers 依序＝prepare（若有）→ drain（`kubectl drain`，image 由 `SYSTEM_UPGRADE_JOB_KUBECTL_IMAGE` 決定）或 cordon（`kubectl cordon`）；主容器＝`spec.upgrade`，預設 privileged＋hostPID/hostIPC/hostNetwork＋掛載 host root。**cordon/drain 是 Job 的 init container 執行的**——所以只要 Job 被建，有設 cordon/drain 的 plan 就會真的封鎖／疏散節點。
- `pkg/upgrade/handle_batch.go`：Job 成功 → 節點打 `plan.upgrade.cattle.io/<plan名>=<hash>` 標籤；若節點被 cordon 且 plan 有 cordon/drain → 自動 uncordon；Job 失敗 → TTL 視窗內 enqueue-or-delete；**plan 被刪 → 刪其所有 Job**；Job 的 version 標籤與 plan 現行 latestVersion 不符 → 刪 Job（升級版本變更時舊 Job 自動作廢）。
- CRD（`pkg/crds/yaml/generated/upgrade.cattle.io_plans.yaml` 與集群實測一致）：required 只有 `upgrade`；無 ClusterPlan CRD（`CRD()` 只註冊 `plans`）。

## 四、對 repo（plan-server.yaml／plan-agent.yaml）的影響與建議

1. **drain bug 目前是意外安全門**：`drain: true` 被 API server 拒（測試 D 重現），所以 repo plan 現在 apply 不進去。WORKPKG-BA 已给修复建议（`drain: {force: true}`）。
2. **修好 bug ≠ 安全**：两份 repo plan 都是「同版＋匹配全部節點＋concurrency: 1＋cordon/drain」。一旦修好并被 sync，SUC 會**立刻**對 worker（3 台，逐台）與 control（1 台）建 Job：逐台 cordon→drain→跑 `rancher/rke2-upgrade:v1.37.3-rke2r1`（`INSTALL_RKE2_VERSION` 同版）。即使版本沒變，節點也會被疏散並執行升級脚本；`upgrade.sh` 對同版的行為**本包未驗證【不確定】**（影像內為 `/bin/upgrade.sh`，可能重裝／重啟 RKE2 服务＝中断风险）。
3. **建议（任一即可，按安全程度排序）**：
   - 升級窗口之外**不要讓 plan 常駐集群**：把 `plan-server.yaml`／`plan-agent.yaml` 從 kustomization resources 移除（或加 build patch 註解），升级时才临时 apply。【推定，最穩妥】
   - 若必須常駐：用 SUC 內建機制上鎖——對所有節點打標籤 `plan.upgrade.cattle.io/rke2-server=disabled`、`plan.upgrade.cattle.io/rke2-agent=disabled`（`SelectConcurrentNodes` 會跳過 `disabled`）；解鎖＝改標籤為 hash 或移除。【原始碼支持，未實測 disabled】
   - 至少把版本鎖改成一個「不存在的哨兵版本」讓 Job 失敗？【不建議】——Job 會重試（backoff 99）且 drain 已發生，風險更高。
4. 无论哪种方案，**CI 應加一條檢查**：repo 內 plan 的 `version` 若等於目前集群版本且被 sync，應告警（本包發現的「同版也建 Job」行為使「同版＝安全」的直覺失效）。

## 五、清理與最終狀態驗證（07:45–07:47 UTC）

- 刪除本包建立的全部 Plan：`eq-suc-test-a-no-version`、`-b-no-match`、`-c-same-version`、`-e-no-concurrency`（D 從未被建立）。
- Job 由 SUC 自動刪除（plan 消失路徑，實測 ~10s 內）；无残留 Job／Pod（僅 controller 本體）。
- 手動移除測試造成的節點標籤：`kubectl label node ip-172-31-38-199 plan.upgrade.cattle.io/eq-suc-test-c-same-version-`；實測 4 節點皆無任何 `upgrade.cattle.io` 相關標籤。
- 最終核對：`kubectl get plans,jobs -n system-upgrade` → 空；4/4 節點 Ready、`v1.37.3+rke2r1` 不變；controller 1/1 Running。**无任何升级、cordon、drain、重启动作发生。**

## 六、未解決事項

1. `rancher/rke2-upgrade` 的 `upgrade.sh` 對「目標版＝目前版」的實際行為未驗證（本包為避免任何真实升级动作刻意不使用该影像）；上述建议 2 的中断风险评估属【不確定】。
2. repo `plan-*.yaml` 的 drain schema bug 未修（不在本包可寫範圍）；修復＋「plan 不常駐」或 disabled 锁的決策属后续工作包／GitOps owner。
3. `channel` 解析路徑（`ResolveChannel`，HTTP 302/2xx）未测试——lab 无 channel server，且与本任务（version 锁）无关。
4. Job 名称后缀 `573ff` 的生成机制（`name.SafeConcatName` 对超长名称的处理）未深究；完整 plan hash 以 Job labels 为准。
5. 「disabled 標籤可擋 Job」只有原始碼依据，未实测（实测需对节点打标签，本包选择以最小副作用收束）。
6. Kyverno 不健康（WORKPKG-AU 范围）对本包无影响（system-upgrade ns 为 privileged，Plan/Job 均顺利建立），未深入。

## 產出檔案

- `docs/WORKPKG-EQ.md`（本档，唯一新增档案）
- 集群侧：无残留（测试 Plan／Job／节点标签全数清除，见第五节）
- 本机 scratch（非 repo、可弃）：测试 YAML 4 份于 `~/.hermes/profiles/mian/cache/scratch/eq-suc/`
