# WORKPKG-AM：generic-app chart 1.24 unittest 補齊、1.52 rebalance label 核對、1.23 dind 例外文件

日期：2026-12-16
範圍：`hwyuan-charts/charts/generic-app/`（templates、values、tests/、README、STATUS/VERIFY-FOLLOWUP）＋本檔。
背景：承接 WORKPKG-AD（Windows toleration／tier 標籤）。DoD 來源：`plan/docs/tasks.md:170（1.23）、:172（1.24）、:254（1.52）`。

## 結論

- **1.24**：新增 `tests/network_test.yaml`（6 案例）與 `tests/ingress_test.yaml`（6 案例），補齐 TCP/UDP、後端協定（backendProtocol/timeouts→ServersTransport）、no-tpl（hostname 含樣板語法照字面渲染）、schema 斷言；os 已由 `tests/windows_test.yaml`（9 案例）覆蓋。**CI（`.github/workflows/helm.yml`）目前只跑 lint＋template、無 unittest，且不在本工作包可寫範圍** → 指令與 workflow 補丁寫入 chart README「測試→CI」段，見下「未解決事項」。
- **1.52**：rebalance 標籤由【推定】的 `hwyuan.uk/rebalance: "true"` 對齊為 **`platform.hwyuan.uk/rebalance: "allowed"`**（契約：`plan/docs/architecture.md:604/1036/1062`），並加「無持久卷」條件（descheduler `ignorePvcPods` 語義）；新增 `tests/rebalance_test.yaml`（4 案例）。**`hwyuan-gitops/platform/descheduler/manifests.yaml`（唯讀）本身尚無 labelSelector 篩選**，chart 侧已對齊、platform 侧待補。
- **1.23**：README 新增「准入政策例外」段（VAP `tenant-host-isolation`、Kyverno `deny-privileged-windows`）；`_helpers.tpl` 補 linux `runtimeClassName` 透傳（非空才渲染）；`tests/dind_test.yaml` 新增「dind × runtimeClassName」suite（3 案例）。`examples/dind.yaml` 缺 `runtimeClassName: kata`（examples/ 不在可寫範圍）。
- **順手修 2 個真 bug**：`networkpolicy.yaml`／`pdb.yaml` 的 `enabled: false | default true` 在 Go template 中 `false` 被視為空值 → 開關失效；改為 `toString` 比較（`dig` 在 helm-unittest 管線會因 `common.Values` 型別報錯，實測後改用 toString）。
- 驗證：`helm lint --strict` exit 0；`helm unittest` **13 suites／48 tests／5 snapshots 全過**（基線 29 tests → 48，無既有快照變動）。

## 逐項變更

| 檔案 | 變更 |
|---|---|
| `templates/_helpers.tpl` | `generic-app.podLabels`：標籤名/值改 `platform.hwyuan.uk/rebalance: "allowed"`，條件加 `hasPersistent != true`；`podSpec`：新增 linux `runtimeClassName` 分支（`{{- else if .Values.runtimeClassName }}`，非空才渲染） |
| `templates/networkpolicy.yaml` | `enabled` 改 `(ne (.Values.networkPolicy.enabled \| toString) "false")`（修正 `false \| default true` 失效 bug） |
| `templates/pdb.yaml` | 同款 `enabled` 修正 |
| `tests/network_test.yaml`（新） | Service：ClusterIP、TCP 預設/UDP protocol、三埠完整斷言；NetworkPolicy：name/podSelector/policyTypes/ingress 埠、`from` 渲染；負面：enabled false／僅 http／mode job → 0 文件 |
| `tests/ingress_test.yaml`（新） | IngressRoute：entryPoints、`Host()` match、services 引用 serversTransport；ServersTransport：forwardingTimeouts read/idle；**no-tpl**：hostname `evil.{{ .Values.tier }}.example.com` 照字面渲染；負面：無 hostname／mode job／http 無 timeouts → 不渲染或不引用 |
| `tests/rebalance_test.yaml`（新） | Deployment：enabled→加標籤、預設→不加（整張 labels map 斷言，避开點號路徑跳脫問題）；StatefulSet：有 PVC＋enabled→不加；Job：mode job＋enabled→加 |
| `tests/dind_test.yaml` | 新增 suite「dind × runtimeClassName」：kata 透傳＋privileged 共存、未設→不渲染、windows→`windows-2022` 不受 linux 分支影響 |
| `values.yaml` | rebalance 註解改新標籤名＋無持久卷條件；runtimeClassName 註解補 linux/kata 用法 |
| `README.md` | rebalance 列改新標籤名；新增「准入政策例外（1.23／1.24）」段；網路表補 hostname/backendProtocol/timeouts/runtimeClassName 列；「測試」段補 CI 指令（plugin 安裝＋`helm unittest charts/<chart>`＋本機實測指令） |
| `STATUS-FOLLOWUP.md` | CI unittest ⚠️→✅ chart 側補齊；1.52「plan 原文不在本機」更正（tasks.md:254 有 DoD 原文）；rebalance label 列改「已對齊」 |
| `VERIFY-FOLLOWUP.md` | rebalance 驗證列改新標籤名；descheduler 標籤名、dind VAP 交互兩條【推定／不確定】更新為現況 |

## 驗證證據（實際輸出）

```
$ helm lint charts/generic-app --strict
1 chart(s) linted, 0 chart(s) failed        # LINT_EXIT=0

$ helm unittest charts/generic-app
Charts:      1 passed, 1 total
Test Suites: 13 passed, 13 total
Tests:       48 passed, 48 total
Snapshot:    5 passed, 5 total
Time:        258.494088ms
```

- 基線对比（改前）：29 tests 全過；改後 48 tests 全過，4 份既有 `.snap` 未變動（`rebalance.enabled` 預設 false、`runtimeClassName` 預設 ""，預設渲染不受影响）。
- schema 斷言實測：helm-unittest 渲染管線會套用 `values.schema.json`——probe 測試設 `protocol: SCTP` 直接報 `values don't meet the specifications of the schema(s) ... must be one of 'TCP', 'UDP'`（probe 檔已刪除，未留殘檔）。
- descheduler 核對（唯讀）：`hwyuan-gitops/platform/descheduler/manifests.yaml` 仅 `ProfileRebalance` profile 名與 `kindSelector:`，**無 labelSelector／metricsProviders／TopologySpread 插件**；`values.yaml:5/26` 同。
- 環境：helm v4.3.3+gcd79a89、helm-unittest plugin 1.3.0（`$HOME/.local/bin`）。

## 未解決事項

1. **CI 無 unittest 步骤**：`.github/workflows/helm.yml` 不在本工作包可寫範圍。補丁（對 CI pinned helm v3.16.2，helm-unittest 官方 README 有 Helm 3 安裝段）：
   ```yaml
   - name: Install helm-unittest
     run: helm plugin install https://github.com/helm-unittest/helm-unittest.git
   - name: helm unittest
     run: helm unittest charts/${{ matrix.chart }}
   ```
   已写入 chart README「測試→CI」段。plugin 1.3.0 未在 v3.16.2 實測（本機 v4.3.3）。
2. **descheduler gitops 側缺口**：`platform/descheduler/manifests.yaml` 無 `labelSelector: {platform.hwyuan.uk/rebalance: allowed}`、無 metricsProviders、為 CronJob 模式（契約要求 Deployment 模式）——chart 侧标签已對齊，但集群生效前需 platform 侧（另工作包）補上。
3. **`examples/dind.yaml` 缺 `runtimeClassName: kata`**：`tier: shared`＋privileged 會被 VAP `tenant-host-isolation` Deny；examples/ 不在本工作包可寫範圍，已於 README 例外清單標注「部署前需補」。
4. **dind socket 路徑與 DoD 原文不同**：chart 用 `unix:///var/run/docker/docker.sock`（emptyDir 掛 `/var/run/docker`），DoD 原文 `unix:///var/run/docker.sock`。判定為刻意子目錄設計（避免 host socket 語義混淆），已於 README 註明；如需逐字對齊 DoD 請上游決定。
5. **1.52 其余契約差異（未改，超出本包指定範圍）**：topologySpreadConstraints 契約要兩條（zone＋hostname），chart 仅一条；滾動更新契約 `maxUnavailable: 0/maxSurge: 1`，chart 預設 25%/25%；`rebalance.enabled` 預設 false vs 契約「副本數 ≥2 預設開啟」。改預設值会變動既有快照与租戶行為，留待上游决策。
6. **`hwyuan-charts` 非 git repository**：无法 commit/diff，驗證僅靠 lint/unittest 輸出。
7. **「介面定義 14／15」字樣不存在於 `plan/docs/architecture.md`**：實際對應「動態調整分配」表（:600–608）與 :1025–1064 段；chart 旧文件引用已更正。
8. **dind 集群實測**（`docker ps/build` 可用、`ss -lnt` 無 2375/2376、VAP 放行）需實際集群，超出本包「不需集群」環境。
