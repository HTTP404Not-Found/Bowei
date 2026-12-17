# WORKPKG-BG5 — 1.51 descheduler 逐出演練＋2.2 SUC 殘缺清查

- **日期**：2026-12-17（Asia/Taipei）
- **範圍**：STATUS-MATRIX.md 列 1.51（重新平衡逐出）、2.2（system-upgrade-controller）兩項；本包**不改 STATUS-MATRIX.md**。
- **環境**：RKE2 v1.37.3+rke2r1／5 節點／us-west-2；Argo CD v2.13.3；`KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml`。
- **規則遵循**：未改 STATUS-MATRIX.md；測試資源（`bg5-hotprobe` pod、`bg5-drain-fix-test` Plan）用完即清並確認無殘留；無金鑰/憑證值入版控；未對 git repo 做任何 commit（見 §2.4 理由）。

---

## 1.51 descheduler 逐出演練（>70% 節點）→ ⛔ 演練不可執行（結構性不可能，原因如下）

### 1.1 現況確認（W7b 修正已生效）

| 項目 | 實況 |
|---|---|
| ArgoCD `platform-descheduler` | **Synced / Healthy** |
| ConfigMap `descheduler/descheduler` | `plugins.balance.enabled: [RemoveDuplicates, LowNodeUtilization]`（W7b commit `cfe11d3` 修正已生效，plugin 确实执行） |
| 門檻 | `thresholds: 60/60/60`（under）、`targetThresholds: 80/80/80`（over） |
| Evictor | `DefaultEvictor`，labelSelector `platform.hwyuan.uk/rebalance=allowed`；`defaultDisabled: [PodsWithLocalStorage]`、`extraEnabled: [PodsWithPVC]` |
| CronJob | `descheduler/descheduler` `*/2 * * * *`、`Forbid`、image `v0.37.0`、`--v=3` |
| 執行狀況 | Job 每 2 分鐘成功完成（最新 `descheduler-29958168`，06:48:06Z succeeded=1） |
| 逐出結果 | 所有 Job 皆 `totalEvicted=0` |

### 1.2 重要更正：LowNodeUtilization 的逐出方向（UA4b:104 記載有誤）

`docs/WORKPKG-UA4b.md:104` 寫「LowNodeUtilization 從**低於 thresholds（60）**的節點逐出（consolidate）」——**與 v0.37.0 原始碼相反**。三重證據：

1. **原始碼**（`pkg/framework/plugins/nodeutilization/lownodeutilization.go`，v0.37.0 tag）：
   - `classifier.Classify()` 回傳 `result[0]`＝underutilized（< `thresholds` 60）、`result[1]`＝overutilized（> `targetThresholds` 80）。
   - 驱逐呼叫為 `evictPodsFromSourceNodes(ctx, ns, highNodes, lowNodes, …)` —— **source（被逐出端）＝highNodes（overutilized >80）**、**destination（迁入端）＝lowNodes（underutilized <60）**。
   - `under` 判定是 AND 語義：cpu、memory、pods **三項全部 <60** 才算 under；`over` 是 OR 語義：任一項 >80 即 over（非對稱設計）。
2. **Job 日誌**（`descheduler-29958136`，06:16Z）：5 節點全部 `category="overutilized"`（cpu 85/88/97/86/98%）、`"Number of underutilized nodes" totalNumber=0`、`"No node is underutilized, nothing to do here, you might tune your thresholds further"`、`totalEvicted=0`。
3. **HighNodeUtilization 對照**（同檔 `highnodeutilization.go:43-45` 註解）：LNU 的註解明言 evict 方向為 over→under，且計算基準是 **requests**（`sum(pod requests)/allocatable`），非實際用量。

### 1.3 「造一個 >70% 的節點」為什麼不能觸發逐出

**四層原因，層層獨立成立：**

1. **70% 根本不到 overutilized 門檻**：`targetThresholds.cpu=80`。落在 60–80% 的節點被標為 appropriately utilized，什麼都不做。要成為被逐出端需 **>80%**。
2. **全集群 5 節點早已全部 >80%**（requests-based cpu 84–98%）——「造一個 >70% 節點」這個前提在集群上已自我實現，但逐出仍然 = 0，因為：
3. **逐出需要 destination**：LNU 只在「存在 <60%（三項全低）的節點」時才搬移 pod。最新 Job（06:48Z）：`underutilized totalNumber=0`、`overutilized totalNumber=5` → 在第一道 early-return 結束。
4. **无法制造 <60% 的 low 節點**（見 §1.4）。

### 1.4  Attempts 與失败原因（實測記錄）

**Attempt：合成熱負載 probe**

```
pod bg5-hotprobe（default ns）：nodeName=ip-172-31-0-41、requests cpu=300m/mem=32Mi、pause:3.10
→ 结果：OutOfcpu（事件原文：requested: 300, used: 2190, capacity: 2000）
   該節點 requests 已達 ~2190m/2000m（其他工作包測試 pod 散佈其間），排不進去
→ 已删除，节点恢复 1690m/2000m = 84.5%；kubectl 確認無任何 bg5 殘留
```

**为什么不能把某節點壓到 <60%（<1200m）——定量盘点：**

- 以 `ip-172-31-0-41` 為例（1690m/84.5%）：系統 pod 僅 kube-proxy 250m＋rke2-canal 250m，其餘 **~1190m 全是 100m/50m 的散佈測試 workload**，分屬 `vxlan-ii-test`、`t-test`、`t-hn-test`、`monitoring`、`kyverno`、`demo`、`chart-pkg`、`ll-probe-client` 等**其他活躍工作包**的 namespace。要移除 ≥500m 需砍掉 5+ 個他包 pod —— 跨 package 干擾，非受控演練可行範圍。
- `ip-172-31-38-199` 更滿（1895m/94.8%），同理。

**为什么不能新增一台空節點當 destination：**

- **cluster-autoscaler 看不到任何 ASG**：日志 `Successfully queried instance requirements for 0 ASGs`、`Regenerating instance to ASG map for ASG names: []`；pending pod 事件 `NotTriggerScaleUp`（如 `bg6-dind-test/bg6-dind-kata`）。CA 參數在 `cmd`（非 `args`）：`--node-group-auto-discovery=asg:tag=k8s.io/cluster-autoscaler/enabled,k8s.io/cluster-autoscaler/hwyuan-lab` 等 7 旗標，image `v1.37.0`。→ 擴節點路线不通。
- **cordon 無效**：under 判定先檢查 `IsNodeUnschedulable`，cordon 的節點被排除在 underutilized 分類之外。
- **烧 CPU 無效**：插件是 requests-based；`kubectl top nodes` 實際 cpu 僅 20–55%，與 requests-based 84–98% 严重脱节，实际用量再高也不改變分類。
- **改 thresholds 属 owner 決策**：DECISIONS-LOG 第 20 項（低 30%／高 70%，每 10 分鐘）為「數值推定、待實測定案」，與集群實際（60/80、每 2 分鐘）不一致；且 ArgoCD selfHeal 會回滚未入 git 的變更，不得徒手改。

### 1.5 可逐出对象盤點（若有 low 節點時）

全集群僅 3 個 pod 帶 `platform.hwyuan.uk/rebalance=allowed`：

| Pod | Node | PVC | 保護狀態 |
|---|---|---|---|
| `jf-test/jf-live-84564458d9-rscmc` | ip-172-31-30-184 | 無 | 可逐出 |
| `jf-test/jf-live-84564458d9-sslpk` | ip-172-31-6-23 | 無 | 可逐出 |
| `jf-test/jf-live-84564458d9-zzj5g` | ip-172-31-38-199 | 無 | 可逐出 |

（`PodsWithPVC` 保護不生效——無 PVC；`PodsWithLocalStorage` 被 defaultDisabled 不擋。）即：政策、label、保護規則全部就緒，**唯一缺的是 destination 節點**。

### 1.6 判定與建議

- **判定**：1.51 的「>70% 節點逐出演練」在现行 policy＋集群状态下**结构性不可執行**，非設定錯誤。descheduler 本身運作正常（每 2 分鐘成功跑、plugin 已啟用、0 逐出是**預期行為**）。DoD「CPU>70% 逐出」口径與 v0.37.0 語義不符（實際語義：over>80% 逐出、且需存在 under<60% 的 destination）。
- **建议（owner 選一）**：
  1. **修 DoD 口径**：將 1.51 验收条件改為「policy 正確啟用＋在存在 underutilized 節點時能逐出」，並以本次日誌證據（plugin 執行、分類正確、early-return 正確）結案；
  2. **受控視窗演練**：由 owner 決定 temporarily 调整 thresholds（如 under=95/over=98，走 git＋ArgoCD 同步），使 4 個 worker 變 low、`ip-172-31-8-178`（98%）變 over → 可觀察 jf-live pod 被逐出（需先確認 jf-test 可承受）；
  3. **加節點**：先修復 CA 的 ASG 探索（確認節點是否真在带 tag 的 ASG 內），扩一台低负载节点作 destination。
- **本包结论**：维持「部分完成」，附上述证据；STATUS-MATRIX 不改（依任務規則）。

---

## 2.2 system-upgrade-controller 殘缺清查 → 缺 1 項（已定位＋已实证修法），真升版不可行

### 2.1 元件盤點（齊備部分）

| 元件 | 實況 | 判定 |
|---|---|---|
| Deployment | `system-upgrade-controller`，image `rancher/system-upgrade-controller:v0.14.2`，1/1 Running | ✅（但 see 观察项） |
| ServiceAccount | `system-upgrade`（Plan 所引用）存在 | ✅ |
| ConfigMap | `rke2-version-lock`：`RKE2_VERSION: v1.37.3+rke2r1`（annotation `hwyuan.uk/task: "2.2"`） | ✅ |
| Plan ×2 | `rke2-agent`、`rke2-server`（CHANNEL `v1.37.3+rke2r1`、VERSION 空） | ⚠️ 见 2.2 |
| ArgoCD App | `platform-system-upgrade-controller` Synced/Healthy，source `git://git-source…:9418/hwyuan-gitops.git` path `platform/system-upgrade-controller` rev `main` | ✅ |
| 升级 Job | `system-upgrade` ns **无任何 Job**（从未建立） | 预期（同版本，见 2.3） |

### 2.2 阻断项：两个 Plan 皆 `Validated=False`

**两个 Plan 完全相同的错误**（`status.conditions`）：

```
type=Validated  status=False  reason=Error
message: "spec.drain cannot specify both deleteEmptydirData and deleteLocalData"
```

- **检查位置**：**SUC controller 端**，非 CRD schema——`pkg/upgrade/plan/plan.go:35` 定义 `ErrDrainDeleteConflict`，`Validate()`（:226-230）在 `DeleteEmptydirData != nil && DeleteLocalData != nil` 时回传错误。
- **git 根因**（`rc4-git/work/platform/system-upgrade-controller/`）：
  - `plan-agent.yaml` L17-18：`deleteEmptydirData: true` ＋ `deleteLocalData: true` 同时存在；
  - `plan-server.yaml` L18-19：同上。
  - （两档均为 2026-12-16 WORKPKG-JR 把 `drain: true` 改成 DrainSpec object 时写入——boolean→object 的修正本身正确，但多带了一个互斥栏位。）
- **影响**：`Validated=False` 的 Plan **SUC 不会对其建立任何 upgrade Job**——即使版本不同也不会动。这是 2.2 的唯一实质缺陷。

### 2.3 修法＋实证（本包已完成验证，未 commit）

**修法**：两个 Plan 的 drain 区块各**删除 `deleteLocalData: true` 一行**（保留 `deleteEmptydirData: true`）。

**无功能损失之论证**（SUC `pkg/upgrade/job/job.go:386-397` 原文）：

```go
if (drain.DeleteLocalData == nil || *drain.DeleteLocalData) &&
   (drain.DeleteEmptydirData == nil || *drain.DeleteEmptydirData) {
    // only available in kubectl version 1.20 or later
    // was delete-local-data in prior versions
    args = append(args, "--delete-emptydir-data")
}
```

→ SUC 只 emit `--delete-emptydir-data`；`DeleteLocalData` 是旧版别名、从未被单独映射。删除它**零行为变化**。

**实证（临时 Plan 实验，已清理）**：

```
建立 plan bg5-drain-fix-test（system-upgrade ns）：
  与 rke2-agent 同 spec，但 drain 只留 deleteEmptydirData: true；
  nodeSelector 设为不存在的 key（bg5.example.com/probe=true）→ 匹配 0 节点，零风险
结果（12 秒内）：
  Validated      | True | PlanIsValid
  LatestResolved | True | Version
  Complete       | True
  system-upgrade ns 仍无 Job（版本相同＋无匹配节点 → SUC 不动，符合预期）
→ 删除临时 Plan，确认只剩 rke2-agent/rke2-server
```

**此实验同时证明两件事**：(a) drain 互斥是唯一的验证阻断项；(b)「同版本无 Job」是 SUC 正常行为，不是缺陷。

### 2.4 为什么本包没有直接 commit 修正

- `rc4-git/work` 目前 checkout 在 **`bg1-executor` 分支**（HEAD `e0519f2`，BG1 工作包），且有未跟踪目录（`PV/`）——**多个工作包并发使用同一 repo**；
- git-source 是**唯读 git-daemon**（未开 receive-pack），更新需走 bare repo＋`kubectl cp` seeding（WORKPKG-RC4 程序），seeding 影响**所有** ArgoCD app；
- 在并发会话中切换分支/推送/seeding 有覆盖他包状态的风险。
- **建议**：由 owner/协调者在空窗时套用 §2.3 的一行删除 patch（两档各一行）→ commit → push → seed → ArgoCD 自动同步 → Plan 转 `Validated=True`。修正后因版本仍相同，**不会**触发任何升级动作（风险为零），但解除未来真升版的阻断。

### 2.5 真升版演练：⛔ 不可行（四重原因）

1. **Plan 验证失败**：两 Plan `Validated=False` → SUC 对它们不会执行任何动作（§2.2）。这是硬阻断。
2. **版本相同**：Plan `version: v1.37.3+rke2r1` ＝ 全部 5 节点现版本；`rke2-version-lock` CM 同值。SUC 设计为只在节点版本 ≠ Plan 版本时建 Job（§2.3 实验已证「同版无 Job」）。要触发必须改 Plan 版本——但那需要真实的更新版本存在。
3. **本机无法确认更新版本**：`update.k3s.io/rke2-release-channel/*`（stable/master.txt/v1.37.txt 等）全部 **404**；`update.k3s.io/v1-release/channels` 只列 **k3s** 频道（上限 v1.37.3+k3s1），无 rke2 频道路径；GitHub API `k3s-io/rke2` releases 亦 404（出口受限）。→ 无法选定一个「确实更新」的 rke2 版本号写入 Plan。
4. **风险不可接受**：`rke2-server` Plan 的 nodeSelector 命中**唯一 control-plane** `ip-172-31-8-178`（cordon＋`drain.force: true`＋`deleteEmptydirData: true`）→ 升版即 API server 中断；`rke2-agent` Plan 会 drain 4 台 worker，其上正跑着其他工作包的活跃负载（bg6-dind-test、ua3-evict、t-ua9-*、jf-live 等）。单 control-plane＋并发工作包状态下做任何真升版都不合适。

**结论**：2.2 的「用 SUC 跑一次真升版」**本包判定不可行**，原因如上；可交付的实质成果是 §2.2-2.4 的缺陷定位＋一行修法＋实证。

### 2.6 观察项（非阻断）

- `system-upgrade-controller-56d65d5847-mtmns`：**restartCount=7**、lastState `Unknown`（exitCode 7）——控制器曾异常重启，现 Running；建议后续查一次 `kubectl describe pod`／事件历史确认原因（OOM？节点驱逐？），本包未深入（超出 2.2 清查范围）。

---

## 3. 验证摘要

| 验证点 | 方法 | 结果 |
|---|---|---|
| descheduler policy 已生效且执行 | ArgoCD Synced/Healthy＋CM 内容＋Job 日志（plugin 分类行） | ✅ |
| 0 逐出为预期行为 | 日志 `underutilized=0` → early-return 原文＋v0.37.0 源码路径 | ✅ |
| >70% 节点不触发逐出 | 全节点 84–98%（>80% over）仍 `totalEvicted=0`；70% 落于 appropriately 区间 | ✅ |
| 合成热负载不可行 | `bg5-hotprobe` → OutOfcpu 事件（used 2190/capacity 2000） | ✅（失败即证据） |
| 测试资源已清理 | `kubectl get pods,plans -A \| grep bg5` → 空 | ✅ |
| Plan 验证失败根因 | 集群 conditions＋`plan.go` 源码＋repo YAML 行号三方吻合 | ✅ |
| 一行修法有效 | 临时 Plan（仅 deleteEmptydirData）→ `Validated=True/PlanIsValid` | ✅（实证） |
| 同版本无 Job 为正常 | 临时 Plan Complete=True 且无 Job＋现有两 Plan 无 Job | ✅ |
| 真升版不可行 | 404×3（rke2 channel）＋版本相同＋Validated=False＋单 CP 风险 | ✅ |
| git repo 未被本包改动 | `git status`（仅他包未跟踪 PV/）、无 commit/push | ✅ |

**遗留给 owner**：(1) 1.51 DoD 口径修订或受控窗口演练（§1.6 三选项）；(2) 2.2 drain 一行 patch 套用时机（§2.4）；(3) SUC pod 7-restart 原因追查（§2.6）；(4) CA「0 ASGs」问题（影响 §1.4 选项 3）。
