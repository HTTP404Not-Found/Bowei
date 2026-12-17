# WORKPKG-BG2｜2.8 Sysbox＋whoami：drop-in false＋pod sysctl 兩全落地（W6 結論實裝）

> 日期：2026-12-17（CST；執行窗口 UTC 05:55–06:12）｜ predecessor：WORKPKG-W6 §10.3 路徑 2（已實測可行，本包轉正式落地）
> 範圍：worker-kvm 節點配置（受控變更＋還原）＋ `test-app/whoami` Deployment（GitOps 落地，保留）＋ `docs/evaluations/sysbox.md`（追加 §11）
> 環境：KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`；AWS_PROFILE=hwyuan（SSM，us-west-2）
> 規則遵守：不改 STATUS-MATRIX.md；繁體中文；不弄死生產 whoami（基線／窗口／還原後皆實測 HTTP 200）；測試產物即測即清；模型呼叫預算 ≤60（實際約 30 次工具呼叫）

## 1. 任務

W6 結論：節點 drop-in 保持 `false`（sysbox 可跑）＋ whoami deployment 加一行 pod sysctl（`ip_unprivileged_port_start=0`）→ 兩者兼得。BG2：在集群實際落地——drop-in 改 `false` → 重啟 rke2-agent → sysbox pod Running；whoami Deployment（test-app ns）加 `securityContext.sysctls` → whoami Running；验证兩者都在；還原節點 baseline 並記錄；更新 `docs/evaluations/sysbox.md`。

## 2. 做了什麼

1. **基線盤點**：drop-in sha256＝`ea7c8c1f…`（`true/true`，＝W6 基線）；sysbox 四服務 active；whoami 兩組（test-app：drop ALL＋:80、無 sysctls；demo：無 securityContext）；生產 whoami（test-app＋demo）HTTP 200 實測。環境觀察：worker-kvm instance 於 05:41:30 UTC reboot 一次（早於本包變更、非本包發起），全 pod 已正常恢復、restart 計數稳定。
2. **GitOps 落地（保留變更）**：`test-app/whoami` Deployment 加 pod 級 `securityContext.sysctls: [{name: net.ipv4.ip_unprivileged_port_start, value: "0"}]`。先以 kubectl patch 生效（rollout 完成、endpoints 更新、HTTP 200），再因 ArgoCD `platform-test-app` 具 **selfHeal: true**（kubectl patch 屬 drift、會被回滚），循 WORKPKG-AA6 手法投遞 git-source：bundle → pod 內 bare repo `fetch main:refs/heads/main`（git-daemon 無 receive-pack），commit **`d2f01a5`**（parent `983f7b4`）→ ArgoCD picked up 後 **Synced/Healthy**、與 live 零冲突、無额外 rollout。本地 mirror `~/hwyuan/hwyuan-gitops/platform/test-app/deployment.yaml` 同步更新。
3. **受控節點變更（false 窗口）**：SSM sed drop-in `true→false`（兩布林；sha `ea7e740e…`＝W6 false 基線）→ `systemctl restart rke2-agent` → 四服務 active、host sysctl 仍 1024（drop-in 只影響 sandbox netns）。
4. **false 窗口验证**：sysbox 煙霧 pod（alpine:3.20、RC sysbox、釘 worker-kvm）✅ Running＋`uid_map 0 165536 65536`；whoami:80 drop-ALL＋pod sysctl 探针（釘 worker-kvm）✅ Running＋`Starting up on port 80`；生產 whoami（test-app＋demo）HTTP 200；5 節點 Ready；生产 pod restarts 零新增。
5. **還原 baseline**：sed `false→true` → sha256＝`ea7c8c1f…`（基線校验一致）→ rke2-agent 重啟 → 四服務 active。還原後重建新 sandbox：sysbox 煙霧 ❌ `FailedCreatePodSandBox … ip_unprivileged_port_start: permission denied`（第 4 次重現，如預期）；whoami＋sysctl 探针 ✅ Running（落地 spec 與 true 基線相容）。
6. **清理＋最終健康检查**：探针全數刪除（`app=bg2-probe` 零殘留）；test-app／demo whoami HTTP 200；5 節點 Ready；drop-in＝基線。
7. **文件**：sysbox.md 追加 §11；建立本檔。

## 3. 結果矩陣

| # | 狀態 | drop-in | 測試 | 結果 |
|---|---|---|---|---|
| 0 | 基線 | true | 生產 whoami（test-app＋demo） | ✅ HTTP 200 |
| 1 | 落地 | true | test-app whoami rollout（＋pod sysctl） | ✅ 2/2 Running、endpoints 更新、HTTP 200 |
| 2 | false 窗口 | false | sysbox 煙霧（RC sysbox、worker-kvm） | ✅ Running、uid_map `0 165536 65536` |
| 3 | false 窗口 | false | whoami:80 drop-ALL＋pod sysctl（worker-kvm） | ✅ Running、`Starting up on port 80` |
| 4 | false 窗口 | false | 生產 whoami＋5 節點 | ✅ 200／全 Ready／restarts 零新增 |
| 5 | 還原 | true（sha＝基線） | sysbox 煙霧重建 | ❌ FailedCreatePodSandBox（第 4 次重現，如預期） |
| 6 | 還原 | true | whoami＋sysctl 探针重建 | ✅ Running（落地 spec 基線相容） |
| 7 | 還原 | true | 生產 whoami（test-app＋demo）＋GitOps | ✅ 200／ArgoCD Synced-Healthy（rev `d2f01a5`） |

## 4. 落地決策記錄

- **whoami sysctl 保留（不回滚）**：任務「還原 baseline」套用到**節點 drop-in**（還原為 `true/true`）；whoami 的 pod sysctl 是本包「落地 W6 結論」的产物——true 基線下與節點預設同值、行為不變（#6/#7 實證），sysbox 重启用時 whoami 已就绪、无需再動。回滚反而多一次production rollout（增加 16H 服務風險）。
- **只改 test-app、不改 demo**：demo whoami 為 root＋默认 caps（含 `NET_BIND_SERVICE`），W6 §10.3 已實測 false 窗口不受影響；少動一個 production deployment。
- **GitOps 而非仅 kubectl patch**：ArgoCD selfHeal 會回滚純 kubectl 變更，故以 bundle 投遞進 repo（`d2f01a5`），live 與 repo 一致、零 drift。
- **副作用（接受）**：rollout 后排程器將 test-app 兩副本由 worker-kvm／0-41 移至 38-199／30-184（affinity 仅要求 pool=shared）→ 生產 whoami 不再驻留 worker-kvm；experiment node 與生產分離，屬正向副作用。demo whoami 副本位置未變。

## 5. 結論

- **兩全方案正式落地**：whoami（test-app）已帶 pod sysctl（GitOps `d2f01a5`、ArgoCD Synced/Healthy）；節點 baseline 還原為 `true/true`。sysbox 重启用剩餘步驟僅一步（需 owner 核准）：worker-kvm drop-in 改 `false/false`＋restart rke2-agent。
- **新證據**：`enable_unprivileged_icmp=true` 時 containerd 另寫 `net.ipv4.ping_group_range`，sysbox-runc 同样拒绝 → 兩布林皆與 sysbox 衝突，sysbox 可用配置必須 `false/false`（補強 W6 §10）。
- **default 判定不變**：Kata＋dind 仍為 docker.sock 類工作负载 default（sysbox 巢狀容器網路不相容、隔离弱於 Kata，sysbox.md §8/§10）。
- 任務 2.8 维持「部分」（§5-3 Kyverno 互動、§5-5 上游維護狀態仍未實測）。

## 6. 改了哪些檔／哪些設定

| 对象 | 變更 | 狀態 |
|---|---|---|
| git-source repo `platform/test-app/deployment.yaml` | ＋pod 級 sysctls（commit `d2f01a5`） | **保留**（落地） |
| `~/hwyuan/hwyuan-gitops/platform/test-app/deployment.yaml`（本地 mirror） | 同上 | **保留**（與 repo 對齊） |
| live `test-app/whoami` Deployment | 同上（kubectl patch → ArgoCD 收斂一致） | **保留**（落地） |
| worker-kvm drop-in `10-sysbox.toml` | `true→false→true`（受控） | **還原**（sha256＝基線 `ea7c8c1f85c00b42373e54a57b7bc20d3987f32afcd72b107dd52af9821c3694`） |
| `docs/evaluations/sysbox.md` | 追加 §11 | 保留 |
| `docs/WORKPKG-BG2.md` | 新建（本檔） | 保留 |
| **未動** | STATUS-MATRIX.md、`demo/whoami`、Service／IngressRoute、`RuntimeClass/sysbox`、其他節點、任何其他 GitOps 檔 | — |

## 7. 驗證

- **還原验证**：drop-in sha256＝基線；rke2-agent／sysbox／sysbox-mgr／sysbox-fs 全 active；還原後 whoami＋sysctl 探针 Running、sysbox 煙霧如預期失败。
- **生產影響**：全程 test-app／demo whoami HTTP 200（基線、false 窗口、還原後三次實測）；5 節點全 Ready；生产 pod restarts 零新增（false 窗口内）；ArgoCD 收斂無额外 rollout。
- **清理**：4 個探针 pod（bg2-sys-smoke ×2、bg2-w80-sys ×2）全數刪除，`app=bg2-probe` 零殘留；SSM 暫檔已清（pod 內 /tmp）。
- **SSM**：3 次 send-command（盤點／改 false／還原）全 Success；無密鑰内容落盤或列印。

## 8. 遺留建議

1. **sysbox 重启用（需 owner 核准）**：worker-kvm drop-in 改 `false/false`＋restart rke2-agent 即可（whoami 已就绪、无需再動）；重启用後建议跑一轮 §8 相容性矩陣複核（巢狀容器網路限制仍適用）。
2. **若確認不再需要 sysbox**：移除 drop-in＋`RuntimeClass/sysbox`（呼應 W6／RH1 遺留建議 #1），worker-kvm 可回歸純 Kata／共享用途。
3. **集群升級後**：重驗 kubelet safe sysctl 清單（`ip_unprivileged_port_start` 是否仍在 safe list）與 containerd `enable_unprivileged_ports` 行為。
4. worker-kvm 05:41:30 UTC 的 instance reboot 来源未追查（非本包發起）；若無對應工作包記錄，建议 owner 確認是否為 AWS 排程事件。
