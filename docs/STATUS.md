# STATUS：文件交付狀態

> 更新：2026-12-16（工作包 O 回填）｜範圍：`/home/ubuntu/hwyuan/docs/`
> **時點／口徑註記（WORKPKG-FJ，2026-12-16）**：本檔內容為工作包 O 回填時點之快照；其後任務狀態以 `STATUS-MATRIX.md`（最新第八版，15:52，【WORKPKG-ET】）為準。本檔與矩陣之已知差異已於相關列加註（0.4 列口徑、文件索引份數、`docs/ops/` 檔數、runbook 份數）。

| 任務 | 交付物 | 狀態 | 備註 |
|---|---|---|---|
| 0.1 確認開工參數 | `docs/decisions.md` | **草稿完成，待使用者確認** | 26 項決策逐項列表（≥18 列要求已滿足）；其中多項標「待使用者確認」或【推定】，未拍板前不算 DoD 完成；Learner Lab 限制已獨立成節。待拍板清單見 `WORKPKG-O.md` §二〔WORKPKG-UA13 註（2026-12-17）：12-17 第二輪 PD 決策（`DECISIONS-DEMO.md` v1.0：PD-1–PD-8、A14）為 Demo 階段過渡方向，不取代 owner 拍板；26 項中 12 項仍待 owner（#5/#6/#8/#10/#11/#14/#15/#18/#19/#22/#23/#26），見 `decisions.md` §七.7——狀態維持「草稿完成，待使用者確認」〕 |
| 0.2 Region 機型供應 | `docs/phase0-baseline.md` §0.2；`docs/decisions.md` §六.1 | **部分完成（已回填 decisions.md）** | DryRun 實測：large/medium、Graviton 允許；xlarge／GPU 被拒；NV 支援僅 m7i／m8i（WORKPKG-GN 更正）。【WORKPKG-LK 2026-12-16】DryRun 複測一致（t3／m6i／m7i／m8i.large ALLOWED、g4dn.xlarge DENIED、t4g.large arm64 ALLOWED），已回填 `decisions.md` §六.1 與 #1／#16／#17；剩餘缺口：Windows Server 2022 AMI 未測、逐 AZ 未測〔WORKPKG-UA13 註（2026-12-17）：兩缺口已 DryRun 閉環——Windows Server 2022 最新 AMI `ami-05f22be9d69060583`（`TPM-…-Base-2026.12.10`）× m7i.large／t3.large 均 ALLOWED；逐 AZ us-west-2a/b/c/d × m7i.large 全 ALLOWED（`decisions.md` §七.1）。剩 NV 開機實測需實際啟動執行個體，超出文件包範圍〕 |
| 0.3 RKE2 細節定案 | `docs/RKE2-FINAL-DECISION.md`；`lab/DEPLOY_STATE.md`；`docs/decisions.md` §六.2 | **部分完成（版本已定案＋本輪實測確認）** | 版本定案 **v1.37.3+rke2r1**（≥v1.37.2+rke2r1 門檻）。【WORKPKG-LK 2026-12-16】`kubectl get nodes` 複測：5 台全 Ready、全 v1.37.3+rke2r1（含新節點 hwyuan-worker-kvm）、CNI rke2-canal；DoD 其餘六小項（bootstrap token、etcd-s3、calico values、system-default-registry、NodeRestriction、service-account-issuer）仍 `[待實測]`，見 `RKE2-FINAL-DECISION.md` §3 |
| 0.4 AWS 帳號基線 | `docs/phase0-baseline.md` §0.4；`docs/decisions.md` §六.3 | **本機無法（盤點已實測並回填）** | Learner Lab 不適用 root MFA／Identity Center／CloudTrail／Budgets；帳號盤點已實測，需正式帳號執行。【WORKPKG-LK 2026-12-16】盤點複測並回填 `decisions.md` §六.3：Roles 24→30、Users=0、InstanceProfiles=2、CloudTrail 0 log groups、Service Quotas 被拒；**新實測** `describe-account-attributes` 回傳實際值（max-instances=20、EIP=5、每 ENI SG=5），更新舊「9 instances／32 vCPU【推定】」〔WORKPKG-UA13 註（2026-12-17）：盤點複核——Roles 30→31（Lab 漂移）、account attributes 複確認 max-instances=20／EIP=5／每 ENI SG=5 與 LK 一致、Secrets Manager list 可讀（5 筆既存，內容未讀）（`decisions.md` §七.2）〕〔WORKPKG-FJ 註（BL-001）：本列「本機無法」係就正式帳號 DoD 之口徑；`STATUS-MATRIX.md` 0.4 列「部分」係依 `_aws-preflight.md` 唯讀盤點已實測之口徑，兩者為時點／口徑差異，非矛盾〕 |
| 0.5 映像上游權杖 | `docs/phase0-baseline.md` §0.5 | **未開始（待處理——待 owner 拍板）** | Docker 訂閱等級待拍板；PAT 未建、Secrets Manager 存放未實測〔WORKPKG-UA13 註（2026-12-17）：標「待處理」——訂閱等級（D2/B6）待 owner，不得代拍；存放端 Secrets Manager 可讀已證（5 筆既存 secret），`ecr-pullthroughcache/docker-hub` 尚不存在；owner 指南 `owner-actions/0.5-dockerhub.md` 已備妥（`decisions.md` §七.3）〕 |
| 0.6 法遵與條款草稿 | `docs/legal/`（4 份） | **草稿完成，待律師審閱** | 服務條款、隱私權政策、AUP、濫用檢舉流程；價格／準據法／保留年限等【推定】待確認。詳見 `STATUS-PHASE2-DOCS.md` |
| 0.6a PSL 申請 | — | **未開始（對外動作→不送；待處理）** | 提交 PSL 屬對外動作，需使用者確認後執行〔WORKPKG-UA13 註（2026-12-17）：本包**不送**——僅網域擁有者可執行；前置＝網域續約 ≥2 年＋`_psl` TXT（RFC 8553），目標 `apps.hwyuan.uk`／`tcp.hwyuan.uk`；owner 指南 `owner-actions/0.6a-psl.md` 已備妥（`decisions.md` §七.4）〕 |
| 2.22–2.26 營運文件 | `docs/ops/`（5 份） | **草稿完成，數值待定案** | 方案配額、保留政策、帳號刪除、SLA／狀態頁、成本保護；詳見 `STATUS-PHASE2-DOCS.md`〔WORKPKG-FJ 註：工作包 O 時點為 5 份；現 `docs/ops/` 共 6 檔（另含 `pending-decisions.md`）〕 |
| 3.11 Runbooks | `docs/runbooks/`（8 份） | **草稿完成，待實測回填** | 8 份 ≥ 6 份要求；每份含情境、影響、處理步驟（指令）、驗證、回滾，且 ≥ 30 行；`[待實測]`／`[待確認]` 標記需在實際叢集驗證後回填 |
| 文件索引 | `docs/INDEX.md` | **已更新** | 收錄 docs/ 下全部 90 份 `.md`（工作包 O 回填，含 WORKPKG-O／WORKPKG-S）〔WORKPKG-FJ 註（BL-022）：90 份為工作包 O 時點；現 docs/ 已逾 220 份 `.md`（動態增加中），INDEX 已由 WORKPKG-FE 於 15:45 更新收錄 `DELIVERABLES.md`、`WORKPKG-EX.md`〕 |

## 0.6／2.22–2.26 明細（摘錄自 `STATUS-PHASE2-DOCS.md`）

| 任務 | 檔案 | 狀態 |
|---|---|---|
| 0.6 | `legal/terms-of-service.md` | 草稿，待律師審閱 |
| 0.6 | `legal/acceptable-use-policy.md` | 草稿，待審閱 |
| 0.6 | `legal/privacy-policy.md` | 草稿，待審閱（金流商未定案） |
| 0.6 | `legal/abuse-report-process.md` | 草稿，待確認 |
| 2.22 | `ops/plans-and-quotas.md` | 草稿 v0.2；plan-controller 已實作＋集群實測（CJ→FN→HO→KD），reconciler 自動觸發未實作〔WORKPKG-OD 註〕 |
| 2.23 | `ops/retention-policy.md` | 草稿；retention API＋purge 排程器已實作（IN＋MN，550 passed），法規年限待確認〔WORKPKG-OD 註〕 |
| 2.24 | `ops/account-deletion.md` | 草稿；`GET /v1/export`＋`DELETE /v1/tenants/me`（dry-run 盤點）已實作（IN），冷靜期／清除 worker 未實作〔WORKPKG-OD 註〕 |
| 2.25 | `ops/sla-and-status.md` | 草稿；狀態頁最小版 `status_check.py` 已落地（LA，23/23 🟢），SLA 數字待確認〔WORKPKG-OD 註〕 |
| 2.26 | `ops/cost-protection.md` | 草稿；`cost_guard.py`＋admin 三端點已實作（IN），用量資料源未接入、門檻待定案〔WORKPKG-OD 註〕 |

## Runbook 清單

1. `runbooks/control-node-replacement.md`（控制節點替換）
2. `runbooks/etcd-restore.md`（etcd 還原）
3. `runbooks/rke2-upgrade.md`（RKE2 升級）
4. `runbooks/attestor-reject-node.md`（attestor 拒絕節點）
5. `runbooks/image-import-failure.md`（映像匯入失敗）
6. `runbooks/tenant-suspension.md`（租戶停權）
7. `runbooks/abuse-handling.md`（濫用處理）
8. `runbooks/windows-node-failure.md`（Windows 節點故障，Phase 2 預演用）

> 〔WORKPKG-FJ 註：上列 8 份為工作包 O 時點清單；其後 `docs/runbooks/` 新增 `staging-env.md`（WORKPKG-CK，2.12 staging 環境），復經 WORKPKG-GJ 新增 `ecr-pull-rebuild.md`（BL-073），現共 10 份（2026-12-16 實測）。〕

## 待辦（接續任務）

- 0.1：使用者拍板 decisions.md 中「待使用者確認」項目（金流、規模目標、價格、前端框架、Docker 訂閱等）；完整清單見 `WORKPKG-O.md` §二。
- 0.2：補 Windows Server 2022 AMI 與逐 AZ 機型實測（decisions.md 回填已由 WORKPKG-LK 完成，見 `decisions.md` §六.1；剩 AMI／逐 AZ 兩項）。〔WORKPKG-UA13（2026-12-17）：AMI／逐 AZ 兩項已 DryRun 閉環（§七.1）；剩 NV 嵌套虛擬化開機實測（需實際啟動執行個體）〕
- 0.3：RKE2 DoD 六小項逐項實測（版本定案與本輪複測已完成，見 `decisions.md` §六.2、`RKE2-FINAL-DECISION.md` §3）。
- 0.4：正式帳號執行基準（root MFA、Identity Center、CloudTrail、Budgets、Service Quotas）；Lab 盤點已回填（`decisions.md` §六.3）。
- 0.5：Docker 訂閱定案後建 PAT 並存 Secrets Manager。〔WORKPKG-UA13（2026-12-17）：**待處理**——待 owner 拍板訂閱等級；指南 `owner-actions/0.5-dockerhub.md`〕
- 0.6：律師審閱 legal/ 四份文件；確認營運者法律主體、價格／退款、準據法、責任上限。
- 0.6a：PSL 提交（對外動作，待使用者確認）。〔WORKPKG-UA13（2026-12-17）：**不送**——僅網域擁有者可執行；指南 `owner-actions/0.6a-psl.md`〕
- 2.22–2.26：依成本模型／法規年限／benchmark 回填數值；2.23／2.24／2.26 之 API 與排程器已部分實作（IN／MN／LA，見各檔 §實作現況），殘餘為冷靜期、清除 worker、用量接入與 owner 拍板項〔WORKPKG-OD 註〕。
- 3.11：各 runbook 的 `[待實測]` 步驟（`--cluster-reset` 實際旗標、attestor 日誌路徑、Windows 服務名、降版可行性等）需在實際叢集驗證後回填。
- PSL 提交、租戶通知等對外動作：需使用者確認後才執行（見各 runbook 與 decisions.md 未解決事項）。
