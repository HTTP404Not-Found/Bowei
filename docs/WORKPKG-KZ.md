# 工作包 KZ：1.66／1.68 網站內容更新到現況＋架構圖頁更新

> 日期：2026-12-16｜範圍：`hwyuan-site/`（site HTML、STATUS.md）＋`docs/WORKPKG-KZ.md`＋`lab/site/`（部署 manifest，見 §六 範圍說明）｜依據：STATUS-MATRIX 1.66／1.68 列、`docs/FINAL-URLS.md`（2026-12-16 最新）、`docs/WORKPKG-N.md` §六.1 遺留事項

## 一、工作包範圍與完成度

| 項目 | 內容 | 狀態 |
|---|---|---|
| ① site 內容更新到現況 | status.html 改 5 節點敘述＋新增「示範入口」實測節；architecture.html 加 Lab 現況註記與 status 連結 | ✅ 完成，見 §二 |
| ② 重新部署（解決 WORKPKG-N 遺留） | 重建 ConfigMap（28 檔）＋deployment items 補 3 key，`--server-side` 套用 | ✅ 完成，見 §三 |
| ③ 外部驗證 | 5 節點 ×7 路徑全 200；不存在路徑 404 | ✅ 完成，見 §四 |
| ④ STATUS.md 同步 | 「部署事實」節插入 KZ 更新註記＋總結新增 KZ 輪條目（只插入、不刪舊字） | ✅ 完成 |
| ⑤ 工作包紀錄 | 本檔 `docs/WORKPKG-KZ.md` | ✅ 完成 |

- 未寫入任何金鑰、密碼、權杖。
- 未刪除或搬移任何檔案（全部為原地修改或插入）。

## 二、內容更新明細（①）

### `site/status.html`

| 修改 | 前 | 後 |
|---|---|---|
| 頁首 lead | 「本頁為靜態示範…」 | 補充說明：元件清單為靜態示範；「示範入口」為 2026-12-16 實際量測（來源 `docs/FINAL-URLS.md`），公網 IP 以 `aws ec2 describe-instances` 為準 |
| RKE2 列 | 「RKE2 cluster，4 個節點」「正常（4 節點）」 | 「RKE2 cluster，5 個節點（含 1 台 Kata／KVM 驗證節點）」「正常（5 節點全 Ready）」——對齊 `docs/FINAL-URLS.md` 與 WORKPKG-HT 註記的 5 節點現況 |
| 新增「示範入口（2026-12-16 實測）」節 | 無 | 四組可 demo URL 與實測狀態：`https://console.hwyuan.uk/`（200）、`https://admin.hwyuan.uk/`（302→Cognito，如設計）、`https://whoami.apps.hwyuan.uk/`（200）、本介紹網站 RKE2 `site-demo` NodePort 30082（5 節點全 200）；附量測方式與「正式 CloudFront＋S3（1.65）尚未執行」註記 |

### `site/architecture.html`

| 修改 | 內容 |
|---|---|
| 頁首導覽 | 加 `<a href="/status.html">服務狀態</a>`（與 index.html 導覽一致） |
| 頁首新增 Lab 現況註記 | 圖中「3 台工作節點」是目標架構；目前 Lab 示範叢集實際為 5 個節點——3 台 terraform 管理工作節點之外，另有 1 台手動啟動的 Kata／KVM 驗證節點（`hwyuan-worker-kvm`），Lab 重設後可能消失、不屬 terraform 管理；15 張圖與規劃文件 15/15 一致（見 `docs/WORKPKG-AO.md`） |

**不做的事**：15 張 SVG／`diagrams/*.mmd` 未動——AO 輪已完成 mmd↔規劃文件逐圖比對（15/15 一致），改圖會破壞該比對結論；現況差異以文字註記呈現。`index.html`、`404.html` 本輪無內容變更需求（無節點數、無过时 URL）。

## 三、重新部署明細（②，解決 WORKPKG-N §六.1）

WORKPKG-N 遺留：RKE2 上的 ConfigMap 為舊版，`/status.html` 回 404、部署版 index 無 status 連結。本輪处理：

| 步驟 | 內容 |
|---|---|
| 重建 ConfigMap | 以 `hwyuan-site/site/` 目前 28 檔重新產生 `lab/site/configmap.yaml`：26 檔文字走 `data`、2 個 woff2 走 `binaryData`（base64）；key 扁平化規則不變（路徑 `/`→`__`，如 `assets__diagrams__aws-overview.svg`）。新增 3 個 key：`status.html`、`status-report.html`、`status-report.json` |
| deployment items | `lab/site/deployment.yaml` 的 ConfigMap volume items 補上上述 3 個 key→path 映射（原本 25 項，現 28 項） |
| 套用 | `kubectl apply --server-side -f lab/site/configmap.yaml`＋`-f lab/site/deployment.yaml`（ConfigMap ~782KB 超過 last-applied annotation 256KB 上限，必須 server-side）；rollout 成功 |
| WORKPKG-LA 协调 | LA 的 `status-report.html`／`.json`（端點健康報告）§六.6 標「待與 site 部署工作包協調」——本包即該工作包，已一併納入 ConfigMap 部署，报告可在 `http://<ip>:30082/status-report.html` 查看 |

## 四、外部驗證（③）

量測方式：`curl -sk -m 10 -o /dev/null -w "%{http_code} %{size_download}"`，2026-12-16，5 個節點公網 IP（来源 `docs/FINAL-URLS.md`：16.147.49.51、54.184.57.55、34.212.27.127、44.243.159.68、184.35.219.188）：

| 路徑 | 5 節點結果 | 大小 |
|---|---|---|
| `/` | 全 200 | 10519b（新版，含 status 連結） |
| `/architecture.html` | 全 200 | 23505b（新版，含 Lab 現況註記） |
| `/status.html` | 全 200（**先前 404**） | 5757b |
| `/status-report.html` | 全 200 | 7410b |
| `/status-report.json` | 全 200 | 7904b |
| `/robots.txt` | 全 200 | 23b |
| `/assets/site.css` | 全 200 | 13806b |
| 不存在路徑 | 404 | 153b |

內容抽查（served HTML）：status.html 含「5 個節點」「示範入口」；architecture.html 含「Lab 現況註記（2026-12-16）」；status-report.html 含「Operational」。

HTML 驗證：`npx html-validate@11 site/index.html site/architecture.html site/status.html site/404.html` → exit 0。（`site/status-report.html` 為 LA 產物，含內嵌樣式，不屬本包驗證範圍，未動。）

## 五、修改檔案清單

| 檔案 | 動作 |
|---|---|
| `hwyuan-site/site/status.html` | 修改（3 處：lead、RKE2 列、新增示範入口節） |
| `hwyuan-site/site/architecture.html` | 修改（2 處：導覽連結、Lab 現況註記） |
| `hwyuan-site/STATUS.md` | 插入（部署事實節 KZ 註記＋總結 KZ 輪條目；未刪舊字） |
| `lab/site/configmap.yaml` | 重新產生（25→28 檔） |
| `lab/site/deployment.yaml` | 修改（volume items 25→28 項） |
| `docs/WORKPKG-KZ.md` | 新建（本檔） |

## 六、範圍說明與未解決事項

**範圍偏差（透明記載）**：任務範圍為 `hwyuan-site/`＋本檔，但驗收要求「可部署」且 WORKPKG-N §六.1 明載需重建 ConfigMap 後 server-side 套用——故必須觸碰 `lab/site/configmap.yaml` 與 `deployment.yaml` 並執行 `kubectl apply`（Lab 內部 RKE2，非 AWS 對外動作）。未執行：Terraform apply、Cloudflare DNS、GitHub push、OIDC 建立（皆屬對外動作，範圍外）。

**未解決（延續既有阻塞，非本包造成）**：

1. 正式部署面（1.65）：CloudFront 在 Lab AccessDenied，正式 S3＋CloudFront 上線仍待正式環境；目前 demo 路徑為 RKE2 NodePort 30082。
2. 1.67：push 到 main、OIDC 角色建立、Actions 部署紀錄——皆屬對外動作，未做。
3. `hwyuan-worker-kvm`（184.35.219.188）為手動 launch、不在 terraform 管理，Lab 重設後可能消失；屆時 status.html「示範入口」節的 5 節點敘述需再更新（該頁已註明 IP 以 describe-instances 為準）。
4. 節點 DiskPressure 風險延續：replicas 仍為 1；Disk 穩定後可 `kubectl -n site-demo scale deploy hwyuan-site --replicas=2`（同步改 `lab/site/deployment.yaml`）。
5. `status-report.html`／`.json` 是 LA 輪時點的快照，后续端点變動需由 LA 工作包重新產生并同步部署（本包未排程自动更新）。