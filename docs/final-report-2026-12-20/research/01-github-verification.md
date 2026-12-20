# GitHub 事實查核報告（Agent A）— Bowei monorepo

## 0. 基本資訊

- 查證時間（台北時間）：2026-12-20 18:07:20 CST (+0800)
- Repo：https://github.com/HTTP404Not-Found/Bowei （default branch main）
- HEAD commit SHA：`9ec0597f24982ed1923e1728861e2af3ffe66812`（`git rev-parse HEAD`）
- HEAD commit 時間／訊息：2026-12-20T06:02:13Z｜`feat(infra): lab-misc 補 tfstate／velero S3 bucket 與 bucket 總表 (#41)`
- 方法：`git clone --depth 1` 到沙箱暫存目錄後 `git fetch --unshallow`（完整歷史共 59 commits；首個 commit `0a63277`，2026-12-17T18:20:03+08:00，Zero，BX1 monorepo 打包）。全程唯讀，未 push、未開 issue/PR、未改動 repo；工作目錄只新增本檔。
- 規模：`git ls-files` 3,198 個追蹤檔，工作樹（含 .git）115MB，`.git` 24MB。
- 備註：公開 git 歷史起點是 2026-12-17 的 monorepo 快照（BX1）；`docs/PROJECT-STATS.md` 自述的統計根目錄是 `/home/ubuntu/hwyuan/`、日期 2026-12-16，早於公開歷史，故部分數字只能在該文件找到、無法在公開 commit 重現。

## 表 1：自述量化數字核對

| 自述數字 | 原始值 | 實測值 | 量測方法／指令 | 判定 | 備註 |
|---|---|---|---|---|---|
| 40,108 Lines of Code | 40,108（docs/PROJECT-STATS.md §1：「五大類程式碼總行數」＝py＋go＋yaml/yml＋tf＋md） | 982,670 行（HEAD，同五類）；排除 lab/ 為 451,845 行；只算 py＋go＋tf＋sh（排除 lab/）為 81,597 行；初始 commit 0a63277 同五類已 935,888 行 | `git ls-files -z '*.py' '*.go' '*.yaml' '*.yml' '*.tf' '*.md'` 後 `xargs -0 wc -l`（計換行字元，含空行與註解；排除 .git／.venv／node_modules／__pycache__／.pytest_cache／dist／build／vendor——目前 repo 無此類追蹤檔）。另用 `git archive 0a63277` 解出後同法計數 | discrepant | 40,108 只出現在 docs/PROJECT-STATS.md；HEAD 各類：py 69,325、go 3,876、yaml 803,809、yml 951、tf 6,767、md 97,942。膨脹主因是 vendored manifests 與 lab/ 內重複副本（例：hwyuan-gitops/platform/kyverno/manifests.yaml 92,842 行，且 lab/rc4-git/work、lab/ki-git-local/ki-work 各一份；kube-prometheus-stack 84,346 行 ×3）及 md 97,942 行。詳見 §3 |
| 741 Files | 741（PROJECT-STATS §1，9 目錄排除快取） | 3,198 個追蹤檔（排除快取目錄後仍 3,198）；PROJECT-STATS 口徑的 9 目錄為 3,174；初始 commit 0a63277 為 2,828 檔（9 目錄 2,819） | `git ls-files -z` 計數；快取／第三方目錄過濾前後相同；另以 `git archive 0a63277` 解出後 `find -type f` 計數 | discrepant | HEAD 分佈：lab 1,252、docs 722、hwyuan-portal 361、hwyuan-gitops 313、hwyuan-operators 238、hwyuan-infra 117、hwyuan-charts 82、hwyuan-site 77、lab-control 13、scripts 12、plan 5、根目錄 5、.github 1。無任何子集等於 741；公開歷史起點已 2,828 檔 |
| 756 Tests Passed | 756（未指明口徑；repo 內找不到任何「756」測試記錄） | 無法執行。靜態盤點：Python 測試檔 130 個；Python `def test_` 函式 1,715 個（backend 1,126、operators 573、lab-control 16；另有 23 處 `@pytest.mark.parametrize` 會再展開）；Go `func Test` 62 個；Helm unittest `it:` 278 個（39 個 test yaml） | `git ls-files -z '*.py'` 後 `xargs -0 grep -hE '^[[:space:]]*(async )?def test_'` 計數；Go 同法 `^func Test`；`it:` 掃 `charts/**/tests/*_test.yaml`。本機無 pytest（python3 3.9.6），go／helm／kyverno／kubectl／terraform 皆 not found，repo 無 .venv，故未實跑；repo 文件記錄的執行環境為 Python 3.14＋Go 1.27.1＋Helm v4.3.3＋Kyverno CLI v1.19.2 | unverifiable | repo 記錄的全量測試（非本次重跑）：docs/TEST-RUN-2026-12-16.md＝Python 355＋Go 29＋Kyverno 20；docs/TEST-RUN-final.md＝pytest 623＋Go 47＋helm unittest 97＋kyverno 20；docs/TEST-RUN-final2.md＝Python 825（含附加）＋Go 47＋helm unittest 103＋kyverno 31。其後各 WORKPKG 記載 backend pytest 由 751→768→780→781→790→…（最高見 991 passed），但 `git grep -nE '\b756\b'` 與 `git log --all -S'756 passed'` 皆無命中。詳見 §4 |
| 6 個 RKE2 Cluster Nodes | 6 節點 | 6（repo 證據） | docs/LIVE-AWS-SNAPSHOT-2026-12-19.md §1（EC2 6 台表）與 §7（6 個節點全 Ready）；docs/aws-rubric-report/evidence/inventory.json 的 `ec2` 陣列 6 筆；hwyuan-infra/terraform/lab-replica/variables.tf:29-47 的 `nodes` 預設 6 台；README.md:6、:13、:206 自述 6 節點（1 control＋5 worker） | confirmed | 僅以 repo 證據確認（2026-12-19 快照／IaC 預設）；無 AWS 憑證未即時查 EC2／kubectl。另 README:13 註明 2 台 t3.large worker 已 drain／cordon、EC2 待停止，live Ready 可能只有 4 台。STATUS-MATRIX.md:210 的附錄標題仍寫「EC2（4 台）」屬 12-16 舊文字 |
| 11 Terraform modules | 11 | 11 | `ls -1d hwyuan-infra/terraform/modules/*/` ＝11：cognito、dedicated-node、ecr、eventbridge、guardduty、image-builder、network、rds、rke2-node、s3、sns；全部 `.tf` 檔共 64 個 | confirmed | 口徑＝`hwyuan-infra/terraform/modules/` 子目錄數。同層 `terraform/` 另有 11 個根 stack 目錄（account-extras、ca-iam、dns、lab、lab-cluster、lab-cluster-kvm、lab-cluster3、lab-control-asg、lab-misc、lab-replica、rke2-ccm）；hwyuan-site/terraform 是另一個 root module。PROJECT-STATS §3（12-16）當時記 9 個模組 |
| 36 Docker Hub 應用範本 | 36 | 36 | `hwyuan-portal/backend/data/templates.yaml`：`grep -cE '^  - id:'` ＝36，image 欄 36 個 Docker Hub 映像名（nginx:latest、httpd:latest、mysql:8.4…）；載入器 hwyuan-portal/backend/app/services/templates_data.py、router hwyuan-portal/backend/app/routers/catalog.py；STATUS-CATALOG.md 亦列 36 筆清單 | confirmed | 數量相符。品質另有記錄（非本次判定對象）：hwyuan-portal/docs/WORKPKG-BQ1.md:15 稱 36 個中 3 個 image 死引用（404/401）、8 個 ports 不符、25 個一致 |
| STATUS-MATRIX.md 約 212KB | 約 212KB | 211,961 bytes（206.99 KiB；十進位 211.96 KB） | `wc -c STATUS-MATRIX.md`；`ls -l STATUS-MATRIX.md` | confirmed | 大小吻合 |
| 166 項專案工作：完成 92／Lab 限制替代 14／部分完成 47／尚未開始 2／決定不實作 11 | 92／14／47／2／11 | 92／14／47／2／11（合計 166） | 以 Python 解析 STATUS-MATRIX.md 第 37 行表頭後的 166 個資料列（ID 166 個且無重複），取第 4 欄狀態計數：完成 92、完成（Lab 降級／替代）14、部分 47、未開始 2、依決策不做／延後 11＝166；與檔內統計表（STATUS-MATRIX.md:27-36）一致；`plan/docs/tasks.md` 以 `grep -cE '^- \[ \] \*\*'` 得 166，任務 ID 集合與矩陣 166 列完全相同（Python set 相等） | confirmed | 矩陣最後更新為 2026-12-17 第十四版（WORKPKG-Y3）；檔內另註明「完成」92 中有 6 項依決策結案、「Lab 降級／替代」14 中有 7 項依決策結案（第二欄），引用時宜說明 |

### 表 1 補充說明

**§3 LOC 與檔案數的落差**：`docs/PROJECT-STATS.md`（2026-12-16）自述統計根目錄為 `/home/ubuntu/hwyuan/`，口徑為 `os.walk`／`find`＋`wc -l`，排除 `.git`、`.venv`、`node_modules`、`__pycache__`、`.pytest_cache`、`dist`、`build`、`vendor`，只計 9 個目錄（hwyuan-charts、hwyuan-gitops、hwyuan-infra、hwyuan-operators、hwyuan-portal、hwyuan-site、lab、scripts、docs），並列出當時各目錄檔數（portal 247、operators 123、gitops 91、docs 80、charts 66、site 56、lab 38、infra 39、scripts 1＝741）。本次在 HEAD 以同口徑量到 9 目錄 3,174 檔、五類 982,670 行；連公開歷史第一個 commit `0a63277`（2026-12-17，12-16 統計之後打包）都已 2,828 檔、935,888 行（docs 587、lab 1,251）。因此 741／40,108 是打包前本機工作區的歷史快照數字，與公開 repo（含所有可取得的 commit）不符，判定 discrepant（不可重現）。

**§4 測試數**：repo 中沒有任何「756」字樣的測試總數。可查到的全量重跑紀錄只有三份（§表 1 備註），合計分別為 404、787（623＋47＋97＋20）、1,006（825＋47＋103＋31，含附件），其後各 WORKPKG 只回報 backend pytest 的滾動基線（751、768、780、781、790…最高 991）。靜態測試函式數（Python 1,715＋Go 62＋Helm `it:` 278）大於任何記錄的 passed 數，因為部分檔案含重複測試／parametrize／不同層重疊，不能直接當成可執行 case 數。本次未實跑測試：沙箱只有 Python 3.9.6 且無 pytest／pyyaml，亦無 go、helm、kyverno、kubectl、terraform，且 repo 未附 .venv；若需實跑，須先安裝 Python 3.14 環境、requirements.txt 與 Go／Helm（含 helm-unittest）／Kyverno CLI 工具鏈。

## 表 2：AWS 服務使用情形

分類定義：**實際使用**＝repo 內有可執行碼（Terraform resource、boto3／SDK client、K8s 控制器設定）或明確 live 證據（2026-12-19 線上快照、CLI 擷取輸出）；**僅提及**＝只出現在文件、示意圖、docstring、placeholder 或可選參數而無實際資源；**未出現**＝掃描範圍內找不到。

| AWS 服務 | 分類 | 證據（檔案路徑：行號） | 備註 |
|---|---|---|---|
| Route 53 | 實際使用 | hwyuan-infra/terraform/dns/main.tf（aws_route53_zone、aws_route53_record、aws_acm_certificate）；hwyuan-infra/terraform/lab-cluster/main.tf（route53 zone/record）；hwyuan-portal/backend/app/services/route53_boto.py:224（boto3 client route53）；hwyuan-gitops/platform/external-dns/values.yaml:3（provider: aws，註「推定 Route53」）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:47（live public zones：apps、tcp、node、internal） | DNS 主體在 Cloudflare，子網域委派給 Route 53；external-dns 的 IRSA 為 placeholder，但 live zone 與 portal route53 client 存在 |
| ALB | 實際使用 | hwyuan-infra/terraform/lab-replica/lb.tf（aws_lb、aws_lb_listener、aws_lb_listener_rule、aws_lb_target_group，README 稱 console ALB `hwyuan-console-alb`）；hwyuan-gitops/platform/alb-controller/values.yaml（aws-load-balancer-controller chart 3.8.0）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md §6；docs/aws-rubric-report/evidence/inventory.json | live：console ALB `hwyuan-console-alb`（含 admin→Cognito 規則）＋alb-controller 建的 Traefik NLB；NLB 另有 `hwyuan-apps-nlb`、`hwyuan-rke2-reg`；tcp-gateway 以 boto3 elbv2 操作 NLB（hwyuan-operators/tcp-gateway/tcp_gateway/nlb_real.py:204） |
| WAF | 實際使用 | hwyuan-infra/terraform/account-extras/main.tf:22（aws_wafv2_web_acl）、:189（aws_wafv2_web_acl_association）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:29-35；docs/aws-rubric-report/evidence/inventory.json（wafv2: hwyuan-console-waf） | live 6 條規則（CommonRuleSet、rate-limit、console-admin-path-deny、injection×2、KnownBadInputs）；STATUS-MATRIX 1.6 部分完成（KnownBadInputs 曾被 Lab 拒、SQLi 殘留） |
| Cognito | 實際使用 | hwyuan-infra/terraform/modules/cognito/main.tf；hwyuan-portal/backend/app/services/cognito_admin.py:190（session.client cognito-idp）；hwyuan-portal/backend/app/cognito_jwt.py；hwyuan-portal/lambda/（presignup 原始碼）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:41-42；inventory.json cognito 兩池 | live：hwyuan-tenants（租戶）與 hwyuan-operators（營運者、MFA ON） |
| RDS | 實際使用 | hwyuan-infra/terraform/modules/rds/main.tf（aws_db_instance、aws_db_subnet_group）；hwyuan-infra/terraform/lab/rds.tf（模組呼叫）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:37；inventory.json rds（hwyuan-portal-db、postgres 18.3、MultiAZ=True、available） | Portal 以 SQL 連線（無 boto3 rds client）；Lab 實際已建立 Multi-AZ |
| ECR | 實際使用 | hwyuan-infra/terraform/modules/ecr/main.tf（aws_ecr_repository、aws_ecr_lifecycle_policy、aws_ecr_pull_through_cache_rule、aws_ecr_repository_creation_template）；hwyuan-portal/backend/app/services/image_registry.py:213、image_mirror.py:100（boto3 ecr）；hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:49（35 個 repo）；inventory.json（ecr: 35） | 每租戶 tenants/<id>/app repo 由執行期建立 |
| EC2（含 RKE2 nodes） | 實際使用 | hwyuan-infra/terraform/lab-replica/main.tf:105（aws_instance for_each 6 台）、variables.tf:29-47；hwyuan-infra/terraform/modules/rke2-node；hwyuan-infra/terraform/lab-cluster、lab-cluster3、lab-control-asg（ASG、launch template、aws_ebs_volume）；hwyuan-operators/node-attestor/cmd/node-attestor/main.go:38（aws-sdk-go-v2/service/ec2）、aws_client.go；hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml:190-195（cloud-provider=aws、ASG auto-discovery）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:6-16；inventory.json ec2 6 筆 | live 6 台（t3.large ×3、m8i.large ×3，1 control＋5 worker）；lab-replica 用預設 VPC；Image Builder 屬同服務族但只到 IaC |
| API Gateway | 實際使用 | scripts/aws-extras/deploy.py:30-47（boto3 apigateway 建 REST API `hwyuan-demo-api`、/items GET/POST、Lambda proxy）；docs/aws-rubric-report/evidence/inventory.json（apigw: hwyuan-demo-api）；docs/api-gateway-demo.openapi.json；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:107 | 僅示範 API（Lambda proxy→DynamoDB）；portal 正式流量走 ALB/NLB |
| Lambda | 實際使用 | hwyuan-infra/terraform/lab-misc/main.tf:134、:150、:164（aws_lambda_function am_bridge、presignup、probe）；hwyuan-portal/lambda/am-sns-bridge/index.py:4（boto3 sns）；hwyuan-portal/lambda/（rp-presignup 等）；scripts/aws-extras/deploy.py:21（create_function hwyuan-demo-items）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:105；inventory.json lambda 4 個 | live 4 個 function，皆 python3.12、LabRole |
| DynamoDB | 實際使用 | hwyuan-infra/terraform/lab-misc/main.tf:105、:114（aws_dynamodb_table tfstate_lock、demo_items）；scripts/aws-extras/demo-stack.cfn.yaml（AWS::DynamoDB::Table hwyuan-demo-items）；scripts/aws-extras/lambda_items.py:2（boto3.resource dynamodb）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:104；inventory.json | 另有 Terraform state 鎖表（hwyuan-tfstate-lock） |
| Step Functions | 實際使用 | scripts/aws-extras/deploy.py:49-57（boto3 stepfunctions 建 hwyuan-demo-flow）；docs/aws-rubric-report/evidence/sfn.txt；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:107 | 最小示範 state machine（呼叫 Lambda 寫 DynamoDB） |
| IAM | 實際使用（Lab 受限） | hwyuan-infra/terraform/rke2-ccm/main.tf、hwyuan-infra/terraform/ca-iam/main.tf、hwyuan-infra/terraform/account-extras/main.tf:271-287（aws_iam_role、aws_iam_role_policy_attachment、data aws_iam_policy_document）、hwyuan-infra/terraform/lab-replica/main.tf（aws_iam_policy_document）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:13（LabInstanceProfile）；docs/aws-rubric-report/report.html（Security: IAM＝Lab 只能用 LabRole／voclabs） | Lab 的 iam:CreateRole 被拒；實跑資源共用 LabRole／LabInstanceProfile，自建角色只在 IaC 或 account-extras 模組（未全套用）；gitops 的 eks.amazonaws.com/role-arn 是 placeholder |
| Secrets Manager | 實際使用 | hwyuan-portal/backend/app/services/secrets_manager.py:79-80（boto3.client secretsmanager）；hwyuan-gitops/platform/external-secrets/clustersecretstore-aws.yaml:16-18（service: SecretsManager）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:43（RDS 密碼等 6 個 secret 名稱）；inventory.json secrets 6 筆；docs/aws-rubric-report/evidence/sec-secrets.txt | Terraform 無 aws_secretsmanager_secret 資源；secret 由 CLI／外部建立，External Secrets 以節點角色（IMDS）讀取 |
| CloudTrail | 實際使用 | hwyuan-infra/terraform/account-extras/main.tf:243（aws_cloudtrail main）、:196-241（trail S3 bucket）；scripts/aws-extras/deploy.py:66（boto3 cloudtrail create_trail）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:40；docs/aws-rubric-report/evidence/cloudtrail.txt；inventory.json s3 含 hwyuan-trail-175827184138 | live trail hwyuan-trail（單 region→S3） |
| GuardDuty | 實際使用 | hwyuan-infra/terraform/modules/guardduty/main.tf（aws_guardduty_detector）；hwyuan-infra/terraform/lab/security.tf:16-27（module guardduty、eventbridge_guardduty）；docs/abuse-baseline.md:57-70（aws guardduty create-detector 與 detector id 輸出）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:46（hwyuan-guardduty-to-sns、hwyuan-guardduty-abuse-to-sns） | 以 repo 內 CLI 實測紀錄為據；inventory.json 無 guardduty 鍵 |
| CloudWatch | 實際使用（部分） | hwyuan-infra/terraform/modules/eventbridge/main.tf:15、:52（aws_cloudwatch_event_rule、aws_cloudwatch_event_target，屬 EventBridge）；hwyuan-infra/terraform/account-extras/main.tf:43 等（WAF cloudwatch_metrics_enabled = true）；scripts/aws-extras/log-analysis.py:3（boto3 client logs，CloudWatch Logs Insights）；docs/aws-rubric-report/report.html（Testing：交易與日誌分析） | 無 aws_cloudwatch_metric_alarm、aws_cloudwatch_log_group、dashboard；主要監控是叢集內 Prometheus／Grafana／Loki。CloudWatch 僅以 EventBridge 規則＋Logs Insights 腳本＋WAF metrics 旗標出現 |
| S3 | 實際使用 | hwyuan-infra/terraform/modules/s3/main.tf；hwyuan-infra/terraform/lab-misc/main.tf:38、:79（site、private bucket）；hwyuan-infra/terraform/account-extras/main.tf:196（trail）；hwyuan-site/terraform/main.tf；hwyuan-operators/node-broker/node_broker/registry_s3.py:47（boto3 s3）；hwyuan-operators/tenant-backup-api/tenant_backup_api/presign_boto.py:50（s3 presign）；hwyuan-operators/node-attestor/cmd/node-attestor/main.go:39（sdk s3）；hwyuan-gitops/platform/velero/values.yaml:22；inventory.json s3 9 桶 | 另有 etcd 快照上 S3（docs/runbooks/etcd-restore.md）、Loki（hwyuan-loki bucket）等 |
| VPC / NAT | 實際使用（IaC 已寫、Lab 未套用） | hwyuan-infra/terraform/modules/network/main.tf（aws_vpc、aws_subnet ×3、aws_internet_gateway、aws_nat_gateway、aws_route_table、aws_vpc_endpoint、aws_network_acl、aws_flow_log、aws_eip）；hwyuan-infra/terraform/lab/network.tf（呼叫 network 模組）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:19-21（live 用預設 VPC、沒有 NAT Gateway）與 §5 差異 #1；STATUS-MATRIX 0.11／0.12 記「部分、未 apply」 | 安全群組（aws_security_group、vpc_security_group_*_rule）在 lab-replica/main.tf 與 lb.tf 有實際對應 live；但完整 VPC/NAT 模組未套用到 Learner Lab |
| KMS | 僅提及（未啟用） | hwyuan-infra/terraform/modules/ecr/main.tf:38-44（encryption_type 可選 AES256 或 KMS，預設 AES256，註「KMS（正式環境建議）」）；docs/IAC-STATE.md:24（S3 模組用 SSE-KMS）；docs/RESOURCE-INVENTORY.md:47（KMS 14 個 aliases 皆 AWS 受管、自有 CMK 0）；docs/WORKPKG-EZ.md:17（KMS CMK 0） | 全 repo 無 aws_kms_key／aws_kms_alias；ECR 實際 AES256、S3 實際 SSE-S3；未建立任何自建 CMK |
| SQS | 僅提及（一次性 CLI 實驗） | docs/WORKPKG-ID.md:84-112（aws sqs create-queue、receive-message 實測 SNS→SQS 投遞）；docs/abuse-baseline.md:170；hwyuan-operators/abuse-worker/abuse_worker/sns_consumer.py:7、:53（docstring 說真實走 SQS Long Polling，但 receive 由外部注入 fake，模組註明「不連真實 AWS」） | 無 aws_sqs_queue Terraform 資源；無 boto3 sqs client、無 Go SQS SDK；應用與 IaC 不使用 SQS |
| SNS | 實際使用 | hwyuan-infra/terraform/modules/sns/main.tf（aws_sns_topic、subscription、policy）；hwyuan-infra/terraform/lab-misc/main.tf:125（aws_sns_topic alerts）；hwyuan-portal/backend/app/services/sns_boto.py:95（session.client sns）；hwyuan-portal/lambda/am-sns-bridge/index.py:4（boto3 sns）；hwyuan-operators/node-attestor/cmd/node-attestor/main.go:40（sdk sns）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:45（hwyuan-platform-alerts、hwyuan-abuse-alerts、node-attestor-alerts）；inventory.json | GuardDuty→EventBridge→SNS 告警鏈（docs/abuse-baseline.md） |
| EKS | 僅提及（placeholder） | hwyuan-gitops/platform/external-dns/namespace.yaml:17-18、hwyuan-gitops/platform/cluster-autoscaler/manifests.yaml:8、hwyuan-gitops/platform/alb-controller/values.yaml:12-14（eks.amazonaws.com/role-arn 註解／IRSA placeholder）；`grep -rn aws_eks --include='*.tf'` 無命中；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md §7（實際是 RKE2 on EC2） | 無 EKS 叢集或 aws_eks_* 資源；IRSA 在 Learner Lab 不可用，改用節點角色 IMDS |

### 表 2 補充：其他掃到的 AWS 服務（不在指定 22 項清單內）

| AWS 服務 | 分類 | 證據 | 備註 |
|---|---|---|---|
| ACM | 實際使用 | hwyuan-infra/terraform/dns/main.tf（aws_acm_certificate、aws_acm_certificate_validation）；hwyuan-portal/backend/app/services/certs_boto.py:26（boto3 acm）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:48 | live 3 張 ISSUED（apps、console/admin、grafana） |
| SSM | 實際使用 | hwyuan-infra/terraform/lab-replica/main.tf（aws_ssm_parameter 存 /hwyuan/rke2-token）；hwyuan-infra/terraform/modules/image-builder/main.tf；hwyuan-operators/node-broker/node_broker/aws_ssm.py:101、:163（session.client ssm、aws ssm send-command）；lab-control/hermes/lab_recover.sh、lab_api.py（aws ssm start-session）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:44 | 另有 /hwyuan/rke2-token SecureString |
| EventBridge | 實際使用 | hwyuan-infra/terraform/modules/eventbridge/main.tf（aws_cloudwatch_event_rule/target、SNS target policy）；hwyuan-infra/terraform/lab/security.tf:24；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:46 | GuardDuty finding 分流至 SNS |
| AWS Backup | 實際使用 | hwyuan-infra/terraform/account-extras/main.tf:252-316（aws_backup_vault、aws_backup_plan、aws_backup_selection、aws_iam_role）；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:39；inventory.json backup（hwyuan-lab-vault，26 還原點） | RDS＋EBS volume，跨區複製到 us-east-1 |
| AWS Budgets | 實際使用 | hwyuan-infra/terraform/account-extras/main.tf:318（aws_budgets_budget）；scripts/aws-extras/deploy.py:73（boto3 budgets）；docs/aws-rubric-report/evidence/budgets.txt；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:107 | hwyuan-monthly（50 USD） |
| CloudFormation | 實際使用（最小示範） | scripts/aws-extras/deploy.py:12-17（boto3 cloudformation create_stack hwyuan-demo）；scripts/aws-extras/demo-stack.cfn.yaml（AWSTemplateFormatVersion 2010-09-09，AWS::DynamoDB::Table）；docs/aws-rubric-report/evidence/cfn.txt；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md:107 | 無 SAM 模板：`grep -rIlE 'AWSTemplateFormatVersion|AWS::Serverless'` 只命中 demo-stack.cfn.yaml，無 AWS::Serverless |
| CloudFront | 僅提及／IaC 未套用 | hwyuan-site/terraform/main.tf（aws_cloudfront_distribution、origin_access_control、response_headers_policy）；docs/aws-rubric-report/evidence/inventory.json（cloudfront: AccessDenied）；docs/aws-rubric-report/report.html（Lab 限制，以 API Gateway EDGE 端點替代） | Lab 拒絕建立 distribution；實際沒有自建 CloudFront |
| STS | 實際使用（隱含） | scripts/aws-extras/deploy.py:5（boto3 sts get_caller_identity）；docs/aws-rubric-report/evidence/inventory.json sts（assumed-role/voclabs）；docs/aws-rubric-report/evidence/sec-sts.txt | 所有 CLI／SDK 呼叫用 Lab 的 STS 暫時憑證 |
| Cost Explorer | 實際使用（腳本） | scripts/aws-extras/cost-report.py:4（boto3 ce get_cost_and_usage）；docs/aws-rubric-report/evidence/cost.txt；docs/aws-rubric-report/report.html（Cost：Cost Explorer／Billing） | 另帳務細節見成本文件（本 agent 只標示存在） |
| EC2 Image Builder | IaC 已寫（未證實 live） | hwyuan-infra/terraform/modules/image-builder/main.tf（aws_imagebuilder_component、image_recipe、infrastructure_configuration、distribution_configuration、image_pipeline、aws_ssm_parameter）；STATUS-MATRIX 0.20a 記「部分、未 apply」 | live inventory 無 Image Builder 項目 |
| EFS | 實際使用（叢集內） | hwyuan-gitops/platform/efs-csi/manifests.yaml、static-pv-test.yaml；docs/LIVE-AWS-SNAPSHOT-2026-12-19.md（SG efs-cb-test-sg；StorageClass efs-cb-sc 由 efs.csi 提供） | 以 EFS CSI driver 掛載測試用檔案系統 |

未發現的服務（僅就掃到的 Terraform `aws_*` 型別、Python boto3 client、Go SDK import、JS/TS SDK 而言）：ElastiCache、OpenSearch、SES、Kinesis、Glue、Athena、Redshift、Bedrock、ECS/Fargate、CodeBuild/CodePipeline/CodeDeploy、Aurora（aws_rds_cluster）等皆無命中；但文件可能有泛泛提及，未逐一列舉。

## 貢獻者統計（commit 作者）

指令：`git shortlog -sne HEAD`（完整歷史，59 commits；`git rev-list --count HEAD`＝59）

| 作者（name <email>） | commits |
|---|---|
| HTTP404 <46433848+HTTP404Not-Found@users.noreply.github.com> | 41 |
| Zero <zero@users.noreply.github.com> | 15 |
| Claude <noreply@anthropic.com> | 3 |
| **合計** | **59** |

- 以 email 區分共 3 個身份；無法從 repo 判定是否為同一人的不同署名。
- 首個 commit `0a63277`（2026-12-17T18:20:03+08:00）作者為 Zero；HEAD `9ec0597`（2026-12-20T06:02:13Z）作者為 HTTP404。

## 無法查證的項目與原因

1. **756 Tests Passed**：repo 現有檔案與完整 git 歷史（`git grep`、`git log --all -S'756 passed'`）都沒有「756」測試數記錄。本次未實跑測試：沙箱沒有 pytest（Python 3.9.6）、pyyaml，亦無 go／helm／kyverno／kubectl／terraform；repo 的實跑紀錄使用 Python 3.14＋Go 1.27.1＋Helm v4.3.3（含 helm-unittest）＋Kyverno CLI v1.19.2，且需要 backend/.venv 與 requirements.txt 安裝。故 756 無法證實、也無法重現；可證實的只有靜態測試程式數量與 repo 自己記錄的歷史全量數字（355+29+20、623+47+97+20、825+47+103+31；以及 backend 後續 751→768→780→781→790…等）。
2. **40,108 LOC 與 741 Files 的原始測量環境**：`docs/PROJECT-STATS.md` 寫明統計根目錄是 `/home/ubuntu/hwyuan/`、日期 2026-12-16，當時未必等於後來的 git 快照；公開 GitHub 歷史第一個 commit 是 2026-12-17（0a63277），該 commit 已量到 2,828 檔／935,888 行，因此 741／40,108 在公開歷史任何可取得的 commit 都無法重現（判定 discrepant；原始本機環境不可查）。
3. **6 節點與所有 AWS 資源的 live 狀態**：本次只用 repo 內證據（docs/LIVE-AWS-SNAPSHOT-2026-12-19.md、docs/aws-rubric-report/evidence/inventory.json、lab/ 紀錄、Terraform 程式碼），沒有 AWS 憑證可呼叫 EC2／ELBv2／RDS 等 API 即時驗證。另 README:13 自述 2 台 t3.large worker 已 drain／cordon、EC2 待停止，因此「6 節點」是機器數／12-19 快照的結論，不代表查證當下 6 台都 Ready。VPC/NAT、Image Builder、CloudFront、自建 IAM 角色等為 IaC 程式碼或未套用，不能算 live 已建立。
4. **AWS 服務是否「實際使用」的判定邊界**：GuardDuty、Cost Explorer、Budgets、CloudFormation、Step Functions、API Gateway、DynamoDB、Lambda 的 live 證據來自 repo 內快照／CLI 記錄（inventory.json、docs/aws-rubric-report/evidence/*.txt、docs/abuse-baseline.md 等），非本次直接呼叫 AWS API；SQS 僅有 docs/WORKPKG-ID.md 的一次性 CLI 實驗與 abuse-worker docstring，無程式碼或 IaC，故列「僅提及」。
5. **成本文件內容**：依指示只標示存在與檔名，未在本報告分析其內容（留給另一個 agent）。

## 附錄 C：docs/ 與 plan/ 檔案清單（名稱與大小 bytes）

### C-1. 成本／定價／billing 相關文件（存在，未深入讀取）

| 檔案 | bytes |
|---|---|
| docs/COST-ESTIMATE-CURRENT.md | 4,533 |
| docs/cost-model.md | 15,256 |
| docs/pricing.md | 15,907 |
| docs/ops/cost-protection.md | 7,827 |
| docs/aws-rubric-report/evidence/cost.png | 58,107 |
| docs/aws-rubric-report/evidence/cost.txt | 1,518 |
| docs/aws-rubric-report/evidence/budgets.png | 75,423 |
| docs/aws-rubric-report/evidence/budgets.txt | 900 |

- 其他含成本／計費內容但非專門檔：docs/aws-rubric-report/report.html（Cost 評分列）、docs/IAC-STATE.md、docs/RESOURCE-INVENTORY.md、docs/decisions.md 等；repo 另有 billing 程式碼目錄 `hwyuan-operators/billing-worker/`、`hwyuan-gitops/platform/opencost/`（不在 docs/plan 範圍）。
- docs/ 共 722 檔、合計 9,022,001 bytes；plan/ 共 5 檔。以下為完整清單（每行「路徑 大小bytes」，依路徑排序）。

### C-2. docs/（722 檔）

```
docs/ADDING-AN-OPERATOR.md 6021
docs/ADMIN-TOKEN.md 10630
docs/ARCHITECTURE.md 38089
docs/BACKLOG.md 38703
docs/CI.md 7744
docs/CONTRIBUTING.md 7519
docs/COST-ESTIMATE-CURRENT.md 4533
docs/DATA-MODEL.md 14509
docs/DECISIONS-DEMO.md 10554
docs/DECISIONS-LOG.md 6081
docs/DELIVERABLES.md 5982
docs/DEMO-WALKTHROUGH.md 27530
docs/DEPLOY-PIPELINE-AUDIT.md 11588
docs/EXPOSURE-SCAN.md 13588
docs/FINAL-URLS.md 9567
docs/FRONTEND-ROUTES.md 6914
docs/GITIGNORE-NOTE.md 1605
docs/IAC-STATE.md 10415
docs/INCIDENT-CY1-repetition-loop-2026-12-18.md 46730
docs/INDEX.md 68664
docs/INSTALL.md 10298
docs/ISOLATION-TEST.md 10884
docs/KATA-KVM-DECISION.md 10558
docs/KUBECONFIG-AND-ACCESS.md 11993
docs/LINK-CHECK-AFTER.md 2512
docs/LINK-CHECK.md 455
docs/LIVE-AWS-SNAPSHOT-2026-12-19.md 13775
docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md 18186
docs/NEXT-ACTIONS.md 14706
docs/ONBOARDING.md 5529
docs/ONCALL-CHEATSHEET.md 9884
docs/OPEN-QUESTIONS.md 10646
docs/OPERATIONS-GUIDE.md 8358
docs/OWNER-ACTIONS.md 6475
docs/PENDING-DECISIONS-AND-LAB-LIMITS.md 31386
docs/PLAN-CHANGELOG.md 6796
docs/PROJECT-STATS.md 4360
docs/QA-FIXES.md 5453
docs/REBUILD-BX1.md 10526
docs/RESOURCE-INVENTORY.md 9777
docs/REVIEW-2026-12-16.md 9649
docs/RKE2-FINAL-DECISION.md 8702
docs/SCREENSHOT-GUIDE.md 5416
docs/SECRETS-MANAGEMENT.md 7532
docs/SECURITY-BASELINE.md 10200
docs/STATUS-PHASE2-DOCS.md 3991
docs/STATUS.md 9654
docs/TEST-RUN-2026-12-16.md 4920
docs/TEST-RUN-final.md 7019
docs/TEST-RUN-final2.md 9270
docs/TEST-SUMMARY.md 3239
docs/TIMELINE.md 10293
docs/TROUBLESHOOTING.md 11511
docs/USER-JOURNEY-1.md 7428
docs/USER-JOURNEY-2.md 13238
docs/USER-JOURNEY-3-RERUN.md 9677
docs/USER-JOURNEY-3.md 10732
docs/USER-JOURNEY-4-compose.md 13693
docs/USER-JOURNEY-5-builds.md 7536
docs/USER-JOURNEY-6-domains.md 12028
docs/USER-JOURNEY-7-others.md 17370
docs/USER-QUESTIONNAIRE.md 7469
docs/VERIFY-ALL.md 5430
docs/WORK-BREAKDOWN-REMAIN.md 20066
docs/WORK-PACKAGE-PLAN-APPENDIX.md 7920
docs/WORK-PACKAGE-PLAN.md 7374
docs/WORK-PACKAGES-REMAINING.md 5939
docs/WORKPKG-A.md 10766
docs/WORKPKG-AA.md 9258
docs/WORKPKG-AA1.md 9581
docs/WORKPKG-AA2.md 7184
docs/WORKPKG-AA3.md 7545
docs/WORKPKG-AA5b.md 6859
docs/WORKPKG-AA6.md 7937
docs/WORKPKG-AA7.md 5122
docs/WORKPKG-AB.md 4893
docs/WORKPKG-AD.md 5045
docs/WORKPKG-AE.md 5775
docs/WORKPKG-AF.md 6627
docs/WORKPKG-AG.md 11473
docs/WORKPKG-AH.md 7894
docs/WORKPKG-AI.md 8978
docs/WORKPKG-AJ.md 5282
docs/WORKPKG-AK.md 9446
docs/WORKPKG-AM.md 7786
docs/WORKPKG-AN.md 6890
docs/WORKPKG-AO.md 5997
docs/WORKPKG-AP.md 13420
docs/WORKPKG-AQ.md 7034
docs/WORKPKG-AR.md 5914
docs/WORKPKG-AS.md 3220
docs/WORKPKG-AU.md 5506
docs/WORKPKG-AV.md 8387
docs/WORKPKG-AW.md 10913
docs/WORKPKG-AX.md 12699
docs/WORKPKG-AY.md 5909
docs/WORKPKG-AZ.md 13467
docs/WORKPKG-B.md 3875
docs/WORKPKG-BA.md 9819
docs/WORKPKG-BB.md 6919
docs/WORKPKG-BB3.md 4724
docs/WORKPKG-BC.md 6996
docs/WORKPKG-BC1.md 8040
docs/WORKPKG-BD.md 4675
docs/WORKPKG-BD1.md 8604
docs/WORKPKG-BE.md 9012
docs/WORKPKG-BF.md 7208
docs/WORKPKG-BG.md 9231
docs/WORKPKG-BG1.md 9473
docs/WORKPKG-BG2.md 8619
docs/WORKPKG-BG3.md 16666
docs/WORKPKG-BG4.md 11940
docs/WORKPKG-BG5.md 15041
docs/WORKPKG-BG6.md 17756
docs/WORKPKG-BH.md 6925
docs/WORKPKG-BI.md 8437
docs/WORKPKG-BJ.md 10850
docs/WORKPKG-BK.md 9560
docs/WORKPKG-BK2.md 8345
docs/WORKPKG-BK3.md 8516
docs/WORKPKG-BM.md 8329
docs/WORKPKG-BM1.md 6722
docs/WORKPKG-BN.md 10350
docs/WORKPKG-BN1.md 8154
docs/WORKPKG-BO.md 9532
docs/WORKPKG-BO1.md 13887
docs/WORKPKG-BP.md 4739
docs/WORKPKG-BQ.md 6897
docs/WORKPKG-BR.md 5954
docs/WORKPKG-BR1.md 9436
docs/WORKPKG-BS.md 8128
docs/WORKPKG-BU.md 3433
docs/WORKPKG-BV.md 5306
docs/WORKPKG-BV1.md 7161
docs/WORKPKG-BW.md 11137
docs/WORKPKG-BW1.md 6373
docs/WORKPKG-BX.md 7384
docs/WORKPKG-BX1-PREP.md 7549
docs/WORKPKG-BY.md 6382
docs/WORKPKG-BY1.md 10493
docs/WORKPKG-BZ.md 10388
docs/WORKPKG-BZ2.md 8289
docs/WORKPKG-BZ4.md 9004
docs/WORKPKG-BZ5.md 14670
docs/WORKPKG-BZ8.md 7749
docs/WORKPKG-C.md 16830
docs/WORKPKG-CA.md 7063
docs/WORKPKG-CA1.md 4866
docs/WORKPKG-CB.md 3402
docs/WORKPKG-CB1.md 13979
docs/WORKPKG-CC.md 8831
docs/WORKPKG-CC1.md 11697
docs/WORKPKG-CD.md 14216
docs/WORKPKG-CD1.md 5889
docs/WORKPKG-CE.md 7988
docs/WORKPKG-CE1.md 7924
docs/WORKPKG-CF.md 7768
docs/WORKPKG-CF1.md 11604
docs/WORKPKG-CG.md 10636
docs/WORKPKG-CH.md 5793
docs/WORKPKG-CI.md 6766
docs/WORKPKG-CJ.md 5611
docs/WORKPKG-CK.md 3814
docs/WORKPKG-CL.md 7549
docs/WORKPKG-CL1.md 7905
docs/WORKPKG-CM.md 4240
docs/WORKPKG-CM1.md 6321
docs/WORKPKG-CM2.md 6356
docs/WORKPKG-CN.md 5265
docs/WORKPKG-CN1.md 8420
docs/WORKPKG-CO.md 8487
docs/WORKPKG-CP.md 7020
docs/WORKPKG-CQ.md 6505
docs/WORKPKG-CQ1.md 6975
docs/WORKPKG-CS.md 13639
docs/WORKPKG-CS1.md 4963
docs/WORKPKG-CT.md 7564
docs/WORKPKG-CU.md 6865
docs/WORKPKG-CV.md 5520
docs/WORKPKG-CW.md 7873
docs/WORKPKG-CX.md 7192
docs/WORKPKG-CY.md 6638
docs/WORKPKG-CY2.md 7242
docs/WORKPKG-CZ.md 11814
docs/WORKPKG-CZ1.md 5761
docs/WORKPKG-D.md 5955
docs/WORKPKG-DA.md 3794
docs/WORKPKG-DA1.md 5826
docs/WORKPKG-DB.md 5618
docs/WORKPKG-DC.md 4170
docs/WORKPKG-DD.md 10330
docs/WORKPKG-DD1.md 8696
docs/WORKPKG-DE.md 6825
docs/WORKPKG-DF.md 6268
docs/WORKPKG-DG.md 3256
docs/WORKPKG-DH.md 3070
docs/WORKPKG-DI.md 3510
docs/WORKPKG-DJ.md 19136
docs/WORKPKG-DK.md 7317
docs/WORKPKG-DM.md 5835
docs/WORKPKG-DN.md 19145
docs/WORKPKG-DO.md 8337
docs/WORKPKG-DP.md 5929
docs/WORKPKG-DQ.md 2706
docs/WORKPKG-DV.md 4493
docs/WORKPKG-DW.md 11618
docs/WORKPKG-DX.md 6525
docs/WORKPKG-DY.md 8759
docs/WORKPKG-DZ.md 5076
docs/WORKPKG-E.md 9272
docs/WORKPKG-EA.md 5991
docs/WORKPKG-EB.md 6242
docs/WORKPKG-EC.md 3310
docs/WORKPKG-ED.md 3756
docs/WORKPKG-EE.md 7787
docs/WORKPKG-EF.md 8850
docs/WORKPKG-EG.md 5508
docs/WORKPKG-EH.md 5418
docs/WORKPKG-EI.md 5504
docs/WORKPKG-EJ.md 4810
docs/WORKPKG-EK.md 7879
docs/WORKPKG-EL.md 3600
docs/WORKPKG-EM.md 5714
docs/WORKPKG-EN.md 8289
docs/WORKPKG-EO.md 5090
docs/WORKPKG-EP.md 6450
docs/WORKPKG-EQ.md 13391
docs/WORKPKG-ER.md 9085
docs/WORKPKG-ES.md 5377
docs/WORKPKG-ET.md 8927
docs/WORKPKG-EU.md 7141
docs/WORKPKG-EV.md 6907
docs/WORKPKG-EX.md 3937
docs/WORKPKG-EY.md 4289
docs/WORKPKG-EZ.md 4920
docs/WORKPKG-FA.md 3580
docs/WORKPKG-FB.md 14848
docs/WORKPKG-FC.md 4252
docs/WORKPKG-FD.md 4277
docs/WORKPKG-FE.md 3625
docs/WORKPKG-FF.md 8080
docs/WORKPKG-FG.md 3006
docs/WORKPKG-FH.md 4137
docs/WORKPKG-FJ.md 9182
docs/WORKPKG-FK.md 13646
docs/WORKPKG-FL.md 3547
docs/WORKPKG-FM.md 5341
docs/WORKPKG-FN.md 7940
docs/WORKPKG-FO.md 7430
docs/WORKPKG-FP.md 5784
docs/WORKPKG-FQ.md 10385
docs/WORKPKG-FR.md 16176
docs/WORKPKG-FS.md 7301
docs/WORKPKG-FT.md 13088
docs/WORKPKG-FU.md 12026
docs/WORKPKG-FV.md 16704
docs/WORKPKG-FW.md 6640
docs/WORKPKG-FX.md 17258
docs/WORKPKG-FY.md 8908
docs/WORKPKG-FZ.md 6141
docs/WORKPKG-G.md 12669
docs/WORKPKG-GA.md 11470
docs/WORKPKG-GAPS.md 5608
docs/WORKPKG-GB.md 9531
docs/WORKPKG-GC.md 9646
docs/WORKPKG-GD.md 11433
docs/WORKPKG-GE.md 7375
docs/WORKPKG-GF.md 18233
docs/WORKPKG-GG.md 17649
docs/WORKPKG-GH.md 14246
docs/WORKPKG-GI.md 7171
docs/WORKPKG-GJ.md 4105
docs/WORKPKG-GK.md 12148
docs/WORKPKG-GL.md 30240
docs/WORKPKG-GM.md 10445
docs/WORKPKG-GN.md 6574
docs/WORKPKG-GO.md 10105
docs/WORKPKG-GP.md 5749
docs/WORKPKG-GQ.md 7690
docs/WORKPKG-GR.md 7323
docs/WORKPKG-GS.md 4323
docs/WORKPKG-GT.md 4618
docs/WORKPKG-GU.md 13312
docs/WORKPKG-GV.md 7658
docs/WORKPKG-GW.md 8129
docs/WORKPKG-GX.md 9901
docs/WORKPKG-GY.md 6028
docs/WORKPKG-GZ.md 7077
docs/WORKPKG-H.md 7828
docs/WORKPKG-HA.md 9036
docs/WORKPKG-HB.md 13110
docs/WORKPKG-HC.md 13070
docs/WORKPKG-HD.md 9703
docs/WORKPKG-HE.md 13246
docs/WORKPKG-HF.md 9505
docs/WORKPKG-HG.md 7957
docs/WORKPKG-HH.md 5474
docs/WORKPKG-HI.md 20960
docs/WORKPKG-HJ.md 10786
docs/WORKPKG-HK.md 11168
docs/WORKPKG-HL.md 6841
docs/WORKPKG-HM.md 5725
docs/WORKPKG-HN.md 15941
docs/WORKPKG-HO.md 6820
docs/WORKPKG-HP.md 8336
docs/WORKPKG-HQ.md 7984
docs/WORKPKG-HR.md 12916
docs/WORKPKG-HS.md 6637
docs/WORKPKG-HT.md 6736
docs/WORKPKG-HU.md 10442
docs/WORKPKG-HV.md 6605
docs/WORKPKG-HW.md 4490
docs/WORKPKG-HX.md 7163
docs/WORKPKG-HY.md 10398
docs/WORKPKG-HZ.md 9850
docs/WORKPKG-I.md 4733
docs/WORKPKG-IA.md 11376
docs/WORKPKG-IB.md 13265
docs/WORKPKG-IC.md 6712
docs/WORKPKG-ID.md 15074
docs/WORKPKG-IE.md 17217
docs/WORKPKG-IF.md 11775
docs/WORKPKG-IG.md 17044
docs/WORKPKG-IH.md 5200
docs/WORKPKG-II.md 12597
docs/WORKPKG-IJ.md 11754
docs/WORKPKG-IK.md 8541
docs/WORKPKG-IL.md 9692
docs/WORKPKG-IM.md 8582
docs/WORKPKG-IN.md 7353
docs/WORKPKG-IO.md 11561
docs/WORKPKG-IP.md 10142
docs/WORKPKG-IQ.md 14153
docs/WORKPKG-IR.md 5678
docs/WORKPKG-IS.md 8380
docs/WORKPKG-IU.md 8220
docs/WORKPKG-IV.md 8572
docs/WORKPKG-IX.md 12860
docs/WORKPKG-IY.md 5253
docs/WORKPKG-IZ.md 11159
docs/WORKPKG-J.md 6829
docs/WORKPKG-JA.md 14669
docs/WORKPKG-JB.md 4915
docs/WORKPKG-JC.md 4846
docs/WORKPKG-JD.md 6342
docs/WORKPKG-JE.md 9875
docs/WORKPKG-JF.md 4171
docs/WORKPKG-JG.md 17784
docs/WORKPKG-JH.md 7073
docs/WORKPKG-JI.md 7280
docs/WORKPKG-JJ.md 13725
docs/WORKPKG-JK.md 9124
docs/WORKPKG-JL.md 4910
docs/WORKPKG-JM.md 10765
docs/WORKPKG-JN.md 10311
docs/WORKPKG-JO.md 10436
docs/WORKPKG-JQ.md 9934
docs/WORKPKG-JS.md 11981
docs/WORKPKG-JT.md 7347
docs/WORKPKG-JU.md 18049
docs/WORKPKG-JV.md 13145
docs/WORKPKG-JW.md 12525
docs/WORKPKG-JX.md 5763
docs/WORKPKG-JY.md 6915
docs/WORKPKG-JZ.md 5391
docs/WORKPKG-K.md 6385
docs/WORKPKG-KA.md 6422
docs/WORKPKG-KB.md 7827
docs/WORKPKG-KC.md 10030
docs/WORKPKG-KD.md 7894
docs/WORKPKG-KE.md 10008
docs/WORKPKG-KF.md 19856
docs/WORKPKG-KG.md 5723
docs/WORKPKG-KH.md 13887
docs/WORKPKG-KI.md 11366
docs/WORKPKG-KJ.md 8901
docs/WORKPKG-KK.md 5446
docs/WORKPKG-KL.md 10180
docs/WORKPKG-KM.md 3859
docs/WORKPKG-KN.md 4852
docs/WORKPKG-KU.md 15396
docs/WORKPKG-KV.md 9007
docs/WORKPKG-KW.md 22750
docs/WORKPKG-KX.md 11305
docs/WORKPKG-KY.md 5514
docs/WORKPKG-KZ.md 7241
docs/WORKPKG-L.md 5829
docs/WORKPKG-LA.md 5775
docs/WORKPKG-LB.md 8297
docs/WORKPKG-LC.md 9360
docs/WORKPKG-LD.md 10486
docs/WORKPKG-LE.md 6965
docs/WORKPKG-LF.md 4833
docs/WORKPKG-LG.md 6850
docs/WORKPKG-LH.md 15348
docs/WORKPKG-LI.md 9216
docs/WORKPKG-LJ.md 8369
docs/WORKPKG-LK.md 7914
docs/WORKPKG-LL.md 15134
docs/WORKPKG-LM.md 9043
docs/WORKPKG-LN.md 12114
docs/WORKPKG-LO.md 9985
docs/WORKPKG-LP.md 17832
docs/WORKPKG-LQ.md 12384
docs/WORKPKG-LR.md 6529
docs/WORKPKG-LS.md 6707
docs/WORKPKG-LT.md 9833
docs/WORKPKG-LU.md 15322
docs/WORKPKG-LV.md 8510
docs/WORKPKG-LW.md 5611
docs/WORKPKG-LX.md 14670
docs/WORKPKG-LY.md 8966
docs/WORKPKG-LZ.md 4083
docs/WORKPKG-M.md 6258
docs/WORKPKG-MA.md 5030
docs/WORKPKG-MB.md 5727
docs/WORKPKG-MC.md 17582
docs/WORKPKG-MD.md 14058
docs/WORKPKG-ME.md 7085
docs/WORKPKG-MF.md 9266
docs/WORKPKG-MG.md 4220
docs/WORKPKG-MH.md 11040
docs/WORKPKG-MI.md 7589
docs/WORKPKG-MJ.md 6314
docs/WORKPKG-MK.md 11968
docs/WORKPKG-ML.md 6831
docs/WORKPKG-MM.md 6455
docs/WORKPKG-MN.md 7261
docs/WORKPKG-MO.md 9378
docs/WORKPKG-MP.md 11106
docs/WORKPKG-MR.md 11769
docs/WORKPKG-MV.md 10529
docs/WORKPKG-MW.md 8289
docs/WORKPKG-MX.md 6035
docs/WORKPKG-MY.md 13130
docs/WORKPKG-MZ.md 8231
docs/WORKPKG-N.md 5585
docs/WORKPKG-NA.md 8116
docs/WORKPKG-NB.md 12024
docs/WORKPKG-NC.md 5725
docs/WORKPKG-ND.md 14642
docs/WORKPKG-NF.md 20969
docs/WORKPKG-NG.md 8251
docs/WORKPKG-NV.md 10218
docs/WORKPKG-NW.md 9720
docs/WORKPKG-NX.md 15776
docs/WORKPKG-NY.md 6707
docs/WORKPKG-NZ.md 9199
docs/WORKPKG-O.md 8154
docs/WORKPKG-OA.md 7675
docs/WORKPKG-OB.md 8558
docs/WORKPKG-OC.md 15684
docs/WORKPKG-OD.md 11117
docs/WORKPKG-OE.md 8515
docs/WORKPKG-OF.md 4514
docs/WORKPKG-P.md 5472
docs/WORKPKG-PA2.md 4442
docs/WORKPKG-PG1.md 9548
docs/WORKPKG-PG2.md 3116
docs/WORKPKG-PG3.md 2990
docs/WORKPKG-PI1.md 8915
docs/WORKPKG-PJ1.md 5498
docs/WORKPKG-PK1.md 6436
docs/WORKPKG-PM1.md 5929
docs/WORKPKG-PN1.md 8094
docs/WORKPKG-PR1.md 6568
docs/WORKPKG-PR5.md 7409
docs/WORKPKG-PS1.md 8794
docs/WORKPKG-PW1.md 6051
docs/WORKPKG-PZ1.md 6174
docs/WORKPKG-Q.md 11104
docs/WORKPKG-QA1.md 6728
docs/WORKPKG-QA2-probe.md 2525
docs/WORKPKG-QA3-probe.md 2007
docs/WORKPKG-QA4-vpa-probe.md 2348
docs/WORKPKG-QA5-vpa-research.md 5291
docs/WORKPKG-QA6-probe.md 2091
docs/WORKPKG-QA7-probe.md 1980
docs/WORKPKG-QB1.md 7169
docs/WORKPKG-QC2-probe.md 3021
docs/WORKPKG-QC3.md 7598
docs/WORKPKG-QC4.md 3742
docs/WORKPKG-QC5.md 2889
docs/WORKPKG-QD2-probe.md 2141
docs/WORKPKG-QE1.md 5306
docs/WORKPKG-QE2-probe.md 2668
docs/WORKPKG-QF1.md 8258
docs/WORKPKG-QF2-probe.md 1785
docs/WORKPKG-QG1.md 5261
docs/WORKPKG-QG2-probe.md 2027
docs/WORKPKG-QG3-probe.md 2412
docs/WORKPKG-QG4-probe.md 1515
docs/WORKPKG-QG5-probe.md 1448
docs/WORKPKG-QH1.md 7143
docs/WORKPKG-QQ1.md 7216
docs/WORKPKG-QR1.md 12127
docs/WORKPKG-QS1.md 6357
docs/WORKPKG-QU1-probe.md 2912
docs/WORKPKG-QV1-probe.md 3159
docs/WORKPKG-QW1.md 4650
docs/WORKPKG-QX1-probe.md 2633
docs/WORKPKG-QY1-compose-flow.md 6218
docs/WORKPKG-QZ1-verify.md 2290
docs/WORKPKG-R.md 8895
docs/WORKPKG-RB-RECOVERY.md 13666
docs/WORKPKG-RB2.md 14303
docs/WORKPKG-RC1.md 15956
docs/WORKPKG-RC2.md 8754
docs/WORKPKG-RC3.md 12112
docs/WORKPKG-RC4.md 14885
docs/WORKPKG-RC5.md 5515
docs/WORKPKG-RC6.md 5403
docs/WORKPKG-RD.md 14502
docs/WORKPKG-RF2.md 10005
docs/WORKPKG-RG1.md 7707
docs/WORKPKG-RH1.md 10227
docs/WORKPKG-RH2.md 3678
docs/WORKPKG-RI.md 10376
docs/WORKPKG-RM.md 4097
docs/WORKPKG-RP.md 8376
docs/WORKPKG-RX.md 8458
docs/WORKPKG-RY.md 7119
docs/WORKPKG-RZ.md 4391
docs/WORKPKG-S.md 12729
docs/WORKPKG-SC.md 6575
docs/WORKPKG-SD.md 9936
docs/WORKPKG-SV.md 6787
docs/WORKPKG-SW.md 17199
docs/WORKPKG-SX.md 3540
docs/WORKPKG-SZ.md 11951
docs/WORKPKG-T.md 4779
docs/WORKPKG-TA.md 7408
docs/WORKPKG-TB.md 9190
docs/WORKPKG-U.md 7099
docs/WORKPKG-UA1.md 11334
docs/WORKPKG-UA10.md 17381
docs/WORKPKG-UA11.md 5611
docs/WORKPKG-UA12.md 10102
docs/WORKPKG-UA13.md 8498
docs/WORKPKG-UA14.md 4705
docs/WORKPKG-UA2.md 9687
docs/WORKPKG-UA3.md 13963
docs/WORKPKG-UA4a.md 12564
docs/WORKPKG-UA4b.md 16623
docs/WORKPKG-UA5.md 11740
docs/WORKPKG-UA6.md 12811
docs/WORKPKG-UA7.md 12108
docs/WORKPKG-UA9.md 12061
docs/WORKPKG-UB.md 14574
docs/WORKPKG-UE.md 7164
docs/WORKPKG-V.md 6375
docs/WORKPKG-V1b.md 7151
docs/WORKPKG-V2.md 7708
docs/WORKPKG-V5.md 8401
docs/WORKPKG-W.md 6909
docs/WORKPKG-W1.md 8303
docs/WORKPKG-W2.md 12604
docs/WORKPKG-W3.md 6764
docs/WORKPKG-W5.md 10751
docs/WORKPKG-W6.md 7162
docs/WORKPKG-X.md 16140
docs/WORKPKG-X2.md 8640
docs/WORKPKG-X3.md 10564
docs/WORKPKG-X4.md 5683
docs/WORKPKG-Y1.md 7838
docs/WORKPKG-Y2.md 7718
docs/WORKPKG-Y3.md 7673
docs/WORKPKG-Z.md 9450
docs/WORKPKG-Z1.md 4449
docs/WORKPKG-Z2.md 8144
docs/abuse-baseline.md 11589
docs/api-gateway-demo.openapi.json 458
docs/api-guide.md 19703
docs/api-reference.md 11743
docs/architecture-summary.md 11176
docs/aws-rubric-report/aws-rubric-report.pdf 985816
docs/aws-rubric-report/evidence/apigw.png 28492
docs/aws-rubric-report/evidence/apigw.txt 252
docs/aws-rubric-report/evidence/budgets.png 75423
docs/aws-rubric-report/evidence/budgets.txt 900
docs/aws-rubric-report/evidence/cfn.png 12582
docs/aws-rubric-report/evidence/cfn.txt 36
docs/aws-rubric-report/evidence/ci.png 28896
docs/aws-rubric-report/evidence/ci.txt 384
docs/aws-rubric-report/evidence/cloudfront-edge.txt 186
docs/aws-rubric-report/evidence/cloudfront.png 25112
docs/aws-rubric-report/evidence/cloudtrail.png 30811
docs/aws-rubric-report/evidence/cloudtrail.txt 246
docs/aws-rubric-report/evidence/cost.png 58107
docs/aws-rubric-report/evidence/cost.txt 1518
docs/aws-rubric-report/evidence/dynamodb.png 19158
docs/aws-rubric-report/evidence/dynamodb.txt 128
docs/aws-rubric-report/evidence/inventory.json 1644
docs/aws-rubric-report/evidence/logs.png 53373
docs/aws-rubric-report/evidence/logs.txt 619
docs/aws-rubric-report/evidence/s3.png 30009
docs/aws-rubric-report/evidence/s3.txt 224
docs/aws-rubric-report/evidence/sec-backup.png 17105
docs/aws-rubric-report/evidence/sec-backup.txt 78
docs/aws-rubric-report/evidence/sec-cognito.png 14815
docs/aws-rubric-report/evidence/sec-cognito.txt 66
docs/aws-rubric-report/evidence/sec-lambda.png 20267
docs/aws-rubric-report/evidence/sec-lambda.txt 124
docs/aws-rubric-report/evidence/sec-rds.png 16181
docs/aws-rubric-report/evidence/sec-rds.txt 71
docs/aws-rubric-report/evidence/sec-secrets.png 32195
docs/aws-rubric-report/evidence/sec-secrets.txt 229
docs/aws-rubric-report/evidence/sec-sts.png 18038
docs/aws-rubric-report/evidence/sec-sts.txt 80
docs/aws-rubric-report/evidence/sec-waf.png 31299
docs/aws-rubric-report/evidence/sec-waf.txt 206
docs/aws-rubric-report/evidence/security.png 56603
docs/aws-rubric-report/evidence/sfn.png 21017
docs/aws-rubric-report/evidence/sfn.txt 153
docs/aws-rubric-report/evidence/web-console-api-health.png 13448
docs/aws-rubric-report/evidence/web-console-home.png 84104
docs/aws-rubric-report/evidence/web-site-home.png 146240
docs/aws-rubric-report/report.html 11066
docs/cf1-n8n-url-503.png 3202
docs/cognito-google-federation.md 26225
docs/cost-model.md 15256
docs/decisions.md 29873
docs/demo-guide.md 9072
docs/evaluations/argocd-performance.md 11596
docs/evaluations/aws-backup-cross-account.md 6615
docs/evaluations/control-plane-metrics-security.md 11754
docs/evaluations/efs.md 10347
docs/evaluations/inplace-pod-resize.md 6386
docs/evaluations/load-aware-scheduling.md 6630
docs/evaluations/payment-provider.md 9709
docs/evaluations/phase2-remaining.md 15461
docs/evaluations/spot-shared-pool.md 11299
docs/evaluations/staging-env.md 3147
docs/evaluations/sysbox.md 18219
docs/evaluations/tenant-self-backup.md 5634
docs/evaluations/three-control-nodes.md 4297
docs/evaluations/windows-calico.md 5360
docs/evaluations/windows-ecr-pull.md 5506
docs/evaluations/windows-image-compat.md 5027
docs/evaluations/windows-image-import.md 5729
docs/evaluations/windows-launch-template.md 7153
docs/evaluations/windows-monitoring-logs.md 5085
docs/faq.md 10877
docs/git-strategy.md 38906
docs/glossary.md 14311
docs/known-issues.md 12656
docs/kyverno-lab-notes.md 8917
docs/legal/abuse-report-process.md 4763
docs/legal/acceptable-use-policy.md 5307
docs/legal/privacy-policy.md 5497
docs/legal/terms-of-service.md 8497
docs/lessons-learned.md 14805
docs/ops/account-deletion.md 8008
docs/ops/cost-protection.md 7827
docs/ops/pending-decisions.md 12801
docs/ops/plans-and-quotas.md 13741
docs/ops/retention-policy.md 12719
docs/ops/sla-and-status.md 6139
docs/owner-actions/0.5-dockerhub.md 5012
docs/owner-actions/0.6a-psl.md 6919
docs/pentest/RESULTS.md 16025
docs/pentest/exposure_probe.sh 2660
docs/pentest/run_all.sh 2221
docs/pentest/test_auth_bypass.py 11635
docs/pentest/test_node_broker_iam.py 11192
docs/pentest/test_ssrf.py 10942
docs/phase0-baseline.md 12640
docs/phase0-coverage.md 8053
docs/phase1-coverage.md 26085
docs/phase2-coverage.md 14802
docs/phase2/2.1a-tenant-self-backup.md 11591
docs/phase2/2.4-custom-domain.md 4885
docs/phase2/2.5-usage-dashboard.md 3843
docs/phase2/2.6-compose-advanced.md 5053
docs/phase2/2.7-git-build.md 3669
docs/phase3-coverage.md 20524
docs/phase3/chaos-tests.md 14614
docs/phase3/compose-compat-plan.md 10750
docs/phase3/dr-drills.md 16418
docs/phase3/image-compat-plan.md 20990
docs/phase3/launch-checklist.md 32422
docs/phase3/pentest-scope.md 12927
docs/phase3/stress-loadtest.py 5818
docs/phase3/stress-test-plan.md 11180
docs/phase3/w5-client.yaml 502
docs/phase3/w5-peer.yaml 625
docs/phase3/w5-probe.yaml 688
docs/pricing.md 15907
docs/risks-status.md 10485
docs/rsync-excludes.txt 1372
docs/runbooks/abuse-handling.md 8379
docs/runbooks/attestor-reject-node.md 8049
docs/runbooks/control-node-replacement.md 8837
docs/runbooks/ecr-pull-rebuild.md 12329
docs/runbooks/etcd-restore.md 11791
docs/runbooks/image-import-failure.md 8580
docs/runbooks/rke2-upgrade.md 9003
docs/runbooks/staging-env.md 6418
docs/runbooks/tenant-suspension.md 7051
docs/runbooks/windows-node-failure.md 8224
docs/success-metrics-status.md 12531
docs/uj1-evidence/01-login.png 210102
docs/uj1-evidence/02-shop.png 333588
docs/uj1-evidence/03-deploy-step1-inspect.png 295370
docs/uj6-evidence/03-domain-added.png 53505
docs/uj6-evidence/04-verify-failed.png 37888
docs/uj6-evidence/05-domain-removed.png 31580
docs/windows/2.13-image-import.md 11721
docs/windows/2.14-launch-template.md 10269
docs/windows/2.15-calico-windows.md 7550
docs/windows/2.16-ecr-pull.md 9428
docs/windows/2.20-monitoring-logs.md 10670
docs/windows/2.21-image-compat.md 14513
docs/windows/README.md 23972
docs/windows/userdata/windows-rke2-agent.ps1 8674
docs/結案報告-2026-12-16.md 17467
docs/結案報告-v2-2026-12-16.md 22050
docs/結案報告-v3-2026-12-16.md 20332
docs/結案報告-v4-2026-12-16.md 5925
docs/結案報告-v5-2026-12-16.md 28322
docs/結案報告-v6-2026-12-16.md 23623
docs/結案報告-v7-2026-12-17.md 12733
```

### C-3. plan/（5 檔）

```
plan/README.md 1212
plan/docs/architecture.md 100677
plan/docs/project-brief.md 43825
plan/docs/tasks.md 50590
plan/docs/ui-plan.md 44606
```
