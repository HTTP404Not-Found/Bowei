# WORKPKG-NV：STATUS-MATRIX 第十一版整合（2026-12-16 20:45）

## 1. 範圍與做法

- 現狀基準：STATUS-MATRIX.md 第十版（【WORKPKG-KJ】2026-12-16 18:26／18:33 寫入）——完成 37／部分 124／未開始 2／本機無法 3＝166。
- 回收對象：矩陣引用＝0 之 WORKPKG（38 份，產出 17:08–19:54，含 18:32 前未收錄者 MC 18:09、NB 18:23、LN 18:20、LP 18:01、LQ 17:59、LR 17:59、LS 17:56、LC 18:23、LE 17:49、LG 17:47、LB 17:47、LK 17:49、IW 17:08 等）。
- 方法：逐列比對 plan/docs/tasks.md DoD 原文×矩陣現況列×WORKPKG 判定；承第十版升等紀律——未 push／未 apply 之骨架不算完成、owner 待決事項不升等、集群側未復驗之 chart 升等須註記。
- 寫入：STATUS-MATRIX.md 升等 25 列、降等 2 列、註記更新 66 列（每列末【WORKPKG-NV 第十一版】簡註）、檔首第十一版更新註記、檔尾「第十一輪彙整」、統計表重算。本包未改其他任何檔案。

## 2. 升等 25 項（部分→完成）

| 任務 | 依據包 | 升等理由摘要 | 條件／偏差註記 |
|---|---|---|---|
| 0.3 | MX | SSM 實測：v1.37.3+rke2r1、etcd-s3 無金鑰＋S3 快照實寫、NodeRestriction 在 apiserver 參數、canal HelmChart values 路徑 | SA-issuer S3／system-default-registry 記錄為正式環境範疇 |
| 0.6 | MZ | docs/legal/ 四份草稿齊備，AUP 含禁止挖礦／垃圾郵件／釣魚條款（grep 驗證） | DoD 字面僅要求「草稿」；律師審閱與公開發布屬 DoD 外對外動作 |
| 0.8 | MR | JB：桶＋lock table＋use_lockfile e2e＋並發鎖實測全過；補齊 3 檔 backend 真名 | 剩「正式環境取消註解啟用」（BL-088）屬環境動作 |
| 0.24 | MR | IO 每小時 etcd-s3 上傳實測運轉（SSM 修改、18:00 量測、retention 24、首次自動快照）；MO 每日 EBS 快照 completed | 偏差：server token 跨區複寫 blocked（Lab 原則） |
| 1.3 | NE | EBS CSI 5/5、gp3 SC＋WFC、IY 全生命週期實測；NE 補缺口：storageclass-gp3.yaml＋集群 default 標註（驗證 true） | SC 命名與 DoD 不同（偏差記註） |
| 1.13b | MX | FR／HZ／LM（LM 已回填②） | systemd-as-PID1 minor 残留註記 |
| 1.15 | LL／MX | LL 判斷「可升」（②③補齊、① JU 已驗）；MX 實測補② namespaced NP 對 Kata Pod 生效（T1 200→T2 deny timeout→T3 200） | ③ IMDS 可達結論反轉、封鎖歸 1.19a |
| 1.17a | NE | 接口定義 10 之 8 組規則全實作（JP：8 VAP programmed_bad=0、18/18；Kyverno CLI 61/61）；NE 補測 kyverno-admission scale 0 副本時 VAP 仍獨立拒絕 | 矩陣「system:nodes 未實作」已過時 |
| 1.19a | NC | chart 層覆蓋（helm unittest／lint／template 全 PASS） | 集群側殘留屬後續重測 |
| 1.21a | NC | 同上 | 集群側殘留見 WORKPKG-NC |
| 1.21b | NC | 同上 | 集群側殘留見 WORKPKG-NC |
| 1.22 | NC | 同上 | 集群側殘留見 WORKPKG-NC |
| 1.22a | NC | 同上 | 集群側殘留見 WORKPKG-NC |
| 1.23 | NC | 同上 | 集群側殘留見 WORKPKG-NC |
| 1.27b | MX | WORKPKG-II 憑證盤點 11 項＋VXLAN 偽造來源 6 變體實測 | R13 回填屬矩陣整合；WireGuard Lab 不適用＝canal |
| 1.28 | ND | JD 回收／EIP 例外邏輯強化（set_sg_allowed_ports()、retire()、request_eip()）＋EIP 真實 allocate→release 實測 | 邏輯層；剩 IAM 回收（Lab deny）與 bind／unbind 屬部署層 |
| 1.30 | ND | IS 真實 NLB 唯讀呼叫、nc 連通、Route53 等效驗證；IS-1 缺陷（create_target_group 缺 VpcId）已修正（33 passed） | 剩 external-dns 部署、NodePort Service |
| 1.41 | MV | TemplateCard 增可選 onDetails prop＋page.tsx 增映像詳情 modal（「以此模板部署→」進 wizard step 2） | 比照 1.43b 先例（無後端端點、UI 如實標註後升） |
| 1.43 | MV／MJ | MV 前端側完結；MJ 後端 :restart／:run-job／metrics 端點實作（509→573 passed） | 即時曲線為週期聚合（秒級需另包） |
| 1.53 | NF §2.8 | DoD 四條全覆蓋；核 app/routers/apps.py:181-192，PATCH／POST /{app_id}:preview 存在 | — |
| 1.54 | NF §2.9 | DoD 四條（SM 寫入、API 不回傳明文、刪除後無法再匯入、稽核記錄）均實作＋測試覆蓋 | 有條件：真 AWS SM live 寫入驗證未做、production backend 切換屬部署層；若堅持真測標準則維持「部分」 |
| 1.66 | MW | 修復 status-report.html CSP 違規、截圖以 KZ 後現況重拍、5 檔 html-validate 全過 | — |
| 1.68 | MW | terraform 同 CSP＋security headers 本機實測 5 頁×2 視口、0 違規、0 失敗請求、16/16 圖載入 | — |
| 2.19 | NC | chart 層覆蓋（全 PASS） | 集群無 Windows 節點、排程未測——環境因素 |
| 3.11 | MY | JJ（17:55）10 份 runbook 全部對 2026-12-16 Lab 現況逐份驗證＋修正 26 處＋升版；MH（18:14）再回填 | 有條件：etcd-restore 1 處【presumed】待實測確認；條件詳 WORKPKG-MY §3.11 |

## 3. 降等 2 項（完成→部分，WORKPKG-MC 抽檢矛盾）

| 任務 | 降等理由 |
|---|---|
| 1.9 | 監控棧部署與 33/33 targets up 屬實；但 DoD「Alertmanager 經 SNS 通知」live 實為 receivers=null、「CloudWatch→SNS 控制節點停機告警」live alarms=0，兩子項未實作（MC #3） |
| 2.10 | CB 跨 AZ E2E 屬實；但 DoD 核心「Kata 內可用性與效能」未實測，且 docs/evaluations/efs.md §7 自述「維持未完成狀態」，與「完成」直接矛盾（MC #8） |

MC 總評：矛盾項均非證據造假，而是「完成」門檻採納過寬。

## 4. 註記更新 66 列（狀態不變）

- MC 抽檢列：0.26（有條件維持，建議補偏差註）、1.5、1.24、1.43a、1.46、1.56。
- NB：1.6（流量仍 NodePort 30090 直連、/admin* 未拒）、1.6a（302 成立、端對端未測）、1.6b（middleware 在、headers 未攔截）。
- NF 判定表回填清單：1.31、1.36b、1.38、1.40、1.49、1.62、2.3、2.4、2.6、2.7。
- ND：1.37（Argo 路徑 G1 未解）、2.1a（備份下載真 E2E 待 S3／MinIO 凭据）。
- NE：1.51（descheduler 已套用、totalEvicted=0 屬預期）。
- MW：1.65（CloudFront AccessDenied）、1.67（push／OIDC／Actions 屬對外動作）。
- MY：3.2–3.12 各列（未達 DoD 項與 Lab 硬限制指向 WORKPKG-MY 各節）。
- MZ：2.23、2.24、2.25、2.26（維持部分，證據回填見 WORKPKG-MZ）。
- NA：2.13（再確認，第十版已升）、2.16、2.17（欄內舊註記已過時，指向 WORKPKG-NA 證據）。
- LC：2.1b（Lab session 已恢復；「部分」內涵更新為單帳號 vault＋plan＋selection＋跨 Region 複製與還原演練已實測）。
- IQ：1.59、1.60、1.61（chart 側全實作、unittest 全過；矩陣「未做」已過時；Pod 級集群實測部分受阻——環境因素）。
- LD：2.8（Sysbox 專屬節點實測結論；Kata＋dind 仍為 default）。
- LG：0.27（正式環境 CCM 配置落地；Lab 不啟用 CCM、維持 NodePort）。
- LK：0.1（26 項拍板需使用者確認，維持部分）、0.2（既有實測結論複測成立，decisions.md 缺口已消除）。
- LN／LS：1.18（LN：共享池 mutate 冪等性缺陷——toleration 重複、無害但建議修；LS：mutation 腳本判定表復測）。
- LP／LR：1.14（定價推算已交付、拍板待 owner）、3.10（pricing.md 升版 v2、六方案建議價【推定、未拍板】）。
- LQ：3.9（還原腳本 8 處差異待修——原 4 項＋新增 #5–#8；演練前必須先修，NO-GO）。
- MR：0.17（再確認，第十版已升）、0.21（維持部分、與 WORKPKG-LJ 矛盾：LIVE 無 hwyuan-rke2-reg 內部 NLB）、0.23（blocked on 0.22 apply＋0.21 NLB）。
- MX：0.20、1.11、1.11a、1.14、1.25、1.55（維持部分，殘餘缺口屬 hwyuan-infra／gitops／owner 裁決）；1.13、1.13a、1.13d（再確認，第十版已升；1.13a 之 Memory emptyDir sizeLimit 缺陷於此標記）。
- MN：2.23（purge scheduler CronJob 落地、映像暫用 :latest）。
- MV：1.42（矩陣已「完成」；補 DoD 文字缺口＋修一個真缺陷）。
- LL：1.15（已升等，見 §2）。

## 5. 去重（第十版已升等者，本輪僅再確認）

MR 0.17、NA 2.13、MZ 2.27／2.28、NC 1.52；MX 對 1.13／1.13a／1.13d 之升等建議第十版已反映。

## 6. 統計（第十一版）

| 狀態 | 數量 |
|---|---|
| 完成 | 60 |
| 部分 | 101 |
| 未開始 | 2 |
| 本機無法 | 3 |
| **合計** | **166** |

驗算：37＋25（升等）−2（降等）＝60 完成；124−25＋2＝101 部分；未開始 2、本機無法 3 不變。

## 7. 未解決事項（承第十版＋本輪新增）

- email 確認待 owner（1.48）；定價係數拍板（1.14——LP 推算已交付、LR v2 建議價未拍板）。
- 並發 apply 鎖競爭（0.8）；OCI 修正版重推（1.21，voc-cancel-cred 阻擋）；多 registry／自簽 CA（1.36a）。
- 集群無 IRSA（1.3／1.8）；ArgoCD 無 repositories（1.37／1.38）。
- 2.1a 備份下載真 E2E 待 S3／MinIO 凭据；1.65 CloudFront 部署側 Lab 仍不可行。
- 1.43 即時曲線為週期聚合（秒級曲線需另包）。
- 3.9 還原腳本 8 處差異待修（NO-GO——LQ）。
- 3.12 法務 4 項❌無法簽核正式對外開放。
- etcd-restore 1 處【presumed】待實測確認（3.11）。
- 1.19a／1.21a 等 chart 層升等但集群側重測待補。
- LN mutate 冪等性缺陷（toleration 重複，無害但建議修）。

## 8. 本輪未逐列回收之包

- NG：僅 DoD 判定表與交接建議（本包不改、僅記錄），未見升等主張。
- KW、ML、MK、ME、LO、MD：取樣未見升等／降等關鍵字。
- LI、LB、LE、LK（部分）：已取結論——LB：VAP enforce 重跑 2 通過／6 失敗（測試 ns 標籤問題、非政策 defect）；LE：Lab 不可行、只能停在 validate。
- IW：檔案未尋得（hwyuan/docs 與 hwyuan-gitops/docs 均無）。
- 若上述內文另有升等建議，留待第十二版補併。

## 9. 邊界聲明

- 本包只改 STATUS-MATRIX.md 並新增本文件；未改任何其他檔案。
- 未寫入任何金鑰、token、密码或連線字串。
- 繁體中文台灣用字。
