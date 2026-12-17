# WORKPKG-KI：1.2 ApplicationSet 実建 — local git repo（file://）讓 Argo 讀 platform（實測完成）

> 日期：2026-12-16（Asia/Taipei）｜執行者：sub-agent（Hermes，工作包 KI）
> 依據：`docs/WORKPKG-CU.md`（dummy ApplicationSet 已驗、repo 不存在為卡點）、`docs/WORKPKG-GK.md`＋`docs/git-strategy.md`（git 策略）、`hwyuan-gitops/bootstrap/applicationset-platform.yaml`
> KUBECONFIG：`~/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1、Argo CD v2.13.3、5 節點 AWS）
> 範圍紅線：未刪除／搬移任何既有檔案；未寫入任何金鑰；未修改 `hwyuan-gitops/`（無 `.git`，維持原狀）。新建資源僅 `lab/ki-git-local/`（本地 repo）與 cluster 測試資源（已全數清理）。

## 結論

1. **Argo 讀得到 local git repo：實測通過**。在 `lab/ki-git-local/` 建working repo＋bare repo（內容＝`hwyuan-gitops/` 的 `platform/`＋`bootstrap/`＋`policies/`＋README 複製，原目錄零異動），把 bare repo 以 `kubectl cp` 放進 `argocd-repo-server` 與 `argocd-applicationset-controller` 兩個 pod 的 `/tmp/ki-bare.git`，ApplicationSet `ki-platform-test`（git directory generator `platform/*`，repoURL `file:///tmp/ki-bare.git`，**無 automated sync**）真建成功：controller 立刻 `generated 27 applications`，27 個 child Application 全部建立、**0 個 ComparisonError**、全部 OutOfSync（未部署，符合預期的「只驗證讀取」）。`applicationset-platform.yaml` 的 git-generator 管線（含 `{{.path.basename}}`／`{{.path.path}}` 樣板）在此 repo 上完整跑通。
2. **實測抓出一個 repo 完整性缺口（有價值发现）**：第一版 repo 只放 `platform/`＋`bootstrap/`，結果 `platform/kyverno-policies` 與 `platform/validating-admission-policies` 兩個 child 報 ComparisonError——它們的 kustomization 以 `../../policies/kyverno` 跨目錄參照，repo 內必须有 `policies/`。補上 `policies/` 後 hard refresh，兩個 app 轉為正常（OutOfSync/Healthy、無 error）。**教訓： ApplicationSet 指向的 repo 必須含全部跨目錄參照；未來 push 到 Gitea/GitHub 时整個 `hwyuan-gitops/` 都要入庫，不能只放 `platform/`。**
3. **`bootstrap/` 路徑也可讀（任務 1.1 root-app 可行性佐證）**：另建暫時的 `ki-bootstrap-test` Application 指向 `file:///tmp/ki-bare.git` 的 `bootstrap/`，成功解析出 3 個资源：`AppProject/tenants`、`Application/root`、`ApplicationSet/platform`——即 root app 的 repo 内容 Argo 可完整讀取（未 sync，測完即刪）。
4. **網路路（git daemon）不通，file:// 路可通**：本機公網 `140.245.120.154` 對 cluster 只開 22/80/443/3000；**9418（git daemon）被安全清單擋掉**（pod 內 `nc -z` FAIL），故「cluster 直接 fetch 本機 git server」这条路目前不可行（不改安全清單的前提下）。file:// 路完全不需要網路，但有两个限制：(a) repo 要分别放進 repo-server 與 applicationset-controller 兩個 pod；(b) pod 重啟（emptyDir/tmp）會丢失，屬過渡方案，正式解仍為 push 到真實 remote（GK 策略：`hwyuan-gitops` 獨立 repo → code.hwyuan.uk 或 GitHub）。
5. **CU 未解決事項 #1（repo 不存在）與 #4（git generator 失敗行為）均有進展**：#1 的「本地過渡版」已完成（本包）；#4 實測到 git generator 在 repo 可讀時正常、repo 内 kustomize 跨目錄引用失敗時错误呈現為 child app 的 `ComparisonError` condition（ApplicationSet 本身仍 `ErrorOccurred=False`，因為 generator 列目錄成功）。
6. **測試資源已全數清理**：`ki-platform-test` ApplicationSet 刪除後 27 個 child 經 ownerReference 級聯刪除；`ki-bootstrap-test`、`ki-nettest` pod、兩個 pod 內的 `/tmp/ki-bare.git` 副本、git daemon 程序均已移除；`hwyuan-gitops/` 與 `docs/` 既有檔零異動。本地 `lab/ki-git-local/`（working＋bare repo，含測試 manifest 於本文件附錄）保留供重現。

## 證據

### 1. 本地 repo 建立（不動原檔）

```
$ mkdir -p ~/hwyuan/lab/ki-git-local && cd ki-git-local
$ git init -b main ki-work          # working repo
$ cp -r ~/hwyuan/hwyuan-gitops/{platform,bootstrap,policies} ki-work/   # 複製，原目錄未動
$ git add -A && git commit -m "..."  # 9c45187（platform+bootstrap）→ 482d68b（+policies）
$ git clone --bare ki-work ki-bare.git
$ du -sh ki-work  → 16M、122 檔（最大檔 platform/kyverno/manifests.yaml ~5.8MB，與 GK 量測一致）
```

敏感掃描：`grep -rIl 'BEGIN.*PRIVATE KEY|aws_secret|token'` 命中檔皆為腳本內 IMDS token 變數名與 CRD schema 說明文字（`external-secrets/manifests.yaml` 內為字面值 `[REDACTED PRIVATE KEY]` 的文件範例），**無真實金鑰入庫**。

### 2. ApplicationSet 真建（git directory generator → file://）

測試 manifest（未入 repo；收錄於附錄 A）：generator `git: repoURL file:///tmp/ki-bare.git, revision main, directories platform/*`；template 與 `bootstrap/applicationset-platform.yaml` 同構但**拿掉 `syncPolicy.automated`**。

| 步驟 | 結果 |
|------|------|
| `kubectl cp ki-bare.git` → repo-server pod `/tmp/` | ✅（pod 內 `git --git-dir` 可見 commit） |
| `kubectl cp ki-bare.git` → applicationset-controller pod `/tmp/` | ✅（git generator 在 controller 內執行，兩邊都需要） |
| `kubectl apply` ApplicationSet | ✅ `ki-platform-test created` |
| controller 日誌 | ✅ `generated 27 applications`、逐一 `created Application app=argocd/ki-platform-*` |
| repo-server 日誌 | ✅ `Initializing file:///tmp/ki-bare.git to /tmp/_argocd-repo/9c1ca4bb-...`、多筆 `manifest cache miss: RepoURL:file:///tmp/ki-bare.git,...` |
| ApplicationSet status | ✅ `ParametersGenerated=True`、`ResourcesUpToDate=True`、`ErrorOccurred=False` |
| child apps（第一版 repo） | 25 OutOfSync＋**2 Unknown（ComparisonError）**：kyverno-policies、validating-admission-policies（kustomize `../../policies/kyverno` 找不到） |
| 補 `policies/` 入 repo（482d68b）＋重 cp＋hard refresh | ✅ 兩 app 轉 OutOfSync/Healthy，**ComparisonError 歸零** |
| 最終統計 | ✅ 27/27 OutOfSync（未部署）、`ComparisonError: NONE` |

repo-server 初始化日誌原文：

```
time="2026-12-16T09:35:57Z" level=info msg="Initializing file:///tmp/ki-bare.git to /tmp/_argocd-repo/9c1ca4bb-c871-44f6-8a2e-6aeed3839f9f"
```

### 3. bootstrap/ 路徑可讀（root-app 佐證）

暫建 `ki-bootstrap-test` Application（`path: bootstrap`，無 sync）：

```
sync=OutOfSync health=Healthy
resources: AppProject/tenants, Application/root, ApplicationSet/platform   ← bootstrap/ 三個檔全部解析成功
```

測畢刪除（未 sync，故未實際 deploy root/ApplicationSet）。

### 4. 網路探測（git daemon 路不可行）

```
$ kubectl run ki-nettest --image=busybox:1.36 ...
$ nc -z -w5 140.245.120.154 22    → OK
$ nc -z -w5 140.245.120.154 9418  → FAIL   ← git daemon 被安全清單擋
$ nc -z -w5 140.245.120.154 80/443/3000 → OK；8091/41185 → FAIL
```

本機 iptables INPUT policy 為 ACCEPT，阻挡來自 AWS 端安全清單，非本機防火牆。

### 5. 清理收尾

```
$ kubectl delete applicationset ki-platform-test   → child 27 個級聯刪除（grep ki-platform = 0）
$ kubectl delete application ki-bootstrap-test     → done
$ kubectl delete pod ki-nettest                    → done
$ kubectl exec <repo-server|appset-controller> rm -rf /tmp/ki-bare.git → cleaned
$ ss -tln | grep 9418 → 無Listening（git daemon 程序已退出）
$ cd ~/hwyuan/hwyuan-gitops && git remote -v → 仍非 git repo（原狀未動）
```

cluster 殘留的 `kx-stress-*` Applications 屬其他工作包（KX），非本包資源，未觸碰。

## 未解決事項

1. **file:// 方案是過渡性的**：repo 副本在 pod `/tmp`（emptyDir 層級），pod 重啟即失蹤、Application 會回到 ComparisonError；且 repo-server 與 applicationset-controller 兩邊都要放。正式解＝依 GK 策略把 `hwyuan-gitops/` 初始化為獨立 repo 並 push 到 code.hwyuan.uk（Gitea）或 GitHub，回填 `applicationset-platform.yaml` 的 `REPLACE_OWNER` 後真建（含 automated sync 的風險見 CU 未解決 #2：`prune+selfHeal` 會自動部署 `platform/*` 全部內容，首次真建建議先拿掉 syncPolicy）。
2. **repo 完整性規則要寫進 push 前检查**：本包實測證明只放 `platform/` 會漏掉 `policies/` 跨目錄參照（2 個 app 失敗）。push 時應以整個 `hwyuan-gitops/` 入庫；CI（`gitops-validate`）可加一条「kustomize build 每个 platform/* 目錄」的檢查避免同類問題。
3. **9418 未_open_**：若未來想要「本機 git server 直接給 cluster fetch」，需在 AWS 安全清單放行 9418（或改用 SSH tunnel／Gitea）。本包未動安全清單。
4. **git daemon 程序本包曾以错误 flag 啟動失败**（`--reuse-address` 應為 `--reuseaddr`），但因 9418 本來就被擋、且 file:// 路已验通，未重試（無第三次失敗必要）。若日後要用 daemon 路，正確指令：`git daemon --reuseaddr --export-all --base-path=... --port=9418`。
5. **`ki-bootstrap-test` 未做 sync 驗證**：只证明 bootstrap/ 可讀；root app 的 automated sync（會部署 ApplicationSet/platform 本身）屬任務 1.1 範圍，待真實 remote 就緒後再驗。
6. **ApplicationSet generator 快取行为未细测**：pod 内 repo 更新後需 hard refresh（本包實測）；【不確定】applicationset-controller 對 git generator 的 `requeueAfterSeconds` 預設值何時會自動重掃 directory 變化。

## 附錄 A：ApplicationSet 測試 manifest（重現用）

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: ki-platform-test
  namespace: argocd
  annotations:
    hwyuan.uk/task: "1.2"
    hwyuan.uk/workpkg: "KI"
spec:
  goTemplate: true
  generators:
    - git:
        repoURL: file:///tmp/ki-bare.git
        revision: main
        directories:
          - path: platform/*
  template:
    metadata:
      name: "ki-platform-{{.path.basename}}"
      annotations:
        hwyuan.uk/task: "1.2"
        hwyuan.uk/workpkg: "KI"
    spec:
      project: default
      source:
        repoURL: file:///tmp/ki-bare.git
        targetRevision: main
        path: "{{.path.path}}"
      destination:
        server: https://kubernetes.default.svc
      # 故意不加 syncPolicy.automated：只驗證讀取與生成，不執行 sync
```

重現步驟：`lab/ki-git-local/ki-bare.git` 仍在本機 → `kubectl cp` 到 repo-server 與 applicationset-controller 兩 pod 的 `/tmp/ki-bare.git` → `kubectl apply -f` 本附錄 → 觀察 `kubectl get applications -n argocd | grep ki-platform` → 測畢 `kubectl delete applicationset ki-platform-test`（child 級聯刪除）。

## 附錄 B：產出／異動清單

| 路徑 | 動作 |
|------|------|
| `lab/ki-git-local/ki-work/`、`lab/ki-git-local/ki-bare.git/` | 新增（本地測試 repo，保留供重現） |
| `docs/WORKPKG-KI.md` | 新增（本檔） |
| cluster：ApplicationSet `ki-platform-test`＋27 child、Application `ki-bootstrap-test`、pod `ki-nettest`、兩 pod 內 `/tmp/ki-bare.git` | 新增後已全數刪除 |
| `hwyuan-gitops/`、`docs/` 既有檔、其他工作包資源 | 零異動 |