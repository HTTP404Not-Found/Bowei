# VERIFY-ALL — 全 Repo 驗證指令集中清單

> 目的：一份可直接複製復跑的驗證指令清單，覆蓋 pytest、Go test、Helm、Kyverno、kustomize、Terraform、link-check、smoke.sh。
> 最近一次全量結果見 `docs/TEST-RUN-2026-12-16.md`（Python 355 passed、Go 29 passed、Kyverno 20 passed、Helm lint 3/3、kustomize 15/15）。
> 執行位置：`/home/ubuntu/hwyuan/`。所有指令均為唯讀驗證，不修改任何 code。

## 0. 環境前置

```bash
cd /home/ubuntu/hwyuan
export PATH="$HOME/.local/bin:/usr/local/go/bin:$PATH"   # helm/kyverno/kubectl 與 go
```

預期：`helm version`、`kyverno version`（注意不支援 `--version`）、`kubectl version --client`、`go version` 均有輸出。

## 1. pytest — Python 測試（backend + operators 九元件）

```bash
VENV=hwyuan-portal/backend/.venv/bin/python

# backend（預期：148 passed / 0 failed）
$VENV -m pytest -q hwyuan-portal/backend

# operators 九個元件（operators 根目錄的 go.mod 只管 Go；Python 測試統一用 backend venv 執行）
for d in abuse-worker app-reconciler billing-worker compose-normalizer \
         image-importer node-broker tcp-gateway dispatch-engine docker-run-parser; do
  echo "=== $d ==="
  (cd hwyuan-operators/$d && $VENV -m pytest -q)
done
```

預期：
- backend：`148 passed`（唯一 warning 為 starlette testclient 的套件層級 deprecation，非失敗）。
- 九元件合計：`207 passed / 0 failed`（28+14+13+26+29+22+15+30+30）。
- Python 總計：**355 passed / 0 failed**。

## 2. Go 測試（node-attestor、compose-converter）

```bash
cd hwyuan-operators
go test -count=1 -v ./node-attestor/... ./compose-converter/...
```

預期：29 個測試案例全數 PASS（node-attestor 18、compose-converter 11，含 testdata fixture），exit code 0。

## 3. Helm（lint + template examples）

```bash
cd /home/ubuntu/hwyuan
# lint 三個 chart
for c in generic-app stack tenant; do helm lint hwyuan-charts/$c; done

# template 各 chart 的 examples
helm template hwyuan-charts/generic-app/examples/basic.yaml
helm template hwyuan-charts/generic-app/examples/dind.yaml
helm template hwyuan-charts/generic-app/examples/job.yaml
helm template hwyuan-charts/generic-app/examples/persistent.yaml
helm template hwyuan-charts/generic-app/examples/windows.yaml
helm template hwyuan-charts/stack/examples/default.yaml
helm template hwyuan-charts/tenant/examples/default.yaml

# 預期負例（應失敗，rc=1）：stack cycle.yaml 設計上拒絕循環依賴
helm template hwyuan-charts/stack/examples/cycle.yaml; echo "rc=$?"
```

預期：
- lint：3 個 chart 全部 0 failed。
- template：basic 6 manifests、dind 1、job 2、persistent 3、windows 3、stack/default 14、tenant/default 5，全部 rc=0。
- `cycle.yaml`：**rc=1 為正確結果**（訊息應含「偵測到循環依賴」），非缺陷。

## 4. Kyverno policy tests

```bash
cd /home/ubuntu/hwyuan/hwyuan-gitops/policies/kyverno
for d in dedicated-mutate dedicated-validate shared-pool-mutate shared-pool-validate tenant-images; do
  echo "=== $d ==="
  kyverno test tests/$d/
done
```

預期：合計 **20 passed / 0 failed**（2+3+3+8+4），每組 exit code 0。

## 5. kustomize（platform 全部 15 目錄）

```bash
cd /home/ubuntu/hwyuan/hwyuan-gitops
fail=0
for d in platform/*/; do
  kubectl kustomize "$d" > /dev/null || { echo "FAIL $d"; fail=1; }
done
[ $fail -eq 0 ] && echo "ALL OK"
```

預期：15/15 目錄 rc=0，共約 34 resources（多為 placeholder Namespace）。任何 FAIL 需逐目錄檢查 `kustomization.yaml`。

## 6. Terraform validate

```bash
cd /home/ubuntu/hwyuan/hwyuan-infra/terraform
terraform -chdir=lab init -backend=false
terraform -chdir=lab validate
# modules 逐一 validate（無變數相依，可直接 validate）
for m in modules/*/; do
  echo "=== $m ==="
  terraform -chdir="$m" validate
done
```

預期：`Success! The configuration is valid.`，所有 module 通過；`init -backend=false` 只下載 provider schema，不接觸任何遠端 state、不使用任何金鑰。

## 7. Link check（文件引用檢查）

```bash
cd /home/ubuntu/hwyuan
python3 scripts/link-check.py
```

預期：掃描 `docs/` 與 `hwyuan-*/` 下所有 `*.md`，輸出寫入 `docs/LINK-CHECK.md`。存在既有無效引用屬文件債（2026-12-16 紀錄為 41 筆，多為指向外部 `hwyuan-cloud-plan-v0.11` 的引用）；新增引用不得造成無效數上升。

## 8. Smoke test（Lab 環境健康檢查，需網路可達）

```bash
cd /home/ubuntu/hwyuan/lab
bash smoke.sh
```

預期：唯讀檢查，不寫入任何資源。
- 4 節點 × 4 NodePort（30080/30081/30082/30090）HTTP 檢查，全部 `OK`（HTTP 2xx/3xx）。
- `kubectl get nodes` 成功，節點全部 Ready。
- Running pods 數量大於 0。
- 結尾顯示 `FAIL=0`（或等價的「全部通過」訊息）。若 Lab 環境已拆除或節點不可達，此項可略過，但需在報告註明原因。

## 9. 一鍵復跑順序建議

1. 第 0～2 節（本機測試，無需網路）。
2. 第 3～5 節（chart/policy/kustomize 靜態驗證）。
3. 第 6 節（terraform validate，需網路下載 provider）。
4. 第 7～8 節（文件與 Lab 環境）。

任何一步 FAIL：先對照 `docs/TEST-RUN-2026-12-16.md` 的基準數字，確認是回归还是既有已知問題（如 `cycle.yaml` 負例、link-check 既有 引用債），再決定是否修。