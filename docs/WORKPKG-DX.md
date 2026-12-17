# 工作包 DX：.gitignore 補強（lab/、根層、6 repo 一致性）

> 日期：2026-12-16（CST）｜依據：`docs/WORKPKG-CZ.md` §4／§5、`docs/WORKPKG-BR.md` 未解決事項 #2
> 鐵律：本工作包**只寫 pattern，不含任何金鑰／token／密碼值**；未刪除或搬移任何檔案（仅新增／追加）。

## 1. 結論

1. **兩個缺口已補上**（WORKPKG-CZ §4 判定之主要風險）：
   - 新增 `lab/.gitignore`：覆蓋 `kubeconfig*`、`*userdata*.sh`（含真 RKE2 token 之两支腳本）、`token_meta.json`、`pw_fingerprint.txt`、`.sg_id`，另加通用秘密形狀（`*.pem`、`*.key`、`*.p12/pfx`、`id_rsa*`、`.env*`、`*.tfstate*`、`*.tfvars`＋`!*.tfvars.example`）與執行期產物（`.venv/`、`__pycache__/`、`.pytest_cache/`、`logs/`）。
   - 新增根層 `/home/ubuntu/hwyuan/.gitignore`：同組秘密 pattern＋`lab/` 特定產物＋`tests/logs/`＋常見快取／編輯器項目。**刻意不忽略 `lab/` 全部內容**（lab/*.md 文件有入庫價值），只比對敏感形狀。
2. **6 repo 已齊一致**：全部 6 個 repo 根層 `.gitignore` 現均含 `kubeconfig*`、`.env*`（＋`!.env.example`）、`*.pem`、`*.key`、`*.tfstate`、`*.tfstate.*`、`*.tfvars`（＋`!*.tfvars.example`）、`tests/logs/`、`.pytest_cache/`。
   - `hwyuan-charts`、`hwyuan-portal`：原無 Terraform 區塊 → 補完整 Terraform 區塊（預防性；兩 repo 現無 terraform）。
   - `hwyuan-gitops`、`hwyuan-operators`：原已有 `*.tfstate` → 補 `*.tfvars`＋`!*.tfvars.example`＋`crash.log`。
   - `hwyuan-infra`、`hwyuan-site`：原已完整 → 僅補 `tests/logs/`、`.pytest_cache/`。
3. **WORKPKG-BR 未解決事項 #2（`tests/logs/`）已解決**：`hwyuan-operators/tests/logs/`（BR 試跑 log 所在）現被 ignore 覆蓋；其餘 5 repo 亦同步加入相同規則。
4. **git 實測驗證通過**：以臨時 repo＋`git check-ignore` 实测，11 個敏感路徑（含 `lab/kubeconfig.yaml`、两支 userdata 腳本、`token_meta.json`、`.sg_id`、`*.pem`、`*.key`、`*.tfvars`、`*.tfstate`、`.env`、`tests/logs/run.log`）全部回傳 IGNORED；根層 .gitignore 亦实测覆盖 `kubeconfig*`、`*.pem`、`*.tfvars`、`lab/kubeconfig.yaml`。
5. 目前所有目錄仍**無 `.git/`**（與 CZ §1#5 一致），故本次補強屬預防性；補上後，即使日后在根層或 `lab/` 執行 `git init`＋`git add .`，已知敏感檔亦不會入庫。

## 2. 證據

### 2.1 修改清單（8 檔：2 新增＋6 追加）

| 檔案 | 動作 | 新增關鍵 pattern |
|---|---|---|
| `lab/.gitignore` | **新增** | `kubeconfig*`、`*userdata*.sh`、`token_meta.json`、`pw_fingerprint.txt`、`.sg_id`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`id_rsa*`、`.env*`、`*.tfstate*`、`*.tfvars`＋`!*.tfvars.example`、`logs/`、`.pytest_cache/`、`.venv/`、`__pycache__/` |
| `/home/ubuntu/hwyuan/.gitignore` | **新增** | 同上秘密組＋`lab/token_meta.json`、`lab/pw_fingerprint.txt`、`lab/.sg_id`、`tests/logs/`、`node_modules/`、`.next/`、`dist/`、`build/`、`.vscode/`、`.idea/`、`.DS_Store` |
| `hwyuan-charts/.gitignore` | 追加 | Terraform 完整區塊（`.terraform/`、`*.tfstate*`、`*.tfvars`＋example、`crash.log`）＋`tests/logs/`、`.pytest_cache/` |
| `hwyuan-gitops/.gitignore` | 追加 | Terraform 區塊補 `*.tfvars`、`!*.tfvars.example`、`crash.log`＋`tests/logs/`、`.pytest_cache/` |
| `hwyuan-infra/.gitignore` | 追加 | `tests/logs/`、`.pytest_cache/`（原有規則已完整） |
| `hwyuan-operators/.gitignore` | 追加 | Terraform 區塊補 `*.tfvars`、`!*.tfvars.example`、`crash.log`＋`tests/logs/`、`.pytest_cache/` |
| `hwyuan-portal/.gitignore` | 追加 | Terraform 完整區塊＋`tests/logs/`、`.pytest_cache/` |
| `hwyuan-site/.gitignore` | 追加 | `tests/logs/`、`.pytest_cache/`（原有規則已完整） |

### 2.2 一致性矩陣（修改後實查，8/8 通過）

| 目標 | `kubeconfig*` | `*.tfstate` | `*.tfvars`＋`!example` | `.env`＋`!example` | `*.pem`/`*.key` | `tests/logs/` | `.pytest_cache/` |
|---|---|---|---|---|---|---|---|
| 根層 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `lab/` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅（由 `logs/` 涵蓋） | ✅ |
| `hwyuan-charts` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `hwyuan-gitops` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `hwyuan-infra` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `hwyuan-operators` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `hwyuan-portal` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `hwyuan-site` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

### 2.3 git check-ignore 實測（2026-12-16，臨時 repo，不动原目錄）

- 以 `lab/.gitignore`：`lab/kubeconfig.yaml`、`lab/control-userdata.sh`、`lab/worker-userdata.sh`、`lab/cognito-test/token_meta.json`、`lab/.sg_id`、`creds.pem`、`server.key`、`prod.tfvars`、`prod.tfstate`、`.env`、`tests/logs/run.log` → **11/11 IGNORED**。
- 換根層 `.gitignore`：`kubeconfig-prod.yaml`、`anything.pem`、`x.tfvars`、`lab/kubeconfig.yaml` → **4/4 IGNORED**。
- 靜態檢查：8 檔關鍵 pattern 覆盖檢查全數 `missing=NONE`（lab/ 之 `tests/logs/` 由 `logs/` 無斜線開頭 pattern 於任意深度匹配，git 實測已確認）。

## 3. 未解決事項

1. **`lab/control-userdata.sh`／`worker-userdata.sh` 硬編碼 token 本體仍在檔內**：本工作包只補 ignore（不入庫），未改腳本內容（範圍限制：不改非 .gitignore 檔）。CZ §5#2 建議的「仿 `hwyuan-infra` 模板改 `$RKE2_TOKEN` 注入」仍待後續工作包處理；在改動前，這兩支腳本靠 `lab/.gitignore`＋根層 `*userdata*.sh` 雙重覆蓋保護。
2. **`.sg_id`／`token_meta.json` 之 Ignore 屬保守取捨**：`.sg_id`（21 bytes，SG id）與 `token_meta.json`（僅含 `sub` 鍵）非金鑰本體，但屬 lab 基礎設施／測試產物，一併 ignore 以免無意入庫；若日後需要入庫文件化，可改以 `!` 例外規則放行。
3. **所有目錄仍無 `.git/`**：本次為預防性補強；实际 `git init`＋首次 commit 時，建議先以 `git status --ignored` 覆核 ignore 生效範圍（尤其根層若同時纳入 6 個子 repo 目錄，需考慮 submodule 或排除策略——不在本工作包範圍）。
4. **`hwyuan-portal` 子層 `.gitignore`（backend/、frontend/）未改**：僅含 venv/node_modules 等；git 規則由根層向下生效，kubeconfig/.env/pem/tfvars 已由根層覆蓋，无需重复（與 CZ §4 判定一致）。