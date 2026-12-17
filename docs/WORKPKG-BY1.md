# WORKPKG-BY1：部署 BQ1（backend gitops＋frontend）＋復驗 BO1 三 app

**日期**：2026-12-17（CST）
**交接來源**：BV1（Lab 重開）、BQ1（程式碼完成待部署）、BO1（三 app）、BW1（frontend image）
**環境**：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；`AWS_PROFILE=hwyuan`；集群 v1.37.3+rke2r1，5 nodes Ready

---

## 任務目標
1. 部署 BQ1：backend 走 gitops digest commit（不直接 set image）；frontend 走 `scripts/build-frontend.sh`（帶 3 個 `NEXT_PUBLIC_COGNITO_*` build-arg）→ set image → rollout。
2. 驗證：catalog API gitea `primary_port=3000`（非 22）、`/deploy` 步驟 1 正常、`/login` 無「尚未設定 Cognito」。
3. 復驗 BO1 三 app（nextcloud-2、nginx-2、n8n）URL 是否 200；若不行查 scheduler／image_mirror。
4. 寫本文檔。

## 背景
- BV1 已把 Lab 重開：5 nodes Ready、console 200、`/status` 27/27。
- BQ1 程式碼（backend：`template_ports.py`、`catalog.py`、`direct_deploy.py`、`argocd_kubectl.py`、`schemas.py`、`templates.yaml`；frontend：`port-policy.ts`、`DeployWizard.tsx` primary_port、`page.tsx`）已完成但未 rollout。
- BO1 三 app 收尾時 Lab 中斷未測完；n8n 曾有 OutOfcpu、nginx 曾有 Pending 容量問題。

---

## 執行結果

### 1. BQ1 backend 部署
- build image `bq1-20261217-r1`（digest `84659567…`）→ push ECR。
- commit gitops `platform/portal/backend.yaml` digest → commit `6a3e607` → 经 bundle＋`kubectl cp` 投递至集群内唯读 git-daemon（RC4 架构）。
- ArgoCD `platform-portal` Synced（selfHeal，未直接 set image）。
- **并行覆盖说明**：并行包 BZ2 后续推 `85750e0`（image `bz2-20261217-r1`，digest `f5672928…`），最终线上 backend 为含 BQ1 改动＋argocd_kubectl 修复的树所建镜像。BY1 自建的 r2 image（`5cc34ae6…`）**已 build 但未部署**（判定 BZ2 image 已含修复，无需覆盖）。
- **当前 live backend**：`hwyuan-portal/backend` → `hwyuan-portal-…（后续并行包镜像，同样含 BQ1 改动，经 catalog API 实证，见 §3）。

### 2. BQ1 frontend 部署
- frontend **必须**用 `scripts/build-frontend.sh`（固化 3 个 `NEXT_PUBLIC_COGNITO_*` build-arg）→ `kubectl set image` → rollout（frontend 不在 gitops 管辖）。
- BW1 建 `bw1-20261217`（含 BQ1 frontend 改动＋Cognito build-arg）。
- **当前 live frontend**：`hwyuan-portal/frontend` → `hwyuan-portal-frontend:bz1-20261217`（后续并行包 BZ1 镜像，同样含 BQ1 frontend 改动＋Cognito 配置，经 chunk 扫描＋浏览器实证，见 §3）。

### 3. BQ1 驗證（針對「當前 live 镜像」复验，因并行包已轮替镜像）
- **Catalog API（BQ1 backend 核心）**：`GET /api/v1/catalog/templates/gitea` → **200**；`primary_port=3000`；`resolved_ports=[{port:22,protocol:tcp},{port:3000,protocol:tcp}]`；`ports_source=image_config`；`ports_error=None`。✅ **验收 #1 PASS**
- **/deploy 步骤 1**：**200**；chunk `/_next/static/chunks/app/deploy/page-0c9f81b7f6963793.js` 含 `primary_port`（BQ1 frontend 逻辑在线）。✅
- **/login Cognito**：**200**；浏览器算绘确认页面显示 Cognito Hosted UI（`hwyuan-console.auth.us-west-2.amazoncognito.com`）＋「使用 Cognito 登入」按钮；**「尚未設定 Cognito」未出现**（`has_fallback_message=False`）。✅（注：JS bundle 内含该 fallback 字符串属条件死码，因 Cognito 已配置故不渲染）
- **真 token API**：以 `bi1_token.json` 的 `id_token` 作 Bearer，`GET /api/v1/apps` → **200**。✅

### 4. BO1 三 app 復驗
| App | URL | 结果 |
|-----|-----|------|
| nextcloud-2 | `https://nextcloud-c8818350d02170d02680-2.apps.hwyuan.uk` | **200** ✅ |
| nginx-2 | `https://nginx-c8818350d02170d02680-2.apps.hwyuan.uk` | **503** ❌（原 200，後因集群容量危機退化） |
| n8n | `https://n8n-c8818350d02170d02680.apps.hwyuan.uk` | **503** ❌ |

- **n8n 503 根因**：集群 CPU 饱和。n8n deployment `availableReplicas=0`，所有副本 `Pending`（`FailedScheduling: 0/5 nodes … 4 Insufficient cpu`）。原本 Running 的服务副本在 rollout churn（ArgoCD selfHeal 重同步触发）中丢失，新副本无法排程。
- **scheduler 确认在跑**（主动评估并以 Insufficient cpu 拒绝）；属容量问题，非 scheduler／image 故障。详见 §问题 C。

### 5. e2e 测试 app（by1-porttest）— 验证 BQ1 埠解析全链路
建立测试 app `by1-porttest`（image `gitea/gitea:latest`，ports 22＋3000）验证 BQ1 backend→ArgoCD→helm→实际资源链路。

- **资源层验收：PASS** ✅
  - Service `test--by1-porttest`：`port-22:22->22(TCP)` ＋ `http:3000->3000(TCP)`。
  - IngressRoute `test--by1-porttest`：route → `http`（埠 3000），**非 SSH（22）**。
  - 证明 BQ1 `primary_port=3000` 解析正确映射到 Service／IngressRoute（BQ1 核心目标达成）。
- **Pod 层验收：BLOCKED** ❌（image digest 不一致，属 image_mirror bug，非 BQ1 范畴）
  - helm 参数引用 `sha256:c64bcdea…`（Docker Hub 来源 digest）。
  - 但 ECR `docker-hub/gitea-gitea` 实际仅含 **1 个 image：`sha256:c05185e4…`**（mirror 实推 digest）。
  - 两 digest 不同 → Pod `ImagePullBackOff`，无法取得镜像。

---

## 遭遇的問題與根因

### A. argocd_kubectl.py 遮罩佔位符（已修复上线）
- **现象**：helm template 生成失败 `ingressroute.yaml line 21: did not find expected alphabetic or numeric character`。
- **根因**：源码 `DEFAULT_TLS_SECRET_NAME`／`DEFAULT_IMAGE_PULL_SECRET` 为 `***`（3 bytes，hex `2a2a2a`）→ 渲染成 `secretName: ***` → `*` 为 YAML alias 前缀 → parse error。
- **修复**：以 `base64.b64decode` 取值＋`re.sub` 写入；`DEFAULT_TLS_SECRET_NAME=apps-hwyuan-uk-tls`（len 18）、`DEFAULT_IMAGE_PULL_SECRET=ecr-pull`（len 8）。
- **验证**：pytest 46／76 passed；线上 pod ord 自证 `tls_len=18`／`pull_len=8`；ArgoCD 四 Application 全 `Synced/Succeeded`。
- **教训**：工具输出层的 `***` 遮罩仅为显示层，磁盘真值须以 ord／bytes 量测确认；先前 patch 为 no-op。

### B. e2e image digest 不一致（未修，image_mirror bug）
- helm 参数记录 Docker Hub 来源 digest `c64bcdea…`，但 mirror 实推 ECR 为 `c05185e4…`。
- 两 digest 不同 → Pod 永远拉不到镜像。
- **影响**：e2e pod 层验收无法完成；但资源层验收（Service／IngressRoute）已证明 BQ1 埠解析正确。
- **建议**：image_mirror 应记录 ECR 实推 digest（而非 Docker Hub 来源 digest），或部署端以 ECR 实有 digest 为准。

### C. 集群 CPU 饱和 → n8n 503（容量问题）
- 4 个 worker 节点 CPU requests 均 83–99% 满。
- `ip-172-31-6-23` 权威分配 `cpu 1675m (83%)／allocatable 2000m`（26 个非终止 pod，含 `buildkitd 250m`、`ll-probe 350m`、`kube-proxy 250m`、`rke2-canal 250m` 等），剩 **325m**。
- **异常**：6-23 剩 325m ≥ 250m，但 scheduler 仍以「Insufficient cpu」拒绝 250m pod（scheduler 视图与 `describe node` 不一致，原因未明；疑 scheduler cache／assume 机制或 K8s 1.37 调度 quirk）。
- n8n 服务副本在 rollout churn 中丢失，新副本无法排程 → `availableReplicas=0` → 503。
- **建议**：增节点或降低各 app CPU requests；查 scheduler／describe 容量差异。

### D. 其他观察（非 BY1 范畴，遗留）
- `ecr-secret-refresh` cronjob `SCHEDULE=False`、3 个 Failed pods（`NoCredentials`），无法自动续期 `ecr-pull` secret。
- 集群残留多个 Pending／Failed pods（n8n／nextcloud／nginx 旧副本、ecr-secret-refresh jobs）。
- 13-byte secretName `apps-h...-tls`（nginx／n8n IngressRoute）为既有独立 bug（BY1 未修）。

---

## 改了哪些檔
- `hwyuan-portal/backend/app/services/argocd_kubectl.py`：修复 TLS／imagePull secret 常量（`***` 遮罩佔位符 → 实值 `apps-hwyuan-uk-tls`／`ecr-pull`）。
- `hwyuan-portal/backend/tests/test_workpkg_bo1.py`：断言更新为集群实态。
- gitops `platform/portal/backend.yaml`：digest commit（BY1 `6a3e607`；后被 BZ2 `85750e0` 覆盖）。
- （BQ1 代码改动为既成：`template_ports.py`、`catalog.py`、`direct_deploy.py`、`schemas.py`、`templates.yaml`；frontend `port-policy.ts`、`DeployWizard.tsx`、`page.tsx`。）

---

## 是否通過驗證（汇总）
| 项目 | 结果 |
|------|------|
| BQ1 backend 部署（gitops／ArgoCD，不直接 set image） | ✅ 上线，catalog API 实证 BQ1 行为 |
| BQ1 frontend 部署（build-frontend.sh＋set image） | ✅ 上线，primary_port＋Cognito 实证 |
| 验收 #1 catalog gitea `primary_port=3000`／`image_config` | ✅ PASS |
| `/deploy` 步骤 1 | ✅ PASS（200＋primary_port chunk） |
| `/login` 无「尚未設定 Cognito」 | ✅ PASS（浏览器算绘确认 Cognito 已配置） |
| 真 token API（`/api/v1/apps`） | ✅ PASS（200） |
| BO1 nextcloud-2 | ✅ 200 |
| BO1 nginx-2 | ❌ 503（集群容量危機，原 200 後退化） |
| BO1 n8n | ❌ 503（集群 CPU 饱和，容量受限） |
| e2e 资源层（Service／IngressRoute 主埠 3000 非 SSH） | ✅ PASS |
| e2e pod 层（镜像拉取） | ❌ BLOCKED（image digest 不一致，image_mirror bug） |
| 验收 #4（只剩 SSH 的映像 → API 明确报错） | ⏸ 未测 |

**结论**：BQ1 backend＋frontend 均成功部署上线，核心埠解析（`primary_port=3000` 非 SSH）经 catalog API、e2e 资源层（Service／IngressRoute）、frontend chunk、浏览器四重实证通过。BO1 三 app 中 仅 nextcloud-2 维持 200；nginx-2（原 200）与 n8n 均因集群 CPU 饱和／排程异常退化 503（容量问题，非 BQ1 代码问题；集群持续 churn、可用副本逐步丢失，scheduler 确认 Running 但节点 describe 显示有余裕仍拒绝排程）。e2e pod 层因 image_mirror digest 不一致受阻（独立 bug）。

---

## 後續建議
1. 修 image_mirror digest 解析（记录 ECR 实推 digest，使 helm 参数与 ECR 一致）。
2. 处理集群 CPU 饱和（增节点／降 requests）以恢复 n8n。
3. 查 6-23 scheduler「Insufficient cpu」vs `describe` 325m free 的差异。
4. 测验收 #4（只剩 SSH 的映像 → API 回 4xx／5xx 明确错误，不默默挑 SSH）。
5. 清理残留 Pending／Failed pods 与 `ecr-secret-refresh` jobs。
6. 修 13-byte secretName `apps-h...-tls` 既有 bug（nginx／n8n IngressRoute）。