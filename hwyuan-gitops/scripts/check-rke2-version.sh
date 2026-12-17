#!/usr/bin/env bash
# 任務 2.2（WORKPKG-NX 新增）：RKE2 版本鎖檢查。
# DoD：版本鎖在 GitOps（versions-configmap＋plan 引用）；CI 檢查只能逐 minor 往上升、
#      不得降版（規則原本只寫在 versions-configmap.yaml 註解，未實作——本腳本補齊）。
#
# 檢查三件事：
#   1. versions-configmap.yaml 的 RKE2_VERSION 存在且格式正確（vMAJOR.MINOR.PATCH+rke2rN）。
#   2. 一致性：plan-server／plan-agent 的 spec.plan.version 與 INSTALL_RKE2_VERSION env
#      皆須與版本鎖一致（升級只改一處的契約）。
#   3. 單調性（與上一個版本比較）：
#      - minor 只可持平或 +1（不得跳級）；
#      - 同 minor：patch 不得下降；
#      - 不得降版（含跨 minor 降版）；major 變動需人工審查（直接_fail）。
#
# 用法：
#   check-rke2-version.sh                 # 自動探索前版：CI push 用 github.event.before、
#                                         # PR 用 origin/$GITHUB_BASE_REF、否則 HEAD~1；
#                                         # 皆無（首次提交）→ 跳過單調性檢查（仍做 1、2）。
#   check-rke2-version.sh <前版號>        # 明確指定前版（本地測試用）。
# 出口碼：0＝通過；1＝失敗。
# 依赖：bash、sed、awk、grep、git（單調性檢查需要；無 git 時自動跳過第 3 項）。

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

LOCK_FILE="platform/system-upgrade-controller/versions-configmap.yaml"
SERVER_PLAN="platform/system-upgrade-controller/plan-server.yaml"
AGENT_PLAN="platform/system-upgrade-controller/plan-agent.yaml"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "OK:   $*"; }

VER_RE='^v[0-9]+\.[0-9]+\.[0-9]+\+rke2r[0-9]+$'

# 取值工具：去掉 key: 前綴後，移除引號、行尾註解（# 起）、尾隨空白。
# （plan 檔的 env value 無引號、configmap/plan version 有引號＋行尾註解，兩式皆須兼容；
#   不用 awk——部分環境为 mawk，不支援 [[:space:]] POSIX class。）
normalize() { sed 's/"//g' | sed 's/[[:space:]]#.*$//' | sed 's/[[:space:]]*$//'; }
get_val() { sed -n "s/^[[:space:]]*$2:[[:space:]]*//p" "$1" | head -1 | normalize; }

# --- 1) 目前鎖版本：存在且格式正確 -------------------------------------------
CURRENT="$(get_val "$LOCK_FILE" RKE2_VERSION)"
[ -n "$CURRENT" ] || fail "無法自 $LOCK_FILE 取出 RKE2_VERSION"
echo "$CURRENT" | grep -qE "$VER_RE" || fail "版本格式不符（期望 vMAJOR.MINOR.PATCH+rke2rN）：$CURRENT"
ok "版本鎖：$CURRENT"

# --- 2) 一致性：server/agent plan 與鎖一致 ------------------------------------
plan_version() { get_val "$1" version; }
# sed 的 n 指令取 name: INSTALL_RKE2_VERSION 的下一行（value: ...）。
env_version() { sed -n '/name:[[:space:]]*INSTALL_RKE2_VERSION/{n;s/^[[:space:]]*value:[[:space:]]*//p;}' "$1" | head -1 | normalize; }
for f in "$SERVER_PLAN" "$AGENT_PLAN"; do
  [ -f "$f" ] || fail "缺少 $f"
  pv="$(plan_version "$f")"
  ev="$(env_version "$f")"
  [ -n "$pv" ] || fail "$f 無法取出 spec.plan.version"
  [ -n "$ev" ] || fail "$f 無法取出 INSTALL_RKE2_VERSION env value"
  [ "$pv" = "$CURRENT" ] || fail "$f version（$pv）與版本鎖（$CURRENT）不一致"
  [ "$ev" = "$CURRENT" ] || fail "$f INSTALL_RKE2_VERSION（$ev）與版本鎖（$CURRENT）不一致"
  ok "$f 版本與鎖一致（version=$pv, env=$ev）"
done

# --- 3) 單調性：逐 minor 上升、不得降版 ---------------------------------------
major_of() { local s="${1#v}"; s="${s%%+*}"; echo "$s" | cut -d. -f1; }
minor_of() { local s="${1#v}"; s="${s%%+*}"; echo "$s" | cut -d. -f2; }
patch_of() { local s="${1#v}"; s="${s%%+*}"; echo "$s" | cut -d. -f3; }
extract_from_stream() { sed -n 's/^[[:space:]]*RKE2_VERSION:[[:space:]]*//p' | head -1 | normalize; }

PREV="${1:-}"
if [ -z "$PREV" ] && command -v git >/dev/null 2>&1 && git rev-parse --git-dir >/dev/null 2>&1; then
  # CI push：github.event.before（checkout fetch-depth: 0 時可用）
  if [ -n "${GITHUB_EVENT_BEFORE:-}" ] && [ "${GITHUB_EVENT_BEFORE}" != "0000000000000000000000000000000000000000" ]; then
    PREV="$(git show "${GITHUB_EVENT_BEFORE}:${LOCK_FILE}" 2>/dev/null | extract_from_stream || true)"
  fi
  # PR：base 分支
  if [ -z "$PREV" ] && [ -n "${GITHUB_BASE_REF:-}" ]; then
    PREV="$(git show "origin/${GITHUB_BASE_REF}:${LOCK_FILE}" 2>/dev/null | extract_from_stream || true)"
  fi
  # 本地／其他：上一個 commit 的內容
  if [ -z "$PREV" ]; then
    PREV="$(git show "HEAD~1:${LOCK_FILE}" 2>/dev/null | extract_from_stream || true)"
  fi
fi

if [ -z "$PREV" ]; then
  ok "查無前版（首次提交或無 git history），跳過單調性檢查"
  exit 0
fi
echo "$PREV" | grep -qE "$VER_RE" || fail "前版格式不符：$PREV"

nM="$(major_of "$CURRENT")"; oM="$(major_of "$PREV")"
nm="$(minor_of "$CURRENT")"; om="$(minor_of "$PREV")"
np="$(patch_of "$CURRENT")"; op="$(patch_of "$PREV")"

[ "$nM" = "$oM" ] || fail "major 版本變動（$PREV → $CURRENT）：不在逐 minor 升版規則內，需人工審查"

diff=$((nm - om))
if [ "$diff" -lt 0 ]; then
  fail "降版：$PREV → $CURRENT（DoD：不得降版）"
elif [ "$diff" -gt 1 ]; then
  fail "跳級升版：$PREV → $CURRENT（DoD：只能逐 minor 往上升，一次 +1）"
elif [ "$diff" -eq 0 ] && [ "$np" -lt "$op" ]; then
  fail "同 minor 內 patch 下降：$PREV → $CURRENT"
else
  ok "單調性通過：$PREV → $CURRENT（minor 差=$diff）"
fi
