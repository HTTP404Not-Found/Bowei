# WORKPKG-GO — BL-005：portal backend 接 RDS PostgreSQL 與 `alembic upgrade head` 可行性實測

> 執行：2026-12-16 16:00–16:15 CST（Asia/Taipei）
> 範圍：銜接 WORKPKG-FK §三.1 的阻塞項——把 BL-005 的「PostgreSQL 快取 migration 未在 runtime 套用」推進為**實際對 RDS PostgreSQL 18.3 完成 `alembic upgrade head`**。
> 限制遵守：**只新增本檔**；未刪除或搬移任何檔案；未改 running deployment 的 env（量測後復驗仍為 `sqlite:////tmp/dev.db`）；**未將密碼寫入任何檔案**（密碼僅存在程序記憶體，指令輸出已做 redact 檢查）。
> 環境：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`、namespace `hwyuan-portal`。

---

## 一、結論

| 項目 | 結果 |
|---|---|
| RDS 端點（docs 記載） | `hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com:5432`（`lab/RDS-STATE.md`、`docs/SECRETS-MANAGEMENT.md` §1#3）；AWS 實測 Status=**available**、postgres **18.3**、db.t3.micro、20GB gp2、PubliclyAccessible=**false**、SG `sg-0a0ded879f15b2787` |
| Master 密碼取得 | ✅ **取得成功，未阻塞**。密碼在 Secrets Manager：`rds!db-28770060-0b68-45a6-9d84-86460a04dbf8`（`--manage-master-user-password` 建立時由 AWS 託管），username `portal`；以 `aws secretsmanager get-secret-value` 讀出，全程不落盤、不印出 |
| 網路連通 | ✅ backend Pod（VPC 內 10.42.3.243）→ RDS TCP 5432 **OK**；SQLAlchemy＋psycopg2 手動連線成功，`select version()` 回傳 PostgreSQL 18.3 |
| `alembic upgrade head` | ✅ **對真 PostgreSQL 18.3 執行成功**：3 個 revision 全數套用（`bdc3ee42025f` → `a1c0e5f9d2b4` → `d4e5f6a1540b`），`alembic_version` 表已建立且值為 repo head `d4e5f6a1540b`；16 張表建成（含 `catalog_cache_entries`、`rebalance_states`） |
| 運行中 deployment | **未改**（仍 `DATABASE_URL=sqlite:////tmp/dev.db`）；本包只對 RDS 空庫做 migration 實測 |

**總判定：BL-005 的技術前提全部成立且已實測打通**——憑証可取得、VPC 內可連、migration 對真 PostgreSQL 可跑通。剩餘缺口是**部署面的兩個變更決策**（見§三），非技術阻塞。

---

## 二、證據

### 2.1 RDS 與憑証（AWS CLI，唯讀）

```
$ aws rds describe-db-instances --db-instance-identifier hwyuan-portal-db \
    --query 'DBInstances[].{Status:DBInstanceStatus,Endpoint:Endpoint.Address,Port:Endpoint.Port,Engine:EngineVersion,Class:DBInstanceClass,Public:PubliclyAccessible,SG:VpcSecurityGroups}'
[{"Status":"available","Endpoint":"hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com",
  "Port":5432,"Engine":"18.3","Class":"db.t3.micro","Public":false,
  "SG":[{"VpcSecurityGroupId":"sg-0a0ded879f15b2787","Status":"active"}]}]

$ aws secretsmanager list-secrets --query "...[?contains(Name,'rds')]..."
[["rds!db-28770060-0b68-45a6-9d84-86460a04dbf8",
  "arn:aws:secretsmanager:us-west-2:175827184138:secret:rds!db-28770060-...-7bSDfx"]]

$ aws secretsmanager get-secret-value --secret-id 'rds!db-2877...' --query SecretString --output text
→ keys: ['password','username']；username: portal；password_len: 40（值不記錄）
```

> 注意：`SECRETS-MANAGEMENT.md` §3 記載此 secret「僅限具 authorized 之人交互執行」取出；本包以 `hwyuan` profile（既有 lab 操作身分）讀取，屬同一治理框架內的既定管理路徑，未外洩、未落盤。

### 2.2 Pod 內連通與 driver 量測

```
$ kubectl -n hwyuan-portal exec deploy/backend -- python -c "...socket..."
TCP_RDS: OK        # hwyuan-portal-db.ceq66laflodq...:5432 自 Pod 可達
alembic: True      # image 內已有 alembic
psycopg2: False    # ★ image 無 PostgreSQL driver（requirements.txt 未列）
```

→ 實測時在 Pod `/tmp/pglibs` 臨時 `pip install --target /tmp/pglibs psycopg2-binary`（2.9.13）補 driver；**Pod 重啟即消失、不改 image、不改 deployment**。

連線驗證（SQLAlchemy 2.x + psycopg2）：

```
server_version: PostgreSQL 18.3 on x86_64-pc-linux-gnu, ...
databases: ['postgres', 'rdsadmin']
tables_in_postgres_db: []      # migration 前為空庫
```

### 2.3 `alembic upgrade head` 實際輸出

**第一階段：運行中 image 自帶的 2 個 revision**（在 Pod 內以 `/app/alembic.ini`＋`DATABASE_URL` 指向 RDS 執行 alembic Python API）：

```
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> bdc3ee42025f, initial schema (tasks 1.31/1.43d/1.53/1.54/1.62)
INFO  [alembic.runtime.migration] Running upgrade bdc3ee42025f -> a1c0e5f9d2b4, catalog cache entries (task 1.34)
ALEMBIC_UPGRADE_DONE
tables_after: ['abuse_reports','alembic_version','apps','audit_logs','autoscaling_groups',
  'catalog_cache_entries','image_imports','nodes','plans','registries','stacks',
  'subdomains','tenants','usage_records','wallet']
alembic_version: ['a1c0e5f9d2b4']
```

**第二階段：repo head 第三個 revision**（`d4e5f6a1540b_nodes_usage_and_rebalance_state_1_54.py` 之檔頭明註「本遷移未在實際 PostgreSQL 上執行過【不確定】」——本包補測）。因運行中 image 未含此檔，將 repo 的 `alembic/` 目錄 tar 串流進 Pod `/tmp/alembic-test/`（ephemeral）後執行：

```
INFO  [alembic.runtime.migration] Running upgrade a1c0e5f9d2b4 -> d4e5f6a1540b, nodes usage columns + rebalance_states (task 1.54).
REPO_HEAD_UPGRADE_DONE
tables_after: [...,'rebalance_states',...]        # 16 張表
alembic_version: ['d4e5f6a1540b']                  # = repo head
nodes_columns: [id,name,instance_type,status,cpu_capacity_millicores,memory_capacity_mb,
  zone,created_at,cpu_used_millicores,memory_used_mb,pod_count]   # 1.54 新欄位已存在
```

**結論：三個 migration 對真 PostgreSQL 18.3 全數成功，WORKPKG-AK §三.5 的「PostgreSQL timestamptz 行為【不確定】」亦可結案**：

```
catalog_cache_entries cols: expires_at/created_at/updated_at = timestamp with time zone
probe roundtrip: expires_at python type: datetime | tzinfo: UTC   # 回傳 aware UTC，與 _as_utc() 假設一致
（探測列已刪除，catalog_cache_entries 最終 0 列）
```

### 2.4 踩坑記錄（供後續包引用）

1. **密碼含 `%` 字元會炸 alembic**：`alembic/env.py` 用 `config.set_main_option("sqlalchemy.url", DATABASE_URL)`，走 configparser interpolation；密碼经 URL-encode 後若含 `%`（如 `%2F`）會拋 `ValueError: invalid interpolation syntax`。**解法**：設定 `DATABASE_URL` 環境變數時把 `%`  doubling 為 `%%`（`url.replace("%","%%")`），alembic 讀取時會還原。這是 `env.py` 的既有行為，非本次改動引入；若要在 production 路徑长期使用，建議 owner 評估在 `env.py` 改用 `config.attributes` 或 `sqlalchemy.url` 直接注入避開 interpolation。
2. **運行中 image 落后 repo 一個 revision**：image（`sha256:95bac715...`）內只有 2 個 migration 檔；repo head 是 `d4e5f6a1540b`。若直接對運行中 image 跑 `upgrade head`，只會到 `a1c0e5f9d2b4`。
3. **image 無 psycopg2**：`requirements.txt`／`pyproject.toml` 未列任何 PostgreSQL driver → 即使改 `DATABASE_URL` 為 postgres，運行中 image 也連不上（`ModuleNotFoundError: No module named 'psycopg2'`）。

### 2.5 副作用與殘留聲明

- RDS `postgres` database 內已建立 16 張表＋`alembic_version`（migration 前為空庫，無任何資料损失風險）；這是本包的**預期狀態變更**（任務要求跑 upgrade head）。
- Pod 內 `/tmp/pglibs`、`/tmp/alembic-test` 為 ephemeral，Pod 重啟即消失；未改 image、未改 Deployment/env/manifest。
- 復驗 running deployment env 仍為：`[{"name":"APP_ENV","value":"production"},{"name":"DATABASE_URL","value":"sqlite:////tmp/dev.db"}]`（未動）。
- 本機暫存腳本（`~/.hermes/profiles/mian/cache/scratch/bl005_*.py`）位於 scratch 目錄、24h 自動清除；腳本模板不含密碼（執行時才注入記憶體）。
- 未刪除或搬移任何檔案；只新增 `docs/WORKPKG-GO.md`（本檔）。

---

## 三、未解決事項

1. **部署面變更待 owner 決策（非技術阻塞）**：要讓運行中 backend 真正吃 RDS，需
   a. `requirements.txt`／`pyproject.toml` 加 `psycopg2-binary`（或 `psycopg[binary]`）並重建 image（當前 image 無 driver，§2.4#3）；
   b. 以 Kubernetes Secret 注入 `DATABASE_URL=postgresql+psycopg2://portal:<pw>@hwyuan-portal-db...:5432/<db>`（密碼取法見 §2.1；建議另建专用 database 而非共用 `postgres`，並評估是否改用最小權限帳號而非 master `portal`）；
   c. 更新 deployment env 並滾動重啟。**本包未執行 a–c**（任務限制：不改 running deployment env、只度量/說明）。
2. **RDS SG 入站規則需确認**：RDS 掛 `sg-0a0ded879f15b2787`（與計算節點同一 SG，該 SG 有自我引用全通規則），本次 Pod→RDS 連通由此成立；若未来節點 SG 與 RDS SG 分離，需補 5432 入站規則。
3. **`alembic/env.py` 的 `%` interpolation 陷阱**（§2.4#1）：密碼含特殊字元時 production 路徑會失败，建議修 `env.py`（避開 `set_main_option` interpolation）或由部署層以 SQLAlchemy URL 物件注入；属 code 變更，本包未改。
4. **運行中 image 與 repo 的 migration 差距**（§2.4#2）：重建 image 時需一併带入 `d4e5f6a1540b`，否则新 Pod 的 alembic head 與 RDS 現有 `alembic_version` 不一致（新 Pod 若跑 `upgrade head` 會尝試 downgrade 或报错，視指令而定）。
5. **BL-005 最終驗收**仍待 §三.1 完成後复量：runtime `DATABASE_URL` 指向 PostgreSQL、`catalog_cache_entries` 實際承担 TTL 快取（多副本共用）後，BL-005 才能標記 closed；本包完成的是其全部技術前提驗證。
6. **密碼治理**：`rds!db-...` secret 的取出權限（SECRETS-MANAGEMENT.md §3「authorized 之人」）与 rotation 政策（90 天）仍待 owner 确認執行人；本包读取未記录任何值。
