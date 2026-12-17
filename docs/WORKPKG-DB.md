# WORKPKG-DB — STATUS-MATRIX 第七版整合＋結案報告 v5 補記（2026-12-16）

> 工作包【WORKPKG-DB】產出。範圍：只寫 `STATUS-MATRIX.md`、`docs/結案報告-v5-2026-12-16.md`（補記）、本檔。
> 規則：繁體中文臺灣用字；不寫金鑰；不確定記【不確定】；未刪除或搬移任何檔案；同一步驟失敗 3 次即停手。

## 一、任務映射

- 回收第六版（14:26 寫入）之後產出之全部 WORKPKG（實際扫描 mtime>14:26，共 45 份，比任務口述「14:55–15:03」更寬），併入 `STATUS-MATRIX.md` 第七版。
- 逐列更新狀態＋加【WORKPKG-X】註記 → 重算統計 → 驗證 166 列 → 補記結案報告 v5 → 本檔。
- 任務清單提及但查無檔案者：CP、CX、CD（`docs/` 不存在）；CO 無新檔。BC 檔仍不存在（沿第六版裁決，1.17a 無新證據）。

## 二、回收清單（45 份）

| 包 | 任務 | 包 | 任務 | 包 | 任務 |
|---|---|---|---|---|---|
| AP | 0.11/0.12/0.14/0.14a/0.17/0.18/0.19a/0.20a 代碼層 | AY | 3.5/3.6/3.7 混沌實測 | BG | repo 對齊（kyverno/descheduler/opencost） |
| BH | 1.6/1.6a/1.6b console ALB | BI | 1.41/1.43a/1.43b/1.43d/1.63 frontend | BJ | 1.45/1.46/1.48/1.49 operators |
| BK | 1.21a/1.22a/1.24/1.52/1.58 chart 實測 | BL | 1.9/1.10 監控堆疊（gitops/docs） | BM | 1.1/1.8/1.20 ESO＋Argo |
| BN | 1.5/1.7 NLB＋DNS | BO | 2.13–2.16/2.20/2.21 Windows 設計 | BP | 3.2 內部滲透自查 |
| BQ | 3.8/3.9 DR 演練 | BR | 3.1/3.1a 排程化 | BS | 2.1 Velero 實測 |
| BT | platform/ 24 目錄 kustomize QA（gitops/docs） | BU | 3.3 映像第二輪 | BV | 0.18 Cognito 營運者池 |
| BW | 1.29 NVIDIA＋1.19a GNP apiVersion | BX | 0.25 Calico/GNP 驗證 | BY | 1.6a/1.6b middleware＋ALB preflight |
| BZ | 1.19a GNP enforcement 實測 | CA | 1.6a 收尾 traefik-admin＋ALB admin TG | CB | 2.10 EFS E2E |
| CC | 修正 BQ 文件 4 處不一致 | CE | 2.29 三控制節點 Terraform 骨架 | CF | 0.26 kubelet reserved 實套 |
| CG | 2.4–2.7 後端煙霧 | CH | 1.44 成本比對表 | CI | 0.19a SNS 訂閱驗證 |
| CJ | 2.22 plan-controller | CK | 2.12 staging 環境 | CL | 3.12 checklist 重盤 |
| CM | 文件索引更新 | CN | 後端映像重建＋部署＋煙霧 | CQ | 1.45/1.48 billing |
| CT | 文件 QA＋link-check | CU | 1.20/1.2 ApplicationSet 驗證 | CV | 3.10 定價推算 |
| CW | 0.18 Google 聯合登入設計 | CY | 2.1a 租戶自助備份骨架 | CZ | 全 repo 金鑰掃描 |
| DA | 1.55 副本分散 | DG | 0.8 tfstate（失敗停手） | DI | API 文件最終化 |

## 三、步驟與結果

1. **扫描與盤點**：python 扫 `docs/`＋`hwyuan-gitops/docs/` 之 WORKPKG mtime>14:26 → 45 份；逐檔取標題、任務映射、結論段。
2. **矩陣掃描**：第六版 166 列（完成 8／部分 143／未開始 12／本機無法 3），與任務背景一致。
3. **逐列更新**：62 列加【WORKPKG-X】註記；17 列狀態變更（未開始→部分 4：0.20a、1.6、1.6a、1.6b；部分→完成 13：0.26、1.5、1.7、1.9、1.20、1.43a、1.43b、1.43d、1.44、1.45、1.63、2.1、2.10）。
4. **重算驗證**：第七版 完成 21／部分 134／未開始 8／本機無法 3，合計 166、無重复 ID；全文無明文金鑰形态（AKIA／PRIVATE KEY 扫描為 0）。
5. **結案報告 v5**：`docs/結案報告-v5-2026-12-16.md` 已由平行包【WORKPKG-DF】於 15:19 產出（本包不得刪除或重寫）→ 以補記章節方式併入第七版統計與狀態變更明細（見該檔「WORKPKG-DB 補記」段）。

## 四、結論

- `STATUS-MATRIX.md` 已為第七版：166 列、統計 21／134／8／3（合計 166，驗證通過）、62 列含本轮【WORKPKG-X】註記、文末新增「第七輪彙整」段。
- 結案報告 v5 存在且含本包補記；本檔即 WORKPKG-DB.md。
- 重要裁決：BX／BZ 推翻 AW「canal 不實作 GNP」；AY 判定 SSM 重啟法未構成真正控制面中斷（3.5 維持部分）；CA／BY／BH 使 console ALB 鏈路由「未開始」升「部分」（未經 Traefik、Cognito domain 缺失）。

## 五、證據

- `STATUS-MATRIX.md` §統計（第七版表）、§第七輪彙整；python 驗證输出：rows=166 unique=166 sum=166。
- 45 份 WORKPKG 檔本身（一手證據：集群／AWS 實測記錄、pytest／helm unittest 結果、kustomize／yq 渲染）。
- 各包明細見 `docs/WORKPKG-*.md`；本檔第二節為索引。

## 六、未解決事項

1. CP、CX、CD 查無檔案；CO 無新檔——若后续落地需再併入（第八版）。
2. chart 模板 GNP apiVersion（projectcalico.org/v3 vs crd.projectcalico.org/v1）待 repo 修復（1.19a 維持部分）。
3. 3.5 真正控制面中斷未驗證（需停 EC2，任務限制不得真停）；3.6 AZ 故障「不做」（同 AZ）。
4. 0.8 tfstate bucket 遭 IAM explicit deny（DG 3 次停手）；Lab S3 全面封鎖【不確定是否永久】。
5. A9 XFF 限流繞過風險取決於 ALB 是否覆寫 XFF【不確定】；BY rate-limit 参数為【推定】值。
6. repo 根與 lab/ 無 .gitignore（CZ；kubeconfig 外洩風險）；repo 未 push（BR／BK 等 cluster 端產物僅在本機）。
7. 與 DF v5 報告之 CZ 描述差異：DF 記「零 AWS 長期金鑰命中」，本包 CZ 讀取記「真命中 7 筆（3 個檔案位置）」——两者均指向無 AWS 長期金鑰，真命中為其他形态機密【不確定細節，以 docs/WORKPKG-CZ.md 原文為準】。
8. 集群 API 本機不可達（DF §五.1，session／凭證時效）——本包未重跑 kubectl／aws CLI，判定全部基於 WORKPKG 一手證據。
