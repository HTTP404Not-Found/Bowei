# 評估：staging 環境（任務 2.12）

> 版本：v0.1（2026-12-16）｜DoD（tasks.md 第 324–325 行）：同一套 Terraform 以變數產生 staging。
> 狀態標記：【未実測】＝未在環境中驗證；【推定】＝建議值，與實際不符時以實際為準。

## 1. 目的

以同一套 Terraform code、不同變數產生 staging 環境，讓 Phase 2 的功能（Windows、EFS、排程等）在正式環境部署前可先驗證，降低直接動 prod 的風險。本文件設計 staging 的變數化方式與資源裁剪策略。

## 2. 設計原則

- 【推定】同一份 Terraform module／workspace 結構，以 `env` 變數（`prod`／`staging`）切換差異；不 fork codebase。
- 【推定】staging 與 prod 共用相同 Region（us-west-2）與 AZ 策略，但資源規模縮小、命名加 `staging-` 前綴，避免與 prod 資源混淆或誤删。
- 【推定】staging 不掛公网域名（或掛獨立子网域如 `staging.hwyuan.uk`【推定】），不對外服務租戶，僅供内部測試。

## 3. 變數差異表（【推定】，實際以 Terraform 变數定義為準）

| 变數 | prod | staging | 备注 |
|---|---|---|---|
| `env` | `prod` | `staging` | 命名前缀、标签来源 |
| 工作节点数量 | 每 AZ 最多 3 台 | 每 AZ 1 台或单 AZ | 成本裁剪【推定】 |
| 控制节点数量 | 1（Phase 2 现状）或 3 | 1 | staging 不做 HA【推定】 |
| 机型 | 依 decisions.md 第 16–17 项 | 同左或更小 | Learner Lab 限制同 prod |
| 域名／DNS | `apps.hwyuan.uk` 等 | 独立子网域或不挂 | 【推定】 |
| EFS／EBS 规模 | 正式容量 | 最小容量 | 【推定】 |
| 监控告警 | 正式 SNS／告警 | 缩减或关 | 【推定】 |
| 计费标签 | 正式 | `env=staging` | 便于成本归集 |

## 4. 实施方案

1. Terraform 结构：确认现有 Terraform 是否已以 workspace／variable 区分环境；若否，引入 `env` variable 与 `locals` 命名前缀【未実測：现有 Terraform 结构需检视】。
2. State 隔离：staging 用独立 state（local backend 或 S3 backend key 区分）【推定】。
3. 部署顺序：staging 先部署基础层（VPC、节点），再部署平台组件，与 prod 相同 pipeline【推定】。
4. 验证内容：Phase 2 各任务（Windows、EFS、resize、排程）先在 staging 跑 §各评估文件的验证计划，再决定 prod 部署。
5. 销毁策略：staging 可整体 `terraform destroy` 以省成本；prod 不可【推定】。

## 5. 未验证事项汇总（全部【未実測】）

1. 现有 Terraform code 的环境参数化程度（是否已支持变数切换）。
2. Learner Lab 额度是否允许同时维护 staging＋prod 两套资源。
3. staging 域名与 DNS 策略（是否挂公网）。
4. 监控／告警在 staging 的裁剪程度。
5. CI 是否需区分 staging／prod pipeline（与 docs/CI.md 子代理的产出对接，本文件不重述）。

## 6. 结论状态

本文件为设计，无实测数据；任务 2.12 无 `[待実測]` 标记但实作依赖现有 Terraform 结构检视，维持未完成状态，待 §4 步骤 1 检视后实作。
