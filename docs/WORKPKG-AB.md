# WORKPKG-AB — 啟動 EC2 與叢集恢復（工作包報告）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-02-16（UTC 04:31–05:08）
執行者：Hermes subagent（工作包 AB）
詳細指令與輸出見 `/home/ubuntu/hwyuan/lab/RECOVERY.md`。

## 工作內容

1. 啟動 4 台 stopped EC2（control + 3 workers，us-west-2）。
2. 取得新公網 IP、更新 kubeconfig 與 control 節點 tls-san。
3. SSM 清磁碟 + 根碟 8GB→30GB 扩容（growpart/resize2fs）。
4. 清除 1003 個 Failed/evicted pods。
5. 修復 hwyuan-portal 的過期 ECR pull secret（ImagePullBackOff 403）。
6. 驗証：4 節點 Ready、DiskPressure=False、4 個 NodePort 外部 200、寫入通道正常。

## 結果摘要

| 項目 | 狀態 |
|---|---|
| 4 台 EC2 | 全 running、status ok、SSM Online |
| 公網 IP | 全部更換（control 新 IP **44.251.163.29**） |
| kubeconfig | server 已更新為新 control IP |
| tls-san | 已更新並重啟 rke2-server（憑証 SAN 含新 IP） |
| 根碟 | 8GB→30GB，使用率 21–28%，DiskPressure 全 False |
| Failed pods | 1003 → 0 |
| Kyverno webhook | 已不存在（前次已清），無鎖死 |
| ECR secret | 重建（旧 token 過期），portal backend/frontend Running |
| NodePort 30080/30081/30082/30090 | 全 HTTP 200 |
| 寫入探測 | create/delete ns 成功 |

## 關鍵指令（实際執行）

```bash
# 啟動與等待
aws ec2 start-instances --instance-ids i-089739bd5c907ece9 i-0be8fe69d3ce5fab2 i-09ea8faaf36422b4e i-0e7dea754142475b3
aws ec2 wait instance-running --instance-ids <同上>
aws ec2 wait instance-status-ok --instance-ids <同上>   # 約 90s 内全部 ok

# kubeconfig IP 更新
sed -i 's#https://44.247.27.229:6443#https://44.251.163.29:6443#' ~/hwyuan/lab/kubeconfig.yaml

# tls-san 更新（SSM，control）
sed -i s/44.247.27.229/44.251.163.29/g /etc/rancher/rke2/config.yaml
systemctl restart rke2-server

# 根碟扩容（AWS 端 + 節點端）
aws ec2 modify-volume --volume-id <vol> --size 30     # 四顆
growpart /dev/nvme0n1 1 && resize2fs /dev/nvme0n1p1   # SSM，四台

# 磁碟清理（SSM，注意 crictl 路徑與 socket）
/var/lib/rancher/rke2/bin/crictl --runtime-endpoint unix:///run/k3s/containerd/containerd.sock rmi --prune
apt-get clean; journalctl --vacuum-size=100M

# Failed pods 清除（注意 namespace 格式）
kubectl get pods -A --field-selector status.phase=Failed \
  -o go-template='{{range .items}}{{.metadata.namespace}}/{{.metadata.name}}{{"\n"}}{{end}}' \
  | awk -F'/' '{print "kubectl delete pod "$2" -n "$1" --wait=false"}' > del.sh
bash del.sh   # 三輪後 Failed=0

# ECR secret 重建（hwyuan-portal）
kubectl delete secret ecr-pull -n hwyuan-portal
kubectl create secret docker-registry ecr-pull -n hwyuan-portal \
  --docker-server=175827184138.dkr.ecr.us-west-2.amazonaws.com \
  --docker-username=AWS --docker-password="$(aws ecr get-login-password --region us-west-2)"
kubectl delete pod -n hwyuan-portal <backend/frontend 卡住 pod>
```

## 踩坑記錄（供後續工作包參考）

1. **公網 IP 全換**：Learner Lab 重啟後非 Elastic IP 都會變。kubeconfig、tls-san、任何寫死 IP 的設定都要更新。tls-san 不改會報 x509 SAN 不符。
2. **crictl 不在 PATH**：用 `/var/lib/rancher/rke2/bin/crictl` + `--runtime-endpoint unix:///run/k3s/containerd/containerd.sock`。
3. **t3 根碟是 NVMe**：`/dev/nvme0n1`（不是 /dev/sda），growpart 目标 `nvme0n1 1`。
4. **modify-volume 回傳 null 不等於失敗**：實際已生效（describe-volumes 確認 30GB）；重複呼叫會報 `OPTIMIZING` 狀態錯。
5. **`kubectl get pods -A -o name` 不含 namespace**：xargs 直接 delete 會打到 default ns 報 NotFound。要用 `namespace/name` 格式。
6. **ECR token 12 小時過期**：上一個工作階段建的 dockerconfigjson secret 過期後，pod 重建時 pull 回 403 → ImagePullBackOff。重建 secret + 删 pod 即解。
7. **SSM 参數是 JSON 字串陣列**，heredoc/巢狀引號會被吃掉；簡單指令用 `commands=["..."]` 即可。

## 验收对照

- [x] 四台 running（describe-instances + status checks ok）
- [x] 節點狀態實際輸出寫入 RECOVERY.md（get nodes + conditions 全量）
- [x] 公網 IP 變化記錄、kubeconfig 更新
- [x] DiskPressure 解除（扩容 + 清理，四台 21–28%）
- [x] webhook 鎖死確認不存在、寫入探測成功
- [x] Failed pods 1003→0
- [x] NodePort 30080/30081/30082/30090 全 200

## 未解決事項

- 下次工作階段重啟後 IP 又會變（無 Elastic IP），tls-san/kubeconfig 需再更新。
- 47 個 Completed pods 残留未清（不影響验收）。
- control 節點 annotation 旧 ExternalIP 残留（無功能影響）。