# WORKPKG-HK：0.25／1.15 Calico vs canal 決策評估

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 HK）
> 範圍：`docs/WORKPKG-HK.md`（本檔，新檔）。只讀評估，未改動任何既有檔案、未触碰集群資源。
> 環境：Lab RKE2 4＋1 節點 v1.37.3+rke2r1，CNI＝**rke2-canal 3.33.108-build20261130**
> 關聯：`docs/WORKPKG-BX.md`（GNP 実測 T0–T7）、`docs/WORKPKG-BZ.md`（模板層 Phase A＋apiGroup 發現）、
> `docs/WORKPKG-ED.md`（chart apiGroup 可配置）、`docs/RKE2-FINAL-DECISION.md` §4（CNI 偏差定案）、
> `plan/docs/tasks.md` 0.25／1.15

## 1. 結論（先講）

1. **Lab（0.25）：不換 Calico，維持 canal＋偏差定案**。
   - 0.25 的 NetworkPolicy 需求（deny-all 隔離、Calico NP、GNP）**已被 canal 內嵌 Felix 全部覆盖且双重実測通過**（BX T4–T7、BZ Phase A）；換 Calico 在政策功能上是**零增益**。
   - Calico 專屬三項（`vxlanMode: Always`、MTU 8951、WireGuard 加密）在 Lab **本来就不可験**（無 WireGuard、canal backend=none）， reinstall 也验不到正式環境的形态——维持 RKE2-FINAL-DECISION §4「Lab 接受偏差、正式環境上 Calico」。
   - 重装属破坏性操作（drain＋换 CNI binary＋重建節點池），且集群正有多個子代理并发使用（15 個 K8s NP、argocd、租户測試 ns 在跑）——**風險遠大於收益**。
2. **正式環境（含 1.15 依賴的租户層）：维持 rke2-calico＋WireGuard＋MTU 8951 定案，迁移风险已被 ED 解除**。
   - BZ 发现的 apiVersion 不匹配（canal＝`crd.projectcalico.org/v1`、真 Calico＝`projectcalico.org/v3`）已由 ED 的 `calicoGlobalPolicy.apiGroup` 可配置机制解决（24/24 unittest 通過）；租户 chart 在两侧都有確定写法，**迁移无语法风险**。
   - 正式環境是 Terraform greenfield，裝 Calico 没有迁移成本；Lab 的 GNP 模板产物已实測 enforcement，语意可直接沿用。
3. **1.15（Kata＋EBS＋Calico 相容性）：政策 enforcement 路径與 CNI 選擇無關，canal 不構成阻礙**。
   - Felix 在 host veth/iptables 層 enforcement，對 Kata（VM＋tap/veth）Pod 预期同样生效【推定：待実測】；目前實測被排程阻擋（`kata-test/idle-kata` Pending：Insufficient cpu）。
   - 1.15 的「Calico NetworkPolicy／GNP 對 Kata Pod 生效」在 Lab 可用 canal Felix 先验（同一 engine），正式環境換真 Calico 後复验即可。
4. **性能：無實測數據，不構成決策依據**。
   - 理論排序：Calico 原生路由／IPIP（無或輕封装）＞ flannel vxlan（Lab 現況）＞ WireGuard 加密（有 CPU 成本、换安全）。
   - Lab 无吞吐基准（`hl-bench` ns 有 8 個 bench pod 但無量測記錄檔）；性能差异应在正式環境或专用 PoC 量測，**不該驱动 Lab 重装**。
5. **0.25 状态建议回填**：維持「部分完成／偏差定案」，但標注「NetworkPolicy／Calico NP／GNP enforcement 已実測通過（canal Felix）」；Calico 專屬三項維持「不適用（canal）」；1.15 从「BLOCKED」改「可推进（政策层不依赖真 Calico）」。

## 2. 決策評估矩陣（canal 現況 vs 完整 Calico）

| 維度 | canal（Lab 現況） | 完整 Calico（正式目標） | 差異影響 |
|---|---|---|---|
| K8s NetworkPolicy | ✅ Felix enforcement（BX T1–T3） | ✅ 同一 Felix engine | **無差異** |
| Calico `NetworkPolicy` CRD | ✅ enforcement（BX T4） | ✅ | 無差異（apiVersion 群組不同，ED 已处理） |
| `GlobalNetworkPolicy` | ✅ ingress／egress 均可（BX T5–T7、BZ Phase A；集群现存 live GNP `t-fb-test-deny`） | ✅ | 無差異 |
| Policy tiers／NetworkSet | CRD 存在但**無 kube-controllers**，Felix 直讀 API | ✅ 完整（含 staleness 處理、IPAM GC） | 租户層 deny-all GNP 用 `default` tier 即可；进階功能（自訂 tier、BGP 联动）才需要 |
| BGP／原生路由 | ❌ `CALICO_NETWORKING_BACKEND=none`，无 BGP daemon | ✅（需 VPC route table 整合或 overlay） | 正式環境若走 overlay（IPIP/WireGuard）則不需要 BGP 整合；决策维持 overlay 方案 |
| 資料路徑 | flannel vxlan（VNI 1），pod MTU 1450 | IPIP／VXLAN／WireGuard，MTU 8951（WG）或 8900（IPIP） | Lab pod MTU 1450 与正式 8951 不同；大檔下載／PMTU 類驗收（0.25 DoD）只能在正式環境验 |
| 加密 | ❌ 無 | ✅ WireGuard | Calico 專屬；Lab 无誘因 |
| IPAM | flannel host-local（10.42.x/節點） | Calico IPAM（block 分配） | 正式環境 Pod CIDR 規劃随 CNI；Terraform 未 apply，無既得约束 |
| 可観測 | Felix metrics 已開（`FELIX_PROMETHEUSMETRICSENABLED=true`）；`reportingInterval=0s`（flow logs 关闭） | 同左＋Calico 原生 telemetry | 两側一致；如需 policy flow 可觀測，正式環境可开 reporting |
| 迁移成本 | — | Lab：破坏性（重建節點池）；正式：greenfield 零迁移 | **Lab 不換、正式直接裝** |

**判定：功能面（政策）两者等价；差异全部集中在「封装／加密／性能／IPAM」，这些恰是 Lab 验不到的项目。换 Calico 唯一能解锁的 0.25 子項就是不可験的三項 → 不換。**

## 3. 證據

### 3.1 集群現況（本包 2026-12-16 実查，唯讀）
- `helm list -A`：`rke2-canal 3.33.108-build20261130`（deployed）；DS `rke2-canal` **5/5 Ready**（5 節點，含新加入的 `ip-172-31-6-23`——CNI 随新节点正常扩展）。
- DS 容器：`calico-node＝rancher/hardened-calico:v3.33.1-build20261130`＋`kube-flannel＝rancher/hardened-flannel:v0.28.11-build20261126`。
- calico-node 关键 env：`CALICO_NETWORKING_BACKEND=none`、`FELIX_IPTABLESREFRESHINTERVAL=60`、`FELIX_PROMETHEUSMETRICSENABLED=true`、`FELIX_XDPENABLED=false`、`FELIX_IPV6SUPPORT=false`；resources：cpu request 250m、无 limit。
- CRD：22 個 `crd.projectcalico.org/v1`；**無 calico-kube-controllers**；`default-ipv4-ippool` 存在但未使用（ipip/vxlan 皆 Never）；tiers：`default`、`kube-admin`、`kube-baseline`。
- felix 設定（`felixconfigurations/default`）：`nftablesMode=Auto`、`reportingInterval=0s`。
- **政策使用现況**：15 個 K8s NP（argocd×14＋`t-fb-test/tenant-baseline`）；**1 個 live GNP `t-fb-test-deny`**（helm release `fb-test`、`apiVersion: crd.projectcalico.org/v1`、order 100、Egress deny IMDS＋SMTP＋放大埠＋Allow 基準）——租户 chart 在 Lab 端到端运行中的直接证据；Calico NP 0 個。
- WireGuard：節點無 wg 介面、無模块載入（本机侧证；节点内核 7.0.0-1021-aws）。
- `kata-test/idle-kata` Pending（FailedScheduling：Insufficient cpu）；RuntimeClass `kata-qemu-runtime-rs` 已存在 → 1.15 实测被排程挡住，與 CNI 無關。
- 控制節點已有 `node-role.kubernetes.io/control-plane:NoSchedule` taint（相对 WORKPKG-FV 评估时的新变化；与本包决策无关，仅记录）。

### 3.2 既有実測文獻引用
- BX（`docs/WORKPKG-BX.md`、`lab/CNI-TEST.md`）：T0 baseline 跨節點連通；T1–T3 K8s NP deny-all/selective allow；T4 Calico NP（BLOCKED→delete→REACHABLE×2）；T5–T7 GNP ingress/egress；pod MTU 1450 vs host flannel.1 8951【不確定】。
- BZ（`docs/WORKPKG-BZ.md`、`lab/GNP-TEST.md`）：Phase A 模板算繪产物 enforcement（P1–P6：SMTP/UDP 放大埠/IMDS net-deny 形态变化、Allow 基準不误伤）；apiVersion 群組不匹配发现；felix 同步延迟（量測前等 ≥60s）。
- ED（`docs/WORKPKG-ED.md`）：`calicoGlobalPolicy.apiGroup` 可配置（預設 `projectcalico.org/v3`、canal 注入 `crd.projectcalico.org/v1`），helm unittest 24/24。
- 决策定案：`docs/RKE2-FINAL-DECISION.md` §4（Lab 接受 canal 偏差；正式環境 rke2-calico＋WireGuard＋MTU 8951／IPIP 8900；GNP deny-all 随租户層）。
- `plan/docs/tasks.md`：0.25 DoD（vxlanMode: Always、MTU 8951、跨 AZ 互通、PMTU、deny-all、WireGuard 吞吐）；1.15 DoD（Kata 掛 EBS PVC、NP/GNP 對 Kata 生效、Kata 連不到 IMDS）；§關鍵路徑「0.25 要在租戶工作負載之前通過：CNI 在叢集建立後很難更換」——**此约束已由「正式環境 greenfield 直接裝 Calico」满足**（Terraform 未 apply，无迁移问题）。

## 4. 决策建议（供 WAI／后续工作包）

1. **Lab：不重装 Calico**（破坏性、零功能增益、并发使用风险）。0.25 维持偏差定案，状态文字按 §1.5 回填 WORKPKG-C §8／STATUS-MATRIX（移交，本包未改）。
2. **正式環境：直接以 rke2-calico chart 部署**（Terraform `lab-cluster/` 路径，`helm-chart-version` pin），MTU 8951（WireGuard）；租户 GNP 用 ED 的 `apiGroup` 默认值 `projectcalico.org/v3`，无需注入。
3. **1.15 推进路径**：先用 Lab canal Felix 验「NP/GNP 對 Kata Pod enforcement」【推定可行】；等 `idle-kata` 排程解阻（cpu）后实测；真 Calico 侧复验留到正式環境。IMDS 部分与 1.19a 的 baseline 问题（§5.3）联动处理。
4. **性能量測**：若需要 canal vs Calico 吞吐对比，开独立 PoC（专用节点池），不在共享 Lab 集群做；0.25 DoD 的「WireGuard 吞吐與 MTU 記錄」本来就只能在正式環境验。
5. **决策记录回填**：本评估结论应登记 `docs/decisions.md`（O 包范围；现况 decisions.md 无 CNI 条目）。

## 5. 未解決事項

1. **BZ 移交项仍未完成**（API 现已恢复可达，本包依范围只读未执行）：Phase B（deniedNets 注入 Pod CIDR variant）、Phase C（ingress deny）、IMDS delete 回切验证、**ns `gnp-bz-test` 清理**（bz-server/bz-client/bz-probe 仍在）。建议下一个工作包执行。
2. **pod MTU 1450 vs flannel.1 8951 不一致**原因【不確定】（BX 遗留）；不影响政策决策，但影响 0.25 DoD 的 MTU 类条目解读。
3. **IMDS 净拦截效果不可区分**【不確定】（AW/BX/BZ 一致结论）：fast-fail vs DROP-timeout 可证 net-deny 生效，但「无 GNP 时 IMDS 是否完全可达」无法正向对照；需 EC2 层（IMDSv2 hop limit、节点 iptables）配合才能厘清，与 1.19a 联动。
4. **1.15 Kata 政策 enforcement 未实测**【推定】：`idle-kata` Pending（cpu 不足）；Kata Pod 的 felix endpoint 注册（canal 模式 Felix 直读 K8s API vs 真 Calico CNI 注册 hostendpoint）行为差异未验。
5. **无吞吐／性能基准数据**：canal vs Calico 的性能差异仅为理论排序；`hl-bench` ns 存在但无量測記錄檔。
6. **无 kube-controllers**：canal 环境 Calico NP/GNP 的 staleness 回收、IPAM GC 等控制器功能缺失（Felix 直读 API 可 enforcement，但行为与完整 Calico 有边界差异）；正式環境装 rke2-calico 时自动补齐，Lab 不处理。
7. **`docs/decisions.md` 无 CNI 决策条目**：本包结论需由 O 包回填（§4.5）。

## 6. 合规確認

- 未删除或搬移任何檔案；仅新增本檔。
- 未修改集群任何资源（全部操作为 `get`／`describe` 唯讀查询）。
- 无金鑰内容写入本档。
- 同一步骤失败未达 3 次（所有查询一次成功）。
