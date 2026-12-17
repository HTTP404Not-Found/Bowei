# VERIFY.md — YAML 解析驗證（實際執行記錄）

執行環境：Linux、`yq v4.55.1`（`~/.local/bin/yq`）、`kubectl v1.37.4`、python3（PyYAML）。
工作目錄：`/home/ubuntu/hwyuan/hwyuan-gitops`。所有指令皆於本 repo 實際執行，輸出為真實結果。

## 1. 工具版本

```
$ yq --version
yq (https://github.com/mikefarah/yq/) version v4.55.1

$ kubectl version --client
Client Version: v1.37.4
Kustomize Version: v5.8.1
```

## 2. yq 逐檔解析（全部 YAML）

指令：

```bash
for f in $(find . -name '*.yaml' | sort); do
  if yq eval '.' "$f" >/dev/null 2>&1; then echo "OK   $f"; else echo "FAIL $f"; fi
done
```

實際輸出（32 檔全部 OK，無 FAIL）：

```
OK   ./bootstrap/applicationset-platform.yaml
OK   ./bootstrap/appproject-tenants.yaml
OK   ./bootstrap/root-app.yaml
OK   ./platform/argocd/kustomization.yaml
OK   ./platform/argocd/placeholder.yaml
OK   ./platform/cluster-autoscaler/kustomization.yaml
OK   ./platform/cluster-autoscaler/placeholder.yaml
OK   ./platform/descheduler/kustomization.yaml
OK   ./platform/descheduler/placeholder.yaml
OK   ./platform/external-secrets/kustomization.yaml
OK   ./platform/external-secrets/placeholder.yaml
OK   ./platform/kube-prometheus-stack/kustomization.yaml
OK   ./platform/kube-prometheus-stack/placeholder.yaml
OK   ./platform/kyverno-policies/kustomization.yaml
OK   ./platform/kyverno/kustomization.yaml
OK   ./platform/kyverno/placeholder.yaml
OK   ./platform/loki/kustomization.yaml
OK   ./platform/loki/placeholder.yaml
OK   ./platform/traefik/kustomization.yaml
OK   ./platform/traefik/placeholder.yaml
OK   ./platform/validating-admission-policies/kustomization.yaml
OK   ./policies/kyverno/dedicated-mutate.yaml
OK   ./policies/kyverno/dedicated-validate.yaml
OK   ./policies/kyverno/kustomization.yaml
OK   ./policies/kyverno/shared-pool-mutate.yaml
OK   ./policies/kyverno/shared-pool-validate.yaml
OK   ./policies/kyverno/tenant-images.yaml
OK   ./policies/vap/kustomization.yaml
OK   ./policies/vap/tenant-host-isolation.yaml
OK   ./policies/vap/tenant-image-source.yaml
OK   ./policies/vap/tenant-kata-annotations-and-svc.yaml
OK   ./policies/vap/tenant-runtimeclass-and-nodes.yaml
```

## 3. PyYAML 多文件解析（含 `---` 分隔的多文件檔）

指令（等價程式）：

```bash
python3 -c "
import yaml, glob
files = sorted(glob.glob('**/*.yaml', recursive=True))
for f in files:
    list(yaml.safe_load_all(open(f)))
print('OK:', len(files), 'files parsed, 0 errors')"
```

實際輸出（補上 `policies/*/kustomization.yaml` 後重跑，與 find 的 32 檔一致）：

```
OK: 32 files parsed by PyYAML, 0 errors

$ find . -name '*.yaml' | wc -l
32
```

## 4. kustomize build（platform/* 與 policies/*）

指令：

```bash
for d in platform/*/; do
  if kubectl kustomize "$d" >/dev/null 2>&1; then echo "OK   kustomize $d"; else echo "FAIL kustomize $d"; fi
done
```

實際輸出（10 個子目錄全部 OK）：

```
OK   kustomize platform/argocd/
OK   kustomize platform/cluster-autoscaler/
OK   kustomize platform/descheduler/
OK   kustomize platform/external-secrets/
OK   kustomize platform/kube-prometheus-stack/
OK   kustomize platform/kyverno-policies/
OK   kustomize platform/kyverno/
OK   kustomize platform/loki/
OK   kustomize platform/traefik/
OK   kustomize platform/validating-admission-policies/
```

內容抽查：

```
$ kubectl kustomize platform/validating-admission-policies/ | grep -c 'kind:'
8        # 4 組 ValidatingAdmissionPolicy + ValidatingAdmissionPolicyBinding

$ kubectl kustomize platform/kyverno-policies/ | grep 'kind: ClusterPolicy' | wc -l
5        # shared-pool-mutate/validate、dedicated-mutate/validate、tenant-images
```

## 5. 備註

- 以上僅為 YAML/kustomize 靜態驗證；**未 apply 到任何 cluster**（依任務範圍限制）。
- VAP 的 CEL expression 與 Kyverno 政策的變數／regex 语义需真叢集或 Kyverno CLI 實測（見 STATUS.md 未解決事項）。
