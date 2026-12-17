# WORKPKG-MB：Kyverno 政策 apiVersion 統一大包（v1alpha1→v1）＋kyverno test 全綠

> 日期：2026-12-16。範圍：`hwyuan-gitops/policies/kyverno/`（3 檔原地修改）＋本檔（新檔）。
> 上游：`docs/WORKPKG-HE.md` §4.4（apiVersion 不一致：HE 4 檔 `policies.kyverno.io/v1`、
> HS `windows-validate.yaml` 與 JV `tenant-images.yaml` `v1alpha1`，建議統一為 `v1`）、
> `docs/WORKPKG-JV.md` §未解 6（同一事項，標記非阻塞）。
> 限制遵守：未刪除或搬移任何檔案（僅原地改 3 行 apiVersion）；未寫入金鑰；未修改任何叢集物件
> （本包僅 repo＋CLI 測試）；同一步驟無失敗重試情形。

## 1. 結論

- **apiVersion 已統一為 `policies.kyverno.io/v1`**：全 repo `grep policies.kyverno.io/v1alpha1`
  在 `hwyuan-gitops/policies/kyverno/` 下零匹配（僅 `cli.kyverno.io/v1alpha1` Test 型別保留，
  那是 CLI 測試格式，非政策 apiVersion）。
- **方向選擇：統一成 `v1`（非 v1alpha1）**。實測依據：先用 `/tmp` 探測副本把
  `windows-validate.yaml` 改成 `v1` 跑 CLI v1.20.0 → 7 passed／0 failed，證明 v1 型別
  在 CLI 與 schema 層完全可用，無需退讓到 v1alpha1。
- **kyverno test 全過**：CEL 7 套（CLI v1.20.0）45 條斷言全數通過；legacy 4 套
  （CLI v1.19.2，v1.20 無法載入 legacy `kyverno.io/v1`，見 HE §4.3）16 條斷言全數通過。
  合計 **61 passed／0 failed**。
- **`kubectl kustomize policies/kyverno` BUILD OK**（kustomization.yaml 未動，僅 apiVersion 行變更）。
- 本包完成 HE §4.4 與 JV §未解 6 所指事項；HE 未解 4 的另一半（CI 版本矩陣）屬 CI 工作包，未做。

## 2. 逐項變更

| 檔案 | 變更 |
|---|---|
| `policies/kyverno/windows-validate.yaml` | `apiVersion: policies.kyverno.io/v1alpha1` → `v1`（HS 遷移檔，本包統一） |
| `policies/kyverno/tenant-images.yaml` | 同上（JV 表列「已部署且 READY=true」之生產政策） |
| `policies/kyverno/tests/tenant-images-configured/tenant-images-configured.yaml` | 同上（測試 fixture 交叉範例，保持與生產檔同型別） |
| `docs/WORKPKG-MB.md` | 本檔（新增） |

未動：HE 4 個 `*-cel.yaml`（本來就是 `v1`）、legacy 4 檔（`kyverno.io/v1`，依限制保留、
其清理屬未來工作包）、所有 `kyverno-test.yaml`（Test 型別 `cli.kyverno.io/v1alpha1` 不變）、
`kustomization.yaml`。

## 3. 驗證證據

環境：kyverno CLI **v1.20.0**（`scratch/he-cli/kyverno`，commit `f666af0`）與系統釘版
**v1.19.2**（`~/.local/bin/kyverno`，HE §4.3 CI 矩陣）。

### 3.1 探測（改檔前，/tmp 副本）

```console
$ sed 's|v1alpha1|v1|' windows-validate.yaml > /tmp/mb-probe/windows-validate-v1.yaml
$ kyverno test /tmp/mb-probe/wv --remove-color     # 引用 v1 副本
Test Summary: 7 tests passed and 0 tests failed    → v1 型別可用，選擇「統一成 v1」
```

### 3.2 改檔後全量測試

```console
$ cd hwyuan-gitops/policies/kyverno
# CLI v1.20.0（CEL 7 套）
tests/dedicated-mutate-cel        Test Summary: 3 tests passed and 0 tests failed
tests/dedicated-validate-cel      Test Summary: 5 tests passed and 0 tests failed
tests/shared-pool-mutate-cel      Test Summary: 4 tests passed and 0 tests failed
tests/shared-pool-validate-cel    Test Summary: 12 tests passed and 0 tests failed
tests/tenant-images               Test Summary: 9 tests passed and 0 tests failed   ← apiVersion 已改 v1
tests/tenant-images-configured    Test Summary: 5 tests passed and 0 tests failed   ← fixture 已改 v1
tests/windows-validate            Test Summary: 7 tests passed and 0 tests failed   ← apiVersion 已改 v1
# CLI v1.19.2（legacy 4 套；v1.20.0 拒絕載入 legacy kyverno.io/v1，屬已知 BL-062 行為）
tests/dedicated-mutate            Test Summary: 2 tests passed and 0 tests failed
tests/dedicated-validate          Test Summary: 3 tests passed and 0 tests failed
tests/shared-pool-mutate          Test Summary: 3 tests passed and 0 tests failed
tests/shared-pool-validate        Test Summary: 8 tests passed and 0 tests failed
合計 61 passed / 0 failed

$ grep -rn "policies.kyverno.io/v1alpha1" policies/kyverno/   → 零匹配
$ kubectl kustomize policies/kyverno                          → exit 0（BUILD OK）
```

## 4. 未解決事項／交接

1. **live 叢集物件未更新**：`tenant-images` 在叢集上仍以舊版 apiVersion 建立
   （JV 表列 READY=true；GF §52 記「repo 為 v1alpha1，叢集以 v1 讀出」——CRD storage 層
   已以 v1 serving）。repo 改成 `v1` 後，下一次 ArgoCD sync 即以 v1 呈現，語意不變；
   本包未執行 sync（超出範圍）。`windows-validate` 仍未部署（NotFound，HS 已記），部署時
   自然使用新 apiVersion。
2. **CI 版本矩陣**（HE §4.3）：`.github/workflows/validate.yml` 仍釘 v1.19.2，無法跑 CEL 套；
   升 v1.20.0＋排除 legacy 目錄屬 CI 工作包，本包未做。
3. **文件敘述同步**：`docs/WORKPKG-KB.md`（L6、L105 記「live 仍為 v1alpha1，建議另包遷移 v1」——
   本包即該遷移，KB 文句可後續更新）、`WORKPKG-HS.md`／`WORKPKG-JV.md` 表列的
   v1alpha1 字樣為歷史紀錄，不改寫（保留原始報告脈絡）。
4. **legacy 4 檔清理**：依「不得刪除或搬移」限制保留；v1.20 叢集不再執行、v1.20 CLI 無法
   載入其測試。清理仍需 owner 確認（HE §4.6）。

## 5. 工作量

模型呼叫約 10 次（遠低於 ≤60 上限）：repo 探查 2、基線測試 1、/tmp 探測 2、原地修改 1
（3 檔平行 patch）、改後驗證 2、全量雙 CLI 測試 1、交叉引用核對 2、本檔撰寫 1。