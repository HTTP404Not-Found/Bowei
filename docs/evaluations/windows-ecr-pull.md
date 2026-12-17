# 評估：Windows ECR 拉取（任務 2.16）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 334–335 行 DoD（`[待確認]`）。
> 本檔補充 `docs/windows/README.md` §5，給出方案決策树與驗收；未呼叫任何 aws CLI／kubectl，未寫入金鑰。

## 1. 目的

讓排程在 Windows 節點（2.14）的租戶 Pod 能從私有 ECR（或平台 registry）拉取 Windows 映像，認證机制與 Linux 侧一致或等安全，避免 Windows 路徑出現第二套認證邏輯。

## 2. 對應 DoD 逐條

DoD 原文：「Windows 版 ecr-credential-provider 可用，或改由控制器每 6 小時輪替 imagePullSecret；私有 ECR 映像可拉」。

| DoD 項目 | 設計回應 |
|---|---|
| 方案 A：Windows 版 ecr-credential-provider | kubelet 的 credential provider 机制（`--credential-provider-config` 指向二進位）在 Windows kubelet（rke2.exe agent 内嵌 containerd）上是否可執行 Linux ELF 二進位？**否**——Windows 需 PE 二進位【推定：containerd on Windows 執行 Windows 原生執行檔】。上游 kubernetes/cloud-provider-aws 的 `credential-provider`（eksd 版 `aws-iam-authenticator`/`docker-credential-ecr-login`）**是否發布 Windows 版本不確定**【不確定：需查上游 release assets 是否含 windows/amd64】。若無 → 方案 A 出局 |
| 方案 B：控制器每 6 小時輪替 imagePullSecret | 平台侧控制器（既有 operator 框架或 cronjob）：對每個租戶 namespace 呼叫 `aws ecr get-authorization-token`（12 小時有效【推定：依 ECR 文件】）→ 更新 `.dockerconfigjson` secret（6 小時輪替留一半緩衝）→ Windows Pod 以 `imagePullSecrets` 拉取。安全：token 僅存於 K8s secret（encrypted at etcd【不確定：RKE2 etcd 加密默認状態】），不落 Git／日誌【全域規則】 |
| 私有 ECR 映像可拉 | 驗收：租戶 namespace 内建一個引用私有 ECR Windows 映像的 Pod → imagePull 成功 → Pod 排到 Windows 節點執行 |

**決策順序**（README §5 已定）：先查方案 A 上游 Windows 二進位是否存在；不存在即採方案 B。本檔建議：**直接以方案 B 為主設計**，方案 A 僅作查證（避免在不确定项上等待）。

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| docker-credential-ecr-login | 随 eksd release【不確定：版本】 | https://github.com/awslabs/amazon-ecr-credential-helper | Linux 侧既有；Windows 二進制存在性待查 |
| kubelet credential provider 机制 | K8s 内建 | https://kubernetes.io/docs/tasks/tools/configure-kubelet-credential-provider/ | 方案 A 机制本體 |
| AWS CLI／SDK（控制器用） | boto3 或 aws-sdk-go | https://docs.aws.amazon.com/sdk/ | `ecr get-authorization-token` 呼叫 |
| Kubernetes secret（dockerconfigjson） | 内建 | — | 方案 B 載體 |

## 4. 部署方式

- **K8s manifests**（方案 B）：新增 `hwyuan-gitops/platform/ecr-secret-rotator/`（或並入既有 operator）：CronJob 每 6h（`0 */6 * * *`【推定】）→ list 租戶 namespace → 更新 secret；RBAC 限本叢集 secrets 寫權限＋租戶 namespace 范围。
- **AWS 資源**：ECR repository 既有（`tenants/<租戶>/` 路徑對接 2.7）；rotation 控制器需 ECR pull 權限（per-tenant role 在 Lab 不可建 → 阻塞，見風险）。
- **不改 repo 程式碼**：本文件僅設計。

## 5. 風險與限制

1. **Learner Lab IAM 受限**：不能建 IAM role → per-tenant ECR 存取角色在 Lab 不可行；Lab 只能用 `LabInstanceProfile`（無 ECR 權限【不確定】）驗證流程骨架。
2. **憑證撤銷**：explicit deny 期間 ECR push/pull 全部冻結（STATUS-MATRIX 2026-12-16），無法實測。
3. **方案 A 不确定性**：上游 Windows 二進位存在性【不確定】；若強行走方案 A 需自行交叉编譯，维護成本高【推定】。
4. **token 有效期假設**：ECR token 12 小時【推定：依 ECR 官方文件，需復驗】；6h 輪替的缓冲合理性依赖此假設。
5. **secret 輪替竞態**：輪替瞬間舊 secret 失效窗口【推定：ECR token 更新后舊 token 是否立即失效不確定】→ 缓解：新 secret 就绪后再删除舊引用（K8s secret 原子更新，風险低【推定】）。
6. **xlarge explicit deny**：与本任務無直接關聯。

## 6. 預期實作步驟（每步 ≤4h）

1. （3h）查證上游 credential-provider Windows release assets（GitHub releases 頁面），結論回填本檔。
2. （4h）方案 B 控制器設計文檔：CronJob manifests＋RBAC＋輪替逻辑伪码（docs 層）。
3. （4h）与 2.1 Velero／2.7 image-builder 的 ECR 權限整合點梳理（避免重復建角色）。
4. （4h）叢集阻塞解除后：Lab 驗證輪替控制器 dry-run（fake token）＋secret 更新檢查。
5. （3h）私有 ECR Windows 映像拉取實測（需 2.13 汇入完成＋Windows 節點存在）。

## 7. 驗收方式

1. 方案 A 查證結論有明确記錄（存在→采用；不存在→方案 B 定案，寫入 DECISIONS-LOG 候選项）。
2. 輪替控制器 manifests 渲染通过（kustomize）；CronJob 排程正确。
3. 叢集實測：租戶 namespace 的 imagePullSecret 每 6h 更新（secret `resourceVersion` 或 annotations 時間戳變化為證據）。
4. 引用私有 ECR Windows 映像的 Pod 在 Windows 節點拉取成功並執行。
5. 無任何 token／密码寫入 Git、日誌或本文件（grep 驗證）。
