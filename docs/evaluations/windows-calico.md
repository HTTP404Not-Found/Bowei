# 評估：Calico on Windows 驗證（任務 2.15）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 332–333 行 DoD（`[待實測]`）。
> 本檔補充 `docs/windows/README.md` §4，提供元件版本與驗證矩陣；未呼叫任何 aws CLI／kubectl。

## 1. 目的

驗證 RKE2 叢集在 Linux 節點使用 Calico 後，Windows 2022 節點（2.14 產出）能經 Calico Windows 支援加入同一 overlay 網路，達成 Linux Pod ↔ Windows Pod 跨節點互通，並確認 NetworkPolicy 在 Windows 節點生效，以及記錄 Windows 不支援 WireGuard 加密的安全影響。

## 2. 對應 DoD 逐條

DoD 原文：「Linux Pod ↔ Windows Pod 跨節點互通（VXLAN）；NetworkPolicy 在 Windows 節點生效；記錄 Windows 不支援 WireGuard 的影響」。

| DoD 項目 | 設計回應 |
|---|---|
| 跨節點互通（VXLAN） | Calico 對 Windows 的支援：Calico Windows node（`calico-node` Windows 版本）以 VXLAN 模式支援【不確定：確切版本支援矩陣需以tigera 官方文件為準；RKE2 Windows 文件建議 `cni: calico` 已反映在 2.14 config】。驗證：Linux Pod（節點 A）ping/curl Windows Pod（節點 B）；記錄封包路徑（IPIP vs VXLAN）與 MTU（VXLAN 開銷 50 bytes【推定】，Windows HNS 需對應 MTU，AWS 節點 MTU 9001 時 overlay 有效 MTU ~8950【推定：需實測】） |
| NetworkPolicy 生效 | Calico Windows 的 policy 實作經 HNS ACL/policy【不確定：實作细節以 Calico 官方 Windows 文件為準】。測試矩陣：① 預設 deny（namespace 預設 policy）→ Windows Pod 出站被拒；② 顯式 allow → 通；③ Linux→Windows 入站規則同樣生效；④ Windows→Linux 出站規則生效 |
| 記錄 WireGuard 影響 | Calico 的 WireGuard 加密**不支援 Windows 節點**【不確定：需以tigera 文件為準，此為已知產業限制】；影響＝Linux↔Windows 段流量僅 VXLAN overlay（未加密，依赖 VPC 內網隔離）。對策：① 服務條款載明（README §0 已提 VXLAN 偽造風險）；② 敏感工作負載不排 Windows 節點（taint 已隔離）；③ 應用層 TLS（mTLS）補強 |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| Calico（Tigera） | 與 RKE2 綁定版本（RKE2 v1.30 内建 Calico v3.29-ish【不確定：確切版本對照以 RKE2 文件為準】） | https://docs.tigera.io/calico/latest/ / https://github.com/projectcalico/calico | CNI；Windows 支援需特定版本【不確定】 |
| Calico Windows node daemonset | 同上 | https://docs.tigera.io/calico/latest/networking/windows/ | Windows 節點 CNI（RKE2 可能已內建【未實測】） |
| RKE2 Windows agent | 與 server 同版 | https://docs.rke2.io/installed/windows | Windows 節點 runtime（2.14） |

## 4. 部署方式

- **K8s manifests**：Calico 以 RKE2 內建 CNI 部署（既有叢集現況為 rke2-canal【未實測：STATUS-MATRIX 0.25 記載 Lab 用 canal 非 Calico】→ **雙重阻塞**：需先切 Calico（2.x 範圍外，屬叢集重建决策）＋需 Windows 節點（2.14）。本文件僅設計驗證流程。
- **驗證 Pod manifests**：新增 `hwyuan-gitops/` 下測試用 manifest（Linux curl Pod＋Windows IIS Pod＋NetworkPolicy 測試案例），以 kustomize 渲染驗證；叢集端執行留待阻塞解除。

## 5. 風險與限制

1. **Lab 叢集用 canal 非 Calico**（STATUS-MATRIX 0.25【不確定：需復查現況】）：切換 CNI 屬叢集級決策，超出本任務範圍；2.15 在 Lab 實際上不可行，只能文件設計＋正式環境驗證。
2. **憑證撤銷**：explicit deny 期間叢集 API timeout，任何叢集驗證無法執行。
3. **Calico Windows 版本支援矩陣不確定**：舊版 Calico 對 Windows 支援有限；需以官方文件确認与 RKE2 綁定版本的兼容性【不確定】。
4. **HNS 與 VXLAN 交互**：Windows HNS（Host Compute Service）對 VXLAN 的支援依賴 Windows Server 版本與 patch level【未實測】。
5. **WireGuard 缺口**：安全文件與服務條款需載明（README §4 已列）；本任務的「記錄影響」即為此產出。
6. **xlarge explicit deny**：Windows 節點僅 large 級，測試規模受限（不影響功能驗證）。

## 6. 預期實作步驟（每步 ≤4h）

1. （3h）查 tigera 官方文件：Calico Windows 支援版本矩陣、VXLAN-only 確認、WireGuard 限制原文，回填本檔。
2. （4h）測試 manifests：Linux/Windows Pod pair＋4 個 NetworkPolicy 案例（kustomize 渲染驗證）。
3. （4h）切換 CNI 决策文件（canal→Calico 的影響評估，供 plan 負責人决策；不改 repo）。
4. （4h）叢集阻塞解除后：Linux↔Windows 互通實測＋MTU 記錄。
5. （3h）NetworkPolicy 4 案例實測＋WireGuard 影響記錄寫入 `docs/SECURITY-BASELINE.md` 引用（文件層）。

## 7. 驗收方式

1. 文件層：Calico Windows 版本支援結論有官方文件引用（URL＋版本號）。
2. 叢集層（阻塞解除後）：Linux Pod ↔ Windows Pod 跨節點互通（curl 200／ping 成功），路徑與 MTU 記錄。
3. NetworkPolicy：deny 案例不通、allow 案例通，双向（Linux→Win、Win→Linux）各驗證。
4. WireGuard 影響：一段文字記錄於 SECURITY-BASELINE 或本檔，含對策（taint 隔離＋應用層 TLS）。
