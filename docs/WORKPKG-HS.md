# WORKPKG-HS：任務 2.17 windows-validate 遷移 CEL ValidatingPolicy ＋ tests

> 日期：2026-12-16。範圍：`hwyuan-gitops/policies/kyverno/windows-validate.yaml`、
> `hwyuan-gitops/policies/kyverno/tests/windows-validate/`、`hwyuan-gitops/policies/kyverno/kustomization.yaml`（僅註解）＋本檔（新檔）。
> 上游：`docs/WORKPKG-GF.md`（BL-062 legacy 分析：windows-validate 為 legacy 型、叢集 NotFound、無 VAP 對應）。
> 限制遵守：未刪除或搬移任何檔案（僅原地改寫既有檔內容＋新增本檔）；同一步驟失敗 3 次即停手（本次零失敗）；本檔不含任何金鑰。

## 1. 結論

- **windows-validate 已由 `kyverno.io/v1` ClusterPolicy 原地改寫為 `policies.kyverno.io/v1alpha1` ValidatingPolicy（CEL）**，三條 DoD 規則全數保留：
  1. Windows Pod 禁 HostProcess 容器（`securityContext.windowsOptions.hostProcess: true` 拒）；
  2. Windows Pod 禁特權（`securityContext.privileged: true` 拒）；
  3. Linux Pod 禁誤用 `windows-2022` RuntimeClass（`spec.os.name` 非 windows 拒）。
- 管轄口徑不變：`spec.os.name: windows` **或** `runtimeClassName: windows-2022` 任一成立；範圍守衛 `t-*` 命名空間改以 CEL `startsWith('t-')` 表達（CEL 型 `resourceRules` 無 namespaces 欄位，同 tenant-images 遷移手法，語意等價）。
- **增強兩點**（相對於 legacy 版）：
  - `initContainers` 也納入 HostProcess／特權檢查（legacy 只查 `containers[]`，特權或 HostProcess initContainer 可規避）；以 `has()` 守衛，無 initContainers 的 Pod 不受影響。
  - legacy 以字串 `"true"`／`"True"` 比對布林欄位；CEL 直接以布林值比對（較正確）。
- **kyverno test 全過**：windows-validate 目錄 7 tests passed / 0 failed（原 6＋新 1）；全 repo 7 個測試目錄合計 **37 tests passed / 0 failed**；`kubectl kustomize policies/kyverno` BUILD OK。

## 2. 逐項變更

| 檔案 | 變更 |
|---|---|
| `policies/kyverno/windows-validate.yaml` | 原地改寫：`kyverno.io/v1` ClusterPolicy → `policies.kyverno.io/v1alpha1` ValidatingPolicy；3 rules → 3 CEL validations ＋ 1 個 `windowsScope` variable；`validationActions: [Deny]`；標頭註解補遷移說明 |
| `policies/kyverno/tests/windows-validate/kyverno-test.yaml` | results 改為 policy＋resource 斷言（CEL 政策無 rule 名稱，同 `tests/tenant-images/` 格式）；新增 `pass-non-tenant-ns`、`deny-hostprocess-init` 兩案例（6 → 7 斷言） |
| `policies/kyverno/tests/windows-validate/resources-pass.yaml` | 新增 `pass-non-tenant-ns`（kube-system 的 Windows Pod 含 HostProcess → 放行為預期：非 t-* 不受管轄） |
| `policies/kyverno/tests/windows-validate/resources-deny.yaml` | 新增 `deny-hostprocess-init`（HostProcess 藏於 initContainers → 拒） |
| `policies/kyverno/kustomization.yaml` | 僅補兩行註解（資源列表不變，windows-validate.yaml 仍在其內） |

### 遷移對照（legacy rule → CEL validation）

| legacy 規則 | CEL validation | 備註 |
|---|---|---|
| `deny-hostprocess`（preconditions: windows 範圍；deny: containers[].hostProcess） | validation 1：`!windowsScope \|\| !containers.exists(hostProcess) && !initContainers.exists(hostProcess)` | 新增 initContainers 覆蓋 |
| `deny-privileged-windows`（同上；deny: containers[].privileged） | validation 2：同構，改查 `privileged == true` | 新增 initContainers 覆蓋 |
| `deny-linux-windows-runtimeclass`（deny: rc=windows-2022 且 os.name≠windows） | validation 3：t-* 內 `rc=='windows-2022' && (無 os \|\| os.name != 'windows')` 即拒 | 語意等價；os 欄位不存在視為非 windows |

## 3. 驗證證據

環境：kyverno CLI `~/.local/bin/kyverno` **v1.19.2**（repo 測試固定版本，見 `KYVERNO-CLI-TESTS.md`；v1.19.2 可執行 `policies.kyverno.io` 型別——tenant-images 已在此版本下測過，本次沿用）。

```console
$ cd hwyuan-gitops/policies/kyverno
$ kyverno test tests/windows-validate/ --remove-color
...
Test Summary: 7 tests passed and 0 tests failed

$ for d in tests/*/; do kyverno test "$d" --remove-color; done
tests/dedicated-mutate/        → 2 passed / 0 failed
tests/dedicated-validate/      → 3 passed / 0 failed
tests/shared-pool-mutate/      → 3 passed / 0 failed
tests/shared-pool-validate/    → 8 passed / 0 failed
tests/tenant-images-configured/→ 5 passed / 0 failed
tests/tenant-images/           → 9 passed / 0 failed
tests/windows-validate/        → 7 passed / 0 failed
合計 37 passed / 0 failed

$ kubectl kustomize policies/kyverno   → BUILD OK
```

windows-validate 測試情境明細：

| 資源 | namespace | 情境 | 預期 |
|---|---|---|---|
| win-ok | t-win1 | 合法 Windows Pod（os＋RC、非特權、無 HostProcess） | pass |
| linux-ok | t-win1 | Linux Pod（kata）不受 Windows 規則影響 | pass |
| pass-non-tenant-ns | kube-system | 非 t-* 的 Windows Pod（含 HostProcess）→ 不管轄 | pass |
| deny-hostprocess | t-win1 | Windows Pod HostProcess 容器 | fail（拒） |
| deny-privileged | t-win1 | Windows Pod 特權容器 | fail（拒） |
| deny-linux-wrong-rc | t-win1 | Linux Pod 誤用 windows-2022 RC | fail（拒） |
| deny-hostprocess-init | t-win1 | HostProcess 藏於 initContainers（legacy 版會漏擋） | fail（拒） |

## 4. 未解決事項

1. **部署未執行**：本包範圍僅 repo 檔改寫＋CLI 測試，未 apply 到任何叢集（WORKPKG-GF 亦確認本次不改叢集）。要讓 2.17 真正 enforcement，需走 `platform/kyverno-policies/` 的既有部署流程 apply，並確認 `kubectl get validatingpolicy windows-validate` READY=True；建議依 GF §3.2 先 `--dry-run=server`／Audit 觀察再切 Deny。
2. **CLI 版本矩陣**：`KYVERNO-CLI-TESTS.md`、`docs/CI.md`、`docs/INSTALL.md` 仍以「repo 政策皆 legacy → CLI 固定 v1.19.2」為前提。windows-validate 與 tenant-images 已是 CEL 型，但其余 4 條仍 legacy，故 v1.19.2 仍是目前唯一可跑全部測試的版本；待 dedicated／shared-pool 四條也遷完後，CI 應一併升 v1.20（GF §3.6）。
3. **HostProcess 白名單**（承 legacy 版註解，README §11）：平台命名空間若未来需 HostProcess 例外（如 CSI），目前靠「非 t-* 不管轄」自然放行；若需求延伸到 t-* 內系統元件，仍需明確白名單機制，本包未做。
4. **UPDATE 操作**：CEL 版 resourceRules 含 CREATE＋UPDATE（同 tenant-images 口徑）；legacy 版預設亦含 UPDATE，但 Windows Pod 實際幾乎不會 UPDATE spec 具風險欄位，影響極小。