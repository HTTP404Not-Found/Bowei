# 工作包 JP：1.17 VAP 全套測試再跑＋叢集實測生效（大包）

- 日期：2026-12-16
- 範圍：只寫本檔；未修改任何政策檔、測試腳本或其他檔案；未刪除或搬移任何檔案。
- 環境：RKE2 v1.37.3+rke2r1，KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；kyverno CLI v1.19.2（`~/.local/bin/kyverno`）＋ v1.20.0（/tmp 暫存，僅供 MutatingPolicy CEL 測試）。
- 對應矩陣：STATUS-MATRIX 1.17（Kyverno 政策：共享池）、1.17a（ValidatingAdmissionPolicy）。

## 結論

1. **VAP 測試全套重跑通過**：`run-vap-tests.sh` 8/8、`run-system-nodes-identity-tests.sh` 10/10，共 **18/18 通過、0 失敗**（真叢集准入測試，全部 `--dry-run=server`，測後無殘留）。
2. **4 個 tenant-* VAP＋system-nodes-* VAP 實測仍在叢集生效**（本輪新實測，非引用舊紀錄）：hostNetwork、Kata annotation、NodePort Service、共享池非 kata runtimeClassName、管理員建 Node、非 ECR digest 映像——全數被對應政策拒絕；合法路徑全數放行。
3. **其他 VAP 仍在位生效**：`ebs-csi-node`（5 validations）、`safe-upgrades.gateway.networking.k8s.io`（2 validations）——VAP＋binding 俱在、expression 非空。
4. **全部 8 條 VAP 在位、無編譯錯誤**：`programmed_bad=0`（validations 總數 5+2+1+4+4+1+2+4=23）。
5. **Kyverno CLI 測試 61/61 通過**：v1.19.2 跑 9 個目錄 54 tests 全過；2 個 `*-mutate-cel` 目錄在 v1.19.2 会 panic（cel-go `reflect.Set` bug，非政策問題），改用 v1.20.0 跑 7 tests 全過（3+4）。
6. **多層防衛實測確認**：映像來源的實際 enforcement 层是 Kyverno CEL ValidatingPolicy `tenant-images`（READY=true）；VAP `tenant-image-source` 因參數 CM 仍為佔位字（`REPLACE_ACCOUNT...`）而守衛放行——此為設計行為（未填時不挡合法来源），與 BC 修正一致。

## 證據

### ① VAP 測試腳本重跑（2026-12-16，真叢集）

```
$ bash tests/vap/run-vap-tests.sh
PASS: S1 占位字参数→放行
PASS: S2 真实host+非ECR映像→拒绝
PASS: S3 合法ECR digest→放行
PASS: S4 别人租户路径→拒绝
PASS: S5 自己租户路径→放行
PASS: S6 参数CM删除+Allow→放行
PASS: N1 一般用户建Node→拒绝
PASS: N2 system:nodes群組通過 VAP（RBAC 第二层挡下属预期）
结果：*** 通过 / 0 失败

$ bash tests/vap/run-system-nodes-identity-tests.sh
PASS: I1 管理员 CREATE Node → 拒绝［VAP(system-nodes-identity)］
PASS: I2 节点身分建立别台节点 → 拒绝［Node authorizer］
PASS: I3 非 node 的 system:nodes 身份建 Node → 拒绝［VAP(system-nodes-identity)］（本政策独有防护）
PASS: I4/I5 节点注册自带 tenant/pool 标签 → 拒绝［NodeRestriction(内置)］
PASS: I6 节点身分注册自己的干净 Node → 放行
PASS: I7 节点 UPDATE 新增 tenant 标签 → 拒绝［NodeRestriction(内置)］
PASS: I8 节点 UPDATE 加 annotation（保留既有标签） → 放行
PASS: I9 管理员 UPDATE 加 tenant 标签 → 放行
PASS: I10 节点数不变（5）、无 iptest 残留
结果：*** 通过 / 0 失败
```

### ② 真實政策在位檢查（`kubectl get validatingadmissionpolicy`）

| VAP | validations | 編譯/Programmed 異常 | binding |
|---|---|---|---|
| tenant-host-isolation | 4 | 0 | ✅ |
| tenant-image-source | 1 | 0 | ✅（paramRef `kube-system/tenant-image-source-params`） |
| tenant-kata-annotations-and-svc | 2 | 0 | ✅ |
| tenant-runtimeclass-and-nodes | 4 | 0 | ✅ |
| system-nodes-create-only | 1 | 0 | ✅ |
| system-nodes-identity | 4 | 0 | ✅ |
| ebs-csi-node | 5 | 0 | ✅ |
| safe-upgrades.gateway.networking.k8s.io | 2 | 0 | ✅ |

### ③ 本輪新實測：真實 VAP 拒絕生效（臨時 ns `t-jp-vapcheck`，labels tenant+tier=shared；全 dry-run，測後 ns 已刪、`kubectl get ns` 確認 NotFound）

| # | 情境 | 結果 | 攔截层 |
|---|---|---|---|
| T1 | hostNetwork: true Pod | ❌ 拒絕 | tenant-host-isolation |
| T3 | `io.katacontainers.config.hypervisor.default_vcpus` annotation | ❌ 拒絕 | tenant-kata-annotations-and-svc |
| T4 | Service type=NodePort | ❌ 拒絕 | tenant-kata-annotations-and-svc |
| T5b | 共享池 `runtimeClassName: crun`（集群已装之非 kata RC） | ❌ 拒絕 | tenant-runtimeclass-and-nodes |
| T2b | 暫將參數 CM 指向假 ECR host 後，`nginx:latest` | ❌ 拒絕 | tenant-image-source（測後 CM 已還原原值並驗證） |
| N1 | 管理員 `kubectl create` Node（dry-run=server） | ❌ 拒絕 | system-nodes-* VAP |
| T2d | 真實 host（175827184138/us-west-2）＋自己租戶路徑 digest＋kata | ✅ 放行 | VAP 守衛＋Kyverno tenant-images 均通過 |
| T2e | 別人租戶路徑（tenants/other-tenant/）digest | ❌ 拒絕 | Kyverno CEL `tenant-images`（READY=true） |

註記（初輪兩項「非预期」之解析，非失敗）：
- **T2 初輪放行**：參數 CM 為佔位字時 VAP 守衛放行＝設計行為（S1 同语义）；實際 enforcement 由 Kyverno `tenant-images` 承担（T2b/T2e 已證其生效）。
- **T5 初輪用 `runtimeClassName: runc` 被拒但非 VAP**：集群未安装名为 `runc` 的 RuntimeClass，由 RuntimeClass 存在性检查先挡；改用集群已装的 `crun` 重测，确认由 tenant-runtimeclass-and-nodes 拒绝（T5b）。

### ④ Kyverno CLI 測試重跑（policies/kyverno/tests/，10 目錄）

| 目錄 | CLI | 結果 |
|---|---|---|
| dedicated-mutate | v1.19.2 | 2/2 |
| dedicated-validate | v1.19.2 | 3/3 |
| dedicated-validate-cel | v1.19.2 | 5/5 |
| dedicated-mutate-cel | v1.20.0 | 3/3 |
| shared-pool-mutate | v1.19.2 | 3/3 |
| shared-pool-validate | v1.19.2 | 8/8 |
| shared-pool-validate-cel | v1.19.2 | 12/12 |
| shared-pool-mutate-cel | v1.20.0 | 4/4 |
| tenant-images | v1.19.2 | 9/9 |
| tenant-images-configured | v1.19.2 | 5/5 |
| windows-validate | v1.19.2 | 7/7 |

合計 **61/61 通過**。`*-mutate-cel` 在 v1.19.2 會 `panic: reflect.Set: value of type *structpb.Struct is not assignable to type *structpb.Value`（cel-go v0.30.0 list 轉換 bug，於 MutatingPolicy patch 路徑觸發）——該兩目錄测试档头已註明依 v1.20.0 設計，故以 v1.20.0 執行；v1.20.0 不能用来看 legacy `kyverno.io/v1` 目录（会报 removed execution），两版本各跑其适用子集。

### ⑤ 集群 Kyverno 侧现状（本輪觀察）

- kyverno controller pods 全 Running（admission ×2、background、cleanup、reports）。
- CEL ValidatingPolicy `tenant-images`：READY=true（enforcement 生效，T2d/T2e 實測佐證）。
- 4 條 legacy ClusterPolicy（dedicated-mutate/validate、shared-pool-mutate/validate）：**READY=False**，message＝「legacy kyverno.io policies are no longer supported, migrate to policies.kyverno.io」——與 STATUS-MATRIX 1.16【WORKPKG-GW】BL-062 記載一致。
- 集群上無任何 `MutatingPolicy` 資源（`kubectl get mutatingpolicy -A` 空）。

## 未解決事項

1. **Mutation gap 未解（沿用 WORKPKG-GW 判定）**：legacy mutate 政策 READY=False 且集群未部署 CEL MutatingPolicy → 共享池 `runtimeClassName: kata` 自動注入、dedicated 池 nodeSelector/toleration 自動注入**在集群侧未生效**。驗證面已由 VAP `tenant-runtimeclass-and-nodes` _cover（拒非 kata），但「補注入」仍需部署 `shared-pool-mutate-cel.yaml`／`dedicated-mutate-cel.yaml`（CLI 已證 7/7 可過）到集群。
2. **`tenant-image-source` 參數 CM 仍為佔位字**（`REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com`）：VAP 层守衛放行中；实际挡源靠 Kyverno `tenant-images`（已填真實值 175827184138／us-west-2）。待 Terraform/ECR 定案後回填 VAP 參數使兩层一致（與 1.20 AppProject 佔位符回填同一依赖）。
3. **tcp-gateway ServiceAccount 的 NodePort/LB 例外未解**（1.17a 既有残留，WORKPKG-IW 已记）：VAP 无法依 `request.userInfo` 排除特定 SA，本輪 T4 实测确认 NodePort 一律被拒（含平台 SA 情境）；仍待 chart 层或 matchConditions 方案。
4. **`platform.hwyuan.uk/tier` 標籤來源未在 repo 內定義**（WORKPKG-F ② 已記）：本輪實測以手动 label 的 ns 驗證 VAP 行為无碍，但正式部署链（portal-api／chart）仍需補齊注入方。
5. **CLI 版本双轨**：`KYVERNO-CLI-TESTS.md` 目前只记 v1.19.2 的 20/20；本轮实际为 61/61（含 v1.20.0 跑的 mutate-cel）。建议后续工作包把 v1.20.0 双版本跑法与 panic 解析写入该文件（超出本工作包可写范围，仅记录）。
6. **`kubectl apply -f policies/vap/` 整目錄對 kustomization.yaml 報錯**（WORKPKG-F 残留缺口 #3）：本輪未重测 apply 路径（测试脚本未触及）；gitops 端仍须用 `-k` 或列档。
