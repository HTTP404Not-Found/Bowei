# WORKPKG-LJ：1.11 節點 join 自動化 — RKE2_TOKEN 注入機制工業化

日期：2026-12-16（Asia/Taipei）
範圍：`lab/`、`hwyuan-infra/terraform/modules/rke2-node/`、本檔
來源需求：WORKPKG-FP §三#2/#5（provisioning 端 token 注入未自動化）、WORKPKG-FR §三#7（節點首次開機因 token 缺失 cloud-init fail）

---

## 一、結論（決策）

**採用 SSM Parameter Store（SecureString `/hwyuan/rke2-token`）作為 RKE2 cluster token 的工業化來源；節點開機時經 boto3 拉取並寫入 `/etc/hwyuan/rke2-token`（0600），userdata／`load_rke2_token()` 契約不變。**

### 方案比較

| 方案 | 優點 | 缺點 | 判定 |
|---|---|---|---|
| A. SSM Parameter Store（SecureString） | 本帳號實測節點端 instance profile 具 `ssm:GetParameter`（LabInstanceProfile/LabRole 已自帶，**无需新建 IAM role**，符合 Learner Lab 限制）；節點已有 python3+boto3 1.34.16；control 模板已有 `ssm:PutParameter` 先例（WORKPKG-HJ `ssm_init_flag`）；版本控管自帶 | 需確保參數先於節點開機發布（bootstrap 順序） | **✅ 採用** |
| B. Secrets Manager + cloud-init 抓取 | rotations 內建 | 節點端需額外 `secretsmanager:GetSecretValue` 權限（LabRole 未實測）；Learner Lab 不能建 IAM role，權限風險高于 A；多一層抽象對 LAB 無益 | ❌ 否決（正式環境可再評估） |
| C. 現狀：terraform `templatefile` 渲染進 user_data | 零執行期依賴 | token 明碼持久於 Launch Template user_data 與 tfstate（EC2 API `describe-instance-data` 可读）；正是本次欲消除的風險面 | ❌ 保留為 `inline` 相容模式，預設不改行為 |
| D. dedicated-node/node-attestor 短 TTL（1.27a） | 最安全 | 依賴 node-attestor 元件尚未上線；非 lab worker join 路徑 | 列為未來收斂方向 |

### 向後相容設計

- `load_rke2_token()` 注入順序：① env `RKE2_TOKEN` → ② 檔 `${RKE2_TOKEN_FILE:-/etc/hwyuan/rke2-token}` → ③ **SSM（新）** → ④ 皆無 fail（exit 1，安裝前失敗，FP 鐵律保留）。
- SSM 來源可用 `RKE2_TOKEN_SSM_PARAM`（預設 `/hwyuan/rke2-token`）、`RKE2_TOKEN_SSM_REGION`（預設 IMDS 自動偵測，fallback us-west-2）設定；成功後**同時寫回 token 檔**，讓 ② 路徑下次直接命中。
- Terraform 模組新增 `rke2_token_source = "inline" | "ssm"`（預設 `inline`，**现有 stacks 行為不變**）＋ `rke2_token_ssm_param`；`rke2_token` 改為可選（default ""）並加 validation：`inline` 模式不得為空。

---

## 二、交付物與證據

### 2.1 新增檔案（皆不含 token 明碼）

| 檔案 | 用途 |
|---|---|
| `lab/rke2-token-publish.sh` | **發布端**（control 節點執行）：讀 `/var/lib/rancher/rke2/server/node-token` → SSM SecureString（冪等 `--overwrite`；tags 僅新建時，因 SSM 限制 tags 與 overwrite 不可同用） |
| `lab/rke2-token-ssm.sh` | **取用端**（任何節點獨立執行／Send-Command）：SSM → `/etc/hwyuan/rke2-token`（0600）；boto3 缺失時 apt `python3-boto3` → pip `--break-system-packages` 雙 fallback |

### 2.2 修改檔案

| 檔案 | 變更 |
|---|---|
| `lab/worker-userdata.sh` | `load_rke2_token()` 新增第三來源（SSM boto3 heredoc，含 boto3 自動安裝 fallback）；錯誤訊息同步更新；`bash -n` 通過 |
| `lab/control-userdata.sh` | 同上 |
| `hwyuan-infra/terraform/modules/rke2-node/variables.tf` | 新增 `rke2_token_source`、`rke2_token_ssm_param`；`rke2_token` default ""＋validation |
| `hwyuan-infra/terraform/modules/rke2-node/main.tf` | templatefile 傳入新變數 |
| `hwyuan-infra/terraform/modules/rke2-node/templates/{worker,control}-userdata.sh.tftpl` | `%{if rke2_token_source == "ssm"}` 區塊：開機時 boto3 拉取（`set +x` 防 xtrace 洩漏）→ 寫 token 檔 → `RKE2_TOKEN` 自檔讀回；else 分支維持原 inline 渲染 |

### 2.3 實測證據（2026-12-16，us-west-2，account 175827184138）

1. **節點端 SSM 讀權限**：worker-3（`i-0e7dea754142475b3`）經 Send-Command boto3 `get_parameter --with-decryption` 讀取 SecureString 成功（`READ_OK type=SecureString`）→ LabInstanceProfile 已具讀權，**不需新建 IAM role**。
2. **發布端**：control（`i-089739bd5c907ece9`）執行 `rke2-token-publish.sh` → `TOKEN_PUBLISHED param=/hwyuan/rke2-token region=us-west-2 version=1 len=97`（長度 97＝现行 token 值長；內容未印出）。
3. **取用端**：worker-3 執行 `rke2-token-ssm.sh`（寫入 temp 目標）→ `TOKEN_WRITTEN len=97`、`perms=600 root`、exit 0。
4. **端到端（真 token、真路徑）**：worker-3 執行自 patched `worker-userdata.sh` 抽出之 `load_rke2_token()` → `SSM_FETCH_OK len=97` → `FETCH_OK token_len=97 perms=600`，`/etc/hwyuan/rke2-token` 已實際就緒（該節點 future 重建可直接命中 ② 檔路徑）。
5. **`load_rke2_token()` 單元測試**（本機，函式自 patched 腳本抽出）：
   - case 1 env 優先 → OK（token_len 正確）
   - case 2 檔來源 → OK（含 `tr -d '\r\n'`）
   - case 3 全無＋SSM 參數不存在 → FAIL rc=1（新錯誤訊息含 SSM 提示）
   - case 5 SSM 拉取成功 → OK，檔案 0600
   - case 6b env 設定时不觸碰 SSM／不寫檔 → OK（`file_exists=no`）
6. **Terraform**：
   - `modules/rke2-node`：`terraform validate` → Success；`fmt -check` 通過
   - consumers：`lab-control-asg`、`lab-cluster3` → `terraform validate` 皆 Success
   - 模板渲染實測（4 組合：worker/control × inline/ssm）：全部 `bash -n` 通過；**ssm 模式渲染結果 grep Dummy token 命中 0**（user_data 無 token）；inline 模式照舊含渲染值
7. **清理**：測試用 `/hwyuan-lj-probe`（假值 SecureString）已刪除；`/hwyuan/rke2-token`（真值）保留為正式來源。

### 2.4 使用方式（運維 SOP）

```bash
# ① token 輪替／新集群：在 control 節點發布（經 SSM Send-Command 或直接執行）
bash lab/rke2-token-publish.sh          # → SSM /hwyuan/rke2-token (SecureString)

# ② 新 worker 開機：userdata 已內建 SSM 拉取，无需任何人工 token 準備
#    （或任何節點手動補檔）
bash lab/rke2-token-ssm.sh              # → /etc/hwyuan/rke2-token (0600)

# ③ Terraform 正式化路徑：設 rke2_token_source = "ssm"（user_data 不含 token）
```

---

## 三、未解決事項／後續工作包（可並行拆分）

1. **LJ-1｜lab-cluster／lab-cluster3 根模組模板同步**：兩根模組仍用自帶 template 副本（inline 模式）。建議改為引用 `modules/rke2-node` 或同步 ssm 區塊；`lab-cluster` 的 `rke2_version` 預設 `v1.31.5+rke2r1` 與 Lab 實測 `v1.37.3+rke2r1` 不一致亦應在此包對齊。
2. **LJ-2｜token 輪替自動化**：目前發布為手動觸發；可加 cron／event（control 上 `node-token` 變更 → 重新發布）＋轮替後既有節點无需重 join（RKE2 token 为 join 凭證，輪替不影響已註冊節點，但新 join 需新值）。
3. **LJ-3｜bootstrap 順序防呆**：全新集群（無既有 control）時 SSM 參數尚無值；首節點 userdata 需容忍「SSM 無參數 → 自行 bootstrap 後發布」路徑（目前首節點仍走 inline 或人工發布）。
4. **LJ-4｜與 node-attestor（1.27a）收斂**：長期方向為 dedicated-node 的短 TTL token 模式；LJ 的 SSM 路徑作為 lab/常規池的過渡工業化方案，兩者在 `rke2_token_source` 列舉上可再擴 `attestor`。
5. **既有節點 userdata 明文核查**：5 台 running 節點建機時之 userdata 是否含明文 token 未逐台查證（`aws ec2 get-console-output`／instance data 未檢查）；若含，屬 BL-074 殘留風險面，建議列入文件治理包一併記錄。
6. **worker server IP 硬編碼**（`https://172.31.8.178:9345`）仍屬 BL-010/BL-056 範圍，不在本包。

---

## 四、鐵律遵守聲明

- 本檔、`lab/rke2-token-ssm.sh`、`lab/rke2-token-publish.sh` 及所有修改檔**均無 token／金鑰明碼**；所有實測輸出僅含長度、權限、參數名與版本號。
- 未刪除或搬移任何檔案；probe 參數為本包自建測試資源，已清理。
- 未改動任何 running 節點之 rke2 服務狀態；worker-3 上新增 `/etc/hwyuan/rke2-token`（0600）為预期之正式化結果（FP 契約之 ② 路徑來源）。
