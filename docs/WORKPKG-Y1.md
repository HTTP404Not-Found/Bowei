# WORKPKG-Y1 — STATUS-MATRIX 第十三版整合（併入 04:07 後 UA／V／W／X 各批升等證據）

- 日期：2026-12-17
- 範圍：只改 `STATUS-MATRIX.md`（第十二版→第十三版）＋新增本檔；不改其他檔；不寫入任何金鑰／憑證。
- 證據來源：docs/ 內實際存在且產出晚於第十二版（04:07）之 WORKPKG——UA1、UA2、UA3、UA4a、UA4b、UA5、UA6、UA7、UA9、UA10、UA11、UA12、UA13、UA14、V1b、V2、V5、W1、W2、W3、W5、W6、X2。
- 未併入（檔案不存在）：UA8、V3、V4、W4b、W7、W7b、X1、X3（X1／X3 可能仍在跑，寫到後下輪併入）。
- 方法：逐列比對各包「升等建議／完成判定」× plan／docs／tasks.md DoD 原文 × 矩陣現況列。仅在有明確完成判定或 DoD 達成證據時升等；工作包明示「維持部分」或殘留未測項者只加註記。每列註記加【WORKPKG-Y1 第十三版】。

## 一、升等（21 列）

### 1.1 部分→完成（17 列）
| id | 證據包 | 關鍵證據 |
|---|---|---|
| 0.14 | UA1 | Cloudflare 14/14 筆記錄收編入 Terraform state；plan 收斂 2 add／20 change（純元數據）／0 destroy |
| 0.14a | UA1 | 2 張 ISSUED 憑證＋3 個 hosted zone＋apps 驗證 CNAME 收編入 state |
| 0.21 | UA2 | NLB listeners 9345／6443 已套用；私有 DNS nslookup→172.31.5.177；E2E 6443→401 JSON、9345→CA PEM；兩組 TG healthy |
| 1.1 | UA4a | root／appset Synced／Healthy，30 apps 展開 |
| 1.9 | UA4a | Alertmanager→SNS→SQS 端到端實測送達（真告警）；CloudWatch alarm 維度正確 |
| 1.11a | UA3 | LimitRange 套用；writeburst 600Mi→Evicted；DiskPressure=False |
| 1.12 | UA3 | kata-deploy DS 4/4；Kata Pod Running；qemu accel=kvm 實測 |
| 0.28 | W2 | node-attestor static pod 真實部署；SQS 實收＋真實 SNS 告警實收 |
| 1.27 | UA6 | token.py 兩處真缺陷修正＋E2E 全通（撤銷前實測） |
| 1.27a | W2 | 登錄表 S3 持久化；bucket＋E2E PASS＋82 tests＋0.28 執行期真實讀取 |
| 1.36b | UA7 | put_secret→upsert 真缺陷修正＋live test 通過 |
| 1.37 | UA6 | quota_bridge.py＋13 新測試，73 passed（程式層完成） |
| 1.40 | UA7 | 後端達成（升等证据四列之一） |
| 1.57 | UA6 | 1.57↔1.36 聯動實測（真 digest＋真 pull 248MB）；v12 缺口已補 |
| 1.62 | UA7 | convert／diff／update／匯出／刪除＋audit_logs 後端達成；chart 端 PVC Keep 列殘留 |
| 2.1a | UA6 | 備份下載 E2E RESULT：PASS＋RBAC 已 apply |
| 2.4 | UA7 | 端到端 live 通過→其實已 active（Route53 TXT＋CNAME→ACM DomainStatus.ACTIVE） |

### 1.2 部分→完成（Lab 降級／替代）（4 列）
| id | 證據包 | 降級原因 |
|---|---|---|
| 0.25 | UA2 | canal 範圍驗證通過（path-MTU DF 1422B 3/3）；純 Calico／WireGuard 未實作 |
| 1.25 | UA3 | 3 個 Linux LT 已套用（x86／arm64／GPU）；偏差：無私有子網（§7） |
| 1.55 | UA3 | 關鍵成功指標達成（HPA 24%→121%、PVC survive 重啟、NodePort 15/15）；殘留截圖存檔＋控制節點停止演練（PD-8） |
| 1.58 | UA9＋X2 | wave／headless／initContainer ✅；Argo 端到端 wave 門控受 k8s 1.37 Job 計數 bug 阻擋，X2 以 initContainer workaround（ua9-wave Synced／Healthy rev 4deb55d；chart 未改） |

## 二、只加註記、狀態不變（46 列）
- UA13 文件收尾（6）：0.1、0.2、0.4、0.5、0.7、0.10。
- UA1 plan-only／待處理（7）：0.11、0.12、0.13、0.15、0.16（SCP 硬阻擋）、0.18、0.20a；0.12 費用估算已完成（≈$295.65／月）。
- UA2／UA3（2）：0.20（userdata 驗證完成、lab-cluster 未 apply）、0.27（plan 驗證、apply 待處理）。
- UA4a／UA4b（6）：1.2、1.8（ESO build 限制＋替代路徑 Argo 讀 ECR OCI chart ✅）、1.10、1.51、2.2、1.13c（前綴複核＋執行層消費實證；白名單裁剪＝產品決策）。
- UA6／W2（2）：1.26（IAM 建角 implicitDeny）、1.36a（公開 4/4 PASS、私有兩個待處理）。
- UA7（4）：1.31、1.38、1.49、2.3（離集群 live 通過；集群內 RBAC＋env 缺失）。
- UA9／UA10／UA11（4）：1.53（UA9 移交 portal-api 租戶總量檢查至此列）、1.61（3 項 ✅、portal-api 檢查 ❌ 移交 1.53）、1.43c（UA10 明示維持部分）、1.67（UA11 明示維持部分）。
- W1（3）：1.6、1.6a、1.6b（ALB 邊緣＋登入 E2E 完成；WAF SQLi 遭 Lab WAFv2 拒絕→待處理）。
- UA14／W6（4）：2.8（兩全方案實測；Kyverno／上游維護未測）、2.9、2.10、2.11。
- UA2（1）：2.12（plan＋state 隔離驗證；apply／計費 tags 待處理）。
- UA12／W5（7）：3.1（W5 探針 10/10；CI 每日排程未建）、3.1a、3.2、3.3、3.4、3.7（W5 HPA 判準 PASS 實錘；CA 判準無法測）、3.12。

## 三、統計對照
| 狀態 | 第十二版 | 第十三版 |
|---|---|---|
| 完成 | 66 | 83 |
| 完成（Lab 降級／替代） | 10 | 14 |
| 部分 | 77 | 56 |
| 未開始 | 2 | 2 |
| 本機無法 | 0 | 0 |
| 依決策不做／延後 | 11 | 11 |
| 合計 | 166 | 166 |

未完成口徑：部分＋未開始＝58（第十二版為 79）。「依決策結案」欄不變（24 列）。

## 四、無對應矩陣列之包（僅記錄於本檔）
- V2：EBS CSI 資料面全數恢復驗證——platform-ebs-csi Synced＋Healthy rev 0be8b48b；PVC backend-data Bound gp3（vol-0a1330c133daf81eb）；VolumeAttachment 实测；租戶 GNP 未倒退；providerID 非阻塞項。
- V5：POST /v1/admin/invites 真 Cognito boto3 live（201、backend=boto3；PreSignUp 白名單對 admin_create_user 同样生效）；tests/test_workpkg_v5.py 9 測試、全量 704 passed；gitops 537b4d7。
- W3：alembic 單一 head b7d2e9f4a1c6；768 passed；live smoke 全綠；未部署。
- UA5：traefik-admin hostNetwork 8443 manifest＋trustedIPs 172.31.0.0/16（commit 911b229）——其矩陣列（1.6／1.6a／1.6b）由 W1 註記涵蓋。

## 五、使用者點名但本輪無升等依據之列
- 1.14、1.16：第十二版已結案（PD-3／PD-1），本輪無新證據，未改。
- 2.5、2.7：本輪 WORKPKG 未見升等判定，未改。
- 1.61：UA9 三項 chart 端 ✅，但 DoD「portal-api 檢查租戶總量」❌ 未實作（移交 1.53 範圍）→維持部分。
- 1.13c：UA4b 前綴複核＋執行層消費 ✅，但 DoD「enable_annotations 只留必要項目」之白名單裁剪屬產品決策未做→維持部分。
- 1.43c：UA10 明示維持部分（殘餘全屬後端 B1～B5）。
- 1.36a：UA6 公開 4/4 PASS、私有兩個待處理→維持部分。
- 1.38：UA7 集群內 RBAC＋env 缺失；V1b E2E 通過但 3 檔修正待重建映像→維持部分。
- 1.53：已為完成；UA9 移交之 portal-api 租戶總量檢查殘留記錄於該列註記。
- 1.55、1.25、1.58、0.25：升「完成（Lab 降級／替代）」而非纯完成，原因如 §1.2。

## 六、驗證
- 統計表六欄同步：完成 83／Lab 降級 14／部分 56／未開始 2／本機無法 0／依決策不做 11＝166。
- 全表狀態重數（腳本）與統計表一致，總列數 166。
- 檔首第十三版註記＋檔尾「第十三輪彙整」已加；67 個被改列之註記均含【WORKPKG-Y1 第十三版】。
- 無金鑰／憑證寫入；繁體中文台灣用字。

## 七、殘留事項
- X1／X3（及 UA8／V3／V4／W4b／W7／W7b）若後續產出，下輪併入。
- 1.61 portal-api 租戶總量檢查殘留移交 1.53 追蹤。
- 1.58 chart 未改；k8s 1.37 Job 計數 bug（kubernetes/kubernetes#109164）待上游修復；3 個 seeder pod 卡 Terminating 待清理。
- 3.7 CA 擴節點判準待 Lab RunInstances 政策解鎖。
- V1b 3 檔修正（direct_deploy.py delete() rc 檢查等）待下次映像重建。
- 1.6／1.6a WAF KnownBadInputs（SQLi）rule group 待 Lab WAFv2 限制解除。
