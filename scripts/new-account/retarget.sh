#!/usr/bin/env bash
# 把 repo 內「舊 Lab 帳號專屬值」換成新帳號的值。預設 dry-run，只列出會改的檔；加 --apply 才真的改。
# 用法：scripts/new-account/retarget.sh <repo-根目錄> [--apply]   （config.env 需先準備好）
# 會處理：帳號 ID、region（僅 ECR／ARN 形式）、Cognito 池／client ID、Route53 zone ID。
# 不處理：映像 digest（@sha256:…）——新帳號 ECR 裡沒有這些 digest，需重 build 後用新 digest 回填
#         （見 docs/NEW-ACCOUNT-REBUILD-RUNBOOK.md §9）；本腳本只會列出殘留清單。
set -euo pipefail
ROOT="${1:?用法: retarget.sh <repo-根目錄> [--apply]}"; APPLY="${2:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "${CONFIG:-$HERE/config.env}"

OLD_ACCOUNT=175827184138
OLD_REGION=us-west-2
OLD_TENANT_POOL=us-west-2_XAPWZNwj1
OLD_OPERATOR_POOL=us-west-2_zc4kk53iw
OLD_TENANT_CLIENT=43imsqu445q9202lagpnidgnu1
OLD_ZONE=Z02622313PJERHS2R12NW

# 組 sed 規則（順序：先換 Cognito 池，再換帳號，再換 ECR／ARN 內的 region）
RULES=()
[ -n "${NEW_TENANT_POOL_ID:-}" ]   && RULES+=("s#${OLD_TENANT_POOL}#${NEW_TENANT_POOL_ID}#g")
[ -n "${NEW_OPERATOR_POOL_ID:-}" ] && RULES+=("s#${OLD_OPERATOR_POOL}#${NEW_OPERATOR_POOL_ID}#g")
[ -n "${NEW_TENANT_CLIENT_ID:-}" ] && RULES+=("s#${OLD_TENANT_CLIENT}#${NEW_TENANT_CLIENT_ID}#g")
[ -n "${NEW_ROUTE53_ZONE_ID:-}" ]  && RULES+=("s#${OLD_ZONE}#${NEW_ROUTE53_ZONE_ID}#g")
RULES+=("s#${OLD_ACCOUNT}#${NEW_ACCOUNT_ID}#g")
if [ "${NEW_REGION}" != "${OLD_REGION}" ]; then
  RULES+=("s#\.ecr\.${OLD_REGION}\.#.ecr.${NEW_REGION}.#g" "s#arn:aws:\([a-z0-9-]*\):${OLD_REGION}:#arn:aws:\1:${NEW_REGION}:#g")
fi

# 只處理部署／程式設定；文件(docs/lab/archive)是舊帳號歷史記錄，不動
mapfile -t FILES < <(cd "$ROOT" && grep -rIlE "${OLD_ACCOUNT}|${OLD_TENANT_POOL}|${OLD_OPERATOR_POOL}|${OLD_TENANT_CLIENT}|${OLD_ZONE}" . \
  --exclude-dir=.git --exclude-dir=docs --exclude-dir=lab --exclude-dir=archive --exclude-dir=new-account --exclude-dir=node_modules \
  --exclude="*.md" --exclude-dir=tests --exclude-dir=__pycache__ || true)

echo "將處理 ${#FILES[@]} 個檔案："; printf '  %s\n' "${FILES[@]}"
if [ "$APPLY" = "--apply" ]; then
  for f in "${FILES[@]}"; do
    args=(); for r in "${RULES[@]}"; do args+=(-e "$r"); done
    sed -i "${args[@]}" "$ROOT/$f"
  done
  echo "✔ 已套用。"
else
  echo "（dry-run；確認後加 --apply）"
fi
echo; echo "── 仍需手動處理的映像 digest 殘留（新 ECR 沒有這些 digest）──"
(cd "$ROOT" && grep -rIn "dkr\.ecr\..*@sha256:" . --exclude-dir=.git --exclude-dir=docs --exclude-dir=lab --exclude-dir=archive --exclude-dir=tests --exclude="*.md" | cut -c1-140) || true
