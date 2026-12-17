# 工作包 LK：0.1–0.4 決策項實測回填（2026-12-16）

> 日期：2026-12-16（Asia/Taipei）｜範圍：`/home/ubuntu/hwyuan/docs/`
> 依據：`STATUS-MATRIX.md` 0.1–0.4 列（部分／待確認／未回填）、`docs/WORKPKG-O.md`、`docs/WORK-BREAKDOWN-REMAIN.md` §O 盤點缺口。
> 目標：把 **DryRun 結果（0.2）、RKE2 版本決定（0.3）、帳號盤點（0.4）** 以本輪直接實測回填 `docs/decisions.md` 與 `docs/STATUS.md`。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰、密碼、權杖；繁體中文台灣用字；僅寫入 `docs/decisions.md`、`docs/STATUS.md`、`docs/WORKPKG-LK.md` 三檔。

## 一、範圍與完成度

| 項目 | 內容 | 狀態 |
|---|---|---|
| ① 0.2 DryRun 實測回填 | 本輪 `run-instances --dry-run` 複測＋回填 `decisions.md` §六.1（#1／#16／#17 佐證） | ✅ 完成 |
| ② 0.3 RKE2 版本決定回填 | 本輪 `kubectl get nodes` 複測（5 節點 v1.37.3+rke2r1）＋回填 `decisions.md` §六.2、`STATUS.md` 新增 0.3 列 | ✅ 完成 |
| ③ 0.4 帳號盤點回填 | 本輪 AWS CLI 盤點複測（含 `describe-account-attributes` 新實測值）＋回填 `decisions.md` §六.3 | ✅ 完成 |
| ④ `STATUS.md` 0.2／0.4 列更新＋待辦更新 | 見下 §四 | ✅ 完成 |
| ⑤ 本檔 `docs/WORKPKG-LK.md` | 工作包紀錄 | ✅ 完成 |

- 0.1 本身（26 項拍板）**不在本包可收斂範圍**：需使用者確認 `WORKPKG-O.md` §二清單，矩陣 0.1「部分」維持（已在 `decisions.md` §六.4 註明）。
- 0.3 DoD 六小項（bootstrap token、etcd-s3 instance profile、calico values 路徑、system-default-registry ECR、NodeRestriction、service-account-issuer S3）**未在本包執行**，維持 `[待實測]`（超出「回填」範圍，且部分需正式環境／控制節點組態變更）。

## 二、本輪實測證據（2026-12-16，帳號 `175827184138`、`us-west-2`、profile `hwyuan`）

### 2.1 DryRun 複測（`aws ec2 run-instances --dry-run`）

| 機型 | AMI | 結果 |
|---|---|---|
| `t3.large` | `ami-07c8d811e6ed3823c`（Ubuntu 24.04 amd64） | ✅ DryRunOperation（ALLOWED） |
| `m6i.large` | 同上 | ✅ ALLOWED |
| `m7i.large` | 同上 | ✅ ALLOWED（NV 支援，Kata 可用） |
| `m8i.large` | 同上 | ✅ ALLOWED（NV 支援，Kata 可用） |
| `g4dn.xlarge` | 同上 | ❌ `UnauthorizedOperation`：`Pvoclabs2` identity policy explicit deny |
| `t4g.large` | `ami-04b89bf604c0781ec`（arm64） | ✅ ALLOWED（Graviton；amd64 AMI 時回 `InvalidParameterValue`，屬架構不符非權限） |

與 `_aws-preflight.md` §2、`phase0-baseline.md` §0.2、WORKPKG-GN NV 更正完全一致 → 0.2 既有實測結論**本輪複測成立**，且「decisions.md 未回填」缺口已消除（`decisions.md` #1／#16／#17 原即標「已實證」，本輪補上 §六.1 回填記錄與時點）。

### 2.2 RKE2 版本複測（`kubectl get nodes -o wide`）

- **5 台全 Ready，全部 `v1.37.3+rke2r1`**：1 控制（`ip-172-31-8-178`，control-plane,etcd，EXTERNAL-IP 44.247.27.229）＋4 工作（`ip-172-31-0-41`、`ip-172-31-30-184`、`ip-172-31-38-199`、`ip-172-31-6-23`＝新節點 `hwyuan-worker-kvm`，WORKPKG-GG BL-057）。
- OS Ubuntu 24.04.5 LTS、kernel 7.0.0-1021-aws、containerd 2.3.7-k3s1。
- CNI：`rke2-canal` DaemonSet 4 組 Pod 2/2 Running（canal 非 calico 之偏差維持 `RKE2-FINAL-DECISION.md` §4 記錄）。
- 版本決定：**v1.37.3+rke2r1 滿足 ≥v1.37.2+rke2r1 門檻** → 0.3「版本選定」具雙重證據（文件層定案＋本輪叢集實測），已回填 `decisions.md` §六.2、`STATUS.md` 0.3 列。

### 2.3 帳號盤點複測（AWS CLI 唯讀）

| 項目 | 指令 | 本輪結果 |
|---|---|---|
| 身分 | `sts get-caller-identity` | `assumed-role/voclabs/user3871534=112021004@live.asia.edu.tw`（與 preflight 一致） |
| IAM 規模 | `iam get-account-summary`、`iam list-roles`、`iam list-instance-profiles` | Users=0、**Roles=30**（preflight 時 24，其間工作包新建）、InstanceProfiles=2（`LabInstanceProfile`、`EMR_EC2_DefaultRole`） |
| CloudTrail | `logs describe-log-groups` | **0 個 log group** → 維持「未啟用」 |
| Service Quotas | `service-quotas get-service-quota`（ec2/L-1216C4A1） | `AccessDeniedException` → 維持「API 無法讀配額」 |
| EC2 account attributes | `ec2 describe-account-attributes` | **新實測值**（preflight 時回 `null`）：`max-instances=20`、`max-elastic-ips=5`、`vpc-max-elastic-ips=5`、`vpc-max-security-groups-per-interface=5`、`supported-platforms=VPC`、`default-vpc=vpc-054b65e2735f9464e` |

**重要更新**：舊文件（`phase0-baseline.md` §0.4、`_aws-preflight.md` §4）記「9 instances／32 vCPU 屬【推定】、account attributes 回 null」；本輪 API 實際回傳 **max-instances=20**（另 EIP 上限 5、每 ENI SG 上限 5）。已回填 `decisions.md` §六.3 並標註舊【推定】遭更新；vCPU 總量仍無法由 API 取得（service-quotas 被拒），維持未實測。

## 三、回填位置對照

| 實測項 | 回填至 | 章節／列 |
|---|---|---|
| 0.2 DryRun 結果 | `docs/decisions.md` | 新增 §六.1（含 #1／#16／#17 狀態佐註） |
| 0.3 RKE2 版本決定 | `docs/decisions.md`；`docs/STATUS.md` | §六.2；STATUS 新增 0.3 列（原無） |
| 0.4 帳號盤點 | `docs/decisions.md`；`docs/STATUS.md` | §六.3；STATUS 0.4 列更新 |
| 矩陣影響說明 | `docs/decisions.md` | §六.4（0.1 維持「部分」之理由） |
| 版本註記 | `docs/decisions.md` 檔頭 | v0.3（WORKPKG-LK） |

## 四、本次變更清單

1. **`docs/decisions.md`**（v0.2→v0.3）：檔頭新增 v0.3 註記；文末新增 §六「實測回填」（6.1 DryRun 複測表、6.2 RKE2 版本決定、6.3 帳號盤點表、6.4 對 0.1 矩陣狀態之影響）。原有 §一–§五 內容未改動。
2. **`docs/STATUS.md`**：0.2 列改「部分完成（已回填 decisions.md）」；**新增 0.3 列**（原表無 0.3）；0.4 列改「本機無法（盤點已實測並回填）」並補本輪複測值；待辦清單 0.2／0.4 更新、新增 0.3 條目。WORKPKG-FJ 時點註記與 BL-001 雙口徑註記保留未動。
3. **`docs/WORKPKG-LK.md`**：本檔。

## 五、驗證

- DryRun 6 機型、kubectl 5 節點、IAM/CloudTrail/ServiceQuotas/account-attributes 均為本輪直接執行並記錄輸出（§二）；未使用推定值冒充實測。
- `decisions.md` §六 與 `STATUS.md` 0.2／0.3／0.4 列交叉引用一致；`phase0-baseline.md`、`_aws-preflight.md`、`RKE2-FINAL-DECISION.md` 為比對來源，**未修改**（其舊【推定】值由 `decisions.md` §六.3 標註更新，不改寫基線檔_history_）。
- 無金鑰／密碼／權杖字串寫入；未刪除或搬移任何檔案；未執行對外動作。
- 簡體字檢查：回填內容已逐行掃描，無簡體混字。

## 六、未解決事項（移交）

1. **0.1 拍板**：`WORKPKG-O.md` §二清單（金流 D1、規模 D4／#22、價格 D4、前端框架、Docker D2、PSL D3 等）仍需使用者確認——本包無法代拍板。
2. **0.2 殘缺**：Windows Server 2022 AMI 未測（待 B4 Lab 重啟）；逐 AZ DryRun 未做；NV 逐機型開機實測未做（唯讀限制）。
3. **0.3 殘缺**：DoD 六小項待實測（部分需正式環境或控制節點組態變更，見 `RKE2-FINAL-DECISION.md` §3）。
4. **0.4 殘缺**：root MFA／Identity Center／CloudTrail／Budgets／Service Quotas 治理項需正式帳號執行；vCPU 總量配額仍無法由 API 讀取。
5. **文件同步建議**（非本包範圍）：`phase0-baseline.md` §0.4 之「9 instances／32 vCPU【推定】」與 `describe-account-attributes 回 null` 敘述已被本輪實測更新（max-instances=20）；因基線檔屬歷史紀錄且本包範圍限 decisions／STATUS／WORKPKG-LK，未直接改寫，建議後續覆蓋率重產時一併註記。