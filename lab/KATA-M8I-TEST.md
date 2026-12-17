# KATA-M8I-TEST：m8i.large＋NestedVirtualization 的 Kata 實測記錄（WORKPKG-FR）

- 日期：2026-12-16（Asia/Taipei）
- 叢集：RKE2 v1.37.3+rke2r1、原 4×t3.large ＋ 新增 1×m8i.large（`i-0eacd984ee9376403`、`172.31.6.23`、us-west-2c）
- 新節點：AMI `ami-07c8d811e6ed3823c`（Ubuntu 24.04.5）、kernel 7.0.0-1021-aws、`--cpu-options NestedVirtualization=enabled`、40GB gp3、SG `sg-0a0ded879f15b2787`、subnet `subnet-02cd48578aac2156c`、`LabInstanceProfile`
- 結果摘要：**KVM 解鎖成功；1.13／1.13a／1.13b 完成（含 i386 不支援的負面發現）；1.13d／1.14／1.15 部分完成**（詳見 `docs/WORKPKG-FR.md`）

## 0. 前置：DryRun 與 launch

```bash
export AWS_PROFILE=hwyuan
aws ec2 run-instances --region us-west-2 --dry-run \
  --image-id ami-07c8d811e6ed3823c --instance-type m8i.large \
  --cpu-options "NestedVirtualization=enabled" \
  --subnet-id subnet-02cd48578aac2156c --security-group-ids sg-0a0ded879f15b2787 \
  --iam-instance-profile Name=LabInstanceProfile
# → An error occurred (DryRunOperation) ... Request would have succeeded, but DryRun flag is set.

aws ec2 run-instances --region us-west-2 \
  --image-id ami-07c8d811e6ed3823c --instance-type m8i.large \
  --cpu-options "NestedVirtualization=enabled" \
  --subnet-id subnet-02cd48578aac2156c --security-group-ids sg-0a0ded879f15b2787 \
  --iam-instance-profile Name=LabInstanceProfile \
  --user-data file:///home/ubuntu/hwyuan/lab/worker-userdata.sh \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":40,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=hwyuan-worker-kvm},{Key=project,Value=hwyuan},{Key=role,Value=worker}]'
```

回傳：

```json
{"ID":"i-0eacd984ee9376403","State":"pending","Type":"m8i.large",
 "CpuOptions":{"CoreCount":1,"ThreadsPerCore":2,"NestedVirtualization":"enabled"},
 "PrivateIP":"172.31.6.23","AZ":"us-west-2c"}
```

### 0.1 userdata 變更插曲

`lab/worker-userdata.sh` 於 15:52 被其他工作包改為外部注入 token（檔頭註解：BL-074／`docs/WORKPKG-FP.md`）。首次開機 `/var/log/hwyuan-bootstrap.log`：

```text
+ set +x
ERROR: RKE2_TOKEN 未設定，且 token 檔 /etc/hwyuan/rke2-token 不存在或不可讀。
       請以環境變數 RKE2_TOKEN 或 RKE2_TOKEN_FILE 指向之檔案提供（勿寫入本檔）。
```

因 cloud-init 提早結束，SSM agent 未裝、RKE2 未裝。改以 SSM 補救（token 僅在記憶體與節點 `/etc/rancher/rke2/config.yaml`，chmod 600，未寫入 repo）：

```bash
# 控制節點取 token（不輸出）
aws ssm send-command --instance-ids i-089739bd5c907ece9 --document-name AWS-RunShellScript \
  --parameters 'commands=["sudo cat /var/lib/rancher/rke2/server/node-token"]'
# 新節點寫入 config.yaml 後安裝：
INSTALL_RKE2_TYPE=agent sh /tmp/rke2-install.sh
systemctl enable --now rke2-agent
```

節點約 30 秒後 Ready：

```text
ip-172-31-6-23   Ready   <none>   30s   v1.37.3+rke2r1
```

## 1. KVM 驗證（SSM）

```bash
aws ssm send-command --instance-ids i-0eacd984ee9376403 \
  --document-name AWS-RunShellScript --parameters 'commands=["..."]'
```

```text
===CPU===
vmx
4
===KVM===
crw-rw---- 1 root kvm 10, 232 Dec 16 07:52 /dev/kvm
===LSMOD===
kvm_intel             540672  0
kvm                  1515520  1 kvm_intel
===DMESG===
[    0.000000] Hypervisor detected: KVM
[    0.000000] kvm-clock: Using msrs 4b564d01 and 4b564d00
...
===UNAME===
Linux ip-172-31-6-23 7.0.0-1021-aws #22~24.04.1-Ubuntu SMP PREEMPT Wed Dec  2 14:32:18 UTC 2026 x86_64
```

節點設定：

```bash
kubectl -n kube-system rollout status ds/kata-deploy     # 5/5 Ready
kubectl label node ip-172-31-6-23 node-restriction.kubernetes.io/pool=shared
kubectl get nodes -l katacontainers.io/kata-runtime=true # 5 nodes
```

RuntimeClass `kata`：handler `kata-qemu-runtime-rs`、overhead `320Mi/250m`、nodeSelector `katacontainers.io/kata-runtime=true`＋`kata-deploy.katacontainers.io/default=true`＋`node-restriction.kubernetes.io/pool=shared`。

## 2. Kata sandbox 啟動（前置）

```yaml
apiVersion: v1
kind: Pod
metadata: {name: kata-vmcheck, namespace: kata-test}
spec:
  runtimeClassName: kata
  nodeSelector: {kubernetes.io/hostname: ip-172-31-6-23}
  containers:
  - name: c
    image: busybox:1.36
    command: ["sh","-c","uname -a; sleep 600"]
```

```text
16:00:28 ContainerCreating
16:00:35 Running
Linux kata-vmcheck 6.18.62 #1 SMP Tue Nov 17 12:01:13 UTC 2026 x86_64 GNU/Linux
```

宿主 `ps` 同時看到 `/opt/kata/bin/qemu-system-x86_64`、`containerd-shim-kata-v2`、`virtiofsd`。

## 3. 1.13 privileged

Pod：`privileged: true`、busybox:1.36、排至 `ip-172-31-6-23`。

```text
===DEV===
crw-rw-rw- ... full / null / random / tty / urandom / zero；/dev 為 tmpfs（size=65536k）
===BLK===
ls: /dev/nvme*: No such file or directory
ls: /dev/xvd*: No such file or directory
ls: /dev/sd*: No such file or directory
===PART===
 254 0 99328 vda / 254 1 95232 vda1 / 254 2 1024 vda2（其餘為 ram0-15）
===CAP===
CapEff: 000001ffffffffff
===MOUNT===
tmpfs on /dev type tmpfs (rw,nosuid,size=65536k,mode=755)
```

配置檔 `/opt/kata/share/defaults/kata-containers/runtime-rs/configuration-qemu-runtime-rs.toml` 查無 `privileged_without_host_devices` 鍵（grep 無輸出）。

## 4. 1.13a 卷語意

ConfigMap `kata-cm`（greeting=hello-kata）、Secret `kata-sec`（password=s3cr3t）、PVC `kata-pvc`（`storageClassName: gp3`、1Gi）、emptyDir、Memory emptyDir（sizeLimit 64Mi）。

```text
16:02:20 pod=Pending pvc=Pending
16:02:27 pod=ContainerCreating pvc=Bound
16:02:35 pod=Running pvc=Bound
===EMPTYDIR=== hello / UNKNOWN（virtiofs）
===MEMDIR=== hi / tmpfs；df -m /mem → 994M（sizeLimit 64Mi 未呈現）
===CM=== hello-kata
===SEC=== s3cr3t
===PVC=== pvc-data；df -h /pvc → 973.4M（volume 1Gi）
===MOUNTS===
none /data virtiofs rw,nodev
tmpfs /mem tmpfs rw
tmpfs /cm tmpfs ro
tmpfs /sec tmpfs ro
none /pvc virtiofs rw,nodev
```

Event：`SuccessfulAttachVolume ... attachdetach-controller AttachVolume.Attach succeeded`。

## 5. 1.13b 客體核心能力

```text
===UNAME=== Linux kata-cap 6.18.62 #1 SMP ... x86_64
===FUSE=== ls: /dev/fuse: No such file or directory
===TUN===  ls: /dev/net/tun: No such file or directory
           crw-r--r-- 1 root root 10, 200 /dev/net/tun（mknod 後）
===SYSCTL=== 1048576（=/proc/sys/vm/max_map_count）
===CGROUP=== cgroup2；/proc/1/comm=sh；/proc/1/cgroup=0::/
===ULIMIT=== nofile 1073741824 / nproc 7936 / stack 8192
===CMDLINE=== ... systemd.unit=kata-containers.target ... cgroup_no_v1=all systemd.unified_cgroup_hierarchy=1 ...
```

- `/proc/filesystems` 含 `fuse`、`fuseblk`、`virtiofs`、`overlay`、`erofs`；`/sys/module/fuse` 存在；`mknod /dev/fuse c 10 229` 成功。
- 客體改 `vm.max_map_count=262144` 後，宿主 SSM 讀值仍 `1048576` → 客體 kernel 獨立。
- 客體 kernel config（`/opt/kata/share/kata-containers/config-6.18.62-211`）：

```text
CONFIG_BPF_SYSCALL=y
CONFIG_CGROUPS=y
CONFIG_MEMCG=y
CONFIG_KVM_GUEST=y
CONFIG_SECCOMP=y
CONFIG_TUN=y
CONFIG_FUSE_FS=y
CONFIG_OVERLAY_FS=y
# CONFIG_IA32_EMULATION is not set
# CONFIG_X86_X32_ABI is not set
```

- linux/386 測試：Kata Pod `i386/busybox:1.36` → `restarts=1 lastState=Error exit=8`；對照 runc Pod 同映像 → Running、`uname -m` x86_64（宿主 kernel 支援 32-bit）。
- 宿主對照：`HOST_SYSCTL=1048576`、`HOST_ULIMIT=1024`。

## 6. 1.13d overhead 量測

單一 idle Kata Pod 啟動後 `ps -eo pid,rss,pcpu,comm`：

```text
8898  28612  0.2 containerd-shim-kata-v2
8913   2332  0.0 virtiofsd
8915   6848  0.0 virtiofsd
8919 233636  4.6 qemu-system-x86_64
合計 RSS = 271,428 KB ≈ 265 MiB
```

`default_memory = 2048`（MiB）；官方 RC overhead 320Mi/250m。備註：%CPU 為行程啟動以來平均，含開機階段。

## 7. 1.14 效能基準（部分）

啟動時間（create→Running，busybox:1.36 映像已快取，同一節點）：

```text
runc#1 1706 ms / runc#2 1629 ms / runc#3 655 ms     （中位 1.63s）
kata#1 3748 ms / kata#2 3692 ms / kata#3 5195 ms     （中位 3.75s）
```

sysbench CPU（`severalnines/sysbench`，`sysbench cpu --threads=1 --cpu-max-prime=20000 run`）：

```text
runc: events 12670.0000/0.00；sum 9995.48
kata: events 12375.0000/0.00；sum 9992.78   → 約 97.6%
```

記憶體：Kata 客體預設 2GiB，宿主 qemu RSS ≈233MiB（總 Kata 行程 ≈265MiB）；runc 閒置行程 RSS ≈2.4MB。`free -m` 在 runc 容器內看到宿主 7776MB。

未完成：網路吞吐（iperf3／nc）與同節點鄰居干擾。原因：`hl-bench` namespace 34 個 `sleep 7200` Pod 佔用新節點 1955m/2000m CPU requests，Kata overhead 250m 無法排入（`kubectl describe node`）。

## 8. 1.15 Kata＋EBS＋CNI

- EBS PVC：同 §4。
- 政策測試：`kata-srv`（Kata，新節點，busybox httpd:8080）＋ Service；`np-client`（runc，ip-172-31-0-41）。

```text
baseline:  wget http://10.42.2.22:8080/ → kata-ok ; http://kata-srv.kata-test/ → kata-ok（rc=0）
GNP 套用： GlobalNetworkPolicy kata-test-deny
           selector: 'app == "kata-srv" && projectcalico.org/namespace == "kata-test"'
           ingress: [{action: Deny}], types: [Ingress]
           等待 70s → podip_rc=1 svc_rc=1（BLOCKED）
刪除 GNP： 等待 70s → podip_after_rc=0 svc_after_rc=0（REACHABLE）
IMDS:      kubectl exec kata-srv -- wget -T3 -O- http://169.254.169.254/latest/meta-data/
           → HTTP/1.1 401 Unauthorized（rc=1）
```

- hop limit：所有執行個體（含新節點）`HttpTokens=required`、`HttpPutResponseHopLimit=2`。
- 未測：IMDSv2 token PUT（節點滿載）。

## 9. 清理

```bash
kubectl delete namespace kata-test
# namespace 已終止（含 PVC→EBS volume 刪除、所有測試 Pod/ConfigMap/Secret/Service）
kubectl -n kube-system get ds kata-deploy   # 5/5
kubectl get nodes -l katacontainers.io/kata-runtime=true  # 5 nodes
```

保留：新 EC2 `i-0eacd984ee9376403`（可依需求 terminate）、新節點 `pool=shared` label、kata-deploy 安裝。

## 10. 重驗指令（後續補測）

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# 1. 確認新節點 KVM
aws ssm send-command --region us-west-2 --instance-ids i-0eacd984ee9376403 \
  --document-name AWS-RunShellScript \
  --parameters 'commands=["ls -l /dev/kvm; grep -c vmx /proc/cpuinfo; lsmod | grep kvm_intel"]'
# 2. 1.14 網路吞吐：兩個 busybox/nc Pod（runc vs kata）或 iperf3 image（networkstatic/iperf3）
# 3. 1.15 IMDSv2：Kata Pod 內 PUT http://169.254.169.254/latest/api/token
```
