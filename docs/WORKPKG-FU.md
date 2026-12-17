# WORKPKG-FU — BL-016：ACME HTTP-01 與 redirect catch-all 互動實測

> 日期：2026-12-16（15:53–15:59 CST 執行）
> 執行者：Hermes subagent（工作包 FU）
> 環境：us-west-2、profile `hwyuan`、`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、Traefik v3.8.2（2 replicas）
> 上游：`docs/BACKLOG.md` BL-016、`docs/WORKPKG-DN.md` §5 第 5 點、`hwyuan-gitops/platform/traefik/redirect-https.yaml`
> 範圍遵守：**只新增本檔 `docs/WORKPKG-FU.md`**；未修改叢集或 repo 其他檔案、未刪除或搬移任何檔案、未寫入任何金鑰。同一步驟失敗 3 次即停手（本包無此情況）。

## 1. 結論

1. **會被攔截：catch-all 確實命中 ACME 路徑。** 實測 `GET http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test` 回 **301 Moved Permanently**，`Location: https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test`（重跑 3 次皆 301）。同一 URL 改用 `HEAD`（即 `curl -I`）或 `POST` 則回 **308 Permanent Redirect**，Location 相同。WORKPKG-DN 記載的 308 並不矛盾：DN 以 `curl -sI`（HEAD）量測得到 308，而 GET 得到 301；兩者出自同一個 `redirect-to-https` middleware，皆為永久轉址。
2. **影響判定：若叢集內沒有 ACME solver 路由，HTTP-01 驗證會失敗。** Let's Encrypt 官方文件明示 HTTP-01 會跟隨 301／308 轉址（最多 10 跳、僅接受 http／https 的 80／443、轉到 HTTPS 時不驗憑證）；但 `curl -sSLk` 實測轉址後的 HTTPS 路徑由 `whoami` router 回應 **200**，內容是 whoami 的 echo 頁（不是 challenge token）→ 內容不符，驗證失敗。因此不能只靠 catch-all 放行，必須讓 challenge 路徑有可用的 solver 路由，或改用 DNS-01。
3. **建議**：
   - **首選 DNS-01**（與 WORKPKG-DN §4.2 方案 B 一致）：完全不經 port 80、不與 catch-all 互動，且可簽 wildcard。代價是 cert-manager 的 DNS-01 solver 與 Route 53 權限。
   - **若必須 HTTP-01：用 cert-manager HTTP-01 solver（`ingressClassName: traefik`）。** solver 會自動建立 per-token 的 Ingress（規則形如 `Host(...) && PathPrefix("/.well-known/acme-challenge/<token>")`，長度 ≥75 > catch-all 的 16），依 Traefik 預設「規則長度＝優先權」自動勝出；本叢集已以 `cert-demo` 間接實證較長規則會勝過 catch-all（長度 32 的 web router，HTTP 回 503 而非 301）。**理論上不需改 catch-all 即可運作**【安裝 cert-manager 後待實測】。
   - **若仍要在 catch-all 加排除**：把 match 改成 ``HostRegexp(`.*`) && !PathPrefix(`/.well-known/acme-challenge/`)``，但**務必同時加 `priority: 1`**——改完後規則長度由 16 變成 63，會反過來蓋過現有 web 路由（如 `cert-demo` 的 32），造成回歸。且「只排除」不會生出 token 服務，仍要 solver 路由接手，否則 ACME 路徑變成 404。
   - 也可在 web entrypoint 加一條高優先權（例如 `priority: 100000`）、不掛 redirect middleware 的 IngressRoute 指向 solver；但 cert-manager 是每個 token 一個 Service，靜態一條路難以對應，仍建議靠 solver 自己的 Ingress。
   - Traefik 內建 ACME 的 `httpChallenge` 文件寫「Redirection is fully compatible with the HTTP-01 challenge」，但本叢集有 2 個 Traefik replica，官方明示多實例共用 `acme.json` 跑 Let's Encrypt 不被建議／不支援 → 仍以 cert-manager 為主。

## 2. 證據

### 2.1 live 設定（2026-12-16 15:53–15:54 CST 讀取）

```console
$ kubectl -n traefik get middleware,ingressroute,svc
middleware.traefik.io/redirect-to-https   28m
ingressroute.traefik.io/web-to-https-redirect   28m
service/traefik                  LoadBalancer   10.43.4.150   <pending>   80:30879/TCP,443:30091/TCP
service/web-redirect-blackhole   ClusterIP      10.43.31.174  <none>      80/TCP

$ kubectl -n traefik get middleware redirect-to-https -o yaml
spec:
  redirectScheme:
    permanent: true
    scheme: https

$ kubectl -n traefik get ingressroute web-to-https-redirect -o yaml
spec:
  entryPoints:
  - web
  routes:
  - kind: Rule
    match: HostRegexp(`.*`)
    middlewares:
    - name: redirect-to-https
    services:
    - name: web-redirect-blackhole
      port: 80

$ kubectl -n traefik get deploy traefik -o jsonpath='{.spec.template.spec.containers[0].image}'
docker.io/traefik:v3.8.2
（args 含 --providers.kubernetescrd、--providers.kubernetesingress、
  --entryPoints.web.address=:8000/tcp、--entryPoints.websecure.address=:8443/tcp、
  --entryPoints.websecure.http.tls=true）

$ kubectl -n test-app get ingressroute whoami -o yaml
spec:
  entryPoints:
  - websecure
  routes:
  - kind: Rule
    match: Host(`whoami.apps.hwyuan.uk`)
    services:
    - name: whoami
      port: 80
```

### 2.2 curl 實測原始輸出（2026-12-16 15:54–15:58 CST）

```console
$ curl -sS -D - -o /dev/null http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
HTTP/1.1 301 Moved Permanently
Location: https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
Date: Wed, 16 Dec 2026 07:54:18 GMT
Content-Length: 17

$ curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' \
    http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test   # 重跑 3 次
301 https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
301 https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
301 https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test

$ curl -sS -I http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
HTTP/1.1 308 Permanent Redirect
Location: https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
Date: Wed, 16 Dec 2026 07:58:17 GMT
Content-Length: 18

$ curl -sS -X POST -D - -o /dev/null http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
HTTP/1.1 308 Permanent Redirect
Location: https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
Date: Wed, 16 Dec 2026 07:58:17 GMT
Content-Length: 18

$ curl -sS -D - -o /dev/null http://whoami.apps.hwyuan.uk/random-xyz
HTTP/1.1 301 Moved Permanently
Location: https://whoami.apps.hwyuan.uk/random-xyz
Content-Length: 17

$ curl -sS -D - -o /dev/null -H 'Host: foo.apps.hwyuan.uk' \
    http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/x
HTTP/1.1 301 Moved Permanently
Location: https://foo.apps.hwyuan.uk/.well-known/acme-challenge/x
Content-Length: 17
```

跟隨轉址後的實際結果（證明「轉到 HTTPS 也拿不到 token」）：

```console
$ curl -sSLk http://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test | sed -n '1,12p'
Hostname: whoami-58576d7457-sbgng
IP: 127.0.0.1
IP: ::1
IP: 10.42.1.233
IP: fe80::ccee:deff:fe79:2357
RemoteAddr: 10.42.3.234:41600
GET /.well-known/acme-challenge/test HTTP/1.1
Host: whoami.apps.hwyuan.uk
User-Agent: curl/8.5.0
Accept: */*
X-Forwarded-Proto: https
X-Real-Ip: 140.245.120.154

$ curl -skS -D - -o /dev/null https://whoami.apps.hwyuan.uk/.well-known/acme-challenge/test
HTTP/2 200
content-type: text/plain; charset=utf-8
content-length: 468
```

結論：HTTP 層被 301 攔下；若驗證伺服器跟隨轉址，HTTPS 層目前回的是 `whoami` 的 200 echo（內容不是 key authorization），不是 ACME token。

### 2.3 優先權機制：較長規則確實勝過 catch-all（live 間接證據）

`cert-demo` namespace 有一條掛在 `web` entrypoint、沒有 redirect middleware 的 IngressRoute（規則 ``Host(`cert-demo.apps.hwyuan.uk`)``，長度 32），其 Service 目前沒有 Pod。實測：

```console
$ curl -sS -D - -o /dev/null http://cert-demo.apps.hwyuan.uk/
HTTP/1.1 503 Service Unavailable
Content-Type: text/plain; charset=utf-8
Date: Wed, 16 Dec 2026 07:57:12 GMT
Content-Length: 20
```

若是 catch-all（優先權 16）勝出，middleware 會在進後端前回 301；實際回 503（Traefik 自己產生，代表已選到 `cert-demo` 的 router 且後端無 endpoints）→ **長度 32 的規則確實蓋過長度 16 的 catch-all**。

| 規則 | 內容 | 長度（＝Traefik 預設 priority） | 備註 |
|---|---|---|---|
| 現行 catch-all | ``HostRegexp(`.*`)`` | 16 | `web-to-https-redirect` |
| `cert-demo`（live） | ``Host(`cert-demo.apps.hwyuan.uk`)`` | 32 | 實測勝過 catch-all（503 而非 301） |
| 未來 solver Ingress（推定） | ``Host(`whoami.apps.hwyuan.uk`) && PathPrefix(`/.well-known/acme-challenge/<token>`)`` | ≥75 | 會勝過 catch-all |
| 加排除（未套用） | ``HostRegexp(`.*`) && !PathPrefix(`/.well-known/acme-challenge/`)`` | 63 | **若未固定 priority，反而 > cert-demo 的 32**；必須加 `priority: 1` |

### 2.4 官方文件依據

- Let's Encrypt〈Challenge Types〉（2026-02-12 更新）：「Our implementation of the HTTP-01 challenge follows redirects, up to 10 redirects deep. It only accepts redirects to “http:” or “https:”, and only to ports 80 or 443. When redirected to an HTTPS URL, it does not validate certificates…」（https://letsencrypt.org/docs/challenge-types/）
- Traefik〈Rules & Priority〉：「To avoid path overlap, routes are sorted, by default, in descending order using rules length. The priority is directly equal to the length of the rule, and so the longest length has the highest priority.」（https://doc.traefik.io/traefik/reference/routing-configuration/http/routing/rules-and-priority/）
- Traefik〈ACME〉的 `httpChallenge` 段：「Redirection is fully compatible with the HTTP-01 challenge.」（https://doc.traefik.io/traefik/reference/install-configuration/tls/certificate-resolvers/acme/）；同頁另註明多個 Traefik 實例共用 Let's Encrypt／`acme.json` 時不具 HA，官方建議改用 cert-manager。

### 2.5 叢集現況

```console
$ kubectl get ns | grep -Ei 'cert|acme'
cert-demo              Active   10h          # 應用 namespace，不是 cert-manager
$ kubectl -n cert-manager get pods
No resources found in cert-manager namespace.
$ kubectl api-resources | grep -Ei 'cert-manager|acme'
（無輸出）
$ kubectl get ingress -A
NAMESPACE   NAME    CLASS     HOSTS             ADDRESS   PORTS   AGE
traefik     admin   traefik   admin.hwyuan.uk             80      59m
```

- cert-manager 尚未安裝（無 CRD、無 solver）；本次量測的是「純 catch-all、無任何 solver 路由」的情境。
- Traefik 的 `--providers.kubernetesingress` 已啟用；`admin` Ingress 顯示 `CLASS=traefik`。依此【推定】未來 solver Ingress 設 `ingressClassName: traefik` 即會被 Traefik 接收（實際仍待 cert-manager 安裝後驗證）。
- 本包未對叢集或 repo 做任何變更；只新增本文件。

## 3. 未解決事項

1. **cert-manager 未安裝**：solver Ingress 自動勝出的整段 HTTP-01 簽發流程尚未 live 驗證（本文件標為【推定】，依據為官方優先權規則＋`cert-demo` 實證）。待未來工作包安裝 cert-manager 後，用 staging CA 對 `whoami.apps.hwyuan.uk` 實測一次。
2. **建議的排除與 priority 調整未套用**：本包範圍只寫文件。若決定走 HTTP-01，需另開工作包修改 `hwyuan-gitops/platform/traefik/redirect-https.yaml`（加 `!PathPrefix` 並固定 `priority: 1`，或改由 solver Ingress 處理），再驗證。
3. **Traefik API 未開放**：port-forward 到 pod `:8080/api/...` 回 404，未能直接讀取 router 的 priority；本文件以規則長度計算與 live 行為（`cert-demo` 503、catch-all 301）間接驗證。
4. **BL-012 的 308 vs 301**：本次實測顯示為 method-dependent（GET → 301；HEAD／POST → 308），Location 相同。是否更新 BACKLOG 由 parent 決定（本包未改動 BACKLOG）。
5. **DNS 現值**：本次 `whoami.apps.hwyuan.uk` 解析為 32.184.216.21／54.188.250.23（與 WORKPKG-DN 記載之 IP 不同，Lab 環境會浮動）；重測時以當下 DNS 為準。
6. **catch-all 範圍**：``HostRegexp(`.*`)`` 會匹配所有到達該 NLB:80 的 Host；本次僅測 `whoami.apps.hwyuan.uk`、`foo.apps.hwyuan.uk` 與自訂 Host 標頭，其他網域（例如走不同 ELB 的 `admin.hwyuan.uk`）未納入。
