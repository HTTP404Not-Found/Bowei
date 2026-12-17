# WORKPKG-LT：IE 集群實測 6 個 generic-app chart bug 修正（模板層＋回規 unittest）

- 日期：2026-12-16（Asia/Taipei）
- 上游：`docs/WORKPKG-IE.md`（1.21／1.21b／1.22／1.23 集群實測，BUG-IE-1..6）
- 範圍：`hwyuan-charts/charts/generic-app/`（templates／tests／examples／README／VERIFY-UNITTEST）＋本文件
- 原則：未刪除／搬移任何 repo 檔案（僅修改內容＋新增測試檔）；同一步驟失敗未超過 3 次；不寫入任何金鑰。
- 工具：helm `v4.3.3+gcd79a89`、helm-unittest `1.3.0`、docker（本機行為驗證用）

---

## 一、結論

IE 包的 6 個 bug 已全數處理：**5 個模板層修正＋1 個文件層处理（BUG-IE-6 需 owner 裁決）**，每項模板修正均補回規 unittest。

| Bug | 根因（IE 包认定） | 本包修法 | 層級 | 回規測試 |
|---|---|---|---|---|
| **BUG-IE-1** 卷名底線違反 RFC 1123 | `generic-app.volName` 只 `replace "/" "-"`，`/var/jenkins_home` → `var-jenkins_home` 遭 API 拒收 | helper 另將 `_` → `-` 並 `lower` 小寫化（RFC 1123 亦禁大寫；原本含大寫的路徑必然被 API 拒，無向後相容問題）。显式 `volumes[].name` 仍優先 | 模板 | `tests/volname_test.yaml`（3 案例：底線、显式 name 優先、大寫）、`tests/job_test.yaml` suite 1（PVC 名／claimName） |
| **BUG-IE-2** postgres initdb 拒 `lost+found` | EBS gp3 `mkfs.ext4` 於 PVC 根建 `lost+found`，initdb 认为非空資料目錄 → CrashLoopBackOff | seed initContainer 尾部清理：**僅當卷內只有 `lost+found`（新卷）時**移除；已有資料的卷完全不動（非破壞性）。README＋`examples/persistent.yaml` 同时提供 PGDATA 子目錄替代方案 | 模板＋文件 | `statefulset_test.yaml` seed 斷言、`job_test.yaml` suite 2 |
| **BUG-IE-3** job 模式無條件注入 seed | `seedInitContainers` 對所有 persistent 卷無條件 `cp -a <path>/. /seed-target/`；busybox 映像無 `/backup` → Init:Error（`examples/job.yaml` 原样失敗） | seed 指令加 `[ -d <path> ]` 存在性 guard：路徑不存在就跳過（seed 無所可 seed），不再失败 | 模板 | `statefulset_test.yaml`、`job_test.yaml` suite 2 |
| **BUG-IE-4** seed `cp -a` EPERM | 非根映像（jenkins uid 1000）對 root 持有挂载點 preserve ownership/times → `Operation not permitted`，無 values 層 workaround | seed initContainer 改以 root 執行（`securityContext.runAsUser: 0`）：`cp -a` 保留映像原始 ownership（实测 jenkins 情境种子檔维持 1000:1000，app 可寫）。**不用** IE 包建议的 `cp -a --no-preserve=ownership`：实测 busybox 1.36 cp 不支援該選項（`unrecognized option`），会破坏 busybox 系映像（正是 `examples/job.yaml` 的映像） | 模板 | `statefulset_test.yaml`（runAsUser 斷言）、`job_test.yaml` suite 2 |
| **BUG-IE-5** dind 未設 `DOCKER_TLS_CERTDIR=""`（DoD 違反） | docker:dind entrypoint 預設 `DOCKER_TLS_CERTDIR=/certs` → dockerd 自動加聽 `tcp://0.0.0.0:2376 --tlsverify`，集群實測 `:::2376 LISTEN`，违反 DoD「ss -lnt 看不到 2375/2376」 | dind sidecar 显式注入 `env: DOCKER_TLS_CERTDIR=""`，关闭映像 TLS 預設，dockerd 只听 chart args 的 unix socket；README dind 節同步改写 DoD 满足条件说明 | 模板 | `dind_test.yaml` 新案例（env[0] 断言）＋快照更新 |
| **BUG-IE-6** Kata virtiofs 共用 emptyDir unix socket 不通 | Kata 下共享 emptyDir 走 virtiofs，app 容器連不上 dind unix socket（dind 容器內 `docker ps/build/run` 全通） | **文件層处理**：README dind 節＋`examples/dind.yaml` 註記載明限制與 workaround（docker 指令在 dind 容器內執行：`kubectl exec <pod> -c dind -- docker ...`）。改走 TCP＋TLS 與 DoD 禁 2375/2376 矛盾 → **需 owner 裁決**，本包未動模板 | 文件 | —（無模板變更；见三、未解決事項） |

**判定影響（供 owner 回填 WORKPKG-IE／STATUS.md 參考）**：1.22 的 `examples/job.yaml` 原样失敗與 jenkins＋persistent 被封死已解除；1.23 的 BUG-IE-5 DoD 違反已修（待集群重驗確認 `ss -lnt` 無 2376）；BUG-IE-6 仍为部分通過因素。

## 二、證據

### 2.1 静态驗證（全部通過）

```
$ helm unittest charts/generic-app        # 修改前基线：13 suites / 50 tests / 5 snapshots 全 PASS
$ helm unittest charts/generic-app        # 修改後：16 suites / 57 tests / 5 snapshots 全 PASS（+7 回規案例）
$ helm lint --strict charts/generic-app   # 1 chart(s) linted, 0 failed
$ helm template t -f examples/*.yaml      # 5 個 examples 全数渲染成功（含 job／dind／persistent）
```

快照（`tests/__snapshot__/`）以 `helm unittest -u` 更新：statefulset（seed 指令改为多行 guard 脚本＋runAsUser）、dind（新增 DOCKER_TLS_CERTDIR env）。

### 2.2 渲染抽查（BUG-IE-1／3／4／5）

- `--set volumes[0].path=/var/jenkins_home`（persistent）→ StatefulSet 卷名／volumeClaimTemplates／initContainer 名皆 `var-jenkins-home`（无底線）；seed 指令含 `if [ -d /var/jenkins_home ]` guard、`runAsUser: 0`、lost+found 清理段。
- job 模式同 path → PVC 名 `t-var-jenkins-home`、pod 卷 `claimName: t-var-jenkins-home` 一致。
- dind（`runOptions.dockerSocket: true`）→ `containers[dind].env[0] = {name: DOCKER_TLS_CERTDIR, value: ""}`，args 维持 `--host=unix:///var/run/docker/docker.sock`，無 ports。

### 2.3 seed 脚本行為验证（docker 实测，busybox 1.36）

| 情境 | 结果 |
|---|---|
| A. 重現 BUG-IE-4：uid 1000 對 root 持有挂载點 `cp -a` | `can't preserve ownership/times ... Operation not permitted`，exit 1（與 IE 集群日誌一致） |
| B. 新指令以 root 執行 | exit 0，內容複製成功，ownership 保留 |
| C. 卷內只有 `lost+found`（新卷） | 被清理，卷變空（initdb 可跑） |
| D. 卷內有資料＋`lost+found` | `lost+found` **保留**（非破壞性） |
| E. 映像無 `/backup`（busybox job 情境） | guard 跳過，exit 0，無 Init:Error |
| F. root＋`cp -a` 保留 1000:1000 ownership | 种子檔維持 jenkins uid，app 容器可寫 |
| G. busybox cp 不支援 `--no-preserve=ownership` | `unrecognized option` → 排除 IE 包建议选项 (a)，改採「以 root 執行」 |

### 2.4 修改檔案清單

| 檔案 | 变更 |
|---|---|
| `charts/generic-app/templates/_helpers.tpl` | `volName`（IE-1）、`seedInitContainers`（IE-2/3/4）、`dindContainer`（IE-5）＋註解 |
| `charts/generic-app/tests/statefulset_test.yaml` | seed 斷言更新（guard／runAsUser／lost+found 腳本全文） |
| `charts/generic-app/tests/dind_test.yaml` | 新增 DOCKER_TLS_CERTDIR 案例 |
| `charts/generic-app/tests/volname_test.yaml` | **新增**（IE-1 回規，3 案例） |
| `charts/generic-app/tests/job_test.yaml` | **新增**（IE-1 job 模式 PVC／claimName＋IE-3 guard，3 案例） |
| `charts/generic-app/tests/__snapshot__/{statefulset,dind}_test.yaml.snap` | `helm unittest -u` 更新 |
| `charts/generic-app/README.md` | 卷名推導、seed 行為、dind DoD 条件（IE-5）、Kata 限制（IE-6）、examples 表 |
| `charts/generic-app/examples/{job,dind,persistent}.yaml` | 仅增註解（IE-2/3/5/6 说明），values 未动 |
| `charts/generic-app/VERIFY-UNITTEST.md` | 更新至 10 檔／16 suites／57 案例＋回規映射表＋踩坑備註 |

未動：`values.yaml`、`values.schema.json`、`Chart.yaml`、其余 templates、其余 test 檔（全部维持 PASS）。

## 三、未解決事項

1. **BUG-IE-6 需 owner 裁決**：Kata（virtiofs）下 app 容器經共享 emptyDir 連不通 dind unix socket。可选方向：(a) 维持现状＋文件告示（本包做法，docker 指令在 dind 容器內執行）；(b) 改 TCP＋TLS——與 DoD「ss -lnt 看不到 2375/2376」矛盾，需修 DoD 或引入非 2375/2376 埠；(c) 研究 virtiofs 替代（如 vsock）——超出 chart 範圍。集群層級根因修複不属 chart 工作包。
2. **集群重驗未在本包執行**：本包验证為静态（unittest／lint／template）＋本機 docker 行為模拟；BUG-IE-5 的「`ss -lnt` 無 2376」与 BUG-IE-2/3/4 的集群端到端确认，建议由下一包（IE 重验或 owner 排程）以真 `helm install` 复验（IE 包 ns 已清理，需重建）。
3. **seed `runAsUser: 0` 与 PSA restricted 的相容性**：若某 ns 强制 PSA `restricted`，seed initContainer 会被拒。IE 集群租户 ns 为 PSA privileged（dind 本就需要 privileged），故现平台无冲突；若未来平台开放 restricted ns，需改为「映像预设用户＋`cp -R`」或提供 values 开关。已如实记录于此，未预做开关（避免过度设计）。
4. **Chart 版本未 bump**：维持 `0.1.0`（快照含 `helm.sh/chart: generic-app-0.1.0` 标签，bump 会牵动全部快照与 OCI tag 策略）。模板修正屬 patch 級（README「版本規則」），建议 owner 决定何时 bump（例：`0.1.1`）并同步 push chart 到 OCI registry。
5. **集群无 `ebs-gp3` StorageClass**：examples 仍用 `ebs-gp3`（chart 預設），IE 集群实测需覆寫 `gp3`。属环境差异非 chart bug，未改 examples 值（其他环境可能存在 ebs-gp3）；部署时依集群实际 SC 覆寫。

## 附錄 A：重現指令

```bash
export PATH=$HOME/.local/bin:$PATH
cd ~/hwyuan/hwyuan-charts
helm unittest charts/generic-app          # 预期：16 suites / 57 tests / 5 snapshots 全 PASS
helm lint --strict charts/generic-app
for f in charts/generic-app/examples/*.yaml; do helm template t -f "$f" charts/generic-app >/dev/null && echo "OK $f"; done
# 渲染抽查
helm template t charts/generic-app --set image.repository=registry.example.com/jenkins \
  --set 'volumes[0].path=/var/jenkins_home' --set 'volumes[0].type=persistent' | grep -A3 "name: dind\|seed-var"
```