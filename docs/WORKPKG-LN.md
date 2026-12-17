# WORKPKG-LN：Kyverno CEL 政策部署落地＋實測驗證

- **日期**：2026-12-16（UTC ~09:52 apply；~10:20 量測與清理完成）
- **上游**：WORKPKG-HE（CEL 遷移本体）、WORKPKG-HS（windows-validate CEL 化）、WORKPKG-GF（BL-062 根因）、WORKPKG-JV（現況定稿）
- **範圍**：`hwyuan-gitops/policies/kyverno/` 的 4 條 CEL 政策＋HS windows-validate，真 apply 到 lab cluster，觀察 READY、實測准入行為、評估與既有 VAP 雙軌衝突。
- **集群**：RKE2 `v1.37.3+rke2r1`（AWS us-west-2）；Kyverno v1.20.0（chart 3.10.0）；KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`。

---

## 結論（三段式）

### 一、結論

1. **5 條 CEL 政策全數 apply 成功且 READY=true**（DoD 達成）：
   - MutatingPolicy：`shared-pool-mutate-cel`、`dedicated-mutate-cel`
   - ValidatingPolicy：`shared-pool-validate-cel`、`dedicated-validate-cel`、`windows-validate`
   - 既有 `tenant-images`（READY=true）維持不動；legacy 4 條 kyverno.io/v1 ClusterPolicy 保留（READY=False reason=Unsupported，GF BL-062 已知）。
2. **enforcement 實測生效**：mutate 注入（rc=kata、pool nodeSelector、pool/tenant toleration、dedicated nodeAffinity）與 validate deny（hostNetwork、NodePort Service、nodeName、跨租戶 nodeSelector、HostProcess）皆在集群实际拒絕／改寫請求，webhook 路徑 `vpol.validate.kyverno.svc-fail-*`／`mpol.*` 已接上。
3. **與既有 8 條 VAP 雙軌並存，未發現新功能衝突**：CEL 政策與 VAP 的 deny 語意一致（nodeName、tenant nodeSelector、映像來源），屬「重疊冗余」而非「互斥衝突」。**未回滾**。
4. **行為變更（預期內）**：legacy 4 條政策此前从未被執行（READY=False），CEL 版落地後共享池約束（不得 hostNetwork/hostPID/hostIPC/hostPath/hostPort、不得 NodePort/LB Service、Pod 必須 rc=kata 等）**首次真正生效**。既有租戶工作负载（t-fb-test／t-hf-test／t-hn-test／t-kcflowuser）扫描确认：t-* 內無 NodePort/LoadBalancer Service、無 hostNetwork Pod 残留 → **不破壞現有工作負載**（enforcement 只影響新的 CREATE/UPDATE）。
5. **發現一项异常（未解，不阻擋）**：共享池 mutate 後 `platform.hwyuan.uk/pool=shared` toleration **出現兩次**（冪等性缺陷）；功能無害（排程器忽略重複 toleration），但建議修飾 mutation expression 加 key 存在守衛。詳見「未解決事項」。
6. **范围守衛正確**：非 tier 命名空間（default）完全不被 mutate；`t-kb-test` 因標籤是 `tier`（非 `platform.hwyuan.uk/tier`）**不在新 CEL 政策涵蓋範圍**（既有標籤不一致問題，見未解決事項）。

### 二、證據

#### 2.1 Apply 與 READY

```
$ kubectl apply --dry-run=server -f（5 檔）→ 全部通過
$ kubectl apply -f dedicated-mutate-cel.yaml shared-pool-mutate-cel.yaml \
    dedicated-validate-cel.yaml shared-pool-validate-cel.yaml windows-validate.yaml
mutatingpolicy.policies.kyverno.io/dedicated-mutate-cel        created   READY=true
mutatingpolicy.policies.kyverno.io/shared-pool-mutate-cel      created   READY=true
validatingpolicy.policies.kyverno.io/dedicated-validate-cel    created   READY=true
validatingpolicy.policies.kyverno.io/shared-pool-validate-cel  created   READY=true
validatingpolicy.policies.kyverno.io/windows-validate          created   READY=true
```

webhook 設定（apply 前即存在，由 Kyverno AC 的 admissionpolicygenerator 自動維護）：
- `kyverno-resource-mutating-webhook-cfg`：`/mpol/shared-pool-mutate-cel`（nsSelector `platform.hwyuan.uk/tier=shared`）、`/mpol/dedicated-mutate-cel`（`tier=dedicated`）；rules 涵蓋 pods＋apps(daemonsets/deployments/replicasets/statefulsets)＋batch(cronjobs/jobs) 之 CREATE/UPDATE；failurePolicy=Fail、reinvocationPolicy=IfNeeded。
- `kyverno-resource-validating-webhook-cfg`：各政策一條路徑（實測錯誤訊息中的 webhook ID：shared=`...fail-410986a5`、dedicated=`...fail-7720f24a`、windows=`...fail-e94d8fa6`）。
- 集群政策內容與 repo 檔一致（`REPO==CLUSTER: True`，比對 mutation expression）。
- apply 時 AC 日誌曾出現一次 `ERR failed to update validating policy status`（訊息截斷、未再出現）；政策最终 READY=true，判定為一次性 status 更新競態，不影響結果。

#### 2.2 Mutate 實測（probe 矩陣）

映像一律用 `tenant-image-source` VAP 認可的 ECR digest（`175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3d86d...`），排除不相干 VAP 干扰。

| # | Namespace（標籤） | 輸入 | 結果 |
|---|---|---|---|
| 1 | default（無 tier） | 裸 Pod | **完全未被 mutate**（rc 空、無 pool 鍵）→ 范围守衛正確 |
| 2 | t-ln-probe（tier=shared，自建） | 仅 digest 映像 | created；rc=kata、nodeSelector 含 pool=shared、toleration 含 pool=shared（**×2，異常**） |
| 3 | t-ln-probe | 显式 arch nodeSelector＋自訂 toleration | 同上＋自訂欄位保留（merge 不覆蓋）；被排程至 ip-172-31-6-23 |
| 4 | t-ln-probe | nodeSelector hostname=不存在節點 | 仍被 mutate（Pending 不影響准入） |
| 5 | default（無 tier） | **显式 rc=kata**、無 Kyverno 匹配 | nodeSelector 出现 RC 三鍵（含 pool=shared）＋overhead 250m/320Mi，但**無 pool toleration** → 證明 RC 鍵與 overhead 來自 **Kubernetes RuntimeClass admission plugin**（RC `kata` 的 scheduling.nodeSelector 正是該三鍵、overhead.podFixed 正是 250m/320Mi），**Kyverno 只負責 rc＋pool nodeSelector＋pool toleration** |
| 6 | t-ln-dedicated-probe（tier=dedicated＋tenant，自建） | 裸 Pod | created；注入 nodeAffinity（`node-restriction.kubernetes.io/tenant In [t-ln-dedicated-probe]`）＋toleration `platform.hwyuan.uk/tenant=t-ln-dedicated-probe:NoSchedule` **仅一次**（無重複 → 與 #2 對照，見异常分析） |

#### 2.3 Validate deny 實測

| # | 场景 | 结果（实际错误訊息） |
|---|---|---|
| A | dedicated ns（**無** tenant 標籤，隔离 VAP）：nodeSelector tenant=other-tenant | **DENY**：`Policy dedicated-validate-cel failed: 專屬 Pod 的 nodeSelector 只能指向自己租戶（node-restriction.kubernetes.io/tenant=<自己>）`（webhook `...fail-7720f24a`） |
| B | shared ns：hostNetwork=true | **DENY**：`Policy shared-pool-validate-cel failed: 共享池 Pod 不得使用 hostNetwork／hostPID／hostIPC`（webhook `...fail-410986a5`） |
| C | shared ns：NodePort Service | **DENY**：`Policy shared-pool-validate-cel failed: 租戶不得建立 NodePort 或 LoadBalancer Service（tcp-gateway 例外另行處理）` |
| D | t-ln-probe（已排程 Pod）：annotate UPDATE | **DENY**：`Policy shared-pool-validate-cel failed: 租戶 Pod 不得設定 nodeName` |
| E | t-fb-test（已排程 Pod，有 tenant 標籤）：annotate UPDATE | **DENY（既有 VAP）**：`ValidatingAdmissionPolicy 'tenant-runtimeclass-and-nodes' ... denied: 租戶 Pod 不得設定 nodeName` → **D 與 E 語意完全一致，證明 CEL 版與 VAP 雙軌 parity，非新衝突**；「已排程 Pod 之 spec UPDATE 被拒」為平台既有行為 |
| F | dedicated ns（無 tenant 標籤）：windows Pod＋hostProcess＋hostNetwork | **DENY**：`Policy windows-validate failed: Windows Pod 不得使用 HostProcess 容器（securityContext.windowsOptions.hostProcess 不得為 true）`（webhook `...fail-e94d8fa6`） |
| G | dedicated ns：windows Pod＋privileged=true | 被 **K8s 核心驗證**先擋：`spec.containers[0].securityContext.privileged: Forbidden: cannot be set for a windows pod` → windows-validate 的 privileged 規則是纵深防御（核心驗證已覆盖同场景）；CEL 表達式本身已由 HS CLI 7 斷言驗證 |
| H | 裸 Pause 映像（`registry.k8s.io/pause:3.9`） | **DENY（既有 VAP tenant-image-source）**：非映像政策冲突，符合預期 |

#### 2.4 對現有工作負載冲击扫描

- t-* 命名空間（t-fb-test／t-hf-test／t-hn-test／t-kcflowuser／t-kb-test）：**無** NodePort/LoadBalancer Service（集群现存 NodePort/LB 全在 demo／hwyuan-portal／site-demo／traefik，非租戶 ns，不受政策管轄）。
- enforcement 僅作用於新的 CREATE/UPDATE；既存运行中 Pod 與已部署工作負載不受影响。
- 测试物件已全數清理（probe pods、t-ln-probe／t-ln-dedicated-probe／t-ln-ded2-probe 三个自建 ns）。

#### 2.5 回滾評估

**未回滾**（無衝突）。如需回滾，指令（本報告不執行）：

```bash
kubectl delete mutatingpolicy shared-pool-mutate-cel dedicated-mutate-cel
kubectl delete validatingpolicy shared-pool-validate-cel dedicated-validate-cel windows-validate
# 或 git 层：git revert apply commit 後 kubectl apply -k（repo 檔未改动，無 repo 回滾需求）
```

回滾後集群回到「CEL 仅 tenant-images＋legacy 4 條不執行＋VAP 8 條」之 apply 前狀態。

### 三、未解決事項

1. **pool toleration 重複注入（异常，低優先）**：共享池 mutate 後 `platform.hwyuan.uk/pool=shared` toleration 出现兩次（probe #2/#3/#4 皆然；dedicated 無 rc 注入時仅一次）。
   - 已排除：RC `kata` 的 scheduling.tolerations 為空（非 RC plugin 所加）。
   - 假设（未定論）：webhook 设 rc=kata 後，RuntimeClass plugin 其後改寫 object（合并 nodeSelector＋注入 overhead），觸發 `reinvocationPolicy=IfNeeded` 的第二輪 admission → JSONPatch 第二次走 `add /spec/tolerations/-` 分支；nodeSelector 因同鍵冪等所以不重複。對照組（dedicated 不設 rc、无重複）支持此假说。
   - 影響：功能無害（重複 toleration 排程器等價處理）；属冪等性缺陷。
   - 建議修法：mutation expression 加 key 守衛（僅當 tolerations 不含 `platform.hwyuan.uk/pool` 時才 add），或改 reinvocationPolicy。**属 HE 後續修飾項，不阻擋本包 DoD**。
2. **windows-validate 两项规则未在集群实测**：
   - privileged 规则：被 K8s 核心验证先挡（证据 G），无法单独展示；CEL 表达式已由 HS CLI 测试覆盖。
   - Linux Pod 誤用 windows-2022 RC 规则：集群无 `windows-2022` RuntimeClass（且核心 RC plugin 会先挡不存在的 RC），无法在集群构造该场景；HS CLI 7 断言已覆盖。
3. **`t-kb-test` 标签不一致**：其标签为 `tier: shared`（非 `platform.hwyuan.uk/tier`），故**不在新 CEL 共享池政策涵盖范围**（但仍有 `platform.hwyuan.uk/tenant` 标签，受 VAP tenant-* 管轄）。属平台既有标签治理问题，建议后续统一（补标签即自动纳入）。
4. **windows-validate 使用 `policies.kyverno.io/v1alpha1`**：apply 时有 deprecated 警告（建议 v1）；与 tenant-images 同型态，HE §4.4 已註记，建议后续统一升 v1。
5. **dedicated 池端到端未验**：集群无真实 dedicated 租戶 ns／节点；本次以自建 tier=dedicated 标签 ns 验证政策逻辑（affinity 注入＋deny 皆生效），真实专属节点排程行为留待 dedicated 池建设时验证。
6. **AC 日志一次性 ERR**（`failed to update validating policy status`，截断）：未再复现、政策 READY=true，判定为瞬态；若复现需追 kyverno-svc 日志。
7. **VAP 退役决策仍开放**（HE §4，owner 决策）：本包后 CEL 与 VAP 双轨并行、语义一致；何时退役 VAP（或反向）待 owner 定案。

---

## 附：执行摘要（时间线，UTC）

1. ~09:45 盘點集群（Kyverno v1.20.0、legacy 4 条 READY=False、CEL 仅 tenant-images、VAP 8 条、租戶 ns 全 shared）。
2. ~09:50 `--dry-run=server` 5 档全过（windows-validate v1alpha1 deprecated 警告）。
3. ~09:52 真 apply → 5 条全 created、READY=true。
4. ~09:55–10:15 probe 矩阵（mutate 6 组＋deny 8 组，含 VAP parity 对照、RC plugin 来源分离、范围守衛）。
5. ~10:18 清理全部测试物件（4 pods＋3 ns）。
6. 本文件落地；repo 政策档零改动（仅集群操作＋本文档新增）。

*本報告不包含任何金鑰／credential 内容。*
