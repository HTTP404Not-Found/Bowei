# WORKPKG-EO — 修 ALB→admin TG unhealthy：node SG 放行 ALB SG（完成，2/3 healthy）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（15:31–15:45 CST）。帳號 175827184138、Profile `hwyuan`、region us-west-2。
承接：`docs/WORKPKG-EG.md` 未解決事項 1（ALB → node:30091 健康檢查 Target.Timeout）。

## 結論

**EG 交接的 SG 缺口已修**：node SG `sg-0a0ded879f15b2787` 新增 30091 inbound
（來源 ALB SG `sg-0d7c2b4c59efd967d`），rule id `sgr-041107fdc7c5e4f76`。
TG `hwyuan-admin-tg/3a54ed97d8c68fdc` 的 3 個 target 中 **2 個已轉 healthy**
（`172.31.0.41`、`172.31.30.184`），ALB 已有可路由的健康 target，forward 路徑不再因
「無健康 target」回 503（EG 事項 1 的後果解除）。

**剩餘 1 個 target（`172.31.38.199`）仍 unhealthy，根因非 SG**：traefik Service
`externalTrafficPolicy: Local` 且只有 2 個 replica（分佈在 0.41／30.184 兩節點），
該節點無本地 endpoint，kube-proxy 對 30091 下 `KUBE-EXTERNAL-SERVICES … has no local
endpoints … -j DROP`（iptables 實查確認），故健康檢查永遠 timeout。修法超出本包範圍
（僅授權改 SG 規則），見未解決事項。

`https://admin.hwyuan.uk` 行為不變：仍 302 → Cognito authorize（302 由 ALB 認證層發出，
與 TG 健康无关，EG 已述）；登入端對端仍需真實帳號（EG 事項 2 沿用）。

## 證據

- **修改前基準**（15:33）：`describe-target-health` → 3 節點 :30091 全
  `unhealthy / Target.Timeout`（與 EG 交接一致）。
- **SG 修改**：`aws ec2 authorize-security-group-ingress --group-id sg-0a0ded879f15b2787
  --protocol tcp --port 30091 --source-group sg-0d7c2b4c59efd967d` → 成功，回
  `SecurityGroupRuleId: sgr-041107fdc7c5e4f76`（一次成功，未達 3 次停手門檻）。
  複驗：30091 inbound 現在同時含 `sg-07589cb0e4e7ee14b`（NLB）＋`sg-0d7c2b4c59efd967d`（ALB）。
- **TG 設定**：HTTPS:30091、health check HTTPS `/`、interval 30s／timeout 5s／healthy
  threshold 5／matcher `200,404`；無 tags（手工管理，非 controller 自動註冊）。
- **健康轉healthy時間線**（規則生效後輪詢，每 ~30s）：15:38:01 起 `172.31.0.41`、
  `172.31.30.184` 轉 `healthy / None`；`172.31.38.199` 至 15:40:38 仍 `Target.Timeout`。
- **第三節點根因查證**：
  - `kubectl get nodes -o wide`：`ip-172-31-38-199` Ready；EC2 側確認掛同一條
    `sg-0a0ded879f15b2787`（排除 SG 差異）。
  - `kubectl get pods -n traefik -o wide`：traefik 2 replica 仅在 `ip-172-31-30-184`、
    `ip-172-31-0-41`；`kubectl get svc traefik -n traefik` → `externalTrafficPolicy: Local`。
  - `kubectl exec kube-proxy-ip-172-31-38-199 -- iptables-save | grep 30091` →
    `KUBE-EXTERNAL-SERVICES … "traefik/traefik:websecure has no local endpoints" … -j DROP`；
    健康節點（0.41）無此 DROP 規則。
  - 丛集內 TLS 探測（curl probe pod）：`https://172.31.0.41:30091/` 與
    `https://172.31.30.184:30091/` 均回 **HTTP 404**（traefik 無對應 router，符合 EG
    「traefik-admin placeholder 未部署 → 404 屬預期」；404 在 matcher 內，故健康檢查放行）。
- **admin.hwyuan.uk 驗測**（15:42）：`curl -sI https://admin.hwyuan.uk` →
  `HTTP/2 302`、`server: awselb/2.0`、Location 為 Cognito
  `…/oauth2/authorize?client_id=78pnh…cou9p&redirect_uri=https://admin.hwyuan.uk/oauth2/idpresponse…`
  （與 EG 完成時一致，未退化）。

## 未解決事項（交接）

1. **第三節點 target 永久 unhealthy（非 SG 問題）**，三选一（皆超出本包授權範圍，未執行）：
   - 把 traefik Deployment scale 到 3 replica（每節點一個 local endpoint）；
   - 或改 `traefik` Service `externalTrafficPolicy: Cluster`（犧牲 client source IP 保留）；
   - 或自 TG 手動 deregister `172.31.38.199:30091`（TG 無 controller tags，不會被自動補回；
     但日後 traefik 若调度到該節點需重新注册）。
   现状影響：ALB 只路由到 2 個健康 target，功能正常；unhealthy target 僅為噪音。
2. **登入端對端未測**（EG 事項 2 沿用）：需真實瀏覽器＋有效 Cognito 帳號；已知鏈路终点
   Cognito → ALB → traefik basicAuth 401 → backend placeholder 404/502，屬預期。
3. **回退方法**（如需撤銷本次 SG 變更）：
   `aws ec2 revoke-security-group-ingress --group-id sg-0a0ded879f15b2787 --protocol tcp
   --port 30091 --source-group sg-0d7c2b4c59efd967d`。

## 修改檔案／資源

- 新增 `docs/WORKPKG-EO.md`（本檔）。未刪除／搬移任何檔案；未做 teardown。
- AWS 變更：node SG `sg-0a0ded879f15b2787` 新增 inbound rule `sgr-041107fdc7c5e4f76`
  （tcp 30091，來源 `sg-0d7c2b4c59efd967d`，保留）。
- 集群侧無變更（只讀查證）；探測用 pod 皆 `--rm` 自動清除。