# WORKPKG-IG — 2.12 staging 驗收＋2.11 Argo CD 效能評估

- **日期**：2026-12-16（CST）
- **範圍**：覆核 CK 的 staging 交付（任務 2.12）并補 DoD 差距；讀取 2.11 plan（`plan/docs/tasks.md` L322–323）並對 Argo CD 調校做實測型評估；本文件為唯一交付物。
- **限制遵守聲明**：未刪除／搬移任何檔案（僅新增本文件；terraform 驗證為唯讀 plan，未改 `hwyuan-infra/` 任何檔案、未 apply）；未寫入任何金鑰、密碼或权杖；同一步驟失敗未超過 3 次。

---

## 一、結論（TL;DR）

1. **2.12 staging 驗收：通過**。CK 交付的 `staging` namespace 實際健康：pod 1/1 Running、HTTP 可respond、`kubectl diff -k` 零漂移、Kyverno 政策不匹配 staging、資源極小（10m CPU／32Mi）。DoD 三項中兩項（staging ns＋最小部署、驗證存活）✅。
2. **2.12 DoD 差距「同一套 Terraform 以變數產生 staging」：部分補上**。實測 `terraform plan -var 'name_prefix=hwyuan-staging'`（`hwyuan-infra/terraform/lab/`）**exit 0：28 to add, 0 to change, 0 to destroy**，outputs 全部帶 `hwyuan-staging-` 前綴（如 `hwyuan-staging-etcd-snapshot`、`hwyuan-staging-loki`）——證明**同一套 Terraform 确实可以變數驅動產生 staging 資源（plan 層級）**。但 (a) 尚無專用 `env` variable／`locals` 命名層（僅靠既有 `name_prefix`）、(b) 無獨立 state 隔離、(c) **未 apply**（Lab 限制：無 state backend、STS 憑證撤銷、額度——见 `docs/IAC-STATE.md` 與 `docs/NEXT-ACTIONS.md` #18 風險註記）。判定：**仍為「部分」，但差距已從「完全未做」收窄為「plan 級驗證完成、apply 待正式帳號」**。
3. **2.11 Argo CD 效能：評估完成（含多處事實修正），壓測未做、维持「部分」**。Argo CD v2.13.3 已安裝且 idle 健康（controller 2m CPU／24Mi），但 **0 個 Application**——根因是 GitOps repo 根本不存在（`bootstrap/root-app.yaml` 的 repoURL 是 `REPLACE_OWNER` placeholder；Gitea `code.hwyuan.uk` 匿名搜尋 0 個 repo；`hwyuan-gitops/` 不是 git repo）。2,000 App 壓測的前置（Git 來源）未就緒，且 Lab 5×(2 vCPU／8GB) 集群（控制面記憶體已 68%）下，瓶頸大概率先是 etcd／apiserver【推定】。
4. **WORKPKG-W 評估文件（`docs/evaluations/argocd-performance.md`）的 sharding 描述與 v2.13 實情不符**，本包已修正（見 §四.3）。單集群 Lab 環境中 sharding 不是正確槓桿；正確槓桿是 processors／repo-server 並行度（見 §四.4）。

---

## 二、2.12 staging 驗收實測（KUBECONFIG=lab/kubeconfig.yaml）

### 2.1 驗收結果（全部實測）

| 檢查項 | 結果 | 證據 |
|---|---|---|
| namespace 存在 | ✅ | `kubectl get ns staging`，label `platform.hwyuan.uk/env=staging` |
| pod 存活 | ✅ | `staging-nginx-69b877c45-5fvdc` 1/1 Running；`kubectl exec ... wget -qO- http://localhost/` 回傳 nginx welcome HTML |
| Deployment 就緒 | ✅ | Available=True、Progressing=True、1/1 available |
| Service | ✅ | ClusterIP 10.43.217.113:80/TCP |
| manifest 零漂移 | ✅ | `kubectl diff -k platform/staging/` exit 0（無輸出） |
| Kyverno 不相斥 | ✅ | 4 條 ClusterPolicy（shared-pool／dedicated × validate／mutate）仅 match `t-*` ns＋`platform.hwyuan.uk/tier` 标签 → staging 不受影響 |
| 資源極小（staging 不擴張約束） | ✅ | requests 10m/32Mi、limits 100m/64Mi；`kubectl top` 實測 1m/9Mi |
| NetworkPolicy | 無 | staging 無 NetworkPolicy（不阻擋，亦無隔離；列為後續選項） |

### 2.2 RESTARTS=1 歸因（CK 未解决事項之一，本包結清）

- pod Last State：Terminated、**Exit Code 255、Reason Unknown**，15:19:40 +0800 結束、15:19:57 重启。
- 節點事件：`ip-172-31-38-199`（worker-1）有 **Rebooted** 事件（boot id `dca08d49-…`，約 15:20 CST）；控制節點同期 NodeNotReady；各節點 kube-proxy pod 仅 31–34m。
- **判定：集群級重啟事件（節點 reboot）所致，非 staging manifest 缺陷**。佐證：`kubectl diff` 零漂移、重啟後 pod 立即恢复 Running 且 HTTP 正常。CK 文件所述「pod 存活」驗收结论成立。

### 2.3 DoD 差距補做：Terraform 變數化驗證（唯讀，未改檔、未 apply）

DoD 原文（`plan/docs/tasks.md` L324–325）：「**同一套 Terraform 以變數產生 staging**」。CK 当时走 `kubectl apply -k` 替代路徑，此項記 ❌。

本包实測（`hwyuan-infra/terraform/lab/`，AWS_PROFILE=hwyuan）：

```
terraform validate            → 通過（.terraform 已 init，providers 已快取）
terraform plan -no-color \
  -var 'name_prefix=hwyuan-staging' \
  -out=/tmp/ig-staging-plan.tfplan
→ exit 0
→ Plan: 28 to add, 0 to change, 0 to destroy
→ Outputs 带 staging 前綴：
  s3_etcd_snapshot_bucket = "hwyuan-staging-etcd-snapshot"
  s3_logs_bucket         = "hwyuan-staging-lab-logs"
  s3_loki_bucket         = "hwyuan-staging-loki"
```

**结论**：`lab/` 根模組的資源命名已全數經 `var.name_prefix` 參數化（`variables.tf` 含 `name_prefix`、`region`、`subnet_ids`、`db_instance_class` 等 9 個变數；grep 全 `*.tf` 无 `staging`／`env`／`environment` 硬編碼命中）→ **同一套 Terraform 以變數產生 staging 在 plan 層級成立**。

**剩余差距（诚实标记）**：
- 无專用 `env` variable／`locals` 環境命名層——staging-env.md §3 設想的「env 變數差異表（節點數、机型、域名…）」未落地；目前僅前綴切換，節點規模類資源不在 `lab/` 模組内（Lab 節點為 CLI 建立，见 `docs/IAC-STATE.md`）。
- 無 state 隔離：`versions.tf` backend "s3" 区块保持註解；目標 bucket `hwyuan-tfstate-175827184138` 未建（`TFSTATE.md`）；Terraform 从未 apply、无 .tfstate。
- **未 apply**（刻意）：Learner Lab 限制（STS 凭證 explicit deny、无 IAM role 权限、額度）＋ apply 會與 CLI 建立的實際資源衝突（`IAC-STATE.md`）。plan 档已存 `/tmp/ig-staging-plan.tfplan`（暫檔，可重產生）。

**2.12 DoD 判定**：三項中——staging ns＋最小部署 ✅（CK，本包複核通過）；驗證存活 ✅（CK＋本包 §2.1–2.2）；「同一套 Terraform 以變數產生 staging」**plan 級 ✅／apply 級 ❌（Lab 限制，移交正式帳號，见 §六 IG-3）**。矩阵状态维持「部分」，但偏差描述建議更新為：「Terraform 變數化已 plan 級驗證（name_prefix=hwyuan-staging，28 add）；apply 與 state 隔離待正式帳號」。

---

## 三、2.11 現況實測（Argo CD）

DoD 原文（L322–323）：「2,000 個測試 Application 壓測；必要時開 controller sharding」`[待實測]`。

### 3.1 安裝與版本

- Argo CD **v2.13.3**（`quay.io/argoproj/argocd:v2.13.3`），argocd ns 已運行 ~3.5h；6 Deployment＋1 StatefulSet 全 1/1（controller 為 **StatefulSet**，非 Deployment）。
- 来源：`hwyuan-gitops/platform/argocd/install.yaml`（helm template 渲染，DO NOT EDIT）；`lab/ARGOCD-BOOTSTRAP.md` 聲称「尚未執行」已过时。
- AppProject：`default`、`tenants` 存在。

### 3.2 关键配置實測（調校基線）

| 項目 | 實測值 | 备注 |
|---|---|---|
| controller 副本 | StatefulSet replicas=1；`ARGOCD_CONTROLLER_REPLICAS=1` | 單副本 |
| controller resources | `{}`（无 requests／limits） | **OOM 风险**：节点仅 8GB，控制面已 68% |
| status-processors | 20（`--help` 預設） | `argocd-cmd-params-cm` 为空 → 全預設 |
| operation-processors | 10（預設） | 同上 |
| app-resync | 180s（預設） | |
| sharding-method | `legacy`（預設；可選 round-robin／consistent-hashing） | `ARGOCD_CONTROLLER_SHARDING_ALGORITHM` 空 |
| kubectl-parallelism-limit | 20（預設） | |
| repo-server 副本／resources | 1／`{}` | |
| repo-server parallelismlimit | 未設定（env `ARGOCD_REPO_SERVER_PARALLELISM_LIMIT` 空；help：「Any value less than 1 means no limit」→ 现行为无上限【自 help 文本推定】） | |
| argocd-cm／argocd-cmd-params-cm | data 空 | 无任何覆寫 |
| Redis | 單实例 deployment（非 HA） | |
| Application／ApplicationSet | **0／0** | root-app 从未生效 |
| Prometheus 抓取 argocd metrics | **无**（ServiceMonitor 比對 argo = 0 筆；`argocd-metrics` svc 8082 存在但未被抓取） | 壓測前须补 |
| idle 用量 | controller 2m/24Mi、repo-server 1m/37Mi、server 1m/25Mi、redis 3m/10Mi | 基線极低 |
| controller 日志 | 仅 07:20:43 UTC（=15:20 CST，节点重啟窗口）的 reflector `dial tcp 10.43.0.1:443: i/o timeout` 瞬時錯誤；当前日志干净（每 10m 一條 GC 行，Alloc ~12MB） | 已自愈，与 §2.2 同一事件 |

### 3.3 集群承載面（壓測可行性）

- 5 節點全 Ready：control（t3.large，`i-089739bd5c907ece9`）＋ worker-1/2/3（t3.large）＋ worker-kvm（m8i.large，`i-0eacd984ee9376403`）；每節點 2 vCPU／~8GB。
- `kubectl top nodes`：control **39% CPU／68% 記憶體**（最高）、worker-3 22%/39%、worker-1 20%/42%、worker-2 17%/43%、kvm 8%/18%。
- etcd 68m/114Mi、apiserver 279m/1833Mi（control 節點）。
- **判定【推定】**：2,000 App（各含 status／tree watch）会让 etcd／apiserver 与 control 節點記憶體先成为瓶頸；xlarge 被 explicit deny（無法直覺擴節點）。壓測前必须：先接 Git 來源、先补 metrics 抓取、建议縮规模（500 App）或移到正式帳號。

---

## 四、2.11 Argo CD 調校評估（對 `docs/evaluations/argocd-performance.md` 的修正與落地建議）

### 4.1 W 文件假設 vs 實測（逐項核對）

| W 文件（v0.1，全【推定】） | 實測修正 |
|---|---|
| 「Argo CD 未安裝、版本不确定」 | **已安裝 v2.13.3**（3.5h）；假設過时 |
| 「叢集 API timeout」阻塞 | 已恢复；仅重啟窗口瞬時錯誤（§3.2） |
| ApplicationSet matrix generator 产生 2,000 App 分散 stress-ns-0…19 | 方向可行，但**前置未就緒**：Git repo 不存在（§五） |
| 判定門檻：2,000 App 全量 sync＜30 min；稳態变更 P95＜60s；controller 記憶體＜4GiB | 保留为目標，仍標【推定·未實測】 |

### 4.2 壓測前置缺口（實測确认，全部阻塞 DoD）

1. **Git 來源不存在**：`bootstrap/root-app.yaml` 与 `applicationset-platform.yaml` 的 repoURL 皆為 `https://github.com/REPLACE_OWNER/hwyuan-gitops.git`（placeholder）；Gitea 匿名 repo 搜尋回 `[]`；`hwyuan-gitops/` 無 `.git`。→ 0 Application 的直接根因。
2. **壓測用 dummy repo 未建**（W 文件步驟 1）。
3. **metrics 未接入 Prometheus**（無 argocd ServiceMonitor）→ 壓測數據無從采集；`argocd-metrics:8082` 经 apiserver proxy 抓取曾 timeout（90s），建议改 ServiceMonitor 或 port-forward。
4. **集群容量**：§3.3。

### 4.3 sharding 事實修正（重要）

W 文件写「`ARGOCD_CONTROLLER_SHARDING=true`＋對 Application 打 `sharding-key` label」——**與 v2.13 實情不符**：
- v2.13 的 sharding 是**以叢集（cluster）為單位**：多副本 controller（`ARGOCD_CONTROLLER_REPLICAS`）＋ cluster secret 的 shard assignment＋`--sharding-method`（legacy／round-robin／consistent-hashing）；tree 大小用 `ARGOCD_APPLICATION_TREE_SHARD_SIZE`（官方 HA 篇）；2.13 另有 dynamic-cluster-distribution（controller 建 `argocd-app-controller-shard-cm` 存映射）。
- **上游 v2.13 不存在 per-Application 的 `sharding-key` label 机制**（未見於官方文件与 `--help` 輸出）。
- **本 Lab 為單集群（in-cluster）→ sharding 没有可分配的第二个 shard，不是正確槓桿**。DoD 中「必要時開 controller sharding」在單集群前提下应判定為「不需要／不適用」，除非未来接入多叢集。

### 4.4 建議調校順序（單集群、壓測就绪後執行；數值依据官方 HA 文件 ~1,000-app 指引）

1. **processors**：`--status-processors` 20→**50**、`--operation-processors` 10→**25**（經 `argocd-cmd-params-cm`，不动 install.yaml）。
2. **repo-server**：replicas 1→**2**＋設 `ARGOCD_REPO_SERVER_PARALLELISM_LIMIT`（建議先 10–20，观測再调）；当前无上限反而可能在 2,000 App 時對 Git 來源造成風暴。
3. **資源邊界**：给 controller／repo-server 加 requests／limits（現為 `{}`；建議 controller requests 500m/1Gi、limits 2 vCPU/4Gi，配合＜4GiB 門檻）。
4. **Redis**：單实例 → 壓測规模大時評估 redis-ha（官方 HA 篇）。
5. **sharding**：仅在多叢集场景启用（§4.3）。
6. 每步变更後量測：app sync 时长、`argocd_app_*` metrics、controller RSS、etcd DB size。

### 4.5 2.11 判定

**維持「部分」**：評估（含修正）完成 ✅；「2,000 App 壓測」❌ 未做，阻塞原因已实測定位（§4.2），移交 §六 IG-1→IG-2 序列。「必要時開 controller sharding」在單集群 Lab 判定為不適用（§4.3）。

---

## 五、交付清單（本包）

| # | 交付物 | 状态 |
|---|---|---|
| 1 | `docs/WORKPKG-IG.md`（本文件） | ✅ 新增 |
| 2 | 2.12 staging 驗收實測＋重啟歸因（§二） | ✅ |
| 3 | Terraform 變數化 plan 級驗證（§2.3，唯讀；plan 暫檔 `/tmp/ig-staging-plan.tfplan`） | ✅ |
| 4 | 2.11 Argo CD 實測基線＋W 文件修正＋調校建議（§三、四） | ✅ |

未修改：`hwyuan-infra/`（仅 plan）、`hwyuan-gitops/`、集群资源（仅读取；staging ns 健康无需变更）。

---

## 六、未解決事項／移交工作包（依「加速、拆大包、最多 20 agent」規則）

- **IG-1（前置，解鎖 2.11 與 2.12-ArgoCD纳管）**：建 GitOps repo——在 Gitea（`code.hwyuan.uk`）建立 `hwyuan-gitops` repo、把本機目录 push、替換 `bootstrap/*.yaml` 的 `REPLACE_OWNER` placeholder、apply root-app＋applicationset-platform；顺带把 `platform/staging/` 纳入 ApplicationSet（CK 未解决事项 5）。预估 ≥50 呼叫（含 Gitea token／权限、首次 sync 验证）。
- **IG-2（2.11 壓測本体，依赖 IG-1）**：建 dummy stress repo＋ApplicationSet generator；**建议先 500 App 缩规模压测**（Lab 容量，§3.3），按 §4.4 顺序调校并采集 metrics；需先补 argocd ServiceMonitor。若缩规模仍不过 → 记录「Lab 容量不足，转正式帐号重测」证据。
- **IG-3（2.12 apply 级收尾，正式帳號）**：`env` variable＋`locals` 命名層、S3 backend state 隔離（建 `hwyuan-tfstate-175827184138`）、在正式帳號 apply staging 变體；Lab 侧维持 plan 級验证为结案证据。对应 `NEXT-ACTIONS.md` #18。
- **IG-4（小项，可并入 IG-1）**：修正过时文件——`lab/ARGOCD-BOOTSTRAP.md`（称「尚未執行」但 Argo CD 已装 3.5h）；`docs/evaluations/argocd-performance.md` 补 §4.3 修正註記（不重写，由主流程决定）。
- **待人工**：Gitea 建仓权限／token（不写入本文件）；staging 是否加 NetworkPolicy（决策项，CK 未决）。

---

## 七、證據附錄（關鍵指令與輸出摘要）

```
# staging 验收
kubectl -n staging get pod,svc,deploy            → 1/1 Running; ClusterIP 10.43.217.113:80; 1/1 available
kubectl -n staging exec deploy/staging-nginx -- wget -qO- http://localhost/  → nginx welcome HTML
kubectl diff -k platform/staging/                → exit 0（零漂移）
kubectl get clusterpolicy                        → 4 条，match 仅 t-* ns
kubectl -n staging get pod ... -o jsonpath (lastState) → Exit 255 / Unknown @15:19:40; node Rebooted event ~15:20

# Terraform（唯读）
cd hwyuan-infra/terraform/lab && terraform validate                    → 通過
terraform plan -var 'name_prefix=hwyuan-staging' -out=/tmp/ig-staging-plan.tfplan
→ exit 0; Plan: 28 to add, 0 to change, 0 to destroy
→ s3_etcd_snapshot_bucket="hwyuan-staging-etcd-snapshot" 等前缀输出

# Argo CD 基线
kubectl -n argocd get sts,deploy,app,appset,appproject   → controller sts replicas=1; 0 Application; 0 ApplicationSet
kubectl -n argocd get sts argocd-application-controller -o jsonpath (env/args/resources)
→ resources={}; ARGOCD_CONTROLLER_REPLICAS=1; SHARDING_ALGORITHM 空; args 全預設(processors 20/10, resync 180, sharding legacy)
kubectl -n argocd top pod   → controller 2m/24Mi; repo-server 1m/37Mi
kubectl top nodes           → control 39%/68%（最高）; 5 节点 2vCPU/8GB
kubectl get servicemonitor -A | grep -ci argo → 0
kubectl -n argocd logs argocd-application-controller-0 | grep -i error → 仅 07:20:43Z 重启窗口 reflector timeout（已自愈）
curl -s https://code.hwyuan.uk/api/v1/repos/search → []（0 repo）
grep -rn "REPLACE_OWNER" hwyuan-gitops/bootstrap/ → root-app.yaml、applicationset-platform.yaml 命中
ls hwyuan-gitops/.git → 不存在（非 git repo）
```

*文件狀態標記慣依循 BACKLOG §四.3：【未實測】【推定】【不確定】引用時不得升級為定論。本包所有實測值皆来自上方指令輸出。*
