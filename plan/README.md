# hwyuan.uk 容器租借平台：規劃文件與介紹網站

版本：規劃文件 v0.11、介面規劃 v0.7（2026-12-16）

## 內容

| 路徑 | 說明 |
|---|---|
| `docs/project-brief.md` | 專案目標、範圍、成功指標、風險（R1–R25），以及〈開工前需要你決定的參數〉 |
| `docs/architecture.md` | 系統架構：12 張架構圖、資料流 A–L、介面定義 1–19、設計決策 ADR 1–44、查證來源 |
| `docs/tasks.md` | 166 個開發任務，每個不超過 4 小時並附完成標準（DoD） |
| `docs/ui-plan.md` | 入口網站介面規劃：11 張線框圖、2 張流程圖、介紹網站與架構圖頁 |
| `hwyuan-site/` | 介紹網站 `cloud.hwyuan.uk` 的完整檔案（首頁、架構圖頁、404、部署流程），說明見裡面的 README |

## 快速預覽網站

```bash
cd hwyuan-site
python3 -m http.server 8000 --directory site
# 開啟 http://localhost:8000/ 與 http://localhost:8000/architecture.html
```

## 開工前

先看 `docs/project-brief.md` 的〈開工前需要你決定的參數〉。標記的意思：

- `[待確認]`：需要你決定，或目前沒有可靠依據
- `[待實測]`：有文件依據，但要在實際環境驗證
