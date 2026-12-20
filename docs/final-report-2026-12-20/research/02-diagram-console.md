# 02 — AWS 架構圖（SVG）解析與平台主控台公開面觀察

- 查核角色：事實查核 agent B
- 產出時間：2026-12-20 17:48–17:52（+08:00；UTC 09:48–09:52）
- 方法：只用 `curl` 對公開 URL 做少量 GET（共 14 個請求：SVG 1、console 首頁 1、首頁引用之公開 JS chunk 9、CSS 1、`/login` 1、`/login` 引用之公開 JS chunk 1），再在本機解析。**未登入、未呼叫任何 API、未送出表單、未嘗試任何密碼、未做路徑掃描或模糊測試。**
- 本檔區分兩類陳述：
  - **【觀察】**＝本次實際抓取的檔案／標頭／位元組內容。
  - **【圖上主張】**＝SVG 作者寫在圖裡的內容，不等於實際部署狀態。

---

## 任務一：SVG 架構圖

### 1.1 來源與抓取事實【觀察】

| 項目 | 值 |
|---|---|
| URL | `https://cloud.apps.hwyuan.uk/assets/diagrams/aws-poster.svg`（父 agent 所述「匯入失敗」的那張圖，本次實測可正常取得） |
| 抓取時間 | 2026-12-20T09:48:14Z（17:48:14 +08:00） |
| HTTP 狀態 | 200 |
| Content-Type | `image/svg+xml` |
| 檔案大小 | 79,709 bytes（Content-Length 與實際下載一致；約 77.8 KiB） |
| ETag / Last-Modified | `"6b279638-1375d"` / Sun, 20 Dec 2026 08:47:52 GMT |
| Server | `nginx/1.27.5` |
| 回應標頭 CSP | `default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self' https://lab-api.hwyuan.uk; base-uri 'self'; form-action 'self'; frame-ancestors 'none'` |
| 畫布 | `viewBox="0 0 1500 850"`、`width="1500" height="850"` |
| 編碼備註 | 實際檔案**沒有**任何 HTML 實體（`&lt;`、`&gt;`、`&amp;`、`&quot;`、`&#` 皆為 0 次）；`<text>`／`<tspan>` 為原生 XML 文字。無 `<script>`、`<image>`、`<foreignObject>`、`<use>`、無外部 `href`/`src`；唯一 URL 是 SVG/XLink 命名空間。 |
| 內部結構 | 1 個 `<title>`、1 個 `<desc>`、74 個 `<text>`、13 條帶箭頭的 `<path>`、9 個編號圓圈、8 個分區框（含外框與圖例樣本） |

> 旁註【觀察】：SVG 所在主機（cloud.apps.hwyuan.uk）的 CSP `connect-src` 列出 `https://lab-api.hwyuan.uk`，這只是回應標頭事實；圖上沒有出現 `lab-api.hwyuan.uk` 字樣。

### 1.2 `<title>` 全文

```
hwyuan Cloud 的 AWS 架構與請求流程
```

### 1.3 `<desc>` 全文

```
使用者經 Route 53、ALB 加 WAF、Cognito 登入後進入 RKE2 叢集上的 portal，資料存 RDS，映像存 ECR。另有一組由 CloudFormation 建立的 API Gateway、Lambda、DynamoDB、Step Functions 示範 API，以及 IAM、Secrets Manager、CloudTrail、GuardDuty、Budgets、Cost Explorer 等安全與營運服務。
```

### 1.4 分區框（由 `<rect>` 座標還原的空間分組）【觀察】

| 框（x, y, w, h） | 框上標題（font-size 15, bold） | 樣式 | 內含圖示中心座標 |
|---|---|---|---|
| (190, 14, 1296, 800) | `AWS Cloud · us-west-2（AWS Academy Learner Lab，全部以 LabRole 運作）`（標題列 y=40） | 實線 #232F3E | 所有 AWS 元件都在此框內 |
| (10, 170, 160, 560) | `使用者與工具` | 虛線 #9AA6BD，在 AWS Cloud 框外左側 | 使用者 (90, 256)、營運者 (90, 456)、GitHub Actions (90, 662) |
| (214, 62, 690, 200) | `入口與驗證` | 實線 #7C8BA8 | Route 53 (284,128)、ALB (440,128)、WAF (566,128)、Cognito (706,128)、CloudFront (846,128，淡化 opacity 0.45 並另加橘色虛線框 x=812 y=94 68×68) |
| (214, 290, 690, 300) | `VPC · 私有子網路（節點沒有公開 IP）` | 實線 #248814 | RKE2 叢集（EC2）(320, 364)、ECR (560, 464)、RDS PostgreSQL (790, 364) |
| (932, 62, 540, 290) | `示範 API · CloudFormation stack「hwyuan-demo」` | 實線 #C7511F | API Gateway (1000,128)、Lambda (1170,128)、DynamoDB (1340,128)、Step Functions (1170,266)、CloudFormation (1340,266) |
| (932, 376, 540, 214) | `儲存與備份` | 實線 #3F8624 | S3 (1030, 444)、AWS Backup (1260, 444) |
| (214, 616, 1258, 176) | `安全與營運` | 填色 #FFF7F8、框線 #DD344C | IAM · STS (300,692)、Secrets Manager (470,692)、CloudTrail (640,692)、GuardDuty (810,692)、Budgets (980,692)、Cost Explorer (1150,692) |
| 圖例（右下，y≈836） | `實線＝已部署`、`虛線＝Learner Lab 拒絕` | 虛線樣本為橘色 #B45309、dasharray 5 4 的 22×12 小矩形 | — |

### 1.5 所有文字標籤（74 個 `<text>`，依分區與 y、x 排序）

**A. AWS Cloud 外框標題（1）**
- y=40, x=206, fs=15 bold：`AWS Cloud · us-west-2（AWS Academy Learner Lab，全部以 LabRole 運作）`

**B. 分區「使用者與工具」（框標題 1 + 元件 7）**
- y=196, x=26, fs=15 bold：`使用者與工具`
- y=320, x=90, fs=13 bold：`使用者`；y=336, fs=11.5：`瀏覽器、docker`
- y=520, x=90, fs=13 bold：`營運者`；y=536, fs=11.5：`admin 入口`
- y=667, x=90, fs=20 bold：`GH`（深色方塊內）；y=702, fs=13 bold：`GitHub Actions`；y=718, fs=11.5：`CI/CD、GitOps`

**C. 分區「入口與驗證」（框標題 1 + 元件 11）**
- y=88, x=230, fs=15 bold：`入口與驗證`
- Route 53：y=176, x=284, fs=13 bold：`Route 53`；y=192, fs=11.5：`hwyuan.uk 網域`
- ALB：y=176, x=440：`ALB`；y=192：`console 入口`
- WAF：y=176, x=566：`WAF`；y=192：`hwyuan-console-waf`
- Cognito：y=176, x=706：`Cognito`；y=192：`租戶池｜營運者池`
- CloudFront：y=176, x=846：`CloudFront`；y=192：`Lab 拒絕`；y=207：`改用 Cloudflare`

**D. 分區「VPC · 私有子網路（節點沒有公開 IP）」（框標題 1 + 元件 7 + 註記 1）**
- y=316, x=888（anchor=end）, fs=15 bold：`VPC · 私有子網路（節點沒有公開 IP）`
- RKE2：y=412, x=320, fs=13 bold：`RKE2 叢集（EC2）`；y=428, fs=11.5：`1 控制＋5 工作節點`；y=443, fs=11.5：`租戶應用在 Kata microVM`
- ECR：y=512, x=560, fs=13 bold：`ECR`；y=528, fs=11.5：`平台與租戶映像`
- RDS：y=412, x=790, fs=13 bold：`RDS PostgreSQL`；y=428, fs=11.5：`Multi-AZ｜portal 資料庫`
- 註記：y=568, x=560, fs=12：`Argo CD 以 GitOps 同步 30 多個平台元件`

**E. 分區「示範 API · CloudFormation stack「hwyuan-demo」」（框標題 1 + 元件 10）**
- y=88, x=948, fs=15 bold（橘色）：`示範 API · CloudFormation stack「hwyuan-demo」`
- API Gateway：y=176, x=1000：`API Gateway`；y=192：`REST｜GET、POST /items`
- Lambda：y=176, x=1170：`Lambda`；y=192, x=1170：`hwyuan-demo-items`
- DynamoDB：y=176, x=1340：`DynamoDB`；y=192：`hwyuan-demo-items`
- Step Functions：y=314, x=1170：`Step Functions`；y=330：`hwyuan-demo-flow（呼叫同一個 Lambda）`
- CloudFormation：y=314, x=1340：`CloudFormation`；y=330：`建立資料表與流程`

**F. 分區「儲存與備份」（框標題 1 + 元件 6）**
- y=402, x=948, fs=15 bold：`儲存與備份`
- S3：y=492, x=1030：`S3`；y=508：`etcd 快照、artifacts`；y=523：`日誌（全部封鎖公開）`
- AWS Backup：y=492, x=1260：`AWS Backup`；y=508：`RDS／EBS 備份、跨區還原`；y=523：`另有 Velero`

**G. 分區「安全與營運」（框標題 1 + 元件 12 + 註記 2）**
- y=642, x=230, fs=15 bold（紅）：`安全與營運`
- IAM · STS：y=740, x=300：`IAM · STS`；y=756：`LabRole／暫時憑證`
- Secrets Manager：y=740, x=470：`Secrets Manager`；y=756：`資料庫密碼、token`
- CloudTrail：y=740, x=640：`CloudTrail`；y=756：`hwyuan-trail → S3`
- GuardDuty：y=740, x=810：`GuardDuty`；y=756：`威脅偵測，告警走 SNS`
- Budgets：y=740, x=980：`Budgets`；y=756：`hwyuan-monthly 預算`
- Cost Explorer：y=740, x=1150：`Cost Explorer`；y=756：`用腳本查詢費用`
- 註記：y=700, x=1330, fs=12：`Pricing API 被 Lab`；y=716：`拒絕，改用文件估算`

**H. 編號與圖例（9 + 2）**
- 編號圓圈（半徑 11，白字）：1 @(160,262)、2 @(360,118)、3 @(640,118)、4 @(440,250)、5 @(540,364)、6 @(456,604)、7 @(900,50)、8 @(1085,118)、9 @(1255,118)
- 圖例：`實線＝已部署`、`虛線＝Learner Lab 拒絕`

### 1.6 箭頭（13 條，座標為 SVG 路徑原文）【觀察】

| # | 起 → 訖（依座標對應圖示） | 路徑 `d` | 線型 | 編號圓圈 |
|---|---|---|---|---|
| 1 | 使用者 → Route 53 | `M122 270 H196 V130 H250` | 實線 | 1 @(160,262) |
| 2 | Route 53 → ALB | `M322 128 H400` | 實線 | 2 @(360,118) |
| 3 | ALB → WAF | `M480 128 H520` | 實線 | 無 |
| 4 | WAF → Cognito | `M610 128 H664` | 實線 | 3 @(640,118) |
| 5 | ALB（框下方 y=206）→ RKE2 叢集 | `M440 206 V290 H320 V330` | 實線 | 4 @(440,250) |
| 6 | RKE2 叢集 → RDS PostgreSQL | `M356 364 H732` | 實線 | 5 @(540,364) |
| 7 | ECR → RKE2 叢集 | `M532 466 H236 V360 H288` | 實線 | 無 |
| 8 | GitHub Actions → ECR | `M122 662 H150 V606 H700 V468 H598` | **虛線**（#34405C，dasharray 6 5） | 6 @(456,604) |
| 9 | 營運者 → API Gateway（沿畫布頂部 y=50 橫跨） | `M122 470 H170 V50 H918 V128 H968` | 實線 | 7 @(900,50) |
| 10 | API Gateway → Lambda | `M1056 128 H1114` | 實線 | 8 @(1085,118) |
| 11 | Lambda → DynamoDB | `M1226 128 H1284` | 實線 | 9 @(1255,118) |
| 12 | Step Functions → Lambda | `M1170 232 V196` | **虛線**（#34405C，dasharray 6 5） | 無 |
| 13 | CloudFormation → Step Functions | `M1290 266 H1230` | **虛線**（#34405C，dasharray 6 5） | 無 |

**虛線語意的觀察與保留**：
- 圖例的虛線樣本是一個 **橘色（#B45309）、dasharray 5 4** 的矩形，與 CloudFront 圖示外圈的橘色虛線框（x=812 y=94）樣式一致；CloudFront 旁邊明寫「Lab 拒絕／改用 Cloudflare」，且圖示透明度 0.45。
- 上表第 8、12、13 條箭頭也是虛線，但顏色是箭頭色 #34405C、dasharray 6 5，與圖例樣本不同樣式，圖上**沒有另行說明**這三條虛線的含義。
- 因此：把「虛線＝Learner Lab 拒絕」套到這三條箭頭（尤其第 8 條是編號 6 的主流程步驟 GitHub Actions → ECR）是**一種可能解讀，但圖上未明確說明**；本報告不替圖下結論。

### 1.7 架構元件清單

| 元件 | 類別 | 圖上依據（原文） |
|---|---|---|
| 使用者 | 外部（人／工具） | 框「使用者與工具」內 `使用者／瀏覽器、docker` |
| 營運者 | 外部（人／工具） | `營運者／admin 入口`，箭頭 9 起點 |
| GitHub Actions | 外部（GitHub；放在「使用者與工具」框，非 AWS 框內） | `GH／GitHub Actions／CI/CD、GitOps` |
| Route 53 | AWS | `Route 53／hwyuan.uk 網域` |
| ALB | AWS | `ALB／console 入口` |
| WAF | AWS | `WAF／hwyuan-console-waf` |
| Cognito | AWS | `Cognito／租戶池｜營運者池` |
| CloudFront | AWS（**圖示淡化＋橘色虛線框，標「Lab 拒絕／改用 Cloudflare」**） | `CloudFront／Lab 拒絕／改用 Cloudflare`，opacity 0.45 |
| Cloudflare | 外部（僅文字，無圖示、無框、無連線） | CloudFront 下方文字 `改用 Cloudflare` |
| RKE2 叢集（EC2） | AWS（EC2）＋平台軟體（RKE2） | `RKE2 叢集（EC2）／1 控制＋5 工作節點／租戶應用在 Kata microVM`，位於「VPC · 私有子網路（節點沒有公開 IP）」框內 |
| portal | 圖上主張為 RKE2 上執行的平台（**見 desc；圖上無獨立 portal 方塊或文字標籤，只有 ALB 的副標「console 入口」**） | desc：`進入 RKE2 叢集上的 portal` |
| Kata microVM | 平台執行技術（文字） | `租戶應用在 Kata microVM` |
| Argo CD | 平台軟體（文字註記，無圖示／無框） | `Argo CD 以 GitOps 同步 30 多個平台元件` |
| RDS PostgreSQL | AWS | `RDS PostgreSQL／Multi-AZ｜portal 資料庫`，位於 VPC 框內 |
| ECR | AWS | `ECR／平台與租戶映像`，位於 VPC 框內 |
| S3 | AWS | `S3／etcd 快照、artifacts／日誌（全部封鎖公開）` |
| AWS Backup | AWS | `AWS Backup／RDS／EBS 備份、跨區還原／另有 Velero` |
| Velero | 平台／備份工具（僅文字「另有 Velero」，無圖示、無連線） | `另有 Velero` |
| API Gateway | AWS（示範 API 框） | `API Gateway／REST｜GET、POST /items` |
| Lambda | AWS（示範 API 框） | `Lambda／hwyuan-demo-items` |
| DynamoDB | AWS（示範 API 框） | `DynamoDB／hwyuan-demo-items` |
| Step Functions | AWS（示範 API 框） | `Step Functions／hwyuan-demo-flow（呼叫同一個 Lambda）` |
| CloudFormation | AWS（示範 API 框；stack 名 `hwyuan-demo`） | `CloudFormation／建立資料表與流程` |
| IAM · STS | AWS | `IAM · STS／LabRole／暫時憑證` |
| Secrets Manager | AWS | `Secrets Manager／資料庫密碼、token` |
| CloudTrail | AWS | `CloudTrail／hwyuan-trail → S3` |
| SNS | AWS（僅在 GuardDuty 副標文字提及，無圖示、無框） | `威脅偵測，告警走 SNS` |
| GuardDuty | AWS | `GuardDuty／威脅偵測，告警走 SNS` |
| Budgets | AWS | `Budgets／hwyuan-monthly 預算` |
| Cost Explorer | AWS | `Cost Explorer／用腳本查詢費用` |
| Pricing API | AWS（僅在註記提及，標示被拒） | `Pricing API 被 Lab 拒絕，改用文件估算` |

**對外端點／命名資源（圖上出現的字串）**
- 網域：`hwyuan.uk`（Route 53 副標）；WAF 名稱 `hwyuan-console-waf`；Trail 名稱 `hwyuan-trail`；預算名稱 `hwyuan-monthly`；CloudFormation stack `hwyuan-demo`；API：`REST｜GET、POST /items`；Lambda／DynamoDB 名稱 `hwyuan-demo-items`；Step Functions 名稱 `hwyuan-demo-flow`；Cognito 兩個池 `租戶池｜營運者池`。
- 區域：`us-west-2`；環境：`AWS Academy Learner Lab，全部以 LabRole 運作`。
- 圖上**沒有**出現任何具體主機名稱（例如 console.hwyuan.uk、cloud.apps.hwyuan.uk、lab-api.hwyuan.uk）或 account ID。

### 1.8 請求流程（完全照圖，含只有座標能看出的細節）

**主平台（入口與驗證 → VPC）**
1. **編號 1**：使用者（瀏覽器、docker）→ Route 53（hwyuan.uk 網域）。
2. **編號 2**：Route 53 → ALB（console 入口）。
3. （無編號）ALB → WAF（hwyuan-console-waf）。
4. **編號 3**：WAF → Cognito（租戶池｜營運者池）。
5. **編號 4**：自 ALB 下方（y=206）垂直向下、左轉至 x=320、再向下進入 **RKE2 叢集（EC2）**；箭頭終點 (320,330) 在 VPC 框內、RKE2 圖示上方。圖上此箭頭起點在 ALB，不是從 Cognito 圖示出發；Cognito 圖示本身沒有任何往 RKE2 的箭頭。
6. **編號 5**：RKE2 叢集 → RDS PostgreSQL（Multi-AZ｜portal 資料庫）。
7. （無編號）ECR → RKE2 叢集（路徑由 ECR 左側出發、繞至 x=236 再向上右轉指向 RKE2）。ECR 與 RKE2 都在「VPC · 私有子網路」框內；ECR 旁註記 `Argo CD 以 GitOps 同步 30 多個平台元件`。
8. **編號 6（虛線）**：GitHub Actions → ECR（路徑沿 y=606 橫向、再上折、再左折，箭頭指入 ECR 右側）。此為圖上唯一被編號的虛線箭頭；其與圖例「虛線＝Learner Lab 拒絕」的關係圖上未明說。

**示範 API（獨立框，CloudFormation stack `hwyuan-demo`）**
9. **編號 7**：營運者 → API Gateway（路徑自營運者出發、沿畫布頂部 y=50 橫跨到 x=918、再下折 y=128、右折入 API Gateway 左側；也就是營運者的箭頭接的是示範 API 的 API Gateway，不是主平台的 ALB）。
10. **編號 8**：API Gateway → Lambda（hwyuan-demo-items）。
11. **編號 9**：Lambda → DynamoDB（hwyuan-demo-items）。
12. （無編號，虛線）Step Functions（hwyuan-demo-flow，標註「呼叫同一個 Lambda」）→ Lambda（箭頭由下往上）。
13. （無編號，虛線）CloudFormation → Step Functions（箭頭由右往左）。

其餘僅以文字／位置表示、**沒有連線**的關係：
- S3：`etcd 快照、artifacts`、`日誌（全部封鎖公開）`；CloudTrail 副標寫 `hwyuan-trail → S3`（圖上無 CloudTrail→S3 箭頭）。
- AWS Backup：`RDS／EBS 備份、跨區還原`、`另有 Velero`（圖上無箭頭）。
- 安全與營運區 6 個圖示全部沒有箭頭連線。
- GuardDuty 副標 `威脅偵測，告警走 SNS`（SNS 無圖示）。
- `Pricing API 被 Lab 拒絕，改用文件估算`（右側自由文字）。
- CloudFront：置於「入口與驗證」框最右，但**沒有**任何箭頭進出，且標「Lab 拒絕／改用 Cloudflare」。

### 1.9 是否區分「主平台」與「示範 API（CloudFormation 建立）」兩套系統？

**有區分【圖上主張】。** 依據：
- 圖上有一個獨立框，標題就是 `示範 API · CloudFormation stack「hwyuan-demo」`（橘色框線 #C7511F，x=932–1472、y=62–352），內含 API Gateway、Lambda、DynamoDB、Step Functions、CloudFormation 五個圖示。
- `<desc>` 明寫「**另有一組**由 CloudFormation 建立的 API Gateway、Lambda、DynamoDB、Step Functions 示範 API」。
- 主平台的三個框（入口與驗證、VPC · 私有子網路、儲存與備份）互相以座標區隔；不過圖上**沒有**任何名為「主平台」的框標題或文字標籤，這是本報告依分區結構所作的歸類，並非圖上原文。
- 兩套系統之間，圖上唯一的交會是：營運者同時有箭頭通向主平台（編號 1–6 路徑的使用者端）與示範 API（編號 7 路徑）；以及 Step Functions 副標「呼叫同一個 Lambda」（指示範 API 框內同一個 `hwyuan-demo-items` Lambda）。圖上沒有任何把示範 API 接到 Route 53／ALB／Cognito／RKE2 的線。

### 1.10 圖上未說明／不明確之處（不推測）

- 虛線箭頭（GitHub Actions→ECR、Step Functions→Lambda、CloudFormation→Step Functions）與圖例「虛線＝Learner Lab 拒絕」的對應關係：圖上未說明。
- `Cloudflare` 只有 CloudFront 副標的「改用 Cloudflare」文字，圖上未畫其位置、與 Route 53/ALB 的關係。
- `portal` 只在 `<desc>` 與 ALB 副標「console 入口」出現，圖上沒有 portal 圖示；portal 與 RKE2 的就緒關係、Ingress 細節未畫。
- Cognito 到 RKE2 / portal 之間沒有箭頭；編號 4 的箭頭起點在 ALB。
- S3 的寫入者（誰把 etcd 快照、artifacts、日誌放進 S3）、AWS Backup 的備份來源、安全與營運區各服務的作用對象都沒有箭頭，只有文字副標。
- SNS、Velero、Argo CD、Pricing API 沒有圖示或連線，只有文字。
- ECR 被畫在「VPC · 私有子網路（節點沒有公開 IP）」框內，圖上未進一步說明其實作方式。
- 圖上未寫部署地域之外的帳號／環境細節（僅寫 us-west-2 與 Learner Lab／LabRole）。
- GitHub Actions「CI/CD、GitOps」的實際作用對象：圖上只有一條箭頭指向 ECR（編號 6，虛線）。

---

## 任務二：平台主控台公開面觀察【觀察】

### 2.1 抓取事實

| URL | 時間（UTC） | HTTP | 大小 | 備註 |
|---|---|---|---|---|
| `https://console.hwyuan.uk/` | 2026-12-20T09:48:15Z | 200 | 9,020 bytes（HTML） | `content-type: text/html; charset=utf-8`；`cache-control: private, no-cache, no-store...`；`server: reverse-proxy`；`x-frame-options: DENY`；CSP 見下 |
| `https://console.hwyuan.uk/login` | 2026-12-20T09:50:26Z | 200 | 7,196 bytes（HTML） | 同一組安全標頭；`server: reverse-proxy` |
| 首頁引用之 8 個 JS chunk（見 2.4）＋CSS 1 個 | 約 09:50Z | 全部 200 | 見 2.4 | 皆為同源 `/_next/static/...` |
| `/login` 引用之 `app/login/page-0911568aabb1b979.js` | 約 09:50Z | 200 | 4,452 bytes | 同上 |

**首頁與 `/login` 回應標頭中的 CSP（逐字）**：
```
default-src 'self'; script-src 'self' 'nonce-…'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://hwyuan-tenants.auth.us-west-2.amazoncognito.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'
```
（nonce 每次回應不同，此處略去。）

### 2.2 首頁 HTML（SSR）可見內容

- `<html lang="zh-Hant">`；`<title>hwyuan 容器租借平台</title>`；`<meta name="description" content="商店、部署精靈、我的應用、帳單與用量">`。
- 跳至主要內容連結：`跳到主要內容`。
- **頁首**：品牌 `hwyuan console`（連結 `/`）；主選單 `aria-label="主選單"`：
  - `商店`（`/`，aria-current=page）、`我的應用`（`/apps`）、`部署`（`/deploy`）、`Compose`（`/compose`）、`映像建置`（`/builds`）；「更多」下拉：`自訂網域`（`/domains`）、`私有 Registry`（`/registries`）、`用量儀表板`（`/usage`）、`帳單`（`/billing`）、`帳號與資料`（`/account`）、`檢舉濫用`（`/report`）。
  - 右上動作：`登入`（`/login`）。
- **主內容（商店頁）**：
  - H1：`商店`；導言：`從精選範本開始，或貼上任何映像位址直接部署。每個應用都會拿到自己的 https 網址。`
  - 面板「從映像開始」：分頁 `貼上映像位址`（預設選中）、`搜尋 Docker Hub`；欄位 `映像位址`（placeholder：`ollama/ollama:latest、ghcr.io/owner/app:tag 或 Docker Hub 網址`）；下拉 `私有 Registry 憑證`，目前唯一選項 `不需要（公開映像）`。
  - 區塊 `精選範本`：提示 `已設定好連接埠、環境變數與儲存空間，選了就能部署。`；篩選框 `篩選範本名稱`；分類 chips：`全部`（選中）、`網站`、`資料庫`、`快取與佇列`、`CI/CD`、`工具`；狀態列 `載入範本中…`（SSR 當下尚無範本卡片；由前端 JS 載入）。
- **頁尾**：`hwyuan 容器租借平台`；連結 `介紹網站`（`https://cloud.hwyuan.uk`，新視窗）、`檢舉濫用`（`/report`）。

### 2.3 `/login` 頁面 HTML（SSR）可見內容

- 版面為兩欄：左側介紹、右側表單。
- 左側：品牌 `hwyuan console`；標語 `部署任何 Docker 映像，`＋`拿到自己的網址。`；示範網址元件 `https://` `blog`（標籤：應用）`-wai`（標籤：帳號）`.apps.hwyuan.uk`（標籤：平台網域）；說明 `從商店選範本、貼上映像，或上傳 docker-compose.yml。`＋連結 `了解平台`（https://cloud.hwyuan.uk）。
- 右側：`<h2>登入</h2>`，下方 `先逛逛商店`（連到 `/`）。
- **重要**：SSR HTML 的登入區塊內**沒有**表單欄位或按鈕；表單由 `/login` 前端 chunk 在瀏覽器端渲染（見 2.5）。本報告未用瀏覽器執行 JS，故「實際畫面顯示哪一種登入方式」屬前端邏輯推論，非直接目視。

### 2.4 首頁引用的公開 JS／CSS 資源（全部 HTTP 200）

| 檔案（`/_next/static/` 下） | 大小 | 內容角色（觀察到的字串） |
|---|---|---|
| `chunks/webpack-74c939c87fa0092a.js` | 3,404 B | runtime |
| `chunks/4bd1b696-c023c6e3521b1417.js` | 173,019 B | React 等框架 |
| `chunks/255-7494a9ede854e6b1.js` | 174,133 B | 框架（含 3 個 `fetch(`，關鍵字掃描未見 hwyuan/cognito） |
| `chunks/main-app-2ecc3bf42ae2d122.js` | 557 B | app runtime |
| `chunks/176-b1374ab33d855c73.js` | 8,869 B | 共用元件 |
| `chunks/690-6c681379f397b745.js` | 8,288 B | **Cognito 設定與 OAuth2 PKCE 流程** |
| `chunks/621-23efd58851c3a19d.js` | 18,424 B | **API client（NEXT_PUBLIC_API_BASE、`/v1/...` 路徑）** |
| `chunks/app/page-546878a680974048.js` | 14,752 B | 商店頁元件 |
| `chunks/polyfills-42372ed130431b0a.js` | 112,594 B | polyfills |
| `css/4527161f22ed7914.css` | 29,008 B | 樣式 |
| `chunks/app/login/page-0911568aabb1b979.js`（由 `/login` 引用） | 4,452 B | 登入頁元件 |

### 2.5 公開 JS 可見的頁面路由

| 路由 | 可見名稱 | 證據來源 | 未登入是否能驗證存在 |
|---|---|---|---|
| `/` | 商店 | 首頁 SSR nav＋title meta | 是（HTTP 200） |
| `/apps` | 我的應用 | 首頁 SSR nav | 否（未請求） |
| `/deploy` | 部署 | 首頁 SSR nav；page.js 有 `/deploy?image=…&registry=…` | 否（未請求） |
| `/compose` | Compose | 首頁 SSR nav | 否（未請求） |
| `/builds` | 映像建置 | 首頁 SSR nav | 否（未請求） |
| `/domains` | 自訂網域 | 首頁 SSR「更多」選單 | 否（未請求） |
| `/registries` | 私有 Registry | 首頁 SSR「更多」選單 | 否（未請求） |
| `/usage` | 用量儀表板 | 首頁 SSR「更多」選單 | 否（未請求） |
| `/billing` | 帳單 | 首頁 SSR「更多」選單；page.js 導覽列 `title: 帳單與儲值狀態`、「餘額」 | 否（未請求） |
| `/account` | 帳號與資料 | 首頁 SSR「更多」選單 | 否（未請求） |
| `/report` | 檢舉濫用 | 首頁 SSR「更多」選單與頁尾 | 否（未請求） |
| `/login` | 登入 | 首頁 SSR 右上按鈕；page.js 未登入時顯示「登入」；login chunk 的 `redirect_uri` 為 `origin + "/login"` | 是（HTTP 200） |
| `/admin` | 營運後台 | page.js／login chunk：只有在 JWT 的 `cognito:groups` 含 `operators` 或 `operator` 時才顯示「營運後台」按鈕；SSR 首頁未出現此連結（因未登入） | 否（未請求；未登入時首頁無此連結） |

其他字串（page.js）： `登入後才能看到精選範本。搜尋 Docker Hub 和解析映像位址不需要登入。`、`部署時會用 digest 鎖定版本，之後映像更新不會影響已部署的應用。`、`找不到這個映像。`、`無法讀取映像的連接埠設定，顯示的是範本建議值。` 等。

### 2.6 是否看到登入／註冊／Cognito 設定

**有看到【觀察】**（全部位於公開靜態 JS；無任何密鑰）：

1. **HTTP 回應標頭**：首頁與 `/login` 的 CSP `connect-src` 明列 `https://hwyuan-tenants.auth.us-west-2.amazoncognito.com`。
2. **`chunks/690-6c681379f397b745.js`（module 8209）** 內嵌設定：
   - `const e="https://hwyuan-tenants.auth.us-west-2.amazoncognito.com", t="596aiv2nrrfe43ejb5qdvsakeh"` → 函式回傳 `{domain, clientId, scopes:"openid email profile"}`。
   - `clientId` 是 OAuth2 公開 app client 識別碼（非密鑰）；本檔不記錄任何其他憑證，JS 中也未見 client secret。
   - OAuth2 流程：`/oauth2/authorize`，參數 `response_type=code`、`client_id`、`redirect_uri=window.location.origin+"/login"`、`scope=openid email profile`、`code_challenge`、`code_challenge_method=S256`、`state`（PKCE＋state）；換 token 端點為 `https://{domain}/oauth2/token`（`grant_type=authorization_code`、`code_verifier`、`redirect_uri`）。
   - 前端儲存：`hwyuan_id_token`，另有兩個在 bundle 內即被截短顯示的鍵名（`"hwyu...er"`、`"hwyu...e"`）。
   - JWT 解析：讀取 `cognito:username`、`email`、`sub`、`cognito:groups`；`cognito:groups` 含 `operators` 或 `operator` 視為營運者。
   - 錯誤字串：「Cognito 尚未設定（NEXT_PUBLIC_COGNITO_DOMAIN／NEXT_PUBLIC_COGNITO_CLIENT_ID）」、「缺少 PKCE code_verifier（登入工作階段失效，請重新登入）」、「state 核對失敗（可能為 CSRF 或工作階段失效），請重新登入」、「無法連接 Cognito token 端點：…」。
3. **`app/login/page-0911568aabb1b979.js`（登入頁元件）** 的文案分支：
   - 已設定 Cognito（`g` 為真）時顯示：`使用 @asia.edu.tw 或 @live.asia.edu.tw 信箱登入；還沒有帳號的話，可以在下一頁註冊。`、按鈕 `用學校信箱登入`、說明 `營運人員登入時需要多重驗證。`；`code`/`state` 回呼處理字串「登入中…」「登入成功，正在前往商店…」。
   - 未設定時（fallback）顯示：`這個環境還沒設定登入服務，只能用下方的開發模式。`、`開發模式：貼上 JWT`、`token 只存在這個分頁，關閉分頁就會清除。`（forms 內有 textarea `dev-token`）。
   - 判斷依據：`g=(0,o.eM)()`，而 `eM` 即「Cognito 設定是否存在（domain 且 clientId 非空）」。因 bundle 內嵌之 domain 與 clientId 皆為非空字面值，**依程式邏輯推論**部署版會走「用學校信箱登入」分支；但這是【推論】，未以瀏覽器執行 JS 目視確認。
4. **註冊頁**：沒有看到獨立的 `/signup`、`/register` 路由；只有上述「還沒有帳號的話，可以在下一頁註冊」文案，指向 Cognito Hosted UI（「下一頁」）。Cognito Hosted UI 本身是否啟用註冊、是否限制 @asia.edu.tw 網域，屬後端設定，公開面看不出。
5. **API base URL**：`chunks/621-23efd58851c3a19d.js` 有 `let a = e(5704).env.NEXT_PUBLIC_API_BASE ?? ""`，後續 `fetch("".concat(a).concat(path))`。在此 bundle 中未見非空字面值 → **推論**此建置之 API base 為空字串，即同源相對路徑（也就是 API 由 `https://console.hwyuan.uk` 自己服務，或由反向代理導向；實際導向目標無法從公開面確認）。沒有看到其他 API host 字串（例如 lab-api）出現在 console 的 JS 中。
6. **JS 中出現的 client 端 API 路徑（僅字串觀察；本次未呼叫、未驗證是否存在）**：
   - 租戶／前台類：`/v1/tenants`、`/v1/tenants/me`、`/v1/tenants/me/audit-logs?limit=`、`/v1/apps`、`/v1/apps/`、`/v1/builds`、`/v1/builds/`、`/v1/stacks`、`/v1/stacks/`、`/v1/stacks:validate`、`/v1/stacks:convert-advanced`、`/v1/registries`、`/v1/registries/`、`/v1/dns/zones`、`/v1/dns/records`、`/v1/subdomains/check/`、`/v1/catalog/search?`、`/v1/plans`、`/v1/images/inspect`、`/v1/export`、`/v1/billing/balance`（由 JS 上下文觀察到）、`/api/image-resolve?`、`/resume`、`/credentials`、`/ports`、`/domains`、`/metrics?days=`（後六者為片段字串，完整組成方式未逐一追查）。
   - 濫用／帳號驗證類：`/v1/abuse/reports`、`/v1/abuse/check-image`、`/v1/abuse/alerts/check`、`/v1/abuse/high-risk-images`、`/v1/account/verification/phone/start`、`/v1/account/verification/phone/verify`。
   - 營運後台類（同樣只是前端 bundle 內字串）：`/v1/admin/nodes`、`:cordon`、`:uncordon`、`:drain`、`/pods`、`:sync`、`/v1/admin/control-plane`、`/v1/admin/tenants`、`/v1/admin/invites`、`/v1/admin/autoscaling/groups`、`/v1/admin/rebalance`、`/v1/admin/cleanup`、`/v1/admin/audit-logs?limit=`、`/v1/admin/audit-logs/export?`、`/v1/admin/abuse-reports?`、`:resolve`、`/v1/admin/legal-holds`、`/v1/admin/retention`、`/retention/policies`、`/v1/admin/retention/purge`、`/v1/admin/cost-guard`、`/check`、`/check-from-usage`、`/resume`。

### 2.7 未登入狀態下無法驗證的事項

- 無法驗證任何登入後頁面（`/apps`、`/deploy`、`/compose`、`/builds`、`/domains`、`/registries`、`/usage`、`/billing`、`/account`、`/admin`）的實際內容、是否 200、是否被前端或後端擋下。
- 無法驗證 Cognito Hosted UI 實際畫面、是否可自助註冊、是否真的只允許 `@asia.edu.tw`／`@live.asia.edu.tw`、營運者是否強制 MFA（「營運人員登入時需要多重驗證」只是前端文案）、`operators` 群組的實際成員與權限。
- 無法驗證登入後是否真的看得到「精選範本」清單（首頁 SSR 只到 `載入範本中…`），也無法驗證未登入時搜尋 Docker Hub／解析映像位址是否可用（需呼叫 API）。
- 無法驗證任何 `/v1/...` API 的實際存在、回應、認證與授權（本次一個 API 都沒呼叫）。
- 無法驗證前端 bundle 推論的「用學校信箱登入」按鈕在瀏覽器實際渲染的結果（未執行 JS）。
- 無法驗證 `NEXT_PUBLIC_API_BASE` 為空時，`/v1/...` 實際由哪個後端服務（反向代理後面是什麼）處理。
- 無法驗證部署流程是否真的操作 RKE2／Kata／ECR／Route 53 等（需要登入與實際部署）。
- 無法驗證登入流程是否真的導向 `hwyuan-tenants.auth.us-west-2.amazoncognito.com` 且成功回來（需點擊按鈕走外部登入）。

---

## 需要與 GitHub repo（Terraform／k8s 設定）交叉核對的點

給 agent A／整合者：

1. **對外端點**：圖上只寫 `hwyuan.uk`、ALB「console 入口」；實際觀察到 `console.hwyuan.uk`（console，Next.js，server: reverse-proxy）與 `cloud.apps.hwyuan.uk`（SVG 主機，nginx/1.27.5）。repo 是否有 Route 53 record／Cloudflare 設定對應這兩個（及 `*.apps.hwyuan.uk`）名稱？圖上沒有 `*.apps.hwyuan.uk` 字樣（console 的 `/login` 頁有 `blog-wai.apps.hwyuan.uk` 範例網址）。
2. **Cloudflare vs CloudFront**：圖上標 CloudFront「Lab 拒絕／改用 Cloudflare」；請核對 repo 是否完全沒有 CloudFront 資源、DNS 是否託管 Cloudflare（或 Route 53 指向 Cloudflare）。另外 `console.hwyuan.uk` 的 server 標頭是 `reverse-proxy`（非 nginx/1.27.5），請核對是否經 Cloudflare 或另一層 proxy。
3. **WAF**：圖上 `hwyuan-console-waf` 掛在 ALB 之後（箭頭 ALB→WAF→Cognito）；repo 是否有對應的 WAFv2 WebACL 名稱與 association（ALB？CloudFront 已不可用時 WAF 掛在哪）。
4. **Cognito**：圖上「租戶池｜營運者池」兩個 pool；公開 JS 只看到 **一個** app client（domain `hwyuan-tenants.auth.us-west-2.amazoncognito.com`、client id `596aiv2nrrfe43ejb5qdvsakeh`、scopes openid email profile、授權碼+PKCE、redirect `/login`），以及前端以 `cognito:groups` 含 `operators`/`operator` 判別營運者。請核對 repo 的兩個 user pool／identity provider（學校信箱網域限制）、app client、是否啟用 self sign-up、MFA 設定。
5. **示範 API（hwyuan-demo）**：圖上 CloudFormation stack `hwyuan-demo`，內含 API Gateway REST（GET、POST /items）、Lambda `hwyuan-demo-items`、DynamoDB `hwyuan-demo-items`、Step Functions `hwyuan-demo-flow`；且圖上 Step Functions→Lambda、CloudFormation→Step Functions 兩條線是**虛線**，GitHub Actions→ECR（編號 6）也是**虛線**。請核對：stack 是否真的部署成功？Step Functions 狀態機是否存在／是否真能呼叫 Lambda（若虛線意為「Lab 拒絕」，是否代表這兩個關係未成立）？GitHub Actions 推 ECR 是否真的走通（OIDC／密鑰方式）？另確認 `lab-api.hwyuan.uk`（來自 cloud.apps 主機 CSP）是否為此示範 API 或另一 API 的實際入口——圖上完全沒提到它。
6. **主平台入口與流程**：圖上編號 4 是「ALB→RKE2」，Cognito 後沒有箭頭；`<desc>` 說「Cognito 登入後進入 RKE2 叢集上的 portal」。請核對 Ingress/IngressRoute：是否 ALB → RKE2 ingress（可能 host `console.hwyuan.uk`）、portal／API 是否分 path 或分 service、Cognito 驗證在哪一層（ALB listener rule？ingress auth？前端 JS？公開 JS 顯示登入是前端發起 OAuth2 PKCE 並帶 token 呼叫 API，這與圖上「ALB→WAF→Cognito→RKE2」的畫法是否一致要對照）。
7. **RKE2 節點規模與型態**：圖上「1 控制＋5 工作節點」EC2、無公開 IP、私有子網路、租戶應用在 Kata microVM；請核對 Terraform 的 EC2 數量、subnet 設計、是否真的沒有 public IP（以及 ALB 如何連私有子網路節點）、Kata runtime 是否為叢集預設。
8. **RDS**：圖上「RDS PostgreSQL、Multi-AZ、portal 資料庫」；請核對 Terraform instance class、Multi-AZ 設定、DB name。
9. **ECR**：圖上 ECR 在 VPC 私有子網路框內，副標「平台與租戶映像」；請核對 repo 是否 ECR 有 VPC endpoint／是否只是區域服務放在 VPC 框內。另有「Argo CD 以 GitOps 同步 30 多個平台元件」——請核對 Argo CD 實際管理的 Application 數量與來源 repo。
10. **S3／備份**：圖上 S3（etcd 快照、artifacts、日誌，全部封鎖公開）、AWS Backup（RDS／EBS 備份、跨區還原）、另有 Velero、CloudTrail `hwyuan-trail → S3`；請核對 bucket 政策（Block Public Access）、備份計畫、Velero 是否真的安裝、CloudTrail trail 名稱與目的地。
11. **安全與營運**：IAM·STS（「全部以 LabRole 運作」）、Secrets Manager（資料庫密碼、token）、GuardDuty（告警走 SNS）、Budgets `hwyuan-monthly`、Cost Explorer、Pricing API 被拒改用文件估算；請核對 repo 是否真的建立／引用這些（在 Learner Lab 下部分服務可能只是文件描述而非 IaC 建立）。
12. **圖與部署一致性風險**：圖上 ALB「console 入口」與實際 `console.hwyuan.uk` 為 Next.js（回應標頭 server: reverse-proxy、CSP 為 Next.js 風格），是否由 RKE2 上的 portal 提供或另有 hosting；靜態 SVG 由 `cloud.apps.hwyuan.uk`（nginx/1.27.5，CSP connect-src 指向 `lab-api.hwyuan.uk`）提供，這是「介紹網站/靜態站」還是某個 app，需對照 repo 的部署清單。

---

## 事實與主張的界線（總表）

**本次觀察到的事實（可直接引用）**
- SVG URL 可公開取得（HTTP 200，79,709 bytes，last-modified 2026-12-20 08:47:52 GMT）；內容如 1.2–1.7 逐字與逐座標所列。
- 圖上明確把「示範 API · CloudFormation stack「hwyuan-demo」」畫成獨立框，與主平台分區分開（1.9）。
- `console.hwyuan.uk` 首頁與 `/login` 皆 HTTP 200；頁面 title「hwyuan 容器租借平台」；SSR 可見內容如 2.2–2.3。
- 首頁與 `/login` 回應標頭的 CSP 含有 `https://hwyuan-tenants.auth.us-west-2.amazoncognito.com`；公開 JS 內有同一 domain、OAuth2 PKCE 端點、公開 app client id、以及學校信箱登入／註冊文案、開發模式 fallback 字串（2.6）。
- 公開 JS 列出 13 個頁面路由（含 `/admin` 僅營運者顯示）與一組 `/v1/...` client 端 API 路徑字串（2.5–2.6）。

**圖自己的主張（未經本次獨立驗證，不等於已部署）**
- AWS 服務清單、數量、名稱（`hwyuan-console-waf`、`hwyuan-trail`、`hwyuan-monthly`、`hwyuan-demo` 等）、「1 控制＋5 工作節點」、「Multi-AZ」、「30 多個平台元件」、「全部封鎖公開」、「全部以 LabRole 運作」。
- 請求流程（1.8）與「實線＝已部署」的宣稱。
- 「Lab 拒絕／改用 Cloudflare」、「Lab 拒絕（CloudFront）」、「Pricing API 被 Lab 拒絕，改用文件估算」。
- `<desc>` 中「進入 RKE2 叢集上的 portal」等敘述。

**推論（非直接目視）**
- 部署版 `/login` 在瀏覽器會顯示「用學校信箱登入」而非開發模式（依 JS 邏輯與內嵌非空 domain/clientId 推論）。
- `NEXT_PUBLIC_API_BASE` 為空字串 → API 呼叫走同源相對路徑。
- 三條深色虛線箭頭的語意（圖上未說明；不採信任何特定解讀）。
