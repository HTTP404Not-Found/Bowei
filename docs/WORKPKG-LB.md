# WORKPKG-LB：VAP tenant-image-source 佔位字填真實 ECR host＋實測生效

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 LB）
> 範圍：`kube-system/tenant-image-source-params` ConfigMap（repo 檔＋live 集群）、本檔（新檔）
> 關聯：`docs/WORKPKG-HF.md`（未解事項 #1：VAP 參數仍佔位）、`docs/WORKPKG-GB.md`（Kyverno tenant-images 已填真實值）、`docs/WORKPKG-JP.md`（雙軌一致待辦）、`hwyuan-gitops/policies/vap/`
> 規則遵守：未刪除或搬移任何檔案（僅修改既有 repo 檔＋集群 ConfigMap＋新增本檔）；未寫入任何金鑰。

## 1. 結論

1. **佔位字已回填真實 ECR host，repo 與集群雙側同步**：
   - `hwyuan-gitops/policies/vap/tenant-image-source-params.yaml`：`ecr-registry-host` 由 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com` 改為 `175827184138.dkr.ecr.us-west-2.amazonaws.com`（與 WORKPKG-GB 的 Kyverno `tenant-images` 同一真實值，雙軌一致）。
   - 集群 `kube-system/tenant-image-source-params` 已 `kubectl apply`（resourceVersion 540645→572686），live 值讀回確認＝`175827184138.dkr.ecr.us-west-2.amazonaws.com`。
2. **VAP enforcement 已實測生效**：CEL 守衛條件（值含 `REPLACE` 即放行）不再成立，`tenant-image-source` VAP 對所有帶 `platform.hwyuan.uk/tenant` 標籤的 namespace 開始拒絕不合規映像。實測 9 情境（見 §3）：7 項符合預期，2 項暴露**雙軌 tenant 路徑不一致**（見 §5 未解決事項 #1）。
3. **政策檔本身無需改動**：`tenant-image-source.yaml` 的 CEL 以 paramRef 讀 ConfigMap，參數化設計（WORKPKG-BC）使本次僅改參數 CM 即完成切換；binding `parameterNotFoundAction: Allow` 守衛保留。
4. **既有 VAP 測試腳本受 enforcement 影響**：`tests/vap/run-vap-tests.sh` 重跑結果 2 通過／6 失敗——失敗原因非政策 defect，而是測試 ns `bc-vap-test` 帶 tenant 標籤，**正式** `tenant-image-source` binding（現已 enforcement）對測試映像（docker.io／假 host 123456789012）先行拒絕，掩蓋了 `-bctest` 副本政策的獨立驗證（詳細見 §4）。本包範圍僅限 ConfigMap＋本檔，未改測試腳本；修正建議見 §5 #2。

### 檔案變更明細

| 檔案 | 變更 |
|---|---|
| `hwyuan-gitops/policies/vap/tenant-image-source-params.yaml` | `ecr-registry-host` 佔位字→`175827184138.dkr.ecr.us-west-2.amazonaws.com`；檔頭註解更新為 WORKPKG-LB 說明 |
| `kube-system/tenant-image-source-params`（集群 live） | `kubectl apply` 同步上述值（`configmap/... configured`） |
| `docs/WORKPKG-LB.md` | 新增（本檔） |

## 2. 變更前狀態（證據）

```
$ kubectl get configmap tenant-image-source-params -n kube-system -o jsonpath='{.data.ecr-registry-host}'
REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com        # resourceVersion 540645
```

VAP `tenant-image-source` 與 binding 均在位（binding paramRef → `kube-system/tenant-image-source-params`），因參數含 `REPLACE` 而守衛放行（WORKPKG-JP 記錄之狀態）。

## 3. 實測矩陣（`kubectl run/apply --dry-run=server`，ns `t-hf-test`，tenant 標籤值 `hf-test`）

digest 範例值：`sha256:` + 64 個 `a`；ECR host＝`175827184138.dkr.ecr.us-west-2.amazonaws.com`（以下簡稱 HOST）。

| # | 情境 | 映像 | 預期 | 實測結果 | 判定 |
|---|---|---|---|---|---|
| T1 | tenant ns＋外部 registry 無 digest | `nginx:latest` | 拒絕 | ❌ `ValidatingAdmissionPolicy 'tenant-image-source' ... denied request: 映像必須來自平台快取或自己租戶的 repo，且以 digest 參照` | ✅ |
| T2 | 假 ECR host | `999999999999.dkr.ecr.us-west-2.amazonaws.com/docker-hub/nginx@sha256:<64hex>` | 拒絕 | ❌ 同上（tenant-image-source 拒絕） | ✅ |
| T3 | 自己租戶路徑（**label 值**）＋digest | `HOST/tenants/hf-test/app@sha256:<64hex>` | 允許 | VAP 放行，但 **Kyverno `tenant-images` 拒絕**（其 tenant 變數＝namespace 名 `t-hf-test`） | ⚠️ 雙軌不一致 |
| T3b | 自己租戶路徑（**namespace 名**）＋digest | `HOST/tenants/t-hf-test/app@sha256:<64hex>` | 允許 | **VAP `tenant-image-source` 拒絕**（其 tenant 變數＝label 值 `hf-test`） | ⚠️ 雙軌不一致 |
| T4 | 平台快取 mirror 前綴＋digest | `HOST/docker-hub/nginx@sha256:<64hex>` | 允許 | ✅ `pod/lbtest created (server dry run)` | ✅ |
| T5 | 他人租戶路徑 | `HOST/tenants/other/app@sha256:<64hex>` | 拒絕 | ❌ tenant-image-source 拒絕 | ✅ |
| T6 | 非 tenant ns | `nginx:latest`（ns `default`） | 允許 | ✅ created（matchConstraints 不含此 ns） | ✅ |
| T7 | ECR host 但無 digest | `HOST/docker-hub/nginx:latest` | 拒絕 | ❌ tenant-image-source 拒絕 | ✅ |
| T8 | 錯誤 region | `175827184138.dkr.ecr.ap-northeast-1.amazonaws.com/docker-hub/nginx@sha256:<64hex>` | 拒絕 | ❌ tenant-image-source 拒絕 | ✅ |

**核心證據**：T1/T7 的拒絕訊息來自 `tenant-image-source` binding——變更前此類請求因佔位字守衛而放行（WORKPKG-JP T2b 需暫時 patch CM 才能觸發拒絕），證明回填後 VAP 層 enforcement 已生效。

## 4. `tests/vap/run-vap-tests.sh` 重跑結果（2 passed／6 failed）

- 失敗情境 S1–S6 全部報 `ValidatingAdmissionPolicy 'tenant-image-source' with binding 'tenant-image-source' denied request`——注意是**正式版** binding（無 `-bctest` 後綴）。
- 根因：測試 ns `bc-vap-test` 帶 `platform.hwyuan.uk/tenant=bc-test` 標籤，正式 VAP matchConstraints（namespaceSelector: tenant Exists）命中；正式參數 CM 現已填真實 host，故測試映像（`docker.io/library/nginx:1.27`、假 host `123456789012...`）全被正式政策拒絕。
- 舊行為：參數為佔位字時正式 VAP 守衛放行，測試得以獨立驗證 `-bctest` 副本；enforcement 啟用後此隔離假設失效。
- N1/N2（system-nodes 防偽造）仍 2/2 通過。
- 測後清理確認：`bc-vap-test` ns、`*-bctest` VAP/binding/CM 全數不存在（trap cleanup 生效，無殘留）。

## 5. 未解決事項（後續工作包）

1. **雙軌 tenant 路徑不一致（新發現，需決策）**：
   - Kyverno `tenant-images`：`tenant` 變數＝`request.object.metadata.namespace`（即 `t-hf-test`）→ 要求映像路徑 `tenants/t-hf-test/`。
   - VAP `tenant-image-source`：`tenant` 變數＝namespace 標籤 `platform.hwyuan.uk/tenant`（即 `hf-test`）→ 要求映像路徑 `tenants/hf-test/`。
   - 後果：任何租戶自建映像路徑必被其中一軌拒絕（T3/T3b 實測確認）。需統一語意（建議：以 ECR repo 實際命名慣例為準，對齊 Kyverno 或 VAP 其中一軌，或明確文件化「tenants/<label>」與「tenants/<ns>」何者為標準）；涉及 `policies/kyverno/tenant-images.yaml` 或 `policies/vap/tenant-image-source.yaml` 修改，超出本包範圍。
2. **`tests/vap/run-vap-tests.sh` 需適配 enforcement 狀態**：要嘛測試 ns 不掛 tenant 標籤＋bctest binding 自建 matchConstraints，要嘛斷言改為「拒絕來源可為正式或 bctest binding」，要嘛在 script 內臨時將正式參數 CM 指向不存在 key（守衛放行）。屬測試基建改動，超出本包範圍。
3. **ECR repo 尚未齊備**（承 WORKPKG-GB §1.6）：`us-west-2` 僅有 `hwyuan-portal-backend`、`hwyuan-portal-frontend`、`hwyuan-charts/generic-app` 三 repo；政策允許的 10 種 mirror 前綴與 `tenants/*` repo 未建，租戶映像經 mirror 匯入流程（1.17／1.18）前仍會被拒（符合政策語意）。
4. **`hwyuan-gitops` 非 git repo**（`git status` 報 not a git repository）：本包以檔案編輯＋kubectl apply 完成「更新 repo」；若後續需要 version control，屬基建事項。

## 6. 驗收對照

- [x] `kube-system/tenant-image-source-params` ConfigMap 佔位字→真實 ECR host（repo 檔＋live 集群雙側）
- [x] 実測生效：9 情境准入測試，VAP 拒絕／放行行為與 CEL 語意一致（T1/T2/T5/T7/T8 拒絕、T4/T6 放行、T3/T3b 暴露雙軌不一致）
- [x] `docs/WORKPKG-LB.md` 產出（本檔）
- [x] 未刪除或搬移任何檔案；未寫入金鑰；無失敗 3 次之步驟（測試腳本重跑失敗屬發現而非操作失敗，已記錄根因）