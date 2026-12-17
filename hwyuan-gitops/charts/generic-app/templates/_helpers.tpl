{{/*
generic-app 共用範本。
注意：本 chart 不對租戶字串使用 tpl（避免樣板注入）。
*/}}

{{- define "generic-app.name" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "generic-app.labels" -}}
app.kubernetes.io/name: {{ .Release.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end -}}

{{- define "generic-app.selectorLabels" -}}
app.kubernetes.io/name: {{ .Release.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{/* 映像參照：有 digest 用 digest，否則 repository:tag */}}
{{- define "generic-app.image" -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" .Values.image.repository .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" .Values.image.repository (default "latest" .Values.image.tag) -}}
{{- end -}}
{{- end -}}

{{/* 是否有 persistent 卷（true/false 字串） */}}
{{- define "generic-app.hasPersistent" -}}
{{- $r := false -}}
{{- range .Values.volumes -}}
{{- if eq .type "persistent" -}}
{{- $r = true -}}
{{- end -}}
{{- end -}}
{{- $r -}}
{{- end -}}

{{/* 卷名稱：自訂 name 優先，否則由 path 轉換。
   BUG-IE-1 修（WORKPKG-IE）：path 含底線（如 /var/jenkins_home）會轉出非法卷名
   （RFC 1123 不允許 `_`）→ API 拒收 StatefulSet。底線一併轉為 `-`，並小寫化
   （RFC 1123 亦不允許大寫；原本含大寫的路徑必然被 API 拒，故無向後相容問題）。 */}}
{{- define "generic-app.volName" -}}
{{- if .name -}}
{{- .name -}}
{{- else -}}
{{- replace "_" "-" (replace "/" "-" .path) | lower | trimPrefix "-" -}}
{{- end -}}
{{- end -}}

{{/* resources：自動注入 ephemeral-storage 預設值（對應 1.11a 方案上限） */}}
{{- define "generic-app.resources" -}}
{{- $res := deepCopy (.Values.resources | default dict) -}}
{{- $req := $res.requests | default dict -}}
{{- if not (hasKey $req "ephemeral-storage") -}}
{{- $_ := set $req "ephemeral-storage" "1Gi" -}}
{{- end -}}
{{- $lim := $res.limits | default dict -}}
{{- if not (hasKey $lim "ephemeral-storage") -}}
{{- $_ := set $lim "ephemeral-storage" "4Gi" -}}
{{- end -}}
resources:
  requests:
    {{- toYaml $req | nindent 4 }}
  limits:
    {{- toYaml $lim | nindent 4 }}
{{- end -}}

{{/* HEALTHCHECK → readinessProbe（CMD → exec；CMD-SHELL → /bin/sh -c；
     os: windows 時 CMD-SHELL 改用 powershell -Command——Windows 容器無 /bin/sh，
     沿用 linux wrapper 會造成探针永远失败（2.19 DoD「健康檢查」在 Windows 模式不可用）。
     預設不設 livenessProbe） */}}
{{- define "generic-app.probeCommandList" -}}
{{- $hc := .Values.healthcheck -}}
{{- $cmd := list -}}
{{- if eq (first $hc.test) "CMD" -}}
{{- $cmd = rest $hc.test -}}
{{- else if eq (first $hc.test) "CMD-SHELL" -}}
{{- if eq (.Values.os | default "linux") "windows" -}}
{{- $cmd = concat (list "powershell" "-Command") (list (join " " (rest $hc.test))) -}}
{{- else -}}
{{- $cmd = concat (list "/bin/sh" "-c") (list (join " " (rest $hc.test))) -}}
{{- end -}}
{{- end -}}
{{- $cmd | toJson -}}
{{- end -}}

{{- define "generic-app.readinessProbe" -}}
{{- $hc := .Values.healthcheck | default dict -}}
{{- if and (ne ($hc.source | default "none") "none") ($hc.test) -}}
readinessProbe:
  exec:
    command: {{ include "generic-app.probeCommandList" . }}
  periodSeconds: {{ $hc.intervalSeconds | default 30 }}
  timeoutSeconds: {{ $hc.timeoutSeconds | default 5 }}
  failureThreshold: {{ $hc.retries | default 3 }}
{{- end -}}
{{- end -}}

{{- define "generic-app.startupProbe" -}}
{{- $hc := .Values.healthcheck | default dict -}}
{{- if and (ne ($hc.source | default "none") "none") ($hc.test) (gt (int ($hc.startPeriodSeconds | default 0)) 0) -}}
startupProbe:
  exec:
    command: {{ include "generic-app.probeCommandList" . }}
  periodSeconds: {{ $hc.intervalSeconds | default 30 }}
  timeoutSeconds: {{ $hc.timeoutSeconds | default 5 }}
  failureThreshold: {{ $hc.retries | default 3 }}
{{- end -}}
{{- end -}}

{{/* Pod 層 securityContext：fsGroup、sysctls、shareProcessNamespace */}}
{{- define "generic-app.podSecurityContext" -}}
{{- if or .Values.fsGroup .Values.runOptions.sysctls .Values.runOptions.init }}
securityContext:
  {{- with .Values.fsGroup }}
  fsGroup: {{ . }}
  {{- end }}
  {{- with .Values.runOptions.sysctls }}
  sysctls:
    {{- toYaml . | nindent 4 }}
  {{- end }}
  {{- if .Values.runOptions.init }}
  shareProcessNamespace: true
  {{- end }}
{{- end }}
{{- end -}}

{{/* Container 層 securityContext：user（uid[:gid]）、capAdd、readOnlyRootFilesystem、privileged */}}
{{- define "generic-app.containerSecurityContext" -}}
{{- $user := .Values.user | default "" -}}
{{- if or $user .Values.runOptions.readOnlyRootFilesystem .Values.runOptions.capAdd .Values.runOptions.privileged }}
securityContext:
  {{- if $user }}
  {{- $parts := splitList ":" $user }}
  runAsUser: {{ int (index $parts 0) }}
  {{- if gt (len $parts) 1 }}
  runAsGroup: {{ int (index $parts 1) }}
  {{- end }}
  {{- end }}
  {{- with .Values.runOptions.capAdd }}
  capabilities:
    add:
      {{- toYaml . | nindent 8 }}
  {{- end }}
  {{- if .Values.runOptions.readOnlyRootFilesystem }}
  readOnlyRootFilesystem: true
  {{- end }}
  {{- if .Values.runOptions.privileged }}
  privileged: true
  {{- end }}
{{- end }}
{{- end -}}

{{/* Pod 卷：emptyDir、persistent（job/cronjob 模式掛 PVC）、shm、tmpfs */}}
{{- define "generic-app.volumes" -}}
{{- $isJob := or (eq .Values.mode "job") (eq .Values.mode "cronjob") -}}
{{- range .Values.volumes }}
{{- $vname := include "generic-app.volName" . }}
{{- if eq .type "emptyDir" }}
- name: {{ $vname }}
  emptyDir: {}
{{- else if eq .type "persistent" }}
{{- if $isJob }}
- name: {{ $vname }}
  persistentVolumeClaim:
    claimName: {{ printf "%s-%s" $.Release.Name $vname }}
{{- end }}
{{- end }}
{{- end }}
{{- with .Values.runOptions.shmSize }}
- name: dshm
  emptyDir:
    medium: Memory
    sizeLimit: {{ . }}
{{- end }}
{{- range $i, $t := .Values.runOptions.tmpfs }}
- name: tmpfs-{{ $i }}
  emptyDir:
    medium: Memory
    {{- with $t.size }}
    sizeLimit: {{ . }}
    {{- end }}
{{- end }}
{{- /* 1.23：dind sidecar 共享卷（socket 走 emptyDir，不暴露 2375/2376 TCP） */ -}}
{{- if .Values.runOptions.dockerSocket }}
- name: dind-socket
  emptyDir: {}
- name: dind-lib
  emptyDir: {}
{{- end }}
{{- end -}}

{{/* 對應的 volumeMounts */}}
{{- define "generic-app.volumeMounts" -}}
{{- range .Values.volumes }}
- name: {{ include "generic-app.volName" . }}
  mountPath: {{ .path }}
  {{- if .readOnly }}
  readOnly: true
  {{- end }}
{{- end }}
{{- with $.Values.runOptions.shmSize }}
- name: dshm
  mountPath: /dev/shm
{{- end }}
{{- range $i, $t := $.Values.runOptions.tmpfs }}
- name: tmpfs-{{ $i }}
  mountPath: {{ $t.path }}
{{- end }}
{{- if $.Values.runOptions.dockerSocket }}
- name: dind-socket
  mountPath: /var/run/docker
{{- end }}
{{- end -}}

{{/* volume-seed initContainer：以同一映像把映像原目錄內容複製到空卷（僅 persistent 卷）。
   BUG-IE-3 修（WORKPKG-IE）：映像可能沒有該路徑（例：busybox 無 /backup，examples/job.yaml
   原样集群失敗 Init:Error）→ 以 [ -d ] 存在性判斷，路徑不存在就跳過(seed 無所可seed)。
   BUG-IE-4 修（WORKPKG-IE）：非根映像（例：jenkins uid 1000）的 `cp -a` 對 root 持有的
   挂载點目錄做 preserve ownership/times → EPERM（Init:Error，無 values 層 workaround）。
   改以 root 執行 seed（`runAsUser: 0`）：`cp -a` 保留映像原始 ownership（实测 jenkins
   情境：种子檔維持 1000:1000，app 容器可寫）。不用 `cp -a --no-preserve=ownership`：
   busybox cp 不支援該選項（实测 busybox 1.36 `unrecognized option`），會破坏 busybox 系映像。
   BUG-IE-2 修（WORKPKG-IE）：EBS gp3 mkfs.ext4 於 PVC 根建 `lost+found`，postgres initdb
   拒绝非空資料目錄（CrashLoopBackOff）→ seed 尾部「僅當卷內只有 lost+found（新卷）」時
   將其移除；已有資料的卷完全不動（不具破壞性）。替代方案（PGDATA 子目錄）見 README。 */}}
{{- define "generic-app.seedInitContainers" -}}
{{- range .Values.volumes }}
{{- if eq .type "persistent" }}
- name: seed-{{ include "generic-app.volName" . }}
  image: {{ include "generic-app.image" $ }}
  securityContext:
    runAsUser: 0
  command:
    - /bin/sh
    - -c
    - |
      if [ -d {{ .path }} ]; then
        cp -a {{ .path }}/. /seed-target/ || exit 1
      fi
      if [ -d /seed-target/lost+found ] && [ -z "$(ls -A /seed-target | grep -vx lost+found)" ]; then
        rm -rf /seed-target/lost+found
      fi
  volumeMounts:
    - name: {{ include "generic-app.volName" . }}
      mountPath: /seed-target
{{- end }}
{{- end }}
{{- end }}

{{/* 应用容器（Deployment／StatefulSet／Job／CronJob 共用） */}}
{{- define "generic-app.appContainer" -}}
- name: app
  image: {{ include "generic-app.image" . }}
  {{- with .Values.command }}
  command:
    {{- toYaml . | nindent 4 }}
  {{- end }}
  {{- with .Values.args }}
  args:
    {{- toYaml . | nindent 4 }}
  {{- end }}
  {{- with .Values.workingDir }}
  workingDir: {{ . | quote }}
  {{- end }}
  {{- if or .Values.stdin (eq .Values.mode "interactive") }}
  stdin: true
  {{- end }}
  {{- if or .Values.tty (eq .Values.mode "interactive") }}
  tty: true
  {{- end }}
  {{- with .Values.ports }}
  ports:
    {{- range . }}
    - name: {{ .name }}
      containerPort: {{ .containerPort }}
      protocol: {{ .protocol | default "TCP" }}
    {{- end }}
  {{- end }}
  {{- if or .Values.env .Values.runOptions.dockerSocket }}
  env:
    {{- with .Values.env }}
    {{- toYaml . | nindent 4 }}
    {{- end }}
    {{- if $.Values.runOptions.dockerSocket }}
    - name: DOCKER_HOST
      value: unix:///var/run/docker/docker.sock
    {{- end }}
  {{- end }}
  {{- with .Values.secretEnv }}
  envFrom:
    {{- range . }}
    - secretRef:
        name: {{ . }}
    {{- end }}
  {{- end }}
  {{- $rp := include "generic-app.readinessProbe" . }}
  {{- if $rp }}
  {{ $rp | nindent 2 }}
  {{- end }}
  {{- $sp := include "generic-app.startupProbe" . }}
  {{- if $sp }}
  {{ $sp | nindent 2 }}
  {{- end }}
  {{- include "generic-app.resources" . | nindent 2 }}
  {{- $sc := include "generic-app.containerSecurityContext" . }}
  {{- if $sc }}
  {{ $sc | nindent 2 }}
  {{- end }}
  {{- if or $.Values.volumes $.Values.runOptions.shmSize $.Values.runOptions.tmpfs $.Values.runOptions.dockerSocket }}
  volumeMounts:
    {{- include "generic-app.volumeMounts" . | nindent 4 }}
  {{- end }}
{{- end -}}

{{/* 1.23：dind sidecar（runOptions.dockerSocket: true 時注入；無任何 TCP 埠）。
   BUG-IE-5 修（WORKPKG-IE，DoD 違反）：docker:dind entrypoint 預設 DOCKER_TLS_CERTDIR=/certs
   → dockerd 自動加聽 `tcp://0.0.0.0:2376`（tlsverify），集群實測 pod netns `:::2376 LISTEN`，
   違反 DoD「ss -lnt 看不到 2375/2376」→ 显式設 `DOCKER_TLS_CERTDIR=""` 关闭 TLS 預設，
   dockerd 只听 chart args 的 unix socket（实测 docker 27 entrypoint 行為）。 */}}
{{- define "generic-app.dindContainer" -}}
- name: dind
  image: {{ printf "%s:%s" .Values.dind.image (.Values.dind.tag | default "27-dind") | quote }}
  env:
    - name: DOCKER_TLS_CERTDIR
      value: ""
  args:
    - --host=unix:///var/run/docker/docker.sock
  securityContext:
    privileged: true
  volumeMounts:
    - name: dind-socket
      mountPath: /var/run/docker
    - name: dind-lib
      mountPath: /var/lib/docker
  {{- with .Values.dind.resources }}
  resources:
    {{- toYaml . | nindent 4 }}
  {{- end }}
{{- end -}}

{{/* Pod spec 共用欄位（enableServiceLinks／automountServiceAccountToken 一律 false，對應 1.21 DoD） */}}
{{- define "generic-app.podSpec" -}}
{{- if and (eq .Values.os "windows") .Values.runOptions.privileged }}
{{- fail "os: windows 不支援 runOptions.privileged（Windows 一律 false）" }}
{{- end }}
{{- if and (eq .Values.os "windows") .Values.runOptions.dockerSocket }}
{{- fail "os: windows 不支援 runOptions.dockerSocket（2.19 DoD：Windows 模式不產生 dind）" }}
{{- end }}
{{- if eq .Values.os "windows" }}
os:
  name: windows
runtimeClassName: {{ .Values.runtimeClassName | default "windows-2022" | quote }}
{{- else if .Values.runtimeClassName }}
{{/* 1.23／1.24：linux RuntimeClass——非空才渲染（例：kata；VAP tenant-host-isolation 要求
   共享池 privileged（如 dind）跑在 runtimeClassName: kata 或專屬節點） */}}
runtimeClassName: {{ .Values.runtimeClassName | quote }}
{{- else if eq .Values.tier "shared" }}
{{/* BZ3（2026-12-17）：共享池（tier=shared，chart 預設）強制 runtimeClassName: kata——
   VAP tenant-runtimeclass-and-nodes 要求共享池 Pod 必須 runtimeClassName=kata
   （未指定 → 拒），Kyverno shared-pool-mutate-cel 亦注入同值作為後備。chart 直接
   寫死使 manifest 與准入行為一致。注意：kata RuntimeClass 的 nodeSelector 已限定
   有 KVM 的節點（node-restriction.kubernetes.io/kvm=true，目前僅 worker-kvm
   m8i.large）——容量與排程註記見 docs/WORKPKG-BZ3.md。 */}}
runtimeClassName: "kata"
{{- end }}
enableServiceLinks: false
automountServiceAccountToken: false
terminationGracePeriodSeconds: {{ .Values.terminationGracePeriodSeconds }}
{{- with .Values.nodeSelector }}
nodeSelector:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{/* 2.19：tolerations——os: windows 時預設附加 os=windows NoSchedule；使用者自訂值合併在後 */}}
{{- $tols := deepCopy (.Values.tolerations | default list) -}}
{{- if eq .Values.os "windows" -}}
{{- $hasOsTol := false -}}
{{- range $tols -}}
{{- if and (hasKey . "key") (hasKey . "value") (eq .key "os") (eq .value "windows") -}}{{- $hasOsTol = true -}}{{- end -}}
{{- end -}}
{{- if not $hasOsTol -}}
{{- $tols = append $tols (dict "key" "os" "operator" "Equal" "value" "windows" "effect" "NoSchedule") -}}
{{- end -}}
{{- end -}}
{{- if $tols }}
tolerations:
  {{- toYaml $tols | nindent 2 }}
{{- end }}
{{- /* hostname 為 IngressRoute Host 規則用（可含點）；不可渲染進 spec.hostname（K8s 不允許含點） */}}
{{- with .Values.runOptions.hostAliases }}
hostAliases:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- include "generic-app.podSecurityContext" . }}
{{- with .Values.topologySpread }}
{{- if .enabled }}
topologySpreadConstraints:
  - maxSkew: {{ .maxSkew | default 1 }}
    topologyKey: {{ .topologyKey | default "kubernetes.io/hostname" }}
    whenUnsatisfiable: {{ .whenUnsatisfiable | default "ScheduleAnyway" }}
    labelSelector:
      matchLabels:
        {{- include "generic-app.selectorLabels" $ | nindent 10 }}
{{- end }}
{{- end }}
{{- if or $.Values.volumes $.Values.runOptions.shmSize $.Values.runOptions.tmpfs $.Values.runOptions.dockerSocket }}
volumes:
  {{- include "generic-app.volumes" . | nindent 2 }}
{{- end }}
{{- if eq (include "generic-app.hasPersistent" .) "true" }}
initContainers:
  {{- include "generic-app.seedInitContainers" . | nindent 2 }}
{{- end }}
{{- with .Values.imagePullSecrets }}
imagePullSecrets:
  {{- toYaml . | nindent 2 }}
{{- end }}
containers:
  {{- include "generic-app.appContainer" . | nindent 2 }}
  {{- if .Values.runOptions.dockerSocket }}
  {{- include "generic-app.dindContainer" . | nindent 2 }}
  {{- end }}
{{- end -}}

{{/* Pod template labels：selectorLabels ＋（rebalance.enabled 且無持久卷時）搬移標籤（1.52）。
   標籤名對齊 architecture.md 動態調整分配表與 descheduler policy（platform.hwyuan.uk/rebalance: allowed）；
   有 PVC 的 Pod descheduler 不搬（ignorePvcPods），故不加標籤 */}}
{{- define "generic-app.podLabels" -}}
{{- include "generic-app.selectorLabels" . }}
{{- if and .Values.rebalance.enabled (ne (include "generic-app.hasPersistent" . | trim) "true") }}
platform.hwyuan.uk/rebalance: "allowed"
{{- end }}
{{- end -}}

{{/* job/cronjob 的 restartPolicy：Always 不合法，改 OnFailure */}}
{{- define "generic-app.jobRestartPolicy" -}}
{{- $rp := .Values.restartPolicy | default "Never" -}}
{{- if eq $rp "Always" -}}
{{- "OnFailure" -}}
{{- else -}}
{{- $rp -}}
{{- end -}}
{{- end -}}