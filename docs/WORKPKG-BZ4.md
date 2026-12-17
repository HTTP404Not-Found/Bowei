# WORKPKG-BZ4｜關對外 NodePort/SG 暴露（30080-30090、6443、9345）→ frontend svc 改 ClusterIP

> 日期：2026-12-17（Asia/Taipei）
> 執行者：sub-agent BZ4
> 範圍：SG `hwyuan-lab-sg`（sg-0a0ded879f15b2787）ingress 規則；`hwyuan-portal/frontend` Service 類型；`deploy/lab-override/frontend.yaml`；`lab/DEPLOY_STATE.md` L33；本文件。**無**源码／映像／ArgoCD／ALB 設定改動。
> 結果：**通過**——外網 30080/30081/30082/30090/6443/9345 全部連不上（timeout，36/36 probes）；`https://console.hwyuan.uk` 維持 200（ALB→Traefik 路徑本來就不經 30090）。

## 1. 實查現狀（修前）

### 1.1 SG 0.0.0.0/0 ingress 全 audit（us-west-2，8 個 SG）

| SG | 0.0.0.0/0 ingress |
|---|---|
| hwyuan-lab-sg（5 台節點全挂此 SG） | tcp **30080、30081、30082、30090**、80、443 |
| hwyuan-console-alb-sg | 80、443（ALB 本身入口，正常） |
| k8s-traefik-traefik（traefik NLB sg） | 80、443（LB 入口，正常） |
| hwyuan-apps-nlb-sg | 80、443（LB 入口，正常） |
| 其餘（default、efs-cb-test、hwyuan-dedicated-nodes） | 無 0.0.0.0/0 ingress |

### 1.2 6443／9345 實際狀態（與 review 敘述的差異）

- **6443**：僅 `172.31.0.0/16`（VPC 內部，rke2-reg **internal** NLB 健康檢查用）。**不存在任何公網規則**。review 引述的 `lab/DEPLOY_STATE.md` L33「本機 IP 140.245.120.154/32 tcp 6443/9345」為过期資訊——實際 SG 上該 /32 只有 9345，6443 沒有。
- **9345**：`140.245.120.154/32`（操作者本機公網 IP，實測 egress 吻合）＋ `172.31.0.0/16`。基線掃描：9345 仅在 control 公網 IP 54.244.26.3 由該 /32 放行（OPEN）。

### 1.3 NodePort Service 清單（kubectl get svc -A）

| Service | NodePort | 備註 |
|---|---|---|
| demo/nginx | 30080 | 測試用 |
| demo/whoami | 30081 | 測試用 |
| site-demo/hwyuan-site | 30082 | 測試用 |
| hwyuan-portal/frontend | 30090 | 本包改 ClusterIP |
| traefik/traefik（LoadBalancer） | 30879／30091 | 刻意入口（apps-NLB／ALB 路徑），保留 |

### 1.4 基線外網掃描（修前，本機 egress 140.245.120.154）

5 個节点公網 IP（34.222.164.27、54.244.26.3、34.216.112.200、16.147.16.167、44.246.206.216）× 6 连接口：
- 30080／30081／30082／30090：**20/20 OPEN**
- 9345：control（54.244.26.3）**OPEN**，其餘 closed
- 6443：全部 closed（與 1.2 一致）
- 另：DEPLOY_STATE 所記 control 公網 IP `44.247.27.229` 全 port 不通（應為未掛上的舊 EIP；實際 control 公網 IP＝54.244.26.3）。

### 1.5 console.hwyuan.uk 路由確認（本包不改 ALB）

ALB `hwyuan-console-alb` 443 listener 規則（實查 describe-rules）：
1. host=admin.hwyuan.uk → Cognito auth → hwyuan-admin-traefik-tg（8443 HTTPS）
2. host=grafana.hwyuan.uk → hwyuan-admin-tg（30091 HTTPS）
3. host=console＋path `/admin*|/api/v1/admin*|/v1/admin*` → fixed-response（403）
4. **host=console.hwyuan.uk → hwyuan-console-traefik-tg（HTTPS 30091）→ Traefik websecure → IngressRoute `console` → frontend:3000（ClusterIP service port）**
5. priority 100：path `*` → fixed-response
- default → hwyuan-console-tg-http（30090 NodePort）：**實務上不可達**（任何未匹配 host 的請求先被 rule 100 攔截）。30090 的唯一「消費者」就是這條死 default。
→ 結論：console 本來就走 ALB→Traefik（實測 response header `server: reverse-proxy`＋CSP nonce＝console-chain middleware），改 ClusterIP／删 30090 SG 規則不影響它。

## 2. 變更內容

### 2.1 SG revoke（`aws ec2 revoke-security-group-ingress`，sg-0a0ded879f15b2787，5 條）

| sgr-id | 規則 | 狀態 |
|---|---|---|
| sgr-061f393d095ad878d | tcp 30080 ← 0.0.0.0/0 | 已删 |
| sgr-0397b48b11220551e | tcp 30081 ← 0.0.0.0/0 | 已删 |
| sgr-0060604d81963d1b5 | tcp 30082 ← 0.0.0.0/0 | 已删 |
| sgr-0835ef03c8c6d3dc1 | tcp 30090 ← 0.0.0.0/0 | 已删 |
| sgr-0c860d9eaf4838cff | tcp 9345 ← 140.245.120.154/32 | 已删（**172.31.0.0/16 保留**） |

6443：無公网規則可删（現狀已合規，僅 VPC 內部）。

### 2.2 frontend Service → ClusterIP

- `hwyuan-portal/deploy/lab-override/frontend.yaml`：`type: NodePort` → `ClusterIP`、移除 `nodePort: 30090`。
- `kubectl apply` → live：`ClusterIP 10.43.4.184 3000/TCP`，endpoints 健康（10.42.3.159:3000）。
- frontend deploy **不在 ArgoCD selfHeal 路徑**（platform-portal app 只管 `platform/portal/{backend,namespace,rbac,kustomization}`，無 frontend.yaml；同 BW1 §2.6 結論）→ 手動 apply 不会被回滚。

### 2.3 事故與恢復（誠實記錄）

第一次 `kubectl apply -f frontend.yaml` 同時同步了 Deployment：檔内影像是旧 digest `sha256:72a81c07…`，而 live 是 BW1 的 `:bw1-20261217`（67 分钟前由 `kubectl set image` 部署）→ **發生一次非預期 image 回滚**（新 RS 94cbd4594）。立即處理：
1. `kubectl rollout undo deployment/frontend` → 原 RS d956d6fc 回升，image 恢復 `:bw1-20261217`，pod 重建一次（frontend-d956d6fc-pzrt5，1/1 Running）；console 全程 200（undo 前後各實測）。
2. 把 frontend.yaml 的 image 行同步為 `:bw1-20261217`（與 live＋BW1 文件一致），再 apply 一次同步 `last-applied-configuration`，杜絕将来任何人 apply 時再次誤回滚。最終 image＝`:bw1-20261217`（BW1 digest sha256:4a2ffef…），svc＝ClusterIP，無殘留新 RS。

## 3. 保留規則與理由（修後 SG 全貌）

| 規則 | 理由 |
|---|---|
| same-SG all traffic（self＋lab-sg） | rke2 節點內部通訊 |
| tcp 6443／9345 ← 172.31.0.0/16 | VPC 內部：rke2-reg internal NLB 健康檢查；worker→control 9345（rke2 server API） |
| tcp 30091 ← ALB SG＋apps-NLB SG | ALB rule2/4 與 apps-NLB 443 → Traefik websecure |
| tcp 30879 ← apps-NLB SG | apps-NLB 80 → Traefik web |
| tcp 8443 ← ALB SG | ALB rule1（admin）→ traefik-admin（hostPort 8443） |
| tcp 80／443 ← 0.0.0.0/0 | **review 未標記，保留**。實查：節點 80/443 是 `rke2-traefik` DaemonSet（RKE2 內建 add-on）的 hostPort（80→8000、443→8443）。實測：node:80 任何 Host 回 404（console IngressRoute 不在此实例）；node:443＋SNI grafana.hwyuan.uk 回 302（標準 Ingress 有路由）、＋SNI console 回 404。→ 無 console 路由洩漏，但 grafana 可繞過 ALB 直達（見 §5.3）。 |

**自我斷線風險確認**：本機 kubectl 走 SSM tunnel（kubeconfig server＝`https://127.0.0.1:16443`），不依賴 6443/9345 ingress；SSM agent 為 outbound 443。修後實測 5/5 nodes Ready、kubectl 正常。

## 4. 驗證（全數通過）

| 檢查 | 結果 |
|---|---|
| 外網掃描 5 节点公網 IP（＋44.247.27.229）× {30080,30081,30082,30090,6443,9345}＝36 probes | **36/36 closed/timeout** ✅（基線 21 OPEN → 0） |
| `https://console.hwyuan.uk` | **200** ✅（`server: reverse-proxy`＝Traefik，CSP nonce＝console-chain） |
| `https://console.hwyuan.uk/login` | **200** ✅ |
| `https://grafana.hwyuan.uk/grafana/login` | 302 ✅（正常登入轉址） |
| `https://admin.hwyuan.uk` | 302 ✅（Cognito 轉址） |
| `kubectl get nodes` | 5/5 Ready ✅ |
| frontend svc／endpoints／image | ClusterIP 3000/TCP；10.42.3.159:3000；`:bw1-20261217` ✅ |
| SG 終態 audit | 0.0.0.0/0 仅剩 80/443（見 §3）；30080-82/90、9345-/32 已不存在 ✅ |

## 5. 遺留問題／後續建議（本包範圍外，未執行）

1. **測試用 NodePort 未改型**：demo/nginx(30080)、demo/whoami(30081)、site-demo/hwyuan-site(30082) 仍為 `type: NodePort`——外部已被 SG 擋死不可達，但 port 仍在節點 bind。建議後續轉 ClusterIP 或直接删除測試 svc。
2. **ALB default TG 死水池**：`hwyuan-console-tg-http`（30090）4 個 target 現為 unhealthy（NodePort 已消失）；因 rule#100（path `*`）攔截，default 不可達、無實際影響。建議删除該 TG 或把 default action 改指 console-traefik-tg，避免将来误用。
3. **節點 80/443（rke2-traefik hostPort）**：grafana.hwyuan.uk 可經 `node公網IP:443`＋SNI 繞過 ALB/Cognito 直達 Traefik（302）。建議評估：关闭 rke2-traefik add-on 的 hostPort、或把 80/443 規則收緊為 LB SG only、或為 grafana 加 ALB-only 限制。
4. **文件過期**：`lab/DEPLOY_STATE.md` L33 已於本包更新為修後實際狀態；`44.247.27.229`（舊 control 公網 IP／tls-san）已不通，實際为 54.244.26.3，建議下次維護時一併修正 tls-san 記錄。

## 6. 改動檔案清單

| 檔案 | 改動 |
|---|---|
| `hwyuan-portal/deploy/lab-override/frontend.yaml` | svc NodePort→ClusterIP、删 nodePort:30090；image 同步為 `:bw1-20261217`（§2.3） |
| `lab/DEPLOY_STATE.md` | L33 SG ingress 描述更新為修後現狀 |
| `docs/WORKPKG-BZ4.md` | 本文件 |
| AWS（非檔案） | SG sg-0a0ded879f15b2787 revoke 5 條 ingress（§2.1）；k8s：frontend svc type、frontend deploy image 還原 |
