# 資料模型（DATA-MODEL）

> 來源：`hwyuan-portal/backend/app/models.py`（task 1.32 起累積）。
> ORM：SQLAlchemy 2.0（`Mapped` / `mapped_column`），Base 來自 `app.db`。
> 共 **13 張表**：`tenants`、`plans`、`apps`、`subdomains`、`registries`、
> `image_imports`、`usage_records`、`wallet`、`audit_logs`、`abuse_reports`、
> `nodes`、`autoscaling_groups`、`stacks`。

## 共同慣例

| 慣例 | 說明 |
|---|---|
| 主鍵 | 全部為 `id: String(32)`，預設值 `uuid.uuid4().hex`（32 字元、無連字號） |
| 時間 | `DateTime(timezone=True)`，預設 `datetime.now(timezone.utc)`；`updated_at` 另帶 `onupdate` |
| 枚舉 | 一律 `Enum(..., native_enum=False)`，以字串值儲存於 DB |
| 軟刪除 | `apps`、`stacks` 有 `deleted_at`（nullable）；其他表無軟刪除欄位 |
| JSON | `run_options`、`detail`、`definition`、`node_ids` 等以 `JSON` 欄位存放弹性結構 |

## 枚舉型別

| 枚舉 | 值 | 用途 |
|---|---|---|
| `TrustLevel` | `new` / `standard` / `trusted` | 租戶信任等級；閂控出站網路政策與可選方案 |
| `AppOS` | `linux` / `windows` | 应用操作系统 |
| `AppMode` | `service` / `job` / `interactive` | 部署模式：常駐服務／跑完即止／互動式 |
| `AppStatus` | `creating` / `running` / `stopped` / `error` / `deleting` | 应用生命周期状态 |
| `SubdomainStatus` | `active` / `in_recovery` / `reclaimed` | 子網域名狀態；`in_recovery`＝已釋放、等待保留期過渡 |

## ER 關聯文字圖

```
                         ┌─────────┐
                         │  plans  │  （方案型錄）
                         └────▲────┘
                              │ plan_id（可為 NULL）
┌──────────────┐   tenant_id   │
│  registries  ├───────────────┤
│ image_imports├───────────────┤
│usage_records ├───────────────┤            ┌──────────┐
│  audit_logs  ├─(可為 NULL)───┤───────────►│ tenants  │
│abuse_reports ├─(可為 NULL)───┤  N:1       │trust_level│
│   stacks     ├───────────────┤            │quota_*    │
└──────────────┘               │            └──┬────┬──┘
                               │        1:N    │    │ 1:1（tenant_id unique,
                               │        ┌──────▼┐   │  cascade delete-orphan）
                               │        │ apps  │ ┌─▼──────┐
                               │        └──┬────┘ │ wallet │
                               │           │      └────────┘
              app_id(可為 NULL) │           │ tenant_id
        ┌───────────────────────┼───────────┤
        │                       │           │
   ┌────▼───────┐        ┌──────▼───────┐   │
   │usage_records│       │ subdomains   │◄──┘（subdomains.tenant_id → tenants）
   └────────────┘        │ (app_id, fqdn,│
                         │  recoverable) │
                         └──────────────┘
   abuse_reports.target_app_id / target_tenant_id → apps / tenants（皆可為 NULL）

   ┌─────────┐  node_ids（JSON 陣列，鬆散參照、非 FK）  ┌────────────────────┐
   │  nodes  │◄─────────────────────────────────────────┤ autoscaling_groups │
   └─────────┘                                          └────────────────────┘
```

### 關聯摘要（FK 一覽）

| FK 欄位 | 來源表 → 參照表 | 可為 NULL | 備註 |
|---|---|---|---|
| `tenants.plan_id` | tenants → plans | 是 | 租戶所屬方案；未指派時 NULL |
| `apps.tenant_id` | apps → tenants | 否 | 一对多；`tenants.apps` relationship |
| `wallet.tenant_id` | wallet → tenants | 否 | **unique**，一对一；刪除租戶時 cascade 一併刪除錢包 |
| `subdomains.tenant_id` | subdomains → tenants | 否 | |
| `subdomains.app_id` | subdomains → apps | 是 | 释放后转 `in_recovery`，保留期后才可复用 |
| `registries.tenant_id` | registries → tenants | 否 | |
| `image_imports.tenant_id` | image_imports → tenants | 否 | |
| `usage_records.tenant_id` | usage_records → tenants | 否 | |
| `usage_records.app_id` | usage_records → apps | 是 | 平台级计量时可无 app |
| `audit_logs.tenant_id` | audit_logs → tenants | 是 | 系统级事件可无租户 |
| `abuse_reports.target_tenant_id` | abuse_reports → tenants | 是 | 举报对象 |
| `abuse_reports.target_app_id` | abuse_reports → apps | 是 | 举报对象 |
| `stacks.tenant_id` | stacks → tenants | 否 | |
| `autoscaling_groups.node_ids` | —（JSON 陣列） | — | 鬆散參照 `nodes.id`，**非** FK |

> `apps.subdomain`（String(63)）是子網域名 label 的**字串快照**，非 FK；
> 正式分配記錄在 `subdomains` 表。

---

## 表格式詳細說明

### 1. `tenants` — 租戶（Tenant）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| username | String(20) | unique, index | 登入用户名 |
| namespace | String(63) | unique | K8s 命名空間（DNS label 上限 63） |
| trust_level | Enum TrustLevel | 預設 `new` | 信任等級；影響出站政策與可用方案 |
| cognito_sub | String(128) | nullable, unique | AWS Cognito user sub |
| plan_id | FK → plans.id | nullable | 目前方案 |
| quota_apps | Integer | 預設 5 | 应用数量配额 |
| quota_cpu | Integer | 預設 2000 | CPU 配额（millicores） |
| quota_memory_mb | Integer | 預設 2048 | 記憶體配额（MB） |
| created_at | DateTime(tz) | 預設 now | 建立时间 |

Relationships：`apps`（1:N，back_populates）、`wallet`（1:1，cascade delete-orphan）。

### 2. `plans` — 方案（Plan）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| code | String(32) | unique | 方案代码 |
| name | String(64) | — | 方案显示名称 |
| price_cents | Integer | 預設 0 | 月base价格（分） |
| quota_apps | Integer | 預設 5 | 应用数量配额 |
| quota_cpu | Integer | 預設 2000 | CPU 配额（millicores） |
| quota_memory_mb | Integer | 預設 2048 | 記憶體配额（MB） |
| min_trust_level | Enum TrustLevel | 預設 `standard` | 購買所需最低信任等级 |
| windows_supported | Boolean | 預設 False | 是否支援 Windows 工作负载 |

### 3. `apps` — 应用（App）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | index | 所属租户 |
| name | String(63) | — | 应用名称 |
| image | String(512) | — | 容器镜像引用 |
| image_digest | String(128) | nullable | 镜像 digest |
| os | Enum AppOS | 預設 `linux` | 操作系统 |
| mode | Enum AppMode | 預設 `service` | 部署模式 |
| status | Enum AppStatus | 預設 `creating` | 生命周期状态 |
| run_options | JSON | 預設 `{}` | ports、env、volumes、resources、replicas、autoscaling… |
| replicas | Integer | 預設 1 | 副本数 |
| cpu_millicores | Integer | 預設 250 | 单副本 CPU（millicores） |
| memory_mb | Integer | 預設 256 | 单副本記憶體（MB） |
| persistent | Boolean | 預設 False | 是否使用持久化存储 |
| subdomain | String(63) | nullable | 子网域名 label（快照，非 FK） |
| created_at / updated_at | DateTime(tz) | onupdate | 建立／更新时间 |
| deleted_at | DateTime(tz) | nullable | 软删除时间戳 |

### 4. `subdomains` — 子网域名注册（Subdomain）

表约束：`UniqueConstraint("label", name="uq_subdomains_label")`。
业务规则：label 唯一；保留字在分配时拒绝；应用删除后转 `in_recovery` 并记录 `recoverable_at`，保留期满后方可复用。

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| label | String(63) | unique, index | 子网域名 label |
| fqdn | String(253) | — | 完整域名 |
| tenant_id | FK → tenants.id | index | 所属租户 |
| app_id | FK → apps.id | nullable | 绑定的应用；释放后为 NULL |
| status | Enum SubdomainStatus | 預設 `active` | active / in_recovery / reclaimed |
| released_at | DateTime(tz) | nullable | 释放时间 |
| recoverable_at | DateTime(tz) | nullable | 可再次分配时间（保留期届满） |
| created_at | DateTime(tz) | 預設 now | 建立时间 |

### 5. `registries` — 镜像仓库凭据（Registry）

秘密材料存于 AWS Secrets Manager，本表只存参照（task 1.36b）。

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | index | 所属租户 |
| name | String(64) | — | 凭据别名 |
| registry_host | String(253) | — | 仓库主机名 |
| secret_ref | String(253) | — | Secrets Manager ARN/名称 |
| created_at | DateTime(tz) | 預設 now | 建立时间 |

### 6. `image_imports` — 镜像导入（ImageImport）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | index | 所属租户 |
| source_image | String(512) | — | 来源镜像 |
| digest | String(128) | nullable | 导入后 digest |
| status | String(32) | 預設 `"pending"` | 导入状态（非枚举，自由字串） |
| detail | JSON | 預設 `{}` | 过程细节 |
| created_at / updated_at | DateTime(tz) | onupdate | 建立／更新时间 |

### 7. `usage_records` — 用量记录（UsageRecord）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | index | 所属租户 |
| app_id | FK → apps.id | nullable | 关联应用（可空） |
| period_start / period_end | DateTime(tz) | — | 计量区间 |
| cpu_core_hours | Float | 預設 0.0 | CPU 核心时 |
| memory_gb_hours | Float | 預設 0.0 | 記憶體 GB 时 |
| storage_gb_hours | Float | 預設 0.0 | 存储 GB 时 |
| network_gb | Float | 預設 0.0 | 网络流量（GB） |
| cost_cents | Integer | 預設 0 | 折算费用（分） |

### 8. `wallet` — 钱包（Wallet）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | **unique**, index | 一对一；cascade 随租戶删除 |
| balance_cents | Integer | 預設 0 | 余额（分） |
| low_balance_alert_cents | Integer | 預設 1000 | 低余额警戒线（分） |
| updated_at | DateTime(tz) | onupdate | 更新时间 |

Relationship：`tenant`（back_populates）。

### 9. `audit_logs` — 稽核日志（AuditLog）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | nullable, index | 关联租户（系统事件可空） |
| actor | String(128) | — | 操作者：cognito sub 或 `"system"` |
| action | String(64) | — | 动作名称 |
| target | String(253) | nullable | 操作对象 |
| detail | JSON | 預設 `{}` | 事件细节 |
| created_at | DateTime(tz) | server_default now | 记录时间 |

### 10. `abuse_reports` — 滥用举报（AbuseReport）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| reporter | String(253) | nullable | 举报者 |
| target_tenant_id | FK → tenants.id | nullable | 被举报租户 |
| target_app_id | FK → apps.id | nullable | 被举报应用 |
| reason | Text | — | 举报理由 |
| status | String(32) | 預設 `"open"` | 处理状态（自由字串） |
| created_at | DateTime(tz) | 預設 now | 举报时间 |

### 11. `nodes` — 集群节点（Node）

Operator API 用节点清单（task 1.54）；生产环境自集群/ASG 同步，portal 保留自有记录供管理 API 与再平衡规划。

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| name | String(128) | unique, index | 节点名称 |
| instance_type | String(64) | 預設 `""` | EC2 实例类型 |
| status | String(32) | 預設 `"active"` | `active` / `draining` / `removed`（自由字串） |
| cpu_capacity_millicores | Integer | 預設 8000 | CPU 容量（millicores） |
| memory_capacity_mb | Integer | 預設 32768 | 記憶體容量（MB） |
| zone | String(64) | nullable | 可用区 |
| created_at | DateTime(tz) | 預設 now | 建立时间 |

### 12. `autoscaling_groups` — 自动伸缩组（AutoscalingGroup）

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| asg_name | String(128) | unique, index | ASG 名称 |
| min_size / max_size / desired_size | Integer | 預設 1 / 10 / 1 | 伸缩边界与期望实例数 |
| instance_type | String(64) | 預設 `""` | 实例类型 |
| node_ids | JSON | 預設 `[]` | 节点 id 清单（鬆散參照 `nodes`，非 FK） |
| created_at / updated_at | DateTime(tz) | onupdate | 建立／更新时间 |

### 13. `stacks` — 多服务栈（Stack）

租户拥有的多服务堆栈（task 1.62）。

| 欄位 | 型別 | 限制/預設 | 說明 |
|---|---|---|---|
| id | String(32) | PK | uuid4 hex |
| tenant_id | FK → tenants.id | index | 所属租户 |
| name | String(63) | — | 栈名称 |
| definition | JSON | 預設 `{}` | `{"services": [...], "volumes": [...]}`（见 schemas.py） |
| status | String(32) | 預設 `"active"` | 状态（自由字串） |
| created_at / updated_at | DateTime(tz) | onupdate | 建立／更新时间 |
| deleted_at | DateTime(tz) | nullable | 软删除时间戳 |

---

## 覆盖确认

对照 `models.py` 全部 13 个 ORM class：
`Tenant`、`Plan`、`App`、`Subdomain`、`Registry`、`ImageImport`、`UsageRecord`、
`Wallet`、`AuditLog`、`AbuseReport`、`Node`、`AutoscalingGroup`、`Stack` — 全数覆盖，无遗漏。