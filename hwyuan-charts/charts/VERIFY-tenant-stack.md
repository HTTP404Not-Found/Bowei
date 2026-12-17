# VERIFY — tenant／stack chart 驗證記錄

日期：2026-12-16（Asia/Taipei）
工具：helm v4.3.3（`$HOME/.local/bin/helm`）、Go go1.27.4、KubeClientVersion v1.37
工作目錄：`/home/ubuntu/hwyuan/hwyuan-charts`
備註：`charts/generic-app` 由另一個子代理建中，本驗證不涉及、未修改。

## 1. helm lint（兩個 chart）

指令：

```
helm lint charts/tenant charts/stack
```

實際輸出（**退出碼 0**）：

```
==> Linting charts/tenant
[INFO] Chart.yaml: icon is recommended

==> Linting charts/stack
[INFO] Chart.yaml: icon is recommended

2 chart(s) linted, 0 chart(s) failed
```

## 2. helm template — tenant

指令：

```
helm template demo charts/tenant -f charts/tenant/examples/default.yaml
```

**退出碼 0**。完整輸出：

```yaml
---
# Source: tenant/templates/namespace.yaml
# 任務 1.19：租戶 namespace；〈介面定義 10〉PSA 設為 privileged（實際把關由 Kyverno＋VAP）
apiVersion: v1
kind: Namespace
metadata:
  name: t-alice
  labels:
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: tenant-0.1.0
    pod-security.kubernetes.io/enforce: privileged
    pod-security.kubernetes.io/enforce-version: latest
    pod-security.kubernetes.io/audit: privileged
    pod-security.kubernetes.io/warn: privileged
---
# Source: tenant/templates/networkpolicy.yaml
# 〈介面定義 10〉「網路政策（修正後）」（任務 1.19）：
# - 入站：允許同 namespace；允許 Traefik（租戶 entrypoint）所在 namespace
# - 出站：CoreDNS（kube-system，UDP／TCP 53）；同 namespace；網際網路
# - IMDS（169.254.0.0/16）與 Pod／Service／VPC CIDR 往返的「阻擋」由 Calico
#   GlobalNetworkPolicy 處理（k8s NetworkPolicy 只能允許列、無法表達否定），
#   見 globalnetworkpolicy.yaml
# - expose: tcp/udp 的對應埠入站由 generic-app chart 依應用產生（1.24），不在本 chart
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: tenant-baseline
  namespace: t-alice
  labels:
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: tenant-0.1.0
spec:
  podSelector: {}
  policyTypes:
    - Ingress
    - Egress
  ingress:
    # 入站：允許同 namespace
    - from:
        - podSelector: {}
    # 入站：允許 Traefik（租戶 entrypoint）所在 namespace
    - from:
        - namespaceSelector:
            matchExpressions:
              - key: kubernetes.io/metadata.name
                operator: In
                values:
                  - "traefik"
  egress:
    # 出站：CoreDNS（UDP／TCP 53）
    - to:
        - namespaceSelector:
            matchExpressions:
              - key: kubernetes.io/metadata.name
                operator: In
                values:
                  - "kube-system"
      ports:
        - port: 53
          protocol: UDP
        - port: 53
          protocol: TCP
    # 出站：允許同 namespace
    - to:
        - podSelector: {}
    # 出站：允許網際網路（允許列 CIDR；
    # 排除 Pod／Service／VPC CIDR 與 IMDS 由 calicoGlobalPolicy 的 deny 處理，
    # k8s NetworkPolicy 無法表達「0.0.0.0/0 但排除 X」）
    - to:
        - ipBlock:
            cidr: "0.0.0.0/0"
---
# Source: tenant/templates/resourcequota.yaml
# 任務 1.61：每個 namespace 有 ResourceQuota；方案配額數值由 portal-api 注入（1.53 检查租戶總量）
apiVersion: v1
kind: ResourceQuota
metadata:
  name: tenant-quota
  namespace: t-alice
  labels:
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: tenant-0.1.0
spec:
  hard:
    limits.cpu: "8"
    limits.memory: 16Gi
    persistentvolumeclaims: "10"
    pods: "20"
    requests.cpu: "4"
    requests.memory: 8Gi
    requests.storage: 50Gi
---
# Source: tenant/templates/limitrange.yaml
# 〈介面定義 10〉：租戶 Pod 必須有 resources（含 ephemeral-storage）；
# LimitRange 提供容器未声明時的預設值
apiVersion: v1
kind: LimitRange
metadata:
  name: tenant-defaults
  namespace: t-alice
  labels:
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: tenant-0.1.0
spec:
  limits:
    - type: Container
      default:
        limits:
          cpu: "1"
          memory: 1Gi
        requests:
          cpu: 100m
          memory: 128Mi
      defaultRequest:
        requests:
          cpu: 100m
          memory: 128Mi
---
# Source: tenant/templates/globalnetworkpolicy.yaml
# Calico GlobalNetworkPolicy（〈介面定義 10〉的 deny 項；任務 1.19／1.19a）：
# - 拒絕 169.254.0.0/16（含 IMDS 169.254.169.254）
# - 拒絕 Pod／Service／VPC CIDR 往返（deniedNets 由 portal-api 依叢集注入）
# - 依信任等級拒絕 TCP 25／465／587 與 UDP 放大埠
# k8s NetworkPolicy 只能允許列，故所有 deny 由此實作；GNP 優先序高於租戶政策
# （Calico 多政策語義：流量須通過所有選取它的政策，任一 deny 即擋）。
# 【推定】namespaceSelector 欄位與表示式語法需以 kubectl 對實際 Calico 版本實測
# （與计划「實作時以 kubectl 實測」的約定一致）；若 1.19a 已部署全域 GNP，
# 請將 calicoGlobalPolicy.enabled 設為 false 避免重複。
apiVersion: projectcalico.org/v3
kind: GlobalNetworkPolicy
metadata:
  name: t-alice-deny
  labels:
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: tenant-0.1.0
spec:
  order: 100
  types:
    - Egress
  namespaceSelector: "platform.hwyuan.uk/tenant == 'alice'"
  egress:
    # 拒絕 link-local（IMDS）與叢集內部網段（Pod／Service／VPC CIDR）往返
    - action: Deny
      destination:
        nets:
          - "169.254.0.0/16"
    # 拒絕郵件埠（TCP 25／465／587）
    - action: Deny
      protocol: TCP
      destination:
        ports:
          - 25
          - 465
          - 587
    # 拒絕 UDP 放大埠
    - action: Deny
      protocol: UDP
      destination:
        ports:
          - 19
          - 123
          - 137
          - 138
          - 1900
          - 5353
          - 11211
    # 基準：允許其他出站（否則本 GNP 會把選取 namespace 的出站全部擋掉）
    - action: Allow
```

另測：`helm template demo-empty charts/tenant`（預設 values、`tenant` 留空）**退出碼 0**、輸出為空（設計：留空時算繪不出任何資源，方便 lint／dry-run）。

## 3. helm template — stack（examples/default.yaml：db＋cache＋web）

指令：

```
helm template s-demo charts/stack -f charts/stack/examples/default.yaml
```

**退出碼 0**。完整輸出：

```yaml
---
# Source: stack/templates/namespace.yaml
# 任務 1.61：堆疊 namespace t-<用戶>--<堆疊>，帶租戶標籤 →
# 所有准入政策（Kyverno／VAP）與預設網路政策照常適用（〈介面定義 18〉）
apiVersion: v1
kind: Namespace
metadata:
  name: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    pod-security.kubernetes.io/enforce: privileged
    pod-security.kubernetes.io/enforce-version: latest
    pod-security.kubernetes.io/audit: privileged
    pod-security.kubernetes.io/warn: privileged
---
# Source: stack/templates/networkpolicy-networks.yaml
# 任務 1.60：自訂網路 → NetworkPolicy，只有同網路的服務互通。
# 注意：k8s NetworkPolicy 為「允許列聯集」語義；若基準政策的 allowSameNamespace
# 仍為 true，同 namespace 互通會覆蓋本隔離（嚴格隔離時請設 false）。
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: net-backend
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
spec:
  podSelector:
    matchExpressions:
      - key: platform.hwyuan.uk/network-backend
        operator: In
        values:
          - "true"
  policyTypes:
    - Ingress
    - Egress
  ingress:
    # 只允許同網路的服務（带相同網路標籤的 Pod）
    - from:
        - podSelector:
            matchExpressions:
              - key: platform.hwyuan.uk/network-backend
                operator: In
                values:
                  - "true"
  egress:
    - to:
        - podSelector:
            matchExpressions:
              - key: platform.hwyuan.uk/network-backend
                operator: In
                values:
                  - "true"
    # 維持 DNS 與網際網路出站（被本政策選取後，基準政策的其他規則仍為聯集的一部分，
    # 但此處顯式保留，避免 allowSameNamespace: false 時斷線）
    - to:
        - namespaceSelector:
            matchExpressions:
              - key: kubernetes.io/metadata.name
                operator: In
                values:
                  - "kube-system"
      ports:
        - port: 53
          protocol: UDP
        - port: 53
          protocol: TCP
    - to:
        - ipBlock:
            cidr: "0.0.0.0/0"

---
# Source: stack/templates/networkpolicy-networks.yaml
# 任務 1.60：自訂網路 → NetworkPolicy，只有同網路的服務互通。
# 注意：k8s NetworkPolicy 為「允許列聯集」語義；若基準政策的 allowSameNamespace
# 仍為 true，同 namespace 互通會覆蓋本隔離（嚴格隔離時請設 false）。
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: net-frontend
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
spec:
  podSelector:
    matchExpressions:
      - key: platform.hwyuan.uk/network-frontend
        operator: In
        values:
          - "true"
  policyTypes:
    - Ingress
    - Egress
  ingress:
    # 只允許同網路的服務（带相同網路標籤的 Pod）
    - from:
        - podSelector:
            matchExpressions:
              - key: platform.hwyuan.uk/network-frontend
                operator: In
                values:
                  - "true"
  egress:
    - to:
        - podSelector:
            matchExpressions:
              - key: platform.hwyuan.uk/network-frontend
                operator: In
                values:
                  - "true"
    # 維持 DNS 與網際網路出站（被本政策選取後，基準政策的其他規則仍為聯集的一部分，
    # 但此處顯式保留，避免 allowSameNamespace: false 時斷線）
    - to:
        - namespaceSelector:
            matchExpressions:
              - key: kubernetes.io/metadata.name
                operator: In
                values:
                  - "kube-system"
      ports:
        - port: 53
          protocol: UDP
        - port: 53
          protocol: TCP
    - to:
        - ipBlock:
            cidr: "0.0.0.0/0"
---
# Source: stack/templates/networkpolicy.yaml
# 基準網路政策（1.60：堆疊之間預設不互通）：
# - 入站：同 namespace（allowSameNamespace）、Traefik 所在 namespace、
#   同租戶堆疊（僅 allowTenantStacks: true 時）
# - 出站：CoreDNS、同 namespace（同上開關）、網際網路、同租戶堆疊（同上開關）
# - IMDS／Pod／Service／VPC CIDR 的 deny 由 tenant chart 的 Calico GlobalNetworkPolicy
#   處理（本 namespace 帶 platform.hwyuan.uk/tenant 標籤，GNP 照常生效）
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: stack-baseline
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
spec:
  podSelector: {}
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - namespaceSelector:
            matchExpressions:
              - key: kubernetes.io/metadata.name
                operator: In
                values:
                  - "traefik"
  egress:
    - to:
        - namespaceSelector:
            matchExpressions:
              - key: kubernetes.io/metadata.name
                operator: In
                values:
                  - "kube-system"
      ports:
        - port: 53
          protocol: UDP
        - port: 53
          protocol: TCP
    - to:
        - ipBlock:
            cidr: "0.0.0.0/0"
---
# Source: stack/templates/resourcequota.yaml
# 任務 1.61：每個堆疊 namespace 有 ResourceQuota；租戶總量由 portal-api 檢查（1.53）
apiVersion: v1
kind: ResourceQuota
metadata:
  name: stack-quota
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
spec:
  hard:
    limits.cpu: "8"
    limits.memory: 16Gi
    persistentvolumeclaims: "10"
    pods: "20"
    requests.cpu: "4"
    requests.memory: 8Gi
    requests.storage: 50Gi
---
# Source: stack/templates/limitrange.yaml
apiVersion: v1
kind: LimitRange
metadata:
  name: stack-defaults
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
spec:
  limits:
    - type: Container
      default:
        limits:
          cpu: "1"
          memory: 1Gi
        requests:
          cpu: 100m
          memory: 128Mi
      defaultRequest:
        requests:
          cpu: 100m
          memory: 128Mi
---
# Source: stack/templates/pvc.yaml
# 任務 1.59：具名卷 → 每個堆疊各自的 PVC（大小預設依方案，由 portal-api 注入）
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: db-data
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: ebs-gp3
  resources:
    requests:
      storage: 10Gi
---
# Source: stack/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: cache
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: cache
  annotations:
    argocd.argoproj.io/sync-wave: "1"
spec:
  clusterIP: None
  selector:
    app.kubernetes.io/name: cache
    app.kubernetes.io/instance: s-demo
  ports:
    - name: redis
      port: 6379
      targetPort: 6379
      protocol: TCP

---
# Source: stack/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: redis-primary
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: cache
  annotations:
    argocd.argoproj.io/sync-wave: "1"
spec:
  clusterIP: None
  selector:
    app.kubernetes.io/name: cache
    app.kubernetes.io/instance: s-demo
  ports:
    - name: redis
      port: 6379
      targetPort: 6379
      protocol: TCP


---
# Source: stack/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: db
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: db
  annotations:
    argocd.argoproj.io/sync-wave: "1"
spec:
  clusterIP: None
  selector:
    app.kubernetes.io/name: db
    app.kubernetes.io/instance: s-demo
  ports:
    - name: mysql
      port: 3306
      targetPort: 3306
      protocol: TCP


---
# Source: stack/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: web
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: web
  annotations:
    argocd.argoproj.io/sync-wave: "1"
spec:
  clusterIP: None
  selector:
    app.kubernetes.io/name: web
    app.kubernetes.io/instance: s-demo
  ports:
    - name: http
      port: 80
      targetPort: 80
      protocol: TCP
---
# Source: stack/templates/deployment.yaml
# 任務 1.58：逐服務产生 generic-app 式資源（generic-app 範本的可重用等價實作）
apiVersion: apps/v1
kind: Deployment
metadata:
  name: cache
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: cache
  annotations:
    # depends_on → sync wave（1.58）：wave = 1 + max(各依赖 wave)；
    # Argo CD 依 wave 部署，前一個 wave 未 Healthy 時不部署下一個
    argocd.argoproj.io/sync-wave: "1"
spec:
  replicas: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: cache
      app.kubernetes.io/instance: s-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: cache
        app.kubernetes.io/instance: s-demo
        platform.hwyuan.uk/network-backend: "true"
    spec:
      enableServiceLinks: false
      automountServiceAccountToken: false
      containers:
        - name: cache
          image: "123456789012.dkr.ecr.us-east-1.amazonaws.com/docker-hub/redis:7"
          ports:
            - name: redis
              containerPort: 6379
              protocol: TCP
          resources:
            requests:
              ephemeral-storage: 1Gi
            limits:
              ephemeral-storage: 4Gi

---
# Source: stack/templates/deployment.yaml
# 任務 1.58：逐服務产生 generic-app 式資源（generic-app 範本的可重用等價實作）
apiVersion: apps/v1
kind: Deployment
metadata:
  name: db
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: db
  annotations:
    # depends_on → sync wave（1.58）：wave = 1 + max(各依赖 wave)；
    # Argo CD 依 wave 部署，前一個 wave 未 Healthy 時不部署下一個
    argocd.argoproj.io/sync-wave: "1"
spec:
  replicas: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: db
      app.kubernetes.io/instance: s-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: db
        app.kubernetes.io/instance: s-demo
        platform.hwyuan.uk/network-backend: "true"
        platform.hwyuan.uk/vol-db-data: "true"
    spec:
      enableServiceLinks: false
      automountServiceAccountToken: false
      containers:
        - name: db
          image: "123456789012.dkr.ecr.us-east-1.amazonaws.com/docker-hub/mariadb@sha256:0000000000000000000000000000000000000000000000000000000000000000"
          ports:
            - name: mysql
              containerPort: 3306
              protocol: TCP
          env:
            - name: MARIADB_ROOT_PASSWORD
              value: change-me
          resources:
            requests:
              ephemeral-storage: 1Gi
            limits:
              ephemeral-storage: 4Gi
          volumeMounts:
            - name: db-data
              mountPath: "/var/lib/mysql"
      volumes:
        - name: db-data
          persistentVolumeClaim:
            claimName: db-data

---
# Source: stack/templates/deployment.yaml
# 任務 1.58：逐服務产生 generic-app 式資源（generic-app 範本的可重用等價實作）
apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
  namespace: t-alice--blog
  labels:
    app.kubernetes.io/instance: s-demo
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: blog
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: web
  annotations:
    # depends_on → sync wave（1.58）：wave = 1 + max(各依赖 wave)；
    # Argo CD 依 wave 部署，前一個 wave 未 Healthy 時不部署下一個
    argocd.argoproj.io/sync-wave: "2"
spec:
  replicas: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: web
      app.kubernetes.io/instance: s-demo
  template:
    metadata:
      labels:
        app.kubernetes.io/name: web
        app.kubernetes.io/instance: s-demo
        platform.hwyuan.uk/network-frontend: "true"
        platform.hwyuan.uk/network-backend: "true"
    spec:
      enableServiceLinks: false
      automountServiceAccountToken: false
      # 1.58：initContainer 等待依賴服務有 Ready 端點（Pod 重啟時也有效）；
      # service_completed_successfully 的依赖由 sync wave＋Job 完成语义处理，不在此等待
      initContainers:
        - name: wait-for-deps
          image: "platform-helpers/wait-toolbox:latest"
          command: ["/bin/sh", "-c"]
          args:
            - |
              until nc -z cache 6379; do sleep 2; done
              until nc -z db 3306; do sleep 2; done
      containers:
        - name: web
          image: "123456789012.dkr.ecr.us-east-1.amazonaws.com/docker-hub/nginx:1.27"
          ports:
            - name: http
              containerPort: 80
              protocol: TCP
          resources:
            requests:
              ephemeral-storage: 1Gi
            limits:
              ephemeral-storage: 4Gi
```

重點檢查（自上述輸出）：

- namespace `t-alice--blog` 帶 `platform.hwyuan.uk/tenant: "alice"` 標籤（1.61）
- Deployment sync wave：`cache`＝1、`db`＝1、`web`＝2（`web.dependsOn: [db, cache]` → 拓撲計算正確，1.58）
- `web` 帶 `wait-for-deps` initContainer：`until nc -z cache 6379`／`until nc -z db 3306`（1.58）
- headless Service（`clusterIP: None`）：`db`、`cache`、`web` 同名；`cache` 另有 `extraServiceNames` 产生的 `redis-primary`（1.60）
- PVC `db-data`：10Gi／storageClass `ebs-gp3`／ReadWriteOnce（1.59）
- NetworkPolicy：`stack-baseline`（範例設 `allowSameNamespace: false` → 無同 namespace 規則，堆疊預設不互通）＋ `net-frontend`、`net-backend`（1.60）
- 所有 workload：`enableServiceLinks: false`、`automountServiceAccountToken: false`、resources 自動含 ephemeral-storage（requests 1Gi／limits 4Gi）
- 無卷／無 secrets 的服務不渲染空的 `volumeMounts:`／`volumes:`

## 4. helm template — stack（負例：循環依賴應被拒）

指令：

```
helm template s-cycle charts/stack -f charts/stack/examples/cycle.yaml
```

預期退出碼 1。**實際退出碼 1**，stderr：

```
Error: execution error at (stack/templates/deployment.yaml:4:13): stack chart: 偵測到循環依賴（服務 "web"）；循環依賴被拒絕，請修正 dependsOn

Use --debug flag to render out invalid YAML
```

→ 循環依賴（web ↔ db）在模板渲染階段即 fail，符合 1.58「循環依賴被拒」。

## 5. helm template — stack（service_completed_successfully → Job）

臨時 values（`migrate` 被 `web` 以 `condition: service_completed_successfully` 依赖）：

```
helm template s-job charts/stack -f jobvals.yaml
```

**退出碼 0**。算繪結果：

- `migrate` → `kind: Job`（batch/v1，sync-wave "1"，restartPolicy OnFailure）
- `web` → `kind: Deployment`（sync-wave "2"），**不帶** wait-for-deps initContainer（completed-successfully 依赖由 sync wave＋Job 完成语义处理）

關鍵輸出片段：

```yaml
1.58：service_completed_successfully 的依赖（或 mode: job）→ Job；
# Argo CD 等 Job 完成（Healthy）後才部署下一個 wave
apiVersion: batch/v1
kind: Job
metadata:
  name: migrate
  namespace: t-alice--jobs-test
  labels:
    app.kubernetes.io/instance: s-job
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: stack-0.1.0
    platform.hwyuan.uk/stack: jobs-test
    platform.hwyuan.uk/tenant: "alice"
    app.kubernetes.io/name: migrate
  annotations:
    argocd.argoproj.io/sync-wave: "1"
spec:
  backoffLimit: 6
  template:
    metadata:
      labels:
        app.kubernetes.io/name: migrate
        app.kubernetes.io/instance: s-job
    spec:
      enableServiceLinks: false
      automountServiceAccountToken: false
      restartPolicy: OnFailure
      containers:
        - name: migrate
          image: "example/migrate:1"
```

## 結論

| 檢查 | 結果 |
|---|---|
| `helm lint charts/tenant charts/stack` | ✅ 退出碼 0（僅 INFO: icon is recommended） |
| `helm template` tenant（examples/default.yaml） | ✅ 退出碼 0 |
| `helm template` tenant（預設 values，tenant 留空） | ✅ 退出碼 0，輸出為空 |
| `helm template` stack（examples/default.yaml） | ✅ 退出碼 0 |
| `helm template` stack（examples/cycle.yaml 負例） | ✅ 退出碼 1，正確報「循環依賴被拒」 |
| Job 转换（service_completed_successfully） | ✅ 退出碼 0，migrate→Job wave 1、web→Deployment wave 2 |
