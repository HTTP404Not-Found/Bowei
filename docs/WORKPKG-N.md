# 工作包 N：hwyuan-site 介紹網站收尾

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16｜範圍：`/home/ubuntu/hwyuan/hwyuan-site/`＋本檔｜依據：`WORK-BREAKDOWN-REMAIN.md` §N（4 項、10h）

## 一、工作包範圍與完成度

| 項目 | 內容 | 狀態 |
|---|---|---|
| ① 盤點現況 | 1.65／1.66／1.67／1.68 逐項 DoD 狀態 | ✅ 完成，見 `hwyuan-site/STATUS.md`（原有）＋§三收尾輪補記 |
| ② 小修 | index 加 status 頁連結、html-validate 重跑、SVG 檢查 | ✅ 完成，見 §四 |
| ③ 部署事實入 STATUS | `lab/SITE-STATE.md` 的 RKE2 部署事實摘入 `hwyuan-site/STATUS.md` 新增「部署事實」節 | ✅ 完成 |
| ④ 工作包紀錄 | 本檔 `docs/WORKPKG-N.md` | ✅ 完成 |

- 僅寫入 `hwyuan-site/`（`site/index.html`、`STATUS.md`）與 `docs/WORKPKG-N.md`；未動 `lab/`、未執行對外動作（apply、push、DNS）。
- 未寫入任何金鑰、密碼、權杖。

## 二、四項任務現況盤點（1.65–1.68）

細項 DoD 拆解見 `hwyuan-site/STATUS.md`，此處只列結論：

| 任務 | 狀態 | 關鍵事實 |
|---|---|---|
| 1.65 S3＋CloudFront＋ACM（3h，部分） | ⚠️ 部分完成 | Terraform 代碼全就緒（私有 bucket＋OAC＋distribution＋us-east-1 ACM，`fmt`／`validate` 通過）；**未 apply**（範圍禁止，且 Lab 的 CloudFront 整個服務 AccessDenied）。Cloudflare DNS CNAME 未做（需對外存取權）。替代路徑：RKE2 `site-demo` 部署已上线並外部驗證（見 §五） |
| 1.66 網頁內容（3h，部分） | ⚠️ 部分完成 | 檔案就緒、無 JS 無外部資源、按鈕全連 `console.hwyuan.uk`、html-validate 通過；未部署到正式環境、無手機／桌面截圖、「明亮簡潔」未目視確認、價格數字未逐字比對 |
| 1.67 自動部署（2h，未開始） | ❌ 未做 | `.github/workflows/deploy.yml` 檔已就緒（sync --delete＋invalidation＋check job）；未 push、OIDC 角色未建（AWS 對外動作）、Actions 紀錄無 |
| 1.68 架構圖頁（2h，部分） | ⚠️ 部分完成 | `/architecture.html`＋15 張 SVG 就緒、SVG 無 `<style>`／`foreignObject`、首頁導覽與頁尾有連結；未部署到正式環境、mmd↔規劃文件未逐圖比對、手機左右捲動未實測、正式 CSP 未實測 |

## 三、收尾輪盤點補記（2026-12-16）

- `site/status.html`（靜態示範服務狀態頁，`robots noindex`，全部標【靜態示範】）已存在於 `site/`，本輪前未有任何頁面連到它 → 本輪補連結（§四）。
- 部署面已由 RKE2 替代方案補上一塊拼圖（`lab/SITE-STATE.md`，2026-12-16 06:05）：`site-demo` namespace、NodePort 30082、4 節點外部 curl 全 200；replicas 因 DiskPressure 降為 1。已摘入 `hwyuan-site/STATUS.md`「部署事實」節。
- 阻塞不變：CloudFront 部署面在 Lab 不可（正式 1.65 仍待正式環境 apply）；1.67 的 OIDC 角色與 push 仍不可做。

## 四、本輪小修（②）明細

| 修改 | 內容 | 驗證 |
|---|---|---|
| index 加 status 連結 | `site/index.html` 頁首導覽與頁尾各加一條 `<a href="/status.html">服務狀態</a>` | html-validate 通過；連結為站內相對路徑，符合「無外部資源」原則 |
| html-validate 重跑 | `npx html-validate@11 site/404.html site/architecture.html site/index.html site/status.html` | **exit 0**，4 檔全過 |
| SVG 檢查 | ① 15 張 SVG 與 `diagrams/*.mmd` 15 檔一一對應；② `grep '<style'`、`grep ' style='`、`grep foreignObject` 均零命中；③ 掃到 `font-style="normal"` 為 SVG 呈現屬性（非 `style` 屬性、非 `<style>` 元素），不受 CSP `style-src 'self'` 限制，判定通過 | 指令輸出見本節；結果記入 STATUS.md 總結 |

## 五、部署事實（③，來源 `lab/SITE-STATE.md`）

已列入 `hwyuan-site/STATUS.md`「部署事實（RKE2 替代部署）」節，重點：

- RKE2 叢集 `site-demo`：ConfigMap `hwyuan-site`（25 檔，含 2 個 woff2 binaryData）、nginx:1.27-alpine、Service NodePort **30082**；因 ConfigMap ~758KB 超過 last-applied annotation 上限，全部 `kubectl apply --server-side`。
- 外部驗證：4 節點 public IP 的 `/`、`/architecture.html`、`/assets/...`、`/robots.txt` 全 200；不存在路徑 404。
- ⚠️ replicas=1（原 plan 2）：4 節點 DiskPressure 抖動曾連續 evict；AWS SG `sg-0a0ded879f15b2787` 已放行 tcp/30082（`sgr-0060604d81963d1b5`）。
- 定位：Lab 替代部署，**不等同** 1.65 正式 CloudFront＋S3 上線。

## 六、遗留事項（本範圍外，給後續工作包）

1. **部署快照落後**：RKE2 上跑的 ConfigMap 是舊版——實測 `http://44.247.27.229:30082/status.html` 回 **404**、部署版 index.html 無 status 連結（本輪只改了 `hwyuan-site/` 原始碼，`lab/` 不在本工作包範圍）。需重建 ConfigMap（含 `status.html` 與新 `index.html`）後 `--server-side` 套用。
2. 正式部署面：Terraform apply（CloudFront 部分需正式環境，Lab 被拒）、Cloudflare DNS CNAME。
3. 1.67：GitHub push＋OIDC 角色＋Actions 首跑（需對外動作與權限）。
4. 驗收補做：手機／桌面截圖、手機左右捲動實測、mmd↔`docs/architecture.md` 逐圖比對、價格數字逐字確認。
5. DiskPressure 穩定後 `site-demo` 副本改回 2（同步改 `lab/site/deployment.yaml`）。