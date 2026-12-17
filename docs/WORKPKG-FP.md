# WORKPKG-FP：BL-074 — userdata 硬編碼 token 改環境變數／檔案注入

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）
> 依據：`docs/BACKLOG.md` BL-074（來源 `WORKPKG-DX.md` §3#1、`WORKPKG-CZ.md` §5#2 建議）
> 範圍：僅改 `lab/control-userdata.sh`、`lab/worker-userdata.sh`，並新增本檔。**未刪除、未搬移任何檔案；未動執行中叢集設定（未執行兩支腳本、未下任何 kubectl/SSM 指令）。**
> 鐵律：本檔不含任何 token／金鑰明碼；兩支腳本改後亦不含。

## 一、結論

1. **BL-074 已修**：`lab/control-userdata.sh`、`lab/worker-userdata.sh` 內原本寫死的 RKE2 cluster token 明碼已移除，`token:` 行改為引用 shell 變數 `$RKE2_TOKEN`。
2. **注入方式（仿 `hwyuan-infra` 模板 `$RKE2_TOKEN` 注入）**：兩支腳本開頭新增 `load_rke2_token()`，依序取用：
   1. 環境變數 `RKE2_TOKEN`（優先）；
   2. token 檔 `${RKE2_TOKEN_FILE:-/etc/hwyuan/rke2-token}`（去尾端換行後讀入）；
   3. 兩者皆無 → 印出明確錯誤並 `exit 1`，**在 apt-get／rke2 安裝之前就失敗**，不會以空 token 啟動服務。
3. **降低外洩面**：讀取 token 期間 `set +x`（避免 xtrace 記錄）；`/etc/rancher/rke2/config.yaml` 以 `umask 077` 子 shell 產生並 `chmod 600`（原為預設 644）。`set -x` 只會印出指令，不會印出命令替換結果之值。
4. **驗證**：`bash -n` 兩檔皆通過；`token:` 行確認為 `$RKE2_TOKEN`；`load_rke2_token()` 以 5 組案例實測（環境變數／檔案／環境變數優先／皆缺失敗／空字串 fallback 檔案）皆符合預期。
5. **未變更行為**：套件安裝、SSM agent、RKE2 server/agent 安裝與啟動流程、control 的 `tls-san` 與 `node-external-ip` 注意事項、worker 的 `server: https://172.31.8.178:9345` 均維持原樣（後者硬編碼 IP 屬 BL-010／BL-056，不在本包範圍）。

## 二、證據

### 2.1 修改清單

| 檔案 | 動作 | 摘要 |
|---|---|---|
| `lab/control-userdata.sh` | 修改 | 移除 token 明碼；新增 `load_rke2_token()`（env → `RKE2_TOKEN_FILE` → 失敗）；config.yaml 改 `$RKE2_TOKEN`＋`umask 077` 子 shell＋`chmod 600` |
| `lab/worker-userdata.sh` | 修改 | 同上；heredoc 由 `<<'EOF'`（禁止展開）改為 `<<EOF` 以展開 `$RKE2_TOKEN`（內文僅 `server:` 與 `token:` 兩行，無其他變數） |
| `docs/WORKPKG-FP.md` | **新增** | 本報告 |

### 2.2 指令與輸出（實際執行）

```text
$ bash -n lab/control-userdata.sh && bash -n lab/worker-userdata.sh && echo BASH_N_OK
BASH_N_OK

$ grep -n 'token:' lab/control-userdata.sh lab/worker-userdata.sh
lab/control-userdata.sh:token: $RKE2_TOKEN
lab/worker-userdata.sh:token: $RKE2_TOKEN
```

- 以 Python 檢查兩檔全文：原 21 字元 token 明碼字面值 **0 命中**（逐檔比對，未列印值）。
- 舊值未被複製到任何新檔（本檔亦無）。

### 2.3 `load_rke2_token()` 行為實測（scratch 目錄抽出函式本體執行，未跑腳本主體）

| 案例 | 輸入 | 結果 |
|---|---|---|
| 1 僅環境變數 | `RKE2_TOKEN=env-tok` | `rc=0`，取 `env-tok` |
| 2 僅檔案 | `RKE2_TOKEN_FILE=<tmp>` 內含 `abc-123\n` | `rc=0`，取 `abc-123`（換行已去除） |
| 3 兩者皆有 | env + file | `rc=0`，環境變數優先（`env-tok`） |
| 4 皆缺 | 檔案不存在 | `rc=1`，stderr 印出「RKE2_TOKEN 未設定，且 token 檔 … 不存在或不可讀」 |
| 5 env 空字串＋檔案 | `RKE2_TOKEN=""` + file | `rc=0`，fallback 讀檔（`abc-123`） |

> 未實際執行兩支腳本主體：其內容為 EC2 開機 userdata（會 `apt-get`＋安裝／啟動 RKE2），依「不要動正在跑的 cluster 設定」與範圍限制，僅做靜態檢查與函式級實測。

### 2.4 使用方式（給後續部署者）

- **Terraform 路徑（正式化，`hwyuan-infra/terraform/lab-cluster/`）**：`templatefile()` 已把 `var.rke2_token`（`sensitive = true`）注入 `$${rke2_token}` → 產生 `RKE2_TOKEN="…"`，不需改動。
- **Lab 直掛 EC2 userdata 路徑**：EC2 user-data 無原生環境變數，需於開機前備妥其一：
  - 前製 AMI／cloud-init 先寫入 `/etc/hwyuan/rke2-token`（`chmod 600`、root 可讀），腳本會自動讀取；或
  - 以 `templatefile`/`envsubst` 於 launch 前渲染 `RKE2_TOKEN`（勿把渲染後含 token 的檔案存回版控）。
- 未提供時腳本會在安裝前明確報錯，便於由 `/var/log/hwyuan-bootstrap.log` 判讀。

## 三、未解決事項

1. **Lab 部署文件未同步**：`docs/INSTALL.md`、`lab/DEPLOY_STATE.md`、`lab/CONTROL-RECOVERY.md` 等若描述「直接以這兩支腳本當 userdata」，日後重建節點需先備妥 `RKE2_TOKEN`／`RKE2_TOKEN_FILE`；本包範圍不含改文件（建議另立文件治理包補註）。
2. **provisioning 端尚未自動化**：本包只改腳本端讀取；Lab 若要走「檔案」路徑，需自建 AMI／cloud-init 或 SSM 預置 `/etc/hwyuan/rke2-token`，此屬部署自動化工作包。
3. **worker 仍硬編碼 control server IP `172.31.8.178`**：属 BL-010／BL-056（IP 浮動）範圍，本包未動。
4. **`.gitignore` 保護仍在**：`lab/.gitignore` 與根層 `*userdata*.sh` 規則保留（即使腳本已無明碼，仍屬防呆），未修改。
5. **建議後續**：把 token 注入改為 SSM Parameter／Secrets Manager（RKE2 正式環境變數描述已提及），或改用 cloud-init 由 Secrets Manager 取 token；此為設計升級，非 BL-074 驗收必要。

—— 工作包 FP 完（2026-12-16）。
