# WORKPKG-EK：修 CD 缺陷 — tenant chart LimitRange＋Kyverno tenant-images 佔位字放行

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 EK）
> 範圍：`hwyuan-charts/charts/tenant/`（缺陷 B）＋`hwyuan-gitops/policies/kyverno/tenant-images.yaml`（缺陷 C）＋本檔（新檔）
> 關聯：`docs/WORKPKG-CD.md`（缺陷 A／B／C）、`docs/WORKPKG-ED.md`（缺陷 A 已修）、`docs/WORKPKG-BC.md`（VAP 佔位字放行手法）、`docs/WORKPKG-AW.md`（stack chart 同根因問題 A）
> 衝突檢查：檢查時 `docs/WORKPKG-EK.md` 不存在；未刪除或搬移任何檔案（僅修改既有檔＋新增測試 fixture 目錄與本檔）。

## 1. 結論

1. **缺陷 A（GNP apiVersion）：已由 WORKPKG-ED 修复，本包仅確認**。
   `charts/tenant/values.yaml` 已有 `calicoGlobalPolicy.apiGroup`（預設 `projectcalico.org/v3`，canal 環境注入 `crd.projectcalico.org/v1`），模板以 `default` 过滤器回落；ED 的 3 個 apiGroup 測試仍在且通過。本包未改 GNP 模板。
2. **缺陷 B（LimitRange 巢狀渲染）：已修**。
   - `values.yaml`：`limitRange.default`／`defaultRequest` 改为扁平标量（`cpu`／`memory`），并加注释说明 API schema 约束。
   - `templates/_helpers.tpl`：新增 `tenant.flatResource`（与 stack chart 的 `stack.flatResource` 同手法，WORKPKG-AW 问题 A 的移植）：巢狀 `{requests, limits}` 旧写法会 defensively 展平（default 取 limits、defaultRequest 取 requests）；helm 深合并的 `null` 残留键剔除。
   - `templates/limitrange.yaml`：`default`／`defaultRequest` 改用 `tenant.flatResource` 渲染（prefer 分别为 `limits`／`requests`）。
   - 效果：預設渲染為 `default: {cpu: "1", memory: 1Gi}`、`defaultRequest: {cpu: 100m, memory: 128Mi}`——符合 `kubectl explain limits.spec.limits` 的扁平 `map[string]Quantity`，SSA 不再拒绝（CD §2 之错误形状消除）。
   - `tests/tenant_test.yaml`：原 1 個巢狀断言测试改为 4 個（flat 標量断言、不可含巢狀鍵回規、舊版巢狀向後相容展平、null 残留剔除）。
3. **缺陷 C（Kyverno tenant-images 佔位字）：已修（同 BC 的 VAP 手法）**。
   - 新增 CEL variable `ecrConfigured`：`!mirrorRe.contains('REPLACE_ACCOUNT') && !mirrorRe.contains('REPLACE_REGION')`；validation expression 加入 `!variables.ecrConfigured ||` 放行分支——佔位字未替换时政策等于未启用，t-* ns 不再被全拒（WORKPKG-CD 缺陷 C 的核心痛点）。
   - admin 把正則中的佔位字换成真实 account／region 后自动开始 enforcement，无需改政策档结构。
   - 与 BC 的 VAP（`tenant-image-source.yaml`）差异说明：VAP 用 paramKind ConfigMap 参数化；Kyverno ValidatingPolicy（policies.kyverno.io）无 paramKind 机制，故以正則字串本身的佔位字侦测为准（语义等价：未配置→放行）。
4. **验收全过**：
   - `helm unittest charts/tenant`：**27 passed／27 total**（ED 后基线 24；本包 LimitRange 测试 1→4）。
   - `helm unittest charts/generic-app`（50）与 `charts/stack`（26）不受影响、全过。
   - `helm lint charts/tenant --set tenant=alice`：0 failed。
   - `kyverno test`：七个测试目录全过，合计 **31 tests passed／0 failed**（原六目录 26＋新目录 5）。

## 2. 变更明细

| 檔案 | 變更 |
|---|---|
| `charts/tenant/values.yaml` | `limitRange.default`／`defaultRequest` 巢狀→扁平標量＋schema 註解 |
| `charts/tenant/templates/_helpers.tpl` | 新增 `tenant.flatResource` define（不改既有 define） |
| `charts/tenant/templates/limitrange.yaml` | `toYaml` → `tenant.flatResource`（prefer limits／requests）＋註解 |
| `charts/tenant/tests/tenant_test.yaml` | LimitRange 測試 1→4 個（flat 断言、無巢狀鍵回規、舊巢狀展平、null 殘留） |
| `hwyuan-gitops/policies/kyverno/tenant-images.yaml` | 新增 `ecrConfigured` variable＋放行分支＋修正註解（正則本體未改，佔位字保留供 admin 替换） |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images/kyverno-test.yaml` | 断言改为「佔位字状态全部放行」（4 項）；測試檔名 metadata 改 `tenant-images-placeholder` |
| `hwyuan-gitops/policies/kyverno/tests/tenant-images-configured/`（新目錄） | 「已配置状态」fixture：政策副本（佔位字→範例真实值 123456789012／ap-northeast-1）＋5 個資源＋kyverno-test.yaml，保留 DoD 1.18 的 enforcement 覆盖（无 digest／错前缀／佔位字映像被拒） |

未动：`resources-pass.yaml`／`resources-deny.yaml`（旧测试资源保留，作为佔位字状态的输入）、GNP 模板、kustomization.yaml（新目录是测试素材，不部署）。

## 3. 證據

```
$ helm unittest charts/tenant
Charts:      1 passed, 1 total
Tests:       27 passed, 27 total        # ED 后基线：24 passed

$ helm unittest charts/generic-app   → 50 passed, 50 total
$ helm unittest charts/stack         → 26 passed, 26 total

$ helm lint charts/tenant --set tenant=alice
1 chart(s) linted, 0 chart(s) failed

$ helm template t charts/tenant --set tenant=alice -s templates/limitrange.yaml
spec:
  limits:
    - type: Container
      default:
        cpu: "1"
        memory: 1Gi            ← 扁平（原缺陷：default.limits: {cpu, memory} 巢狀）
      defaultRequest:
        cpu: 100m
        memory: 128Mi

$ helm template t2 charts/tenant --set tenant=bob \
    --set limitRange.default.requests.cpu=250m --set limitRange.default.limits.cpu=2 \
    -s templates/limitrange.yaml        # 旧版巢狀注入 → 展平
      default:
        cpu: 2                     ← prefer "limits" 生效

$ cd hwyuan-gitops/policies/kyverno && for d in tests/*/; do kyverno test "$d" --remove-color; done
tests/dedicated-mutate/          2 passed / 0 failed
tests/dedicated-validate/        3 passed / 0 failed
tests/shared-pool-mutate/        3 passed / 0 failed
tests/shared-pool-validate/      8 passed / 0 failed
tests/tenant-images/             4 passed / 0 failed   ← 佔位字状态：全部放行
tests/tenant-images-configured/  5 passed / 0 failed   ← 已配置状态：enforcement（新）
tests/windows-validate/          6 passed / 0 failed
合計 31 passed / 0 failed
```

tenant-images-configured 的 5 个断言：`images-ok-mirror`（mirror 前缀＋digest，含 initContainers）pass、`images-ok-tenant`（tenants/<ns>/ 路径）pass、`deny-no-digest`（仅 tag）fail、`deny-bad-prefix`（evil.example.com）fail、`deny-placeholder-image`（REPLACE 佔位字映像）fail。

## 4. 未解決事項

1. **集群端未实测**：本包为 repo 端修复（helm unittest＋kyverno CLI）。CD 报告所述 SSA 拒绝与 t-* ns 全拒应在下次集群验证时复测（`helm install`＋建 pod）；本包工作无集群操作。
2. **ECR 真实值未填**：`tenant-images.yaml` 正則仍含佔位字（设计如此——放行守衛生效中）；admin 填入真实 account／region 后 enforcement 自动启用。VAP 侧参数 CM（`tenant-image-source-params`）同样待填（BC 未解決事項 1）。
3. **`KYVERNO-CLI-TESTS.md` 未更新**：该文档记载 tenant-images 为 4 tests（旧断言）；本包后 tenant-images 目录语义改为「佔位字状态」＋新增 configured 目录（5 tests）。属文档同步工作，不在本包范围【建议后续工作包处理】。
4. **Kyverno 与 VAP 双轨并存**：CD §4 观察到 VAP（in-tree）先于 Kyverno webhook 评估；本包只修 Kyverno 侧佔位字问题，VAP 侧已由 BC 修复，两侧放行语义现一致（未配置→放行）。
5. 【不确定】`policies.kyverno.io/v1alpha1` ValidatingPolicy 的 `variables` 在更高 Kyverno 版本（v1.20+）的相容性未核对；本集群 CLI 为 v1.19.2（KYVERNO-CLI-TESTS.md 记载）。
