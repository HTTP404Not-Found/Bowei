# WORKPKG-BZ：1.19a GNP 実測（canal Felix enforcement）＋WORKPKG-AW 問題 D 修訂回填

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 BZ）
> 環境：Lab RKE2 4 節點 v1.37.3+rke2r1，CNI＝rke2-canal（calico-node `rancher/hardened-calico:v3.33.1-build20261130`）
> 範圍：`docs/WORKPKG-BZ.md`（本檔，新檔）＋`lab/GNP-TEST.md`（新檔，完整実測記錄）＋`docs/WORKPKG-AW.md` 尾節修訂（追加，未删改原文）
> 測試資源：ns `gnp-bz-test`、GNP `t-bz-probe-deny`（已删）；未触碰其他 ns
> 关联：`docs/WORKPKG-BX.md`（T4–T7 机制验证）、`docs/WORKPKG-C.md` §8、`docs/WORKPKG-AW.md` 問題 D

## 1. 結論（先講）

1. **1.19a GNP 模板的 enforcement 在 lab 集群実測通過**（Phase A，faithful 算繪＋僅改 apiVersion）：
   - TCP 25／465／587 deny：baseline REACHABLE(0s) → apply 後 BLOCKED(5s timeout)×3 埠全部生效。
   - UDP 放大埠（1900 代表）deny：baseline 有 echo → apply 後 no-echo，生效。
   - **Allow 基準規則生效**：TCP 8080（不在 deny 清单）與 DNS（53）保持 REACHABLE——GNP 没有把选取 ns 的出站全挡。
   - IMDS net（169.254.0.0/16）deny：形态从 baseline 快速失败(0s)变为 DROP timeout(5s)——net-deny 生效的可区分信号（详见 §4.3）。
2. **chart 模板 apiVersion 与 lab 集群 CRD 群組不匹配（新发现，需回補 repo 决策）**：
   模板宣告 `projectcalico.org/v3`（標準 Calico），但本集群 canal chart 安装的 CRD 服务於
   `crd.projectcalico.org/v1`（`spec.group=crd.projectcalico.org`、`versions=v1`、managed-by Helm）。
   原样 apply 直接报 `no matches for kind "GlobalNetworkPolicy" in version "projectcalico.org/v3"`。
   BX 的 T4–T7 同样使用 `crd.projectcalico.org/v1`。本包以「仅改 apiVersion 一行」的可測版本完成実測；
   **正式環境（真 Calico）仍应用 `projectcalico.org/v3`**，故模板本身不算 bug，但需要「目标集群 CRD 群組探测／可配置」机制
   （建议：portal-api 注入或 values 加 `apiGroup` 栏位，见 §6 建议 1）。
3. **AW 問題 D 修訂已回填**（WORKPKG-AW.md 尾節「2026-12-16 BX/BZ 修訂註記」）：
   「canal 的 felix 不实作 Calico GNP」→「felix 实作 GNP enforcement（BX T4–T7＋BZ Phase A 双重実测）」；
   「IMDS 无 GNP 已 BLOCKED 无法区分」→ 部分修订：fast-fail vs DROP-timeout 形态差异可区分 net-deny 生效，
   但 IMDS 正向拦截净效果仍不可直接验证【不確定】。
4. **AW 問題 B（VAP tenant-image-source）现况更新**：validation 表示式已含逃生门
   `variables.ecrHost.contains('REPLACE')`，param ConfigMap 仍为佔位值 → 带 tenant 标签 ns 可建一般映像 pod
   （本包 bz-probe/bz-server/bz-client 实证）。faithful 模板的 `platform.hwyuan.uk/tenant` namespaceSelector 得以直接实测。
5. **felix 同步延迟实测**：本次 apply 后 t+37s 首次 probe 已 BLOCKED（BX 曾观察 15s 未生效；`FELIX_IPTABLESREFRESHINTERVAL=60`）。
   维持「量测前等 ≥60s」的操作建议。
6. **namespaceSelector 表示式語法实测可用**：模板【推定】栏位的 `platform.hwyuan.uk/tenant == 'bz-probe'`
   （含斜线/点标签键＋单引号值）API 接受且 felix 实际选中 pod 并 enforcement（REACHABLE→BLOCKED 即选中证据）。
   标准 Calico 预期同样可用【推定：未在真 Calico 上跑】。
7. **未完成项（API server 不可达，环境层）**：Phase B（deniedNets 注入 Pod CIDR variant）、Phase C（ingress deny）、
   ns `gnp-bz-test` 清理——07:03Z 起 `44.251.163.29:6443` TCP 封闭（同期其他子代理并发操作集群），
   重试中；恢复后补做。详见 §5 与 lab/GNP-TEST.md §5–8。

## 2. 執行步骤摘要

| 步骤 | 内容 | 结果 |
|---|---|---|
| 1 | 读 WORKPKG-BX／AW／C §8 | ✅（BX T4–T7 已验机制；AW 問題 D 为修订对象） |
| 2 | helm template 算绘 tenant chart GNP＋套用到 gnp-bz-test | ✅（apiVersion 需适配，见 §1.2；Phase A apply 成功） |
| 3 | probe pod 验 ingress/egress deny 与 allow | ✅ egress 全套（§4）；ingress 待 API 恢复（Phase C） |
| 4 | 记录结果（等 ≥65s felix 同步） | ✅ lab/GNP-TEST.md §3–4 |
| 5 | WORKPKG-AW.md 尾加修訂节 | ✅（追加，未删改原文） |
| 6 | 清理 ns | ⚠️ GNP 已删；ns 待 API 恢复（§5） |

## 3. 算繪输出（faithful，完整见 lab/GNP-TEST.md §1）

```
$ helm template gnp-bz-release . --set tenant=bz-probe -s templates/globalnetworkpolicy.yaml
apiVersion: projectcalico.org/v3          ← 与本集群 CRD 群組 crd.projectcalico.org/v1 不匹配（唯一改动点）
kind: GlobalNetworkPolicy
metadata:
  name: t-bz-probe-deny
spec:
  order: 100
  types: [Egress]
  namespaceSelector: "platform.hwyuan.uk/tenant == 'bz-probe'"
  egress:
    - action: Deny  → nets: 169.254.0.0/16
    - action: Deny  → TCP ports: 25, 465, 587
    - action: Deny  → UDP ports: 19, 123, 137, 138, 1900, 5353, 11211
    - action: Allow（基準）
```

## 4. 実測結果矩陣（Phase A；详细指令输出见 lab/GNP-TEST.md §3–4）

| # | 测试 | baseline（无 GNP） | GNP apply 后（t+73s） | 判定 |
|---|---|---|---|---|
| P1 | Allow 基準：TCP 8080 | REACHABLE 0s | REACHABLE 0s | ✅ allow 规则生效 |
| P2 | Deny TCP 25 | REACHABLE 0s | **BLOCKED 5s timeout** | ✅ |
| P3 | Deny TCP 465 | REACHABLE 0s | **BLOCKED 5s timeout** | ✅ |
| P3b | Deny TCP 587 | REACHABLE 0s | **BLOCKED 5s timeout** | ✅ |
| P4 | Deny net IMDS 169.254.169.254 | FAIL 0s（快速失败） | **FAIL 5s timeout（DROP 形态）** | ✅ 形态变化＝net-deny 生效信号；净拦截仍不可正向验证【不確定】 |
| P5 | Allow：DNS 53 | REACHABLE | REACHABLE | ✅ |
| P6 | Deny UDP 1900（放大埠） | echo [PING] | **no-echo** | ✅ |

方法论：`wget -T 5 -q -O /dev/null; rc=$?` 真实 exit code（BX 教训，不用 pipe 掩盖）；elapsed 区分 REACHABLE／DROP-timeout／fast-fail 三形态。

### 4.1 与 BX 的衔接
- BX T5–T7 证明「GNP 机制可行」；BZ Phase A 进一步证明「**1.19a 租户 chart 模板的实际算繪产物**在 lab 集群被 felix enforcement」——从机制层推进到模板层。
- BX 表「GNP deny-all 預設策略（租户層）：机制已験、部署未做」→ BZ 后更新为「模板算繪产物已部署并实測 enforcement（Phase A）」。

### 4.2 集群事实（供后续包引用）
- Calico CRD：22 个，群組 `crd.projectcalico.org/v1`（Helm／canal chart 安装，2026-12-15T19:31:26Z）。
- 无 calico-kube-controllers（BX §2）；felix 直接读 API 渲染。
- VAP `tenant-image-source`：逃生门生效（§1.4）。

### 4.3 IMDS 可区分性说明
AW/BX 记「IMDS 无 GNP 已 BLOCKED → 净效果不可区分」。BZ 观察：无 GNP 时 wget 为 **0s 快速失败**
（节点层拒绝，非 DROP）；有 GNP（deny 169.254.0.0/16）时变为 **5s timeout**（felix DROP 形态）。
两种失败形态不同 → net-deny 规则确实在 IMDS 路径上生效。但因 IMDS 服务本身拒绝无 token 请求，
「若没有 GNP，IMDS 是否真的完全可达」仍无法正向对照【不確定】；delete-GNP 回切验证（timeout→fast-fail）待 API 恢复补做。

## 5. 待处理事项（API server 不可达阻断）

- 07:03:30Z 起 API 端点 `44.251.163.29:6443` TCP 封闭（`kubectl get nodes` i/o timeout；curl connect=0）。
  同期集群有其他子代理并发操作（bs-restore-*、chart-bk-158 Terminating、system-upgrade、velero、monitoring 等）。
- 重试统计：07:06:34Z–07:18:31Z 共 12 次全失败（context deadline exceeded／Client.Timeout），07:18:36Z 最后一次确认仍 DOWN；背景重试迴圈已结束（本代理收尾时 kill）。
- 依「同一步骤失败 3 次即停手、标记待处理」规则：Phase B／C／清理标记待处理并移交。
- **移交清单（API 恢复后执行，详见 lab/GNP-TEST.md §5–8）**：
  1. Phase B：`--set-json 'calicoGlobalPolicy.deniedNets=["169.254.0.0/16","10.42.0.0/16"]'` 重算绘 variant
     （⚠️ 勿用 `--set 'deniedNets[1]=...'`——实测会使首项渲染为 null，API 拒绝），验证 Pod CIDR net-deny 对可达目标生效。
  2. Phase C：ingress deny test GNP（types: [Ingress]，Deny TCP 8080＋Allow 基準），验证 ingress 方向 enforcement。
  3. IMDS delete 回切验证（timeout→fast-fail）。
  4. **清理：`kubectl delete ns gnp-bz-test`**（bz-server／bz-client／bz-probe 仍在；GNP t-bz-probe-deny 已删、gnp-bz-var-deny 未建）。

## 6. 决策建议（供 WAI／后续工作包）

1. **chart apiVersion 适配**：tenant chart GNP 模板建议加 `calicoGlobalPolicy.apiGroup`（預設 `projectcalico.org`，
   version 預設 `v3`）由 portal-api 依目标集群注入；或部署前探测 CRD 群組。lab（crd.projectcalico.org/v1）与
   正式环境（projectcalico.org/v3）需求不同，硬编码任一方都会在一侧失败。
2. **helm 列表注入方式**：portal-api 注入 deniedNets 时用 `--set-json`（或 values 文件），避免 `--set 'list[i]='` 的 null 首项坑。
3. **WORKPKG-C §8／STATUS-MATRIX 回補建议**（本包范围外，移交）：「Calico NP／GNP CRD 可用＋enforcement」在 canal
   环境已双重实測（BX T4–T7、BZ Phase A）；1.19a 可从 BLOCKED 改「部分已验（enforcement 机制＋模板算繪产物；apiVersion 适配与 Phase B/C 待补）」。
4. **felix 同步等待**：维持 ≥60s 量测等待（本次 t+37s 已生效，但 BX 曾见 15s 未生效）。

## 7. 清理確認（截至撰写时）

- GNP `t-bz-probe-deny`：已删（07:02:24Z；`kubectl get globalnetworkpolicies.crd.projectcalico.org` → No resources found）。
- GNP `gnp-bz-var-deny`：未建立（apply 被 API 验证拒绝，无残留）。
- ns `gnp-bz-test`：仍在（待 API 恢复删除，§5.4）。
- 其他 ns／资源：未触碰（chart-bk-*、bs-*、velero、monitoring、demo 等均未动）。
- 无金鑰内容写入任何交付文件。