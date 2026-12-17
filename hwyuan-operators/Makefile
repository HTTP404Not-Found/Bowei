# hwyuan-operators — 一鍵跑全部元件測試
#
# Targets:
#   make test     全部執行（Python + Go）
#   make test-py  逐 Python 元件目錄 cd 進去除 pytest
#   make test-go  go test ./...（repo 根為單一 module，涵蓋 node-attestor、compose-converter）
#
# 變數（可用環境變數或列上變數覆寫）:
#   PYTEST  pytest 指令（預設自動偵測：pytest → python3 -m pytest）
#   GO      go 指令（預設自動偵測：PATH → /usr/local/go/bin/go）

# Python 元件：以下 12 個目錄，各自含 pyproject.toml（pythonpath=["."]）
PY_COMPONENTS := image-inspector image-importer compose-normalizer tcp-gateway \
	billing-worker node-broker dispatch-engine docker-run-parser \
	abuse-worker app-reconciler plan-controller tenant-backup-api

PYTEST ?= $(shell command -v pytest >/dev/null 2>&1 && echo pytest || echo "python3 -m pytest")
GO ?= $(shell command -v go 2>/dev/null || echo /usr/local/go/bin/go)

.PHONY: test test-py test-go

test:
	@rc=0; \
	$(MAKE) --no-print-directory test-py || rc=1; \
	$(MAKE) --no-print-directory test-go || rc=1; \
	echo ""; \
	if [ $$rc -eq 0 ]; then echo "RESULT: ALL TESTS PASSED"; \
	else echo "RESULT: SOME TESTS FAILED"; fi; \
	exit $$rc

test-py:
	@failed=0; \
	for d in $(PY_COMPONENTS); do \
		echo ""; \
		echo "==> [$$d] pytest"; \
		if (cd $$d && $(PYTEST) -q); then \
			echo "==> [$$d] PASS"; \
		else \
			echo "==> [$$d] FAIL"; \
			failed=1; \
		fi; \
	done; \
	echo ""; \
	if [ $$failed -ne 0 ]; then \
		echo "RESULT: some Python component tests FAILED"; \
		exit 1; \
	else \
		echo "RESULT: all Python component tests PASSED"; \
	fi

test-go:
	@if [ ! -x "$(GO)" ]; then echo "ERROR: go not found ($(GO))"; exit 1; fi; \
	echo ""; \
	echo "==> [go] $$($(GO) version)"; \
	$(GO) test ./...
