#!/usr/bin/env bash
# ============================================================
# WORKPKG-EJ + WORKPKG-GQ — 0.14/0.14a Terraform import 收編腳本
#
# 目的：把 WORKPKG-BB（2026-12-16）以 AWS CLI／Cloudflare API 建立的
#       3 個 Route 53 public zone、2 張 ACM 憑證（含驗證狀態資源），
#       收編進 hwyuan-infra/terraform/dns/ 模組的 state。
#
# WORKPKG-GQ（BL-068）擴充：一併收編 Cloudflare 側的 12 筆 NS 委派記錄
#       與 2 筆 ACM 驗證 CNAME（cloudflare_record.ns_delegation ×12、
#       cloudflare_record.acm_validation ×2）。record id 不手抄：
#       執行期向 Cloudflare API（唯讀 GET）查詢；token 只從環境變數
#       CLOUDFLARE_API_TOKEN 讀取，不寫入任何檔案、不回顯。
#
# 資料來源：docs/WORKPKG-BB.md — Zone ID、ACM ARN、Cloudflare zone id、
#       驗證 CNAME 記錄名直接解析該檔表格／條列；NS 與驗證 CNAME 的
#       Cloudflare record id 執行期查 CF API。NS 委派 key 的索引順序
#       以 terraform.tfstate 內 name_servers 的實際順序為準（BB 表格
#       順序僅為 fallback）。
#
# 安全限制：
#   - 預設 DRY-RUN：只印出將執行的 terraform import 指令，不呼叫
#     terraform、不寫入 AWS／Cloudflare state。若已設定
#     CLOUDFLARE_API_TOKEN，dry-run 會以唯讀 GET 向 CF API 解析真實
#     record id（仍不做任何寫入）。
#   - 真正執行需明示 --execute，且先完成 terraform init；execute 模式
#     需要 CLOUDFLARE_API_TOKEN（只想收編 Route 53／ACM 時用 --no-cf）。
#   - 本腳本不含任何金鑰；Cloudflare token 只經環境變數傳入。
#
# 用法：
#   bash import.sh                # dry-run：列出指令（預設）
#   bash import.sh --execute      # 實際執行 terraform import（謹慎）
#   bash import.sh --no-cf        # 跳過 Cloudflare 段（只收編 zone／ACM）
#   bash import.sh --help         # 顯示協助
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
TF_DIR="${SCRIPT_DIR}"
BB_DOC="${REPO_ROOT}/docs/WORKPKG-BB.md"
PARENT_DOMAIN="hwyuan.uk"
VAR_FILE="terraform.tfvars.example"
TF_STATE="${TF_DIR}/terraform.tfstate"
CF_API_BASE="https://api.cloudflare.com/client/v4"

EXECUTE=0
SKIP_CF=0

usage() {
  cat <<'EOF'
用法：bash import.sh [--execute] [--no-cf]

預設為 DRY-RUN：只印出將執行的 terraform import 指令，不呼叫 terraform、
不寫入 state。

選項：
  --execute   實際執行 terraform import（需先完成 terraform init；
              並需 CLOUDFLARE_API_TOKEN 環境變數，用於查詢 Cloudflare
              record id 與 terraform cloudflare provider）
  --no-cf     跳過 Cloudflare 段（12 筆 NS 委派＋2 筆 ACM 驗證 CNAME），
              只收編 Route 53 zone 與 ACM 憑證
  -h, --help  顯示本協助

資料來源：
  docs/WORKPKG-BB.md  — Zone ID、ACM ARN、Cloudflare zone id、驗證 CNAME 記錄名
  Cloudflare API      — record id（執行期唯讀查詢；需 CLOUDFLARE_API_TOKEN）
  terraform.tfstate   — NS 委派 key 索引（name_servers 實際順序）

安全：
  本腳本不含任何金鑰；Cloudflare token 只從環境變數 CLOUDFLARE_API_TOKEN
  讀取（不寫入檔案、不回顯）。execute 模式會自動把 TF_VAR_cloudflare_api_token
  由 CLOUDFLARE_API_TOKEN 匯出（僅記憶體，供 terraform cloudflare provider）。
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --execute) EXECUTE=1 ;;
    --no-cf)   SKIP_CF=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知參數：$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# ---------- 前檢 ----------
if [[ ! -f "${BB_DOC}" ]]; then
  echo "ERROR: 找不到資料來源 ${BB_DOC}" >&2
  exit 1
fi
if [[ ! -d "${TF_DIR}" ]]; then
  echo "ERROR: 找不到 terraform 目錄 ${TF_DIR}" >&2
  exit 1
fi

# ---------- 解析 WORKPKG-BB.md：zone 表 ----------
# 表格列格式：| apps.hwyuan.uk | `Z02622313PJERHS2R12NW` | ns-... |
ZONE_LINES=()
while IFS= read -r line; do
  ZONE_LINES+=("$line")
done < <(grep -E '^\|[[:space:]]*(apps|tcp|node)\.' "${BB_DOC}" || true)
if [[ ${#ZONE_LINES[@]} -ne 3 ]]; then
  echo "ERROR: 從 WORKPKG-BB.md 解析到 ${#ZONE_LINES[@]} 個 zone（預期 3 個：apps/tcp/node）" >&2
  exit 1
fi

# ---------- 解析 WORKPKG-BB.md：ACM 憑證表 ----------
CERT_LINES=()
while IFS= read -r line; do
  CERT_LINES+=("$line")
done < <(grep -E '^\|[[:space:]]*(apps|console)[[:space:]]*\|.*arn:aws:acm:' "${BB_DOC}" || true)
if [[ ${#CERT_LINES[@]} -ne 2 ]]; then
  echo "ERROR: 從 WORKPKG-BB.md 解析到 ${#CERT_LINES[@]} 張 ACM 憑證（預期 2 張：apps/console）" >&2
  exit 1
fi

# ---------- GQ：解析 Cloudflare zone id ----------
# 優先序：環境變數 CF_ZONE_ID → WORKPKG-BB.md（zone（id `...`）→ tfvars.example
CF_ZONE_ID="${CF_ZONE_ID:-}"
if [[ -z "${CF_ZONE_ID}" ]]; then
  CF_ZONE_ID=$(grep -E 'zone（id' "${BB_DOC}" | grep -oE '[0-9a-f]{32}' | head -n1 || true)
fi
if [[ -z "${CF_ZONE_ID}" ]]; then
  CF_ZONE_ID=$(grep -E '^cf_zone_id' "${TF_DIR}/${VAR_FILE}" 2>/dev/null | grep -oE '[0-9a-f]{32}' | head -n1 || true)
fi

# ---------- GQ：解析 Cloudflare 側 ACM 驗證 CNAME ----------
# BB 檔格式（恰 2 列，console／admin 憑證寫入 Cloudflare 者）：
#   - `_4adcf37bdce4c2ab20902209b7f62844.console` → `_720c...acm-validations.aws.`
# apps 憑證的驗證 CNAME 寫入 Route 53（非 Cloudflare），不在本段範圍。
CF_VALIDATION_LINES=()
if [[ ${SKIP_CF} -eq 0 ]]; then
  if [[ -z "${CF_ZONE_ID}" ]]; then
    echo "ERROR: 無法解析 Cloudflare zone id（可用環境變數 CF_ZONE_ID 指定）" >&2
    exit 1
  fi
  while IFS= read -r line; do
    CF_VALIDATION_LINES+=("$line")
  done < <(grep -E '^[[:space:]]*-[[:space:]]+`_[0-9a-f]{32}\.[a-z]+`' "${BB_DOC}" || true)
  if [[ ${#CF_VALIDATION_LINES[@]} -ne 2 ]]; then
    echo "ERROR: 從 WORKPKG-BB.md 解析到 ${#CF_VALIDATION_LINES[@]} 筆 Cloudflare 側 ACM 驗證 CNAME（預期 2 筆：console/admin）" >&2
    exit 1
  fi
fi

# ---------- 工具函式 ----------
# 由驗證記錄 label（如 admin）找出所屬 ACM 憑證主網域（如 console.hwyuan.uk）：
# 在 BB 憑證表的「網域／SAN」欄中找含 "<label>.<parent>" 的列。
cert_domain_for_label() {
  local label="$1" line domains clabel
  for line in "${CERT_LINES[@]}"; do
    domains=$(awk -F'|' '{gsub(/^[[:space:]]+|[[:space:]]+$/,"",$4); print $4}' <<<"$line")
    if grep -qF "${label}.${PARENT_DOMAIN}" <<<"$domains"; then
      clabel=$(awk -F'|' '{gsub(/^[[:space:]]+|[[:space:]]+$/,"",$2); print $2}' <<<"$line")
      echo "${clabel}.${PARENT_DOMAIN}"
      return 0
    fi
  done
  return 1
}

# 印出某子網域的 4 個 Route 53 NS（每列一個），順序＝terraform 視圖的
# aws_route53_zone.delegated[sub].name_servers 順序（for_each key 索引依據）。
# 優先序：terraform.tfstate（收編後的實際順序）→ WORKPKG-BB.md zone 表
# （fallback；BB 順序未必與 Route53 實際順序一致，會有 WARN）。
ns_order_for() {
  local sub="$1" n line
  if [[ -f "${TF_STATE}" ]] && command -v jq >/dev/null 2>&1; then
    n=$(jq -r --arg s "$sub" '[.resources[] | select(.type=="aws_route53_zone" and .name=="delegated") | .instances[] | select(.index_key==$s) | .attributes.name_servers] | flatten | length' "${TF_STATE}" 2>/dev/null || echo 0)
    if [[ "$n" == "4" ]]; then
      jq -r --arg s "$sub" '.resources[] | select(.type=="aws_route53_zone" and .name=="delegated") | .instances[] | select(.index_key==$s) | .attributes.name_servers[]' "${TF_STATE}"
      return 0
    fi
  fi
  echo "WARN: 無法自 terraform.tfstate 讀取 ${sub} 的 name_servers 順序；改用 WORKPKG-BB.md zone 表順序。" >&2
  echo "WARN: BB 順序未必與 Route53 實際 name_servers 順序一致，import key 索引請以 state／plan 覆核。" >&2
  line=$(grep -E "^\|[[:space:]]*${sub}\.${PARENT_DOMAIN}[[:space:]]*\|" "${BB_DOC}" | head -n1)
  awk -F'|' '{print $4}' <<<"$line" | tr '、' '\n' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' | grep -v '^$' || true
}

# 查詢 Cloudflare API（唯讀 GET）。$1=path（以 / 起頭）；成功時回響應 JSON。
# 需要 CLOUDFLARE_API_TOKEN（只從環境變數讀取，不寫檔、不回顯）。
cf_api_get() {
  local path="$1" resp ok
  if [[ -z "${CLOUDFLARE_API_TOKEN:-}" ]]; then
    echo "ERROR: 未設定 CLOUDFLARE_API_TOKEN（token 只從環境變數讀取，不寫入檔案）" >&2
    return 1
  fi
  if ! command -v curl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
    echo "ERROR: 查詢 Cloudflare API 需要 curl 與 jq" >&2
    return 1
  fi
  resp=$(curl -sS \
    -H "Authorization: Bearer ${CLOUDFLARE_API_TOKEN}" \
    -H "Content-Type: application/json" \
    "${CF_API_BASE}${path}") || {
    echo "ERROR: Cloudflare API 請求失敗：${path}" >&2
    return 1
  }
  ok=$(jq -r '.success // "invalid"' <<<"$resp" 2>/dev/null || echo "invalid")
  if [[ "$ok" != "true" ]]; then
    echo "ERROR: Cloudflare API 回應異常（success!=true）：${path}" >&2
    jq -r '.errors[]? | "  - code=\(.code): \(.message)"' <<<"$resp" 2>/dev/null >&2 || true
    return 1
  fi
  echo "$resp"
}

# ---------- 組出 terraform import 指令：Route 53 zones ＋ ACM ----------
# 注意（WORKPKG-GD 未解決事項 #1）：-var-file 必須放在 ADDR ID 之前，
# 否則 terraform import 失敗。
CMDS=()
CF_CMDS=()
for line in "${ZONE_LINES[@]}"; do
  label=$(awk -F'|' '{gsub(/^[[:space:]]+|[[:space:]]+$/,"",$2); print $2}' <<<"$line")
  label="${label%%.*}"
  zid=$(awk -F'|' '{gsub(/^[[:space:]]+|`|[[:space:]]+$/,"",$3); print $3}' <<<"$line")
  CMDS+=("terraform import -var-file=${VAR_FILE} 'aws_route53_zone.delegated[\"${label}\"]' ${zid}")
done
for line in "${CERT_LINES[@]}"; do
  domain=$(awk -F'|' '{gsub(/^[[:space:]]+|[[:space:]]+$/,"",$2); print $2}' <<<"$line")
  domain="${domain}.${PARENT_DOMAIN}"
  arn=$(awk -F'|' '{gsub(/^[[:space:]]+|`|[[:space:]]+$/,"",$3); print $3}' <<<"$line")
  CMDS+=("terraform import -var-file=${VAR_FILE} 'aws_acm_certificate.this[\"${domain}\"]' ${arn}")
  # WORKPKG-HG：aws_acm_certificate_validation 不支援 import（provider 5.100.0，
  # WORKPKG-GD #3／BL-067），已自收編清單排除；apply 時該資源會重新建立，屬預期。
done

# ---------- GQ：組出 Cloudflare 段指令 ----------
# 填入全域陣列 CF_CMDS。
# 有 CLOUDFLARE_API_TOKEN 時：執行期查 CF API 取真實 record id（唯讀 GET）。
# 無 token（僅 dry-run）：印出查詢指令，record id 以 <cf-record-id> 佔位。
build_cf_cmds() {
  CF_CMDS=()
  local have_token=0
  [[ -n "${CLOUDFLARE_API_TOKEN:-}" ]] && have_token=1

  local line fqdn sub idx want rid resp nfound
  local ns_list=()

  # ---- 12 筆 NS 委派（cloudflare_record.ns_delegation["<sub>|<0-3>"]）----
  for line in "${ZONE_LINES[@]}"; do
    fqdn=$(awk -F'|' '{gsub(/^[[:space:]]+|[[:space:]]+$/,"",$2); print $2}' <<<"$line")
    sub="${fqdn%%.*}"
    ns_list=()
    while IFS= read -r nsx; do ns_list+=("$nsx"); done < <(ns_order_for "$sub")
    if [[ ${#ns_list[@]} -ne 4 ]]; then
      echo "ERROR: ${sub} 解析到 ${#ns_list[@]} 個 NS（預期 4 個）" >&2
      return 1
    fi
    resp=""
    if [[ $have_token -eq 1 ]]; then
      resp=$(cf_api_get "/zones/${CF_ZONE_ID}/dns_records?type=NS&name=${fqdn}&per_page=100") || return 1
      nfound=$(jq -r '.result | length' <<<"$resp")
      if [[ "$nfound" != "4" ]]; then
        echo "WARN: CF API 對 ${fqdn} 回傳 ${nfound} 筆 NS（預期 4 筆）" >&2
      fi
    fi
    idx=0
    for want in "${ns_list[@]}"; do
      if [[ $have_token -eq 1 ]]; then
        # 以 NS 主機名（去尾點、不分大小寫）比對 CF 記錄 content，取 record id
        rid=$(jq -r --arg c "$want" '[.result[] | select(((.content | rtrimstr(".")) | ascii_downcase) == (($c | rtrimstr(".")) | ascii_downcase))] | (.[0].id // "")' <<<"$resp")
        if [[ -z "$rid" ]]; then
          echo "ERROR: CF API 查無 ${fqdn} 的 NS 記錄 ${want}（無法取得 record id）" >&2
          return 1
        fi
      else
        rid="<cf-record-id>"
      fi
      # WORKPKG-UA1 修正：cloudflare provider 的 import ID 格式為
      # 「zoneID/recordID」（BL-066 同類缺陷；只給 recordID 會回
      # invalid id ... should be in format "zoneID/recordID"）。
      CF_CMDS+=("terraform import -var-file=${VAR_FILE} 'cloudflare_record.ns_delegation[\"${sub}|${idx}\"]' ${CF_ZONE_ID}/${rid}")
      idx=$((idx + 1))
    done
  done

  # ---- 2 筆 ACM 驗證 CNAME（cloudflare_record.acm_validation["<憑證主網域>|<驗證記錄名>"]）----
  for line in "${CF_VALIDATION_LINES[@]}"; do
    local rec_name label cert_domain key
    rec_name=$(grep -oE '`_[0-9a-f]{32}\.[a-z]+`' <<<"$line" | head -n1 | tr -d '`')
    label="${rec_name#*.}"
    cert_domain=$(cert_domain_for_label "$label") || {
      echo "ERROR: 無法由驗證記錄 ${rec_name} 判定所屬憑證（BB 憑證表找不到 ${label}.${PARENT_DOMAIN}）" >&2
      return 1
    }
    # main.tf local.acm_validation key＝"<憑證主網域>|<dvo.domain_name>"
    key="${cert_domain}|${label}.${PARENT_DOMAIN}"
    if [[ $have_token -eq 1 ]]; then
      resp=$(cf_api_get "/zones/${CF_ZONE_ID}/dns_records?type=CNAME&name=${rec_name}.${PARENT_DOMAIN}&per_page=10") || return 1
      nfound=$(jq -r '.result | length' <<<"$resp")
      rid=$(jq -r '(.result[0].id // "")' <<<"$resp")
      if [[ "$nfound" != "1" || -z "$rid" ]]; then
        echo "ERROR: CF API 查 ${rec_name}.${PARENT_DOMAIN} 回傳 ${nfound} 筆（預期 1 筆）" >&2
        return 1
      fi
    else
      rid="<cf-record-id>"
    fi
    # WORKPKG-UA1 修正：import ID 格式「zoneID/recordID」（同 ns_delegation 段）。
    CF_CMDS+=("terraform import -var-file=${VAR_FILE} 'cloudflare_record.acm_validation[\"${key}\"]' ${CF_ZONE_ID}/${rid}")
  done
}

# 解析 Cloudflare 段指令：dry-run 與 execute 都先解析一次供印出；execute
# 另於 Phase 2（zone／憑證收編後）重新解析，以反映 state 的實際順序。
if [[ ${SKIP_CF} -eq 0 ]]; then
  if [[ ${EXECUTE} -eq 1 && -z "${CLOUDFLARE_API_TOKEN:-}" ]]; then
    echo "ERROR: --execute 需要 CLOUDFLARE_API_TOKEN 環境變數（查詢 Cloudflare record id、" >&2
    echo "       並供 terraform cloudflare provider 使用）；只想收編 Route 53 zone 與 ACM" >&2
    echo "       憑證請加 --no-cf。" >&2
    exit 1
  fi
  build_cf_cmds || exit 1
fi

# ---------- 輸出 ----------
echo "== WORKPKG-EJ/GQ import 收編指令 =="
echo "資料來源：docs/WORKPKG-BB.md（Route 53 zone ×3、ACM 憑證 ×2＋驗證狀態 ×2"
if [[ ${SKIP_CF} -eq 0 ]]; then
  echo "         ；GQ：Cloudflare NS 委派 ×12＋ACM 驗證 CNAME ×2，CF zone id=${CF_ZONE_ID}）"
else
  echo "         ；--no-cf：跳過 Cloudflare 段）"
fi
if [[ ${EXECUTE} -eq 1 ]]; then
  echo "模式：EXECUTE（實際執行 terraform import）"
else
  echo "模式：DRY-RUN（預設，只印指令；有 CLOUDFLARE_API_TOKEN 時會唯讀查詢 CF API 解析真實 record id）"
fi
echo

echo "-- Route 53 zones 與 ACM 憑證（${#CMDS[@]} 條）--"
for cmd in "${CMDS[@]}"; do
  if [[ ${EXECUTE} -eq 1 ]]; then echo "$cmd"; else echo "[DRY-RUN] $cmd"; fi
done
echo

if [[ ${SKIP_CF} -eq 0 ]]; then
  echo "-- Cloudflare NS 委派＋ACM 驗證 CNAME（${#CF_CMDS[@]} 條，WORKPKG-GQ 新增）--"
  if [[ -z "${CLOUDFLARE_API_TOKEN:-}" && ${EXECUTE} -eq 0 ]]; then
    echo "# CLOUDFLARE_API_TOKEN 未設定：以下 record id 為 <cf-record-id> 佔位。"
    echo "# 設定 token 後重跑本腳本（唯讀 GET，不做任何寫入）即解析真實 id。查詢指令："
    for line in "${ZONE_LINES[@]}"; do
      fqdn=$(awk -F'|' '{gsub(/^[[:space:]]+|[[:space:]]+$/,"",$2); print $2}' <<<"$line")
      echo "#   curl -sS -H \"Authorization: Bearer \$CLOUDFLARE_API_TOKEN\" \"${CF_API_BASE}/zones/${CF_ZONE_ID}/dns_records?type=NS&name=${fqdn}\""
    done
    for line in "${CF_VALIDATION_LINES[@]}"; do
      rec_name=$(grep -oE '`_[0-9a-f]{32}\.[a-z]+`' <<<"$line" | head -n1 | tr -d '`')
      echo "#   curl -sS -H \"Authorization: Bearer \$CLOUDFLARE_API_TOKEN\" \"${CF_API_BASE}/zones/${CF_ZONE_ID}/dns_records?type=CNAME&name=${rec_name}.${PARENT_DOMAIN}\""
    done
  fi
  for cmd in "${CF_CMDS[@]}"; do
    if [[ ${EXECUTE} -eq 1 ]]; then echo "$cmd"; else echo "[DRY-RUN] $cmd"; fi
  done
  echo
fi

# ---------- 執行 ----------
if [[ ${EXECUTE} -eq 1 ]]; then
  if ! command -v terraform >/dev/null 2>&1; then
    echo "ERROR: PATH 中找不到 terraform 指令" >&2
    exit 1
  fi
  if [[ ! -d "${TF_DIR}/.terraform" ]]; then
    echo "ERROR: ${TF_DIR} 尚未初始化，請先 terraform init" >&2
    exit 1
  fi
  cd "${TF_DIR}"
  if [[ -n "${CLOUDFLARE_API_TOKEN:-}" ]]; then
    # 供 terraform cloudflare provider 使用（僅記憶體；不寫檔、不回顯）
    export TF_VAR_cloudflare_api_token="${CLOUDFLARE_API_TOKEN}"
  fi

  ok=*** fail=0
  run_one() {
    echo "+ $1"
    if eval "$1"; then
      ok=***
    else
      fail=$((fail + 1))
      echo "WARN: 指令失敗（繼續後續）：$1" >&2
    fi
  }

  echo "== Phase 1：Route 53 zones 與 ACM 憑證 =="
  for cmd in "${CMDS[@]}"; do run_one "$cmd"; done
  echo

  if [[ ${SKIP_CF} -eq 0 ]]; then
    echo "== Phase 2：Cloudflare NS 委派＋ACM 驗證 CNAME =="
    # Phase 1 後重新解析：terraform.tfstate 已含 zone／憑證，name_servers 與
    # domain_validation_options 順序以實際 state 為準（WORKPKG-GD #2：for_each
    # 取資源 computed 屬性，部分 state 下 Terraform 會拒收，故須在 zone／憑證
    # 收編完成後才 import Cloudflare 記錄）。
    build_cf_cmds || exit 1
    for cmd in "${CF_CMDS[@]}"; do run_one "$cmd"; done
    echo
  fi

  echo "== 完成：成功 ${ok} 條、失敗 ${fail} 條 =="
  if [[ ${fail} -gt 0 ]]; then
    echo "NOTE: 有指令失敗；aws_acm_certificate_validation 已排除於收編清單（WORKPKG-HG，BL-067）。" >&2
    echo "      請以 terraform plan -var-file=${VAR_FILE} 驗證差異。" >&2
    exit 1
  fi
else
  echo "== Dry-run 完成：以上為將執行的指令（未執行任何寫入）=="
  echo "下一步（--execute 前）："
  echo "  1. 確認 ${TF_DIR} 已完成 terraform init（.terraform/ 存在）"
  if [[ ${SKIP_CF} -eq 0 ]]; then
    echo "  2. 設定環境變數 CLOUDFLARE_API_TOKEN（只經環境變數，勿寫入檔案；"
    echo "     execute 模式會自動匯出 TF_VAR_cloudflare_api_token 供 provider 使用）"
  else
    echo "  2. （--no-cf：不需要 Cloudflare token）"
  fi
  echo "  3. bash import.sh --execute"
  echo "  4. terraform plan -var-file=${VAR_FILE} 確認差異收斂"
  echo
  echo "已知限制（WORKPKG-GD／HG）："
  echo "  - aws_acm_certificate_validation 不支援 import（#3／BL-067），已排除於收編清單（WORKPKG-HG）"
  echo "  - for_each 取資源 computed 屬性，Cloudflare 記錄須在 zone／憑證收編後 import（#2）"
  echo "  - apps 憑證的 Route 53 驗證 CNAME（_b9f6...apps）與模組重複記錄瑕疵（#5）不在本腳本範圍"
fi