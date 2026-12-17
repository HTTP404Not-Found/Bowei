# WORKPKG-EB：清 BZ 殘留（gnp-bz-test ns）＋測試 ns 殘留盤點

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 EB）
> 環境：Lab RKE2 集群（API `44.251.163.29:6443` 已恢復，KUBECONFIG=`lab/kubeconfig.yaml`）
> 範圍：只刪 Kubernetes namespace（集群資源），**未刪除／搬移任何檔案**；本檔為新檔
> 关联：`docs/WORKPKG-BZ.md` §5.4（移交清理）、`lab/CLUSTER-CLEANUP.md` §3（WORKPKG-DP runbook 同一項目）、`docs/WORKPKG-BS.md`（bs-restore-* 已验收 🟢）、`docs/NEXT-ACTIONS.md` #2（img-compat 清理計画）

## 1. 結論（先講）

1. **ns `gnp-bz-test` 已删除**（BZ 移交項目，WORKPKG-BZ §5.4／CLUSTER-CLEANUP §3）：
   删除前含 bz-server／bz-client（Running）＋bz-probe（Completed）3 個 pod、無 GNP CR
   （`t-bz-probe-deny` BZ 已刪、`gnp-bz-var-deny` 未建）。`kubectl delete ns gnp-bz-test` →
   验证回 **NotFound**，无 finalizer 阻塞。
2. **bs-restore-demo／bs-restore-src 已一併删除**：WORKPKG-BS §二 已標 🟢 完成
   （`bs-restore-demo` 50/50 restored、`bs-restore-src-clean` Completed），屬已完成測試殘留，
   且在任務明示候選清單內。兩 ns 删除後均验证回 **NotFound**。
3. **chart-bk-\*、img-bu-\*、img-de-test：已不存在，無跨範圍殘留**。
   - `chart-bk-*`（含 BZ 期間觀測到的 chart-bk-158 Terminating）：ns 表無此類 ns。
   - `img-bu-test`（BU 包）：文件自記「測完已刪除」（IMG-COMPAT-2.md），集群確認無。
   - `img-de-test`：無。
   - 另查 PV／PVC／ClusterRole／ClusterRoleBinding 均無上述名稱殘留。
4. **其他測試候選 ns 盤點結果見 §3**：多数為「使用中／依指示保留」，未触碰；
   唯 `img-compat` 有 NEXT-ACTIONS #2（P0）的删除計画但未在本包明示清單，留待責任包執行（§4.1）。
5. `cd-ctl-net`（本包開始時 Terminating）已於期間自然消失（其他代理完成删除），非本包处理。

## 2. 執行與證據

| 步骤 | 指令／动作 | 结果 |
|---|---|---|
| 1 | 盘点 `kubectl get ns`＋gnp-bz-test 内容 | 3 pod（bz-server/bz-client Running、bz-probe Completed）、无 GNP；API 已恢复 |
| 2 | `kubectl delete ns gnp-bz-test --wait=false` | `namespace "gnp-bz-test" deleted` |
| 3 | `kubectl delete ns bs-restore-demo bs-restore-src --wait=false` | 两 ns deleted |
| 4 | 验证 `kubectl get ns gnp-bz-test bs-restore-demo bs-restore-src` | 全部 **NotFound**（07:27Z 前后） |
| 5 | 残留扫描：ns／PV／PVC／ClusterRole(Binding) grep `chart-bk\|img-bu\|img-de` | 全部无 |
| 6 | Terminating 卡住扫描 | 无 Terminating ns |

删除前快照（证据留存）：
- gnp-bz-test：`pod/bz-client 1/1 Running`、`pod/bz-server 1/1 Running`、`pod/bz-probe 0/1 Completed`。
- bs-restore-demo：nginx 3/3、whoami 2/2、whoami-loadgen 1/1 全 Running（BS restore 映射還原产物）。
- bs-restore-src：空（`bs-restore-src-clean` restore 验收后的 ns）。

## 3. 測試 ns 殘留清單（盘点时点 2026-12-16T07:28Z）

### 3.1 本包已删（3 個）

| ns | 性質 | 删除依据 |
|---|---|---|
| `gnp-bz-test` | BZ GNP 実測殘留 | WORKPKG-BZ §5.4 移交＋本包任務明示 |
| `bs-restore-demo` | BS restore 映射還原測試 | WORKPKG-BS §二 🟢 完成＋任務明示候選 |
| `bs-restore-src` | BS 干净重建測試 | 同上 |

### 3.2 已確認消失（无残留）

| ns | 備註 |
|---|---|
| `chart-bk-*`（含 chart-bk-158） | ns 已無；PV/PVC/ClusterRole 無殘留 |
| `img-bu-test` | IMG-COMPAT-2.md 自記「測完已刪除」，集群確認 |
| `img-de-test` | 無 |
| `cd-ctl-net` | 本包開始時 Terminating，期間由其他代理完成删除 |

### 3.3 保留（使用中／依指示保留／平台 ns）——未触碰

| ns | 狀態 | 保留理由 |
|---|---|---|
| `efs-cb-test` | 空（僅 default cm） | WORKPKG-CB §6 明示「ns、SC、PV、PVC、EFS、CSI driver 依指示保留」 |
| `img-compat` | busybox-sleep/memcached/mongo/postgres/redis Running | 不在本包明示清單；NEXT-ACTIONS #2（P0）有 `delete ns img-compat` 計画→§4.1 |
| `staging` | staging-nginx 1/1 Running | label `platform.hwyuan.uk/env=staging`、`part-of=hwyuan-staging`（06:55Z 建），平台 staging 環境，使用中 |
| `test-app` | whoami 2/2 Running | NLB-DNS-TEST／WORKPKG-BA/BN/BY 引用，可能為其他包使用中 |
| `recovery-test` | 空（僅 default cm） | CLUSTER-PLATFORM-INSTALL 最初 11 ns 之一，平台安裝基线 |
| `cert-demo` | deployment 0/0＋svc | 同上（平台 ns）；已縮成零副本，属可清但非測試殘留授权範圍 |
| `chart-pkg` | basic 2/2 Running | OPENCOST／WORKPKG-AW/AZ 引用，使用中 |
| `demo`／`site-demo`／`hwyuan-portal` 等 | 平台與展示负载 | 非測試殘留 |

### 3.4 关联资源说明（非残留、会自清或属 velero 包）

- Velero `bs-demo-backup`／`bs-src-backup`（TTL 24h）與兩個 restore CR 仍在 `velero` ns：
  TTL 到期自動清；若有人重跑 restore 會重建已删 ns——属預期行為，本包不动 velero 資源。
- `lab/CLUSTER-CLEANUP.md` §3（gnp-bz-test）已由本包完成，可勾銷；§1–2（Completed pod 清理）
  现状：全集群 Failed phase pod 僅 kube-system 1 個（DiskPressure 風暴已退），殘量极低。

## 4. 未解決事項／移交

1. **img-compat 删除未执行**：NEXT-ACTIONS.md #2（P0 #3）明列 `kubectl delete ns img-compat`，
   但不在本包任務明示清單，且 ns 內仍有 Running 负载（可能有其他包引用）。
   建议：由 NEXT-ACTIONS #2 责任包执行，或 WAI 确认无引用后本清单候补删除。
2. **cert-demo 縮零殘留**（deployment 0/0＋svc＋2 個舊 RS）：平台 ns 非測試殘留授权範圍，未动；如需清可由平台包处理。
3. 无其他 Terminating 卡住 ns；无 PV/PVC/ClusterRole 名稱殘留。
4. 本包未删除／搬移任何檔案；未写入任何金鑰内容。