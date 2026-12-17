# 工作包總規劃（WORK-PACKAGE-PLAN）

> 版本：2026-12-16（A–AJ 派工中後更新）
> 依據：`STATUS-MATRIX.md` 第五版（166 項：完成 5／部分 123／未開始 35／本機無法 3）
> 規則：每個工作包一個可獨立驗收的產出、≥20 次模型呼叫、檔案範圍互不重疊；同時最多 20 個。

## 一、現況

| 狀態 | 數量 |
|---|---|
| 完成 | 5 |
| 部分 | 123 |
| 未開始 | 35 |
| 本機無法（Learner Lab IAM 限制） | 3 |

**進行中（11 個）**：Y、Z、AB、AC、AD、AE、AF、AG、AH、AI、AJ

**已完成（27 個）**：A–X、AA（部分工作包於本輪完成，詳見 docs/WORKPKG-*.md）

---

## 二、工作包總表

### Wave 1 — 進行中（11 個）· 已完成後不重派

| 包 | 內容 | 覆蓋任務 | 狀態 |
|---|---|---|---|
| Y | Velero／SUC manifests 落地 | 2.1、2.1a、2.1b、2.2 | 進行中 |
| Z | 濫用防護進階／大小上限／金流 skeleton | 2.3、1.11a、1.47 | 進行中 |
| AB | 啟動 4 台 EC2、修復叢集 | 0.23 前置、1.55 前置 | 進行中 |
| AC | system:nodes VAP＋Kyverno 測試 | 1.17a | 進行中 |
| AD | tenant chart tier／Windows toleration | 1.19、2.19 | 進行中 |
| AE | node-broker／attestor AWS client | 1.26–1.28、0.28 | 進行中 |
| AF | frontend 剩餘占位功能 | 1.43、1.43c、1.37a | 進行中 |
| AG | 8 份 runbook 補完 | 3.11 | 進行中 |
| AH | phase3 文件、cost-model、checklist | 3.5–3.12 文件 | 進行中 |
| AI | ECR pull-through／S3／SG-NACL | 0.15、0.16、0.13 | 進行中 |
| AJ | docs/ops＋legal 整理、待確認決策表 | 2.22–2.26 | 進行中 |

### Wave 2 — repo 層可立即做（10 個，AK–AT）

| 包 | 名稱 | 覆蓋任務 | 依賴 | 檔案範圍 | 〜呼叫數 |
|---|---|---|---|---|---|
| AK | 後端補漏 A：catalog PG 快取、日誌/終端/attach API、app-reconciler 接線 | 1.34、1.40、1.38 | 等 Z 完成（同後端） | hwyuan-portal/backend | 25 |
| AL | 後端補漏 B：Cognito 全面接線、子網域 Route53 寫入介面、rebalance 語義測試 | 1.33、1.39、1.53、1.54、1.62 | 等 Z 完成 | hwyuan-portal/backend | 25 |
| AM | generic-app chart 剩餘 unittest 與檢核清單 | 1.24、1.52、1.23 | 無 | hwyuan-charts/charts/generic-app | 20 |
| AN | stack chart 剩餘：具名卷共用、單檔 ConfigMap、network_mode service、配額 | 1.59、1.60、1.61 | 無 | hwyuan-charts/charts/stack | 20 |
| AO | hwyuan-site 收尾＋截圖清單＋1.67 部署流程演練（不 push） | 1.66、1.67、1.68 | 無 | hwyuan-site、docs | 20 |
| AP | infra 收尾 B：Cloudflare/ACM 模組說明、Google 聯登設計、RDS Multi-AZ、SNS 訂閱設計 | 0.14、0.14a、0.18、0.17、0.19a | 無 | hwyuan-infra/terraform | 20 |
| AQ | operators 收尾：tcp-gateway 真 NLB client、image-inspector Kata Job 設計、派送矩陣 | 1.30、1.36、1.37 | 無（避開 node-*/billing 檔） | hwyuan-operators（tcp-gateway、image-inspector、dispatch-engine） | 25 |
| AR | docs 總整理：LINK-CHECK、INDEX、phase2-coverage、矛盾清理 | 文件層 | 無 | docs/（非 WORKPKG-* 檔） | 20 |
| AS | STATUS-MATRIX v6：回收 Y/Z/AA/AC–AT 結果 | 整合 | 等 Wave 2 完成 | STATUS-MATRIX.md、結案報告、INDEX | 20 |
| AT | 後端測試與安全：限流、audit log、Cognito 測試覆蓋補強 | 1.31、1.49、1.44 | 等 Z 完成 | hwyuan-portal/backend | 20 |

### Wave 3 — 需叢集／AWS（7 個，AU–BA）· 待 AB 回報叢集健康後啟動

| 包 | 名稱 | 覆蓋任務 | 前置 |
|---|---|---|---|
| AU | 平台安裝批次 1：EBS CSI → metrics-server → Kyverno → Argo CD | 1.1、1.2、1.3、1.16、1.50 | 叢集 Ready、磁碟已清 |
| AV | Kata Containers 實測（1.12–1.15） | 1.12、1.13、1.13a–d、1.14、1.15 | AU（Kata CRD/controller） |
| AW | 堆疊與租戶 chart 叢集驗收（GNP、stack chart、compat） | 1.19a、1.58–1.61、1.64 | 叢集 Ready、Calico 決策 |
| AX | Phase 3 測試：隔離、暴露掃描、映像相容 | 3.1、3.1a、3.3、3.4 | 叢集 Ready |
| AY | 混沌／壓測／DR 演練（3.5–3.9） | 3.5、3.6、3.7、3.8、3.9 | AX 通過 |
| AZ | 平台安裝批次 2：OpenCost、dind、HPA 驗證、descheduler | 1.44、1.23、1.50、1.51 | AU |
| BA | 控制節點復原驗證、etcd 快照上 S3、1.55 端到端重跑 | 0.23、0.24、1.55 | 叢集 Ready、0.24 腳本就緒 |

### Wave 4 — 需使用者決策／對外動作（不派子代理，列給 WAI）

| 項目 | 待決事項 |
|---|---|
| 0.5 | Docker 訂閱／上游帳號與 PAT |
| 0.6a | Public Suffix List 送件（對外） |
| 0.7 | 建 6 個 GitHub repo＋push（對外） |
| 0.14 | Cloudflare API token |
| 0.18 | Google OAuth client |
| 1.47 | 金流服務商選定 |
| 3.2 | 外部滲透測試是否委外 |
| 3.10 | 定價決策 |
| 3.12 | 公開上線 |

---

## 三、執行規則

1. **不重疊**：同一檔案任何時刻只由 1 個子代理動；後端類（AK、AL、AT）等 Z 完成才派。
2. **依序回收**：Wave 2 全部回報後，派 AS 做 STATUS-MATRIX v6 整合。
3. **叢集類**：AB 回報叢集 Ready 前不派 Wave 3；派出時全部只讀叢集＋apply repo 內已驗證的 manifests。
4. **失敗即停**：任何子代理 status 非 completed、缺三段回報、無證據 → 停止補位，回報 WAI。
5. **每個子代理 brief 必附**：使用者限制原文、範圍（唯讀／可寫路徑）、驗收標準、工作量上限、繁體中文臺灣用字、不寫金鑰、回報三段格式。
6. **AWS 憑證**：Learner Lab 每 3 小時 refresh，新憑證在 `~/.aws/credentials [academy]` 與 ~/.local/state/awsacademy/creds.json（機器本地路徑、非 repo 檔）；執行 `~/.local/bin/awslab-sync` 後用 `AWS_PROFILE=hwyuan`。

---

## 四、覆蓋檢查

- 待辦 = 未開始 35 ＋ 部分 123 = **158 項**（另 5 完成、3 本機無法不在規劃內）。
- 已用程式逐 id 比對：**158/158 都對應到某個工作包**（0 遺漏、0 多餘）。
- 完整對照表：`docs/WORK-PACKAGE-PLAN-APPENDIX.md`（158 列：任務｜名稱｜現況｜下一個工作包）。
- 注意：Wave 1 的 11 個包中，**Z、AD、AE、AF、AG、AH、AJ 已結束（待回報）**，目前實際仍在跑的是 Y、AB、AC、AI（以 `delegate_task list` 為準）。
- 交叉覆蓋：部分 id 同時屬「Wave 1 已交付、Wave 3 驗收」（如 1.6–1.6b → AU、2.4–2.7 → AW、1.25／1.7 → BA），以附錄的「下一個工作包」為準。

## 五、派工紀錄與判定（2026-12-16）

- **AD、AE、AF、AG、AH、AJ、Z 已交付**：`docs/WORKPKG-{AD,AE,AF,AG,AH,AJ,Z}.md` 皆存在（5–11 KB）。**標題措辭差異**：AE 用「交付內容／測試證據／未解決事項」、AJ 用「做了什麼／差距與後續／驗收自檢」、Z 用「一、任務…／四、測試匯總／五、未解決事項」——內容等價，判定為**格式差異非缺段**，不重派。
- **Z 已落地**（`WORKPKG-Z.md` 記測試 240→267 passed）→ 後端檔已釋出，AK 於 12:58 派出（同後端第 1 順位）。
- **AP 歸屬**：與 AI 同屬 `hwyuan-infra/terraform`；AI 尚在執行中，**AP 在 AI 回報後立即派出**（不併入其他包），為 Wave 2 最後一包。
- **AL、AT** 等 AK 回報後再派（同為 backend）；**AS** 待 Wave 2 全數回報後做矩陣 v6。
