# WORKPKG-GB：BL-060 — tenant-images ECR 佔位字填真實值＋Kyverno 測試＋改動影響

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 GB）
> 範圍：`hwyuan-gitops/policies/kyverno/tenant-images.yaml`、`hwyuan-gitops/policies/kyverno/tests/`、本檔（新檔）
> 關聯：`docs/BACKLOG.md` BL-060、`docs/WORKPKG-EK.md`（佔位放行守衛）、`docs/WORKPKG-BB.md`（帳號 175827184138／region us-west-2）、`docs/WORKPKG-CD.md` 缺陷 C
> 規則遵守：未刪除或搬移任何檔案（僅修改既有檔＋新增本檔）；未寫入任何金鑰。

## 1. 結論

1. **真實 ECR 值已填入 `tenant-images.yaml`**：
   - account：`175827184138`
   - region：`us-west-2`
   - ECR host：`175827184138.dkr.ecr.us-west-2.amazonaws.com`
   - `mirrorRe` 與 `tenantRe` 兩條正則的 `REPLACE_ACCOUNT`／`REPLACE_REGION` 均已替換，正則本體不再含佔位字。
2. **Enforcement 生效**：`ecrConfigured` 變數（`!mirrorRe.contains('REPLACE_ACCOUNT') && !mirrorRe.contains('REPLACE_REGION')`）現在為 `true`，`t-*` namespace 的 Pod 映像驗證正式啟用；守衛仍保留——若日後有人把佔位字寫回正則，政策會自動退回放行，不會重演全拒。
3. **測試已更新為真實值 enforcement**：`tests/tenant-images/` 由「佔位字狀態全部放行（4 案例）」改為「已配置狀態（9 案例）」：3 個應通過（mirror 前綴＋digest 含 initContainers、自己租戶 `tenants/t-shared1/`、非 `t-*` namespace 不受管）＋6 個應拒絕（無 digest、外部 registry、mirror 前綴但無 digest、佔位字映像、他人租戶路徑、錯誤 region）。
4. **`tests/tenant-images-configured/` 保留**：此目錄為 EK 建立的獨立 fixture（範例值 `123456789012`／`ap-northeast-1`），依「不得刪除或搬移」規則保留，僅更新檔頭註解；5 個案例仍全過。
5. **`kyverno test` 全過**：七個測試目錄合計 **36 passed／0 failed**（改動前 31；tenant-images 4→9）。
6. **改動影響**：
   - 此 repo 檔由 `platform/kyverno-policies/kustomization.yaml` 以 `../../policies/kyverno` 引用，為部署來源。套用後，`t-*` namespace 的 Pod CREATE/UPDATE 映像必須符合：
     - `175827184138.dkr.ecr.us-west-2.amazonaws.com/(docker-hub|ghcr|quay|ecr-public|k8s|gitlab|azurecr|chainguard|mirror-public|platform-helpers)/<repo>@sha256:<64hex>`，或
     - `175827184138.dkr.ecr.us-west-2.amazonaws.com/tenants/<自己的 namespace>/<repo>@sha256:<64hex>`
     - `initContainers` 若存在亦須符合；非 `t-*` namespace 不受影響。
   - **叢集現況未套用**：實查 live ValidatingPolicy `tenant-images` 仍為舊版（generation 1、建立於 2026-12-15T22:09Z），`mirrorRe` 仍含 `REPLACE_ACCOUNT`／`REPLACE_REGION` 且**沒有** `ecrConfigured` 變數（即目前 live 對 `t-*` 是「全部拒絕」狀態）。本包未對叢集做任何寫入；待部署流程套用本 repo 版本後，才會切換為真實 host 的 enforcement。
   - **ECR repo 尚未齊備**：`aws ecr describe-repositories --region us-west-2` 僅有 `hwyuan-portal-backend`、`hwyuan-portal-frontend`、`hwyuan-charts/generic-app` 三個 repo；政策允許的 mirror 前綴與 `tenants/*` repo 尚未建立。enforcement 生效後，`t-*` 租戶映像若尚未經 1.17／1.18 mirror 匯入流程放入上述 repo，仍會被政策拒絕（符合政策語意，代表 mirror 端前置工作尚未完成）。目前叢集 `t-fb-test`、`t-ga-iso` 內無 Pod。

### 檔案變更明細

| 檔案 | 變更 |
|---|---|
| `hwyuan-gitops/policies/kyverno/tenant-images.yaml` | `mirrorRe`／`tenantRe` 佔位字→`175827184138`／`us-west-2`；檔頭新增 WORKPKG-GB 說明；`ecrConfigured` 註解更新（邏輯不變） |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images/kyverno-test.yaml` | 改為已配置狀態 9 案例（metadata name `tenant-images`） |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images/resources-pass.yaml` | 改用真實 ECR host；新增 `images-ok-tenant`、`pass-non-tenant-ns` |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images/resources-deny.yaml` | 改用真實 ECR host；新增 `deny-placeholder-image`、`deny-other-tenant`、`deny-wrong-region` |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images-configured/tenant-images-configured.yaml` | 僅檔頭註解更新（標明生產政策已填真實值） |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images-configured/kyverno-test.yaml` | 僅檔頭註解更新 |
| `docs/WORKPKG-GB.md` | 新增本檔 |

未動：`kustomization.yaml`、VAP 政策與參數 ConfigMap、其他 Kyverno 政策與測試、其他文件。

## 2. 證據

### kyverno test（CLI v1.19.2，`--remove-color`）

```
$ cd hwyuan-gitops/policies/kyverno
$ for d in tests/*/; do kyverno test "$d" --remove-color; done
tests/dedicated-mutate/          2 passed / 0 failed
tests/dedicated-validate/        3 passed / 0 failed
tests/shared-pool-mutate/        3 passed / 0 failed
tests/shared-pool-validate/      8 passed / 0 failed
tests/tenant-images/             9 passed / 0 failed   ← 真實值已配置狀態（新增 5 案例）
tests/tenant-images-configured/  5 passed / 0 failed   ← fixture 保留
tests/windows-validate/          6 passed / 0 failed
合計 36 passed / 0 failed
```

`tests/tenant-images/` 明細（9 筆全部 `Pass`／`Ok`）：

```
images-ok-mirror          pass   （mirror 前綴＋digest，含 sidecar 與 initContainer）
images-ok-tenant          pass   （tenants/t-shared1/＋digest）
pass-non-tenant-ns        pass   （hwyuan-portal ns，startsWith('t-') 守衛）
deny-no-digest            fail→斷言成立（只有 tag）
deny-bad-prefix           fail→斷言成立（evil.example.com）
deny-mirror-no-digest     fail→斷言成立（mirror 前綴、只有 tag）
deny-placeholder-image    fail→斷言成立（REPLACE 佔位字映像）
deny-other-tenant         fail→斷言成立（tenants/t-other/）
deny-wrong-region         fail→斷言成立（ap-northeast-1）
```

### 其他驗證

```
# 政策正文（非註解）已無 REPLACE 佔位字；僅剩 ecrConfigured 守衛的字面檢查與註解
$ grep -n "REPLACE" tenant-images.yaml
（僅註解行與第 53–54 行守衛 `.contains('REPLACE_ACCOUNT')`／`.contains('REPLACE_REGION')`）

# YAML 解析（pyyaml safe_load_all）
OK tenant-images.yaml
OK tests/tenant-images/kyverno-test.yaml
OK tests/tenant-images/resources-deny.yaml
OK tests/tenant-images/resources-pass.yaml
OK tests/tenant-images-configured/tenant-images-configured.yaml
OK tests/tenant-images-configured/kyverno-test.yaml

$ kubectl kustomize .
kustomize OK
```

### 叢集現況（唯讀查詢）

```
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.spec.variables[*].name}'
tenant mirrorRe tenantRe                      ← live 無 ecrConfigured 變數（舊版）
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.spec.variables[1].expression}'
"^REPLACE_ACCOUNT\\.dkr\\.ecr\\.REPLACE_REGION\\.amazonaws\\.com/(...)/[^@]+@sha256:[a-f0-9]{64}$"
$ kubectl get pods -n t-fb-test / -n t-ga-iso
（無 Pod）
```

### ECR repo 實況（唯讀）

```
$ aws ecr describe-repositories --region us-west-2 --profile hwyuan --query 'repositories[].repositoryName' --output text
hwyuan-portal-backend	hwyuan-charts/generic-app	hwyuan-portal-frontend
```

### 影響面查核

- `platform/kyverno-policies/kustomization.yaml` 第 5 行：`- ../../policies/kyverno` → 本政策檔為平台 Kyverno 政策部署來源。
- VAP `tenant-image-source` 的 guard 為 `ecrHost == '' || ecrHost.contains('REPLACE')` 放行；live 參數 ConfigMap `kube-system/tenant-image-source-params` 仍為 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com`，本次未改，VAP 側仍為放行狀態。

## 3. 未解決事項

1. **叢集尚未套用**：本包範圍僅 repo＋文件，live ValidatingPolicy 仍是舊版（無 `ecrConfigured`、佔位字正則），目前 `t-*` ns 為全拒狀態；需由部署流程套用 `policies/kyverno` 後才會切到真實值 enforcement。套用前應確認 `t-*` 內既有工作負載映像符合新規則（目前兩個 `t-*` ns 均無 Pod）。
2. **ECR mirror／tenants repo 未建立**：帳號內目前僅 3 個 repo（portal backend／frontend、charts generic-app），政策允許的 mirror 前綴與 `tenants/<ns>/*` 皆不存在。enforcement 生效後，未經 mirror 匯入的租戶映像會被拒；此為 1.17／1.18 匯入端尚未完成的前置缺口。
3. **VAP 參數仍為佔位字**：`hwyuan-gitops/policies/vap/tenant-image-source-params.yaml` 與叢集 `kube-system` ConfigMap 皆仍為 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com`；VAP 守衛因此放行。不在本包可改範圍，若要雙軌一致需另包填入 `175827184138.dkr.ecr.us-west-2.amazonaws.com`。
4. **`KYVERNO-CLI-TESTS.md` 未同步**：該文件仍記載 tenant-images 為 4 tests／佔位字狀態，與現況（9 tests、已配置 enforcement、合計 36）不符；屬文件同步工作，不在本包範圍（EK 亦已列後續）。
5. **重複 fixture**：`tests/tenant-images-configured/` 保留了一份範例值的政策副本（不得刪除規則），與生產政策正則邏輯重複；未來若允許清理，可評估合併以免雙份維護漂移。
6. **其他 ECR 佔位字未動**：如 AppProject `sourceRepos`、Windows 相關文件等仍含 `REPLACE_ACCOUNT`／`REPLACE_REGION`，不在 BL-060／本包範圍。
