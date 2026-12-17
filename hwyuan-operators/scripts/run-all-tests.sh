#!/usr/bin/env bash
# hwyuan-operators — 一鍵跑全部元件測試（與 Makefile 同邏輯）
#
# 用法: ./scripts/run-all-tests.sh [py|go|all]   （預設 all）
#   py   逐 Python 元件目錄 cd 進去除 pytest
#   go   go test ./...（repo 根為單一 module）
#
# 可用環境變數 PYTEST / GO 指定指令；未指定時自動偵測。
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Go 元件：node-attestor、compose-converter（同一 go.mod，go test ./... 即涵蓋）
# Python 元件：以下 12 個目錄，各自含 pyproject.toml（pythonpath=["."]）
PY_COMPONENTS=(
  image-inspector
  image-importer
  compose-normalizer
  tcp-gateway
  billing-worker
  node-broker
  dispatch-engine
  docker-run-parser
  abuse-worker
  app-reconciler
  plan-controller
  tenant-backup-api
)

detect_pytest() {
  if [ -n "${PYTEST:-}" ] && command -v "${PYTEST%% *}" >/dev/null 2>&1; then
    printf '%s' "$PYTEST"; return 0
  fi
  if command -v pytest >/dev/null 2>&1; then
    printf 'pytest'; return 0
  fi
  if python3 -m pytest --version >/dev/null 2>&1; then
    printf 'python3 -m pytest'; return 0
  fi
  return 1
}

detect_go() {
  if command -v go >/dev/null 2>&1; then command -v go; return 0; fi
  if [ -x /usr/local/go/bin/go ]; then printf '/usr/local/go/bin/go'; return 0; fi
  return 1
}

run_py() {
  local pt failed=0 d
  pt="$(detect_pytest)" || { echo "ERROR: pytest not found（可用 PYTEST 環境變數指定）"; return 1; }
  for d in "${PY_COMPONENTS[@]}"; do
    echo ""
    echo "==> [$d] pytest"
    if (cd "$d" && $pt -q); then
      echo "==> [$d] PASS"
    else
      echo "==> [$d] FAIL"
      failed=1
    fi
  done
  echo ""
  if [ "$failed" -ne 0 ]; then
    echo "RESULT: some Python component tests FAILED"
    return 1
  fi
  echo "RESULT: all Python component tests PASSED"
}

run_go() {
  local go
  go="$(detect_go)" || { echo "ERROR: go not found"; return 1; }
  echo ""
  echo "==> [go] $($go version)"
  (cd "$REPO_ROOT" && "$go" test ./...)
}

target="${1:-all}"
case "$target" in
  py) run_py ;;
  go) run_go ;;
  all)
    rc=0
    run_py || rc=1
    run_go || rc=1
    echo ""
    if [ "$rc" -eq 0 ]; then echo "RESULT: ALL TESTS PASSED"; \
    else echo "RESULT: SOME TESTS FAILED"; fi
    exit "$rc"
    ;;
  *)
    echo "用法: $0 [py|go|all]" >&2
    exit 2
    ;;
esac
