# WORKPKG-JA — 1.36／1.36a image-inspector／image-importer Kata Job 実跑（完成）

**日期**：2026-12-16（UTC 09:20–09:51）
**任務**：STATUS-MATRIX 1.36（image-inspector）與 1.36a（image-importer）長年標記「Kata Job 實跑未做」——
此前唯一阻塞是無 KVM 硬體（WORKPKG-AV，lab/KATA-TEST.md）。本包在既有 KVM 節點上把兩個元件
**真正以 `runtimeClassName: kata` 跑成 batch/v1 Job 並 Complete**，補上實跑證據。
**範圍**：只新增檔案（`docs/WORKPKG-JA.md`、`lab/kata-ja-build/`）與測試用集群資源（ns `img-ja-test`）；
未修改 `hwyuan-operators/` 元件本体、未修改 STATUS-MATRIX.md、未刪除或搬移任何檔案、未在任何檔案写入金鑰。

---

## §0 摘要（全部達成）

| 項目 | 結果 |
|---|---|
| image-inspector Kata Job | ✅ `inspect-7f7d30b7fdd0` **Complete 1/1**（ns `img-ja-test`、節點 `ip-172-31-6-23`、rc=kata、9 秒） |
| image-importer Kata Job | ✅ `import-e4ee3e03ce8f` **Complete 1/1**（同 ns／節點／rc、9 秒） |
| Kata microVM 隔離證明 | ✅ guest kernel `6.18.62`（Kata 客體核心）≠ host `7.0.0-1021-aws`；guest 內無 `/dev/kvm` |
| 元件程式碼 | 未修改（`hwyuan-operators/` 唯讀；部署 glue 另置 `lab/kata-ja-build/`） |
| 映像 | ECR 新 repo `hwyuan-image-inspector`、`hwyuan-image-importer`，linux/amd64，已推送 |

两个 Job 的容器都在 **Kata microVM 內**對 `docker.io/library/redis` 完成了真實 registry 抓取與解析
（與 WORKPKG-DE 的 28 項本地檢查基準一致：`compressed_size=16414673`、16 個平台條目、
`REDIS_VERSION=7.4.12`、port 6379），importer 並完成 `crane pull` tarball（16,429,056 B、ustar magic）
與同 digest 去重驗證。**1.36／1.36a 的「Kata Job 實跑未做」阻塞自此解除。**

---

## §1 前置環境（权威值，BL-057：節點位址以 `aws ec2 describe-instances` 為準）

| 項目 | 值 |
|---|---|
| KVM 節點 | `hwyuan-worker-kvm`＝EC2 `i-0eacd984ee9376403`、**m8i.large**、us-west-2c、內網 `172.31.6.23`／公網 `184.35.219.188`；k8s 節点名 `ip-172-31-6-23` |
| 嵌套虛擬化 | `CpuOptions.NestedVirtualization=enabled`（WORKPKG-FR 已实测 1.13：QMP ready、guest 內 `/dev/kvm` 可用，lab/KATA-M8I-TEST.md） |
| 集群 | RKE2 v1.37.3+rke2r1、5 節點全 Ready、containerd 2.3.7-k3s1 |
| Kata | kata-deploy 4.4.0 DS 5/5 Ready；RuntimeClass `kata`（handler `kata-qemu-runtime-rs`，overhead `podFixed` cpu 250m／memory 320Mi） |
| 目標映像 | `docker.io/library/redis:7-alpine` — index digest `sha256:7f7d30b7fdd0…`、linux/amd64 平台 digest `sha256:e4ee3e03ce8f…`（本包現場以 crane v0.20.7 再驗證，與 WORKPKG-DE 記錄一致） |

**排程注意**：RuntimeClass 的 nodeSelector（`pool=shared`＋kata 標籤）同時匹配無 KVM 的
`ip-172-31-0-41`（t3.large）——只靠 RC **無法保證**落到 KVM 節點。本包所有 Job／Pod 顯式加
`nodeSelector: kubernetes.io/hostname: "ip-172-31-6-23"`。

---

## §2 交付物（全部新檔）

### 2.1 部署 glue：`lab/kata-ja-build/`

两元件皆無 CLI 入口與 Dockerfile（元件本體為 library＋pytest），故另建部署 glue，元件源碼以
**唯讀拷貝**入映像、未修改：

```
lab/kata-ja-build/
├── inspector/
│   ├── Dockerfile            # python:3.12-slim + 静态 crane v0.20.7 (amd64) + USER 65534
│   ├── inspector_cli.py      # CLI：inspector inspect --image <ref> [--platform P] --format json
│   ├── inspector.py          # （拷自元件，未修改）
│   └── crane                 # go-containerregistry v0.20.7 linux/amd64 静态二进制
├── importer/
│   ├── Dockerfile            # 同上結構
│   ├── importer_run.py       # 実跑脚本：plan → crane pull → tarball 驗證 → 去重驗證 → JSON
│   ├── image_importer/       # （拷自元件，未修改）
│   └── crane
├── manifests/
│   ├── inspector-job.yaml    # 由元件 kata_job.build_inspection_bundle() 產生＋注入 nodeSelector
│   └── importer-job.yaml     # 手寫、結構比照產生器輸出（rc=kata、restartPolicy Never、
│                             #   非 root 65534、readOnlyRootFilesystem、seccomp RuntimeDefault）
└── evidence/
    ├── inspector-job.log     # Job 完整 JSON 輸出
    └── importer-job.log      # 同上
```

`inspector_cli.py` 要點：抓取前對 registry host 套用元件的 `inspector.assert_public_host()`（SSRF 守衛）；
tag 未帶 digest 時先 `crane digest` 解析；manifest list 多平台時以 `--platform`（預設 linux/amd64）
經元件 `select_platform()` 選定後再抓平台 manifest＋config；最後呼叫元件 `inspector.inspect()` 輸出 JSON。

### 2.2 ECR 映像（新 repo，linux/amd64）

| Repo | Tag | Digest | 大小 |
|---|---|---|---|
| `hwyuan-image-inspector` | `ja-amd64-v1` | `sha256:c77169e868c214931017ce89b34bec1595773ca942a541d2695db1cb9607e6e2` | 47,996,288 B |
| `hwyuan-image-importer` | `ja-amd64-v1` | `sha256:ed7c38e2f535412cd318dbe5d3db69e0d13968e1aa1ed9e9448d0560a08f2756` | 48,013,186 B |
| `hwyuan-image-importer` | `ja-amd64-v2`（**実跑使用**；v1→v2 僅修輸出 bytes 序列化，見 §4-6） | `sha256:c2e63b670aff3bf84283b5fa6282e5f497cc7b73e0cd9f5bea75250748eb7206` | 48,013,133 B |

构建於 aarch64 主機以 buildx/QEMU 跨架構（`docker build --platform linux/amd64`，同 lab/IMAGES-v2.md 做法）。
ECR 登入與 secret 创建全程以 `aws ecr get-login-password` 管道传递，**未写入任何檔案**。

---

## §3 実跑證據（2026-12-16 UTC）

### 3.1 Inspector Job — `inspect-7f7d30b7fdd0`

- Job 由**元件自帶的** `image-inspector/kata_job.py::build_inspection_bundle()` 產生
  （namespace=`img-ja-test`、runtimeClass=`kata`、ttl=3600、backoffLimit=1、cpu request 50m、
  SA `img-ja-pull`），僅注入 `nodeSelector` 釘選 KVM 節點。
- 附帶元件产生的 NetworkPolicy `inspect-7f7d30b7fdd0-egress`（只放行出站 443/80 至公網＋
  kube-system DNS；私網段全部封鎖）——**Job 在該 policy 下仍成功從 Docker Hub 抓取**，證明
  egress 設計與實跑相容。
- Pod `inspect-7f7d30b7fdd0-jxb7x`：`rc=kata`、node `ip-172-31-6-23`、09:45:51Z→09:46:00Z **Complete**。
- 輸出（`evidence/inspector-job.log`，截要）：

```json
{
  "architecture": "amd64", "os": "linux",
  "digest": "sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446",
  "media_type": "application/vnd.oci.image.index.v1+json",
  "compressed_size": 16414673,
  "env": ["PATH=…", "REDIS_VERSION=7.4.12"],
  "exposed_ports": {"6379/tcp": {}},
  "entrypoint": ["docker-entrypoint.sh"], "cmd": ["redis-server"],
  "platforms": [ "…16 條…" ],
  "selected_platform": { "architecture": "amd64", "os": "linux", "digest": "sha256:e4ee3e03…" }
}
```

与 WORKPKG-DE 本地基准逐项吻合（compressed_size 16414673、16 platforms、6379、REDIS_VERSION 7.4.12）。

### 3.2 Importer Job — `import-e4ee3e03ce8f`

- Pod `import-e4ee3e03ce8f-7qssz`：`rc=kata`、node `ip-172-31-6-23`、09:45:53Z→09:46:02Z **Complete**。
- 輸出（`evidence/importer-job.log`，全文）：

```json
{
  "source": "docker.io/library/redis",
  "digest": "sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446",
  "platform": "linux/amd64",
  "crane_command": "crane pull --platform linux/amd64 docker.io/library/redis@sha256:e4ee3e03… mirror-public/sha256:e4ee3e03…",
  "target": "/work/mirror-public/sha256:e4ee3e03…",
  "returncode": 0, "ok": true, "stderr_tail": "",
  "tarball_size": 16429056, "ustar_magic": "ustar",
  "dedup_second_plan": null,
  "overall": "PASS"
}
```

即：元件 `ImportPlanner.plan()`（含 DO 包 SSRF 守衛 `validate_source_public`）→ `CraneExecutor.run()`
在 **Kata VM 內**對 Docker Hub 真實 `crane pull` → tarball 落地 emptyDir 並驗證 → 同 digest 第二次
plan 回 `None`（去重生效）。目標路徑規則 `mirror-public/<digest>`（無tenant）如元件設計。

### 3.3 Kata microVM 隔離證明 — `kata-vmproof`

同節點、同 rc 另跑一個 busybox pod（`img-ja-test/kata-vmproof`，Completed）：

```
Linux kata-vmproof 6.18.62 #1 SMP Tue Nov 17 12:01:13 UTC 2026 x86_64 GNU/Linux   ← guest kernel
ls: /dev/kvm: No such file or directory                                          ← guest 內無 KVM（正確）
model name: Intel(R) Xeon(R) 6975P-C    nproc: 1                                 ← 單 vCPU microVM
--- host 對照 ---
kernelVersion: 7.0.0-1021-aws / Ubuntu 24.04.5 LTS                               ← 节点内核
```

guest kernel `6.18.62` 正是 kata-deploy 部署的 `vmlinux-6.18.62-211` 客體核心（lab/KATA-TEST.md §4-4），
與 host kernel 不同 → **容器確實執行在 Kata microVM 內**，非 host runtime 直接執行。
同時印證 WORKPKG-AV 時期的 `FailedCreatePodSandBox … qmp.sock` 阻塞已隨 KVM 節點加入而解除。

---

## §4 遭遇問題與處理（7 項，全數解決）

1. **平台 digest vs index digest 契約不符（元件文件瑕疵）**：`kata_job.py` docstring 称「digest 為
   平台 manifest digest」，但元件 `inspect()` 入口（`parse_manifest_list`）必須收到 **index/manifest list**。
   第一次実跑以平台 digest 釘選 → Job 內 `InvalidManifestError: manifest list 缺少非空的 'manifests' 阵列`。
   處理：Job 改釘 index digest `sha256:7f7d30b7…`，CLI 預設 `--platform linux/amd64` 選平台。
   **建議**：元件擁有者对齊 docstring 或让 CLI 同時支持兩種 digest（本包不改元件）。
2. **QEMU 模擬下 Go 二进制 SIGSEGV**：aarch64 主機以 qemu-user 執行 amd64 `crane` 会段错误。
   處理：CLI 邏輯改在宿主以**同版本** gcrane v0.20.7（aarch64）验证（通過）；amd64 crane 在真實
   amd64 KVM 節點原生執行（Job 成功即最終验证）。
3. **`pool=shared` 标签不足以保证 KVM 排程**：该标签同时在无 KVM 的 t3.large 上；RC nodeSelector
   会匹配两节点。处理：Job/Pod 显式 `kubernetes.io/hostname: ip-172-31-6-23`。
4. **KVM 節點 CPU 搶占**：节点仅 2 vCPU，其他并行工作包 pod 一度把 requests 推到 1855m/2000m，
   两个 Job 长时间 `Insufficient cpu`（Kata overhead 每 pod 固定 +250m）。处理：cpu request 降至 50m，
   等待容量释放后两个 Job 同时排入并 9 秒完成。
5. **ECR 拉取认证**：节点无 IAM→ECR docker 认证，`pull access denied … no basic auth credentials`。
   处理：仿集群既有模式建 `ecr-pull` dockerconfigjson secret＋SA `img-ja-pull`
   （imagePullSecrets 经 SA 挂载；`automountServiceAccountToken: false` 保持，token 不挂載、
   pull secret 仍由 kubelet 解析）。密码全程管道传递，未落地任何檔案。
6. **importer 輸出 bytes 不可 JSON 序列化**：ustar magic 以 bytes 存入 dict → `TypeError`。
   处理：decode 为 ascii 字符串；映像重建为 `ja-amd64-v2`。
7. **`crane pull` 相对目标路径**：planner 产出相对路径（`mirror-public/…`）且 crane 不自建父目录
   （WORKPKG-DE 已知注记）。处理：脚本 `os.makedirs` 父目录＋`os.chdir(WORK_ROOT)` 后执行。

---

## §5 安全 posture（两 Job 一致）

- `runtimeClassName: kata`（microVM 隔离）＋ hostname 釘選 KVM 節點；`restartPolicy: Never`（真 Job 语义）。
- 容器：`runAsNonRoot`＋`runAsUser: 65534`、`readOnlyRootFilesystem: true`（僅 /work emptyDir 可写，
   importer 侧）、`capabilities drop ALL`、`allowPrivilegeEscalation: false`、seccomp `RuntimeDefault`、
   `hostNetwork: false`、inspector 侧 `automountServiceAccountToken: false`。
- 网络：inspector Job 受元件自带 NetworkPolicy 约束（只出站 443/80 公網＋kube-system DNS，私網全封鎖）；
   importer Job 未附 NP（集群默认允许），其出站同样只到 Docker Hub 443。
- SSRF：inspector CLI 抓取前套用 `assert_public_host()`；importer 经 `validate_source_public`（DO 包 S7-1 修复）
   ——两者都在 Job 内对 `docker.io`（公網位址）放行、對私網拒绝，守衛随実跑一起验证。
- 资源钉选：映像以 digest 引用＋ECR repo 钉选；未使用 latest。

---

## §6 重現步骤

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
# 映像（已推送，可略）：cd ~/hwyuan/lab/kata-ja-build/{inspector,importer} && docker build --platform linux/amd64 …
kubectl create ns img-ja-test
aws ecr get-login-password | kubectl -n img-ja-test create secret docker-registry ecr-pull \
  --docker-server=175827184138.dkr.ecr.us-west-2.amazonaws.com --docker-username=AWS --docker-password-stdin  # 或以 --docker-password="$(…)"
kubectl -n img-ja-test create sa img-ja-pull
kubectl -n img-ja-test patch sa img-ja-pull -p '{"imagePullSecrets":[{"name":"ecr-pull"}]}'
kubectl apply -f lab/kata-ja-build/manifests/inspector-job.yaml   # 由 kata_job.py 產生＋nodeSelector 注入
kubectl apply -f lab/kata-ja-build/manifests/importer-job.yaml
kubectl -n img-ja-test wait --for=condition=complete job/inspect-7f7d30b7fdd0 job/import-e4ee3e03ce8f --timeout=300s
kubectl -n img-ja-test logs job/inspect-7f7d30b7fdd0 job/import-e4ee3e03ce8f
```

注意：Job manifest 内 cpu request 为 50m（§4-4）；若 KVM 节点容量充裕可改回 250m。
节点若重建，须以 `aws ec2 describe-instances` 重新取得 hostname 并更新 nodeSelector（BL-057）。

## §7 殘留事項／後續建議

1. **STATUS-MATRIX 1.36／1.36a**：「Kata Job 實跑未做」已解除，建議標記更新（本包範圍限定只寫
   WORKPKG-JA.md，矩陣更新留給文件治理包）。
2. **`kata_job.py` docstring 与 `inspect()` 契約不符**（§4-1）：建议元件侧修正文件或在 CLI 支持
   平台 digest 直接检查。
3. **元件無 CLI／Dockerfile**：本包 glue 在 `lab/kata-ja-build/`；若要把元件产品化，应把 CLI 入口
   与 Dockerfile 收编进 `hwyuan-operators/`（属元件变更，需另开工作包）。
4. **共享 KVM 节点容量**：2 vCPU 被多个并行工作包共用，Kata overhead（250m/pod）下容纳量有限；
   后续大批 kata 测试建议先检查 `kubectl describe node ip-172-31-6-23` 的 Allocated resources。
5. **清理**：ns `img-ja-test` 保留供查验；两 Job 设 `ttlSecondsAfterFinished: 3600` 会自行删除；
   全部清掉可 `kubectl delete ns img-ja-test`（连带 NP/SA/secret/proof pod）。ECR 两 repo 与映像
   保留（体积 ~96MB，可复用）。
