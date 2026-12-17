# VERIFY-UNITTEST — generic-app helm-unittest 快照測試

## 結論

1.21 DoD 的「helm template 快照測試」已補上並持續扩充：`tests/` 下 10 個 helm-unittest
測試檔、16 個 suite，共 59 個測試案例、5 份快照斷言，**全部通過**。
WORKPKG-LT（IE 集群實測 6 bug 修正）新增 7 個回規案例（volname_test.yaml 3、job_test.yaml 3、
dind_test.yaml 1），並更新 statefulset_test.yaml 的 seed initContainer 斷言。
WORKPKG-NC（2026-12-16）新增 2 個 Windows healthcheck wrapper 案例（windows_test.yaml：
CMD-SHELL→powershell -Command、CMD→直接 exec），總數 57→59。

## 環境

- helm：v4.3.3（`~/.local/bin/helm`）
- plugin：helm-unittest 1.3.0（`helm plugin install https://github.com/helm-unittest/helm-unittest --verify=false` 安裝成功，與 helm 4 相容）

## 測試檔

| 檔案 | 涵蓋 | 案例數 |
|---|---|---|
| `tests/deployment_test.yaml` | Deployment 渲染條件（service/interactive/job/persistent）、replicas、rolling update 預設 | 8 |
| `tests/hpa_test.yaml` | autoscaling/v2 HPA 渲染、cpu/memory 指標、scaleTargetRef（Deployment vs StatefulSet） | 5 |
| `tests/statefulset_test.yaml` | persistent 卷 → StatefulSet＋volumeClaimTemplates、volume-seed initContainer（guard/root/lost+found 清理，BUG-IE-2/3/4 回規）、size/storageClass 預設 | 5 |
| `tests/dind_test.yaml` | `runOptions.dockerSocket: true` → dind sidecar（unix socket、privileged、無 TCP 埠、`DOCKER_TLS_CERTDIR=""` BUG-IE-5 回規）、DOCKER_HOST env、dind-socket 卷、`tag` 預設 `27-dind`、runtimeClassName × dind | 8 |
| `tests/volname_test.yaml` | **WORKPKG-LT 新增**：BUG-IE-1 回規—卷 path 含底線／大寫 → RFC 1123 合法卷名（statefulset volumeClaimTemplates、显式 name 優先） | 3 |
| `tests/job_test.yaml` | **WORKPKG-LT 新增**：BUG-IE-1 回規—job 模式獨立 PVC 名／claimName（pvc.yaml、job.yaml）；BUG-IE-3 guard 渲染 | 3 |
| `tests/ingress_test.yaml` | IngressRoute／ServersTransport（1.24：後端協定、timeouts、Host 規則、no-tpl）＋負面案例 | 6 |
| `tests/network_test.yaml` | 1.24 網路：expose tcp/udp → ClusterIP Service＋入站 NetworkPolicy＋負面案例 | 6 |
| `tests/rebalance_test.yaml` | 1.52 rebalance 搬移標籤（Deployment／StatefulSet／Job） | 4 |
| `tests/windows_test.yaml` | 2.19 Windows 模式（os.name／RuntimeClass／toleration／不產生 dind／deny 組合／healthcheck wrapper） | 11 |

快照檔自動生成於 `tests/__snapshot__/`（deployment、hpa、statefulset、dind 各一份）。

## WORKPKG-LT 回規映射（IE 集群實測 6 bug）

| Bug | 修法 | 回規測試 |
|---|---|---|
| BUG-IE-1 卷名底線（RFC 1123） | `volName` helper：`_`→`-`、小寫化 | `volname_test.yaml`（3）、`job_test.yaml` suite 1 |
| BUG-IE-2 postgres initdb `lost+found` | seed initContainer 新卷自動清理 lost+found | `statefulset_test.yaml` seed 斷言、`job_test.yaml` suite 2 |
| BUG-IE-3 job 模式無條件 seed | seed 指令加 `[ -d <path> ]` guard | `statefulset_test.yaml`、`job_test.yaml` suite 2 |
| BUG-IE-4 seed `cp -a` EPERM | seed initContainer `runAsUser: 0` | `statefulset_test.yaml`、`job_test.yaml` suite 2 |
| BUG-IE-5 dind 未設 `DOCKER_TLS_CERTDIR=""` | dind sidecar env 显式設空字串 | `dind_test.yaml`（1） |
| BUG-IE-6 Kata virtiofs unix socket | 文件層（README＋examples 註解）；修法需 owner 裁決 | —（無模板變更，见 WORKPKG-LT.md 未解決事項） |

## 實際執行輸出

```
$ helm unittest charts/generic-app

Charts:      1 passed, 1 total
Test Suites: 16 passed, 16 total
Tests:       59 passed, 59 total
Snapshot:    5 passed, 5 total
Time:        ~420ms
```

（16 個 suite 全 PASS明細略；完整輸出以實際執行為準。）

## 重現方式

```bash
export PATH=$HOME/.local/bin:$PATH
helm plugin install https://github.com/helm-unittest/helm-unittest --verify=false   # 僅首次
cd hwyuan-charts && helm unittest charts/generic-app
```

## 備註

- 初版 dind 測試用 `lengthEqual: count: 0` 斷言「無 TCP 埠」失敗（dind 容器根本沒有 `ports` 欄位，非空清單），已改用 `isNull`。
- WORKPKG-LT 踩坑：helm-unittest 測試檔中 `value: |` 块標量若位於**檔尾且無尾換行**，解析結果會少一個 `\n`，與模板渲染值（`|` clip 保留尾換行）不相等 → 測試檔結尾必須有換行。
- seed 指令為 YAML 块標量多行腳本；断言時用 `equal` ＋ 完整字串（含尾換行），比片段比對更严格。