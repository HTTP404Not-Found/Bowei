# RDS-STATE.md — 任務 0.17：RDS PostgreSQL（Learner Lab）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

建立時間：2026-12-16 05:58 (Asia/Taipei)
帳號：175827184138｜Region：us-west-2｜Profile：hwyuan

## 結果：✅ available（可連線）

| 欄位 | 值 |
|---|---|
| DB Instance Identifier | `hwyuan-portal-db` |
| Status | **available** |
| Endpoint | `hwyuan-portal-db.ceq66laflodq.us-west-2.rds.amazonaws.com` |
| Port | 5432 |
| Engine | postgres 18.3（參數群組 default.postgres18） |
| Class | db.t3.micro |
| Storage | 20 GB gp2 |
| Master Username | `portal` |
| 密碼管理 | `--manage-master-user-password`（AWS 管理，密碼存入 RDS secret；本檔不含任何密碼） |
| Publicly Accessible | false（僅 VPC 內部可連） |
| VPC | vpc-054b65e2735f9464e（default VPC） |
| Security Group | sg-0a0ded879f15b2787 |
| DB Subnet Group | `hwyuan-lab-db`（新建；4 個 default subnet，跨 us-west-2a/b/c/d，Status=Complete） |
| Backup | retention 1 天，window 12:02–12:32 UTC，AutoMinorVersionUpgrade=true |
| Multi-AZ | **true**（2026-12-16 16:55 起；Primary us-west-2d、Secondary us-west-2c，實測見 `docs/WORKPKG-IH.md`） |

## 連通驗證（SSM RunCommand，instance i-089739bd5c907ece9 = hwyuan-control，唯讀測試）

- DNS 解析：`172.31.57.111` ✅
- TCP 5432：`TCP_OK` ✅（VPC 內可達）
- psql 登入測試：未做（control 節點無 psql 安裝，`NO_PSQL`；且 master 密碼由 AWS 管理，未取出）
- Command ID：`8c19b29c-67cb-4326-9305-f96e3b6fb6c2`，Status=Success

## 建立過程

1. `aws rds describe-db-engine-versions --engine postgres` → 可用版本含 18.3、13.23 等
2. `describe-db-subnet-groups` → 原本無任何 subnet group
3. `create-db-subnet-group --db-subnet-group-name hwyuan-lab-db` → 成功，SubnetGroupStatus=Complete
4. `create-db-instance hwyuan-portal-db ...` → 成功（status: creating）
5. Poll：creating → configuring-enhanced-monitoring → backing-up → **available**（約 05:58）

## 注意 / 未做事項

- `describe-orderable-db-instance-options` 查詢逾時（API 慢），未影響建立；db.t3.micro 實際可用。
- 未做任何刪除／修改其他資源的操作。
- 成本：db.t3.micro ≈ $0.017/hr + 20GB gp2 儲存費；若後續任務不需要，由使用者決定是否刪除（本任務範圍禁止刪除）。
- 若需要密碼給應用服務使用，可另行 `aws secretsmanager get-secret-value --secret-id rds!db-...`（本檔刻意不含密碼）。
