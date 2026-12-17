# WORKPKG-BZ8 — P3 小修包（seed_demo、ns 命名、hop 註解、KVM TF、alembic、測試 region、README）

> 日期：2026-12-17。範圍：review 發現的 7 項小修；全部為本機程式碼／文件變更，
> **未動 live 叢集、未 apply 任何 Terraform、未改任何 AWS 資源**。

## 1. seed_demo.py：demo 租戶補 cognito_sub、run_options 補 volumes

檔：`hwyuan-portal/backend/scripts/seed_demo.py`

- 問題①：L65-72 建的 demo tenant 沒有 `cognito_sub` → admin／Cognito 對應流程缺值。
- 問題②：L117、L126 示範 app 的 `run_options` 只有 `{replicas, ports}`，缺 `volumes` key
  → 詳情頁（`frontend/app/apps/[id]/page.tsx` 直接讀 `run_options.volumes.length`）会崩。

修改：

- 新增 `DEMO_COGNITO_SUB = "demo-cognito-sub-seed"` 常數與 `--cognito-sub` CLI 參數
  （空字串＝不設）；`seed(db, cognito_sub=...)` 建 tenant 時帶入。
- 冪等修復：重跑時若旧版 seed 建的 tenant `cognito_sub IS NULL` → 補齊；
  若 app `run_options` 缺 `volumes` key → 補 `volumes: []`（用 **key 存在性**判斷，
  不能用 truthiness——空 list 是合法值，否則每次重跑都會誤標 updated）。
- `run_options` 统一经 `_run_options(replicas)` 產生（含 `volumes: []`）。

驗證：

- `scripts/seed_demo.py --db-url sqlite:////tmp/bz8_seed.db` 建立成功，DB 讀回確認
  tenant 带 `cognito_sub`、兩個 app 的 `run_options` 都含 `volumes: []`。
- 模拟 legacy 列（`cognito_sub=NULL`＋run_options 缺 volumes）重跑 → 两欄位皆修復、
  `apps_updated=1`、其余冪等（`tenant_created=false`）。
- `pytest tests/test_seed_demo.py` → 3 passed（含 idempotent／drift-converge 回归）。

## 2. namespace 命名統一：一律以 `tenant.namespace` 為準

檔：`hwyuan-portal/backend/app/services/k8s_exec.py`（L33-49 附近）、
`app/services/argocd_kubectl.py`（docstring 註記更新）

- 問題：`pod_selector_for()` 用 `f"tenant-{app.tenant_id}"` 推導 ns，但實際落地慣例是
  `create_tenant`／`direct_deploy` 的 `t-<username>`（DB `Tenant.namespace` 欄位）
  → 两套命名不一致；`k8s_exec_real.resolve_namespace()` 虽优先取 DB，但 selector 层
  仍回传错误值。
- 修改：`pod_selector_for()` 现先安全读 `app.tenant.namespace`（DB source of truth，
  detached／lazy-load 异常时不抛错），拿不到才退回 `tenant-<tenant_id>` legacy fallback；
  `resolve_namespace()` 行为不变（其既有优先序与之兼容）。
- `argocd_kubectl.py` docstring 的【不確定】註記更新为「已統一」說明。
- 未改 `direct_deploy.delete()`／`argocd_kubectl.destination_namespace()` 的
  `t-<username>` 前缀推導——这两处只有 resource name、无 DB session，且前缀推導結果
  与 DB 值一致；已在 docstring 註記因。

驗證：`pytest tests/test_workpkg_mk.py tests/test_workpkg_l.py`（resolve_namespace／
select_pod／logs command 回归）→ 全数通过；全套 `pytest tests/` → **880 passed**。

## 3. lab-cluster main.tf：IMDS hop limit 註解修正

檔：`hwyuan-infra/terraform/lab-cluster/main.tf`（control LT，原 L277-279）

- 問題：註解写「hop limit 1」但实际值 `http_put_response_hop_limit = 2`。
- 修改：註解改为与实际一致（2），并註记原因：集群内 ESO／velero／ECR 相关元件
  （pod 内取 node role 凭證的路径）需穿透一层容器网路存取 IMDS；hop 1 会让它们
  拿不到凭證。worker LT 的 hop 1 註解（RC1 安全底线）本来就与实际一致，未动。
- 纯註解变更，不影响 plan／state。

驗證：`terraform fmt -check`（lab-cluster）→ exit 0。

## 4. hwyuan-worker-kvm（m8i.large）Terraform 化

新檔：`hwyuan-infra/terraform/lab-cluster-kvm/`（`main.tf`、`templates/worker-userdata.sh.tftpl`、`README.md`）

- 背景：第 5 台节点 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、m8i.large、NV enabled、
  us-west-2c）为手动 launch、不在 TF 管理内（`docs/WORKPKG-GV.md` §5「集群外管理缺口」）。
- 交付：独立 TF 模块（不塞进 lab-cluster，避免与现有 tfstate 纠缠）：
  - `create_kvm_worker` 预设 **false**（count=0）→ 即使被引用也不会建资源、不变更 live。
  - `cpu_options { nested_virtualization = "enabled" }`、根碟 50GB gp3 **encrypted**
    （CX 建议；live 节点为 40GB 未加密，收编时以 `ignore_changes` 处理或重建）。
  - worker IMDS hop limit 1（与 lab-cluster worker LT 一致）。
  - userdata template 标 `hwyuan.uk/pool=kvm`（与共享池 worker 区隔）。
  - README 记载收编 live 节点的 `terraform import` 步骤与 tfvars 必填项。
- **未 init、未 apply、无 tfstate**（验证用的临时 `.terraform/` 已清除）。

驗證：`terraform fmt -check -recursive` → OK；`terraform init -backend=false` ＋
`terraform validate` → **Success! The configuration is valid.**

## 5. alembic.ini ＋ 測試 region

檔：`hwyuan-portal/backend/alembic.ini`、`backend/tests/test_workpkg_iz.py`（L203 测试）

- `alembic.ini` 加 `prepend_sys_path = .` → alembic CLI 从 backend/ 执行时
  `env.py` 的 `import app.db`／`app.models` 必可解析（不再依赖 cwd／PYTHONPATH）。
- `test_apply_alert_backend_boto3_with_topic_injects` 加
  `monkeypatch.setenv("AWS_DEFAULT_REGION", "us-west-2")` → boto3 default chain
  建 client 需 region；测试环境无 `AWS_DEFAULT_REGION`／`~/.aws/config` 时
  原本会 `NoRegionError`，现固定不依赖宿主环境。

驗證：`.venv/bin/python -m alembic heads` → head 正常解析（exit 0）；
`env -u AWS_DEFAULT_REGION -u AWS_REGION pytest tests/test_workpkg_iz.py` → passed
（确认无 region 环境下测试仍稳）。

## 6. README.md 改寫

檔：`hwyuan/README.md`

- 删 AWS 帳號 ID `175827184138`（原 L35）与 control 节点公網 IP `44.247.27.229`
  （原 L37，两处）→ 改为「敏感环境资讯不写入本档；权威值见 `lab/AWS_RESOURCES.md`
  与 `aws ec2 describe-instances`」。
- 專案說明更新：「多租戶 GPU 共享平台」→「多租戶應用共享平台（K8s-based app
  hosting）」；「RKE2 四節點」→「五節點」（含 `hwyuan-worker-kvm`，指向新 TF 模块
  与 WORKPKG-GV／HT）；「任務 0.7 未開始／尚未接上 Argo CD」→ 与现况对齐
  （0.7：repo 未建未 push；Argo CD 已安装于 Lab 但 GitOps repo 仍骨架）。
- Lab 摘要日期 2026-12-16 → 2026-12-17。

驗證：`grep -n "175827184138\|44\.247\.27\.229" README.md` → 无命中（exit 1）。
注：`STATUS-MATRIX.md` 等其他档仍含帳號 ID（本包范围仅 README）。

## 7. 驗證總表

| 项目 | 指令 | 结果 |
|---|---|---|
| backend 全套测试 | `pytest tests/ -q` | **880 passed** |
| seed_demo 实跑＋legacy 修复 | `seed_demo.py --db-url sqlite:////tmp/...` ＋ DB 读回 | OK（cognito_sub／volumes 齐） |
| alembic | `python -m alembic heads` | exit 0 |
| lab-cluster TF | `terraform fmt -check` | exit 0 |
| lab-cluster-kvm TF | `terraform fmt -check` ＋ `validate` | Success |
| README 敏感值 | grep 帳號 ID／IP | 0 命中 |

## 未做／边界

- 未变更 live：无 kubectl apply、无 terraform apply、无 AWS API 写入。
- `lab-cluster-kvm` 模块未接进任何 parent module／CI（收编 live 节点属后续 owner 决策）。
- README 仅改根层一份；`STATUS-MATRIX.md`、`lab/*.md` 内的帳號 ID／IP 未动
  （本包指定范围仅 README.md；如需全面清除应另开包）。
- `direct_deploy.delete()`／`argocd_kubectl.destination_namespace()` 的 name-prefix
  ns 推導保留（无 DB 可用；结果与 DB 一致，docstring 已註记）。