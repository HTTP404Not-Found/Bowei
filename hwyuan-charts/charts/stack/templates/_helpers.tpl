{{/*
stack chart 共用範本（任務 1.58–1.61）。
注意：本 chart 不對租戶字串使用 tpl（避免樣板注入）。
*/}}

{{- define "stack.nsName" -}}
{{- if .Values.name -}}
{{- .Values.name -}}
{{- else -}}
{{- printf "t-%s--%s" .Values.tenant .Values.stack -}}
{{- end -}}
{{- end -}}

{{- define "stack.labels" -}}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
platform.hwyuan.uk/stack: {{ .Values.stack }}
platform.hwyuan.uk/tenant: {{ .Values.tenant | quote }}
{{- end -}}

{{/* 映像參照：有 digest 用 digest，否則 repository:tag */}}
{{- define "stack.image" -}}
{{- $img := . -}}
{{- if kindIs "string" $img -}}
{{- $img -}}
{{- else -}}
{{- if $img.digest -}}
{{- printf "%s@%s" $img.repository $img.digest -}}
{{- else -}}
{{- printf "%s:%s" $img.repository ($img.tag | default "latest") -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* dependsOn 正規化：輸出 YAML list of {name, condition}；
    支援列（字串，condition 預設 service_started）與 map（{名稱: {condition: ...}}） */}}
{{- define "stack.depList" -}}
{{- $out := list -}}
{{- $d := .dependsOn -}}
{{- if $d -}}
{{- if kindIs "map" $d -}}
{{- range $k, $v := $d -}}
{{- $cond := "service_started" -}}
{{- if kindIs "map" $v -}}
{{- $cond = $v.condition | default "service_started" -}}
{{- end -}}
{{- $out = append $out (dict "name" $k "condition" $cond) -}}
{{- end -}}
{{- else -}}
{{- range $d -}}
{{- $out = append $out (dict "name" . "condition" "service_started") -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- $out | toYaml -}}
{{- end -}}

{{/* sync wave（1.58）：wave = 1 + max(各依赖的 wave)；
    循环依赖拒绝：递归深度超过服务数即 fail */}}
{{- define "stack.wave" -}}
{{- $services := .services -}}
{{- $name := .name -}}
{{- $depth := .depth | default 0 | int -}}
{{- if not (hasKey $services $name) -}}
{{- fail (printf "stack chart: dependsOn 引用的服務 %q 不存在" $name) -}}
{{- end -}}
{{- if gt $depth (len $services) -}}
{{- fail (printf "stack chart: 偵測到循環依賴（服務 %q）；循環依賴被拒絕，請修正 dependsOn" $name) -}}
{{- end -}}
{{- $svc := index $services $name -}}
{{- $deps := $svc.dependsOn | default list -}}
{{- $max := 0 -}}
{{- if kindIs "map" $deps -}}
{{- range $k, $v := $deps -}}
{{- $w := include "stack.wave" (dict "services" $services "name" $k "depth" (add $depth 1)) | int -}}
{{- if gt $w $max -}}{{- $max = $w -}}{{- end -}}
{{- end -}}
{{- else -}}
{{- range $deps -}}
{{- $w := include "stack.wave" (dict "services" $services "name" . "depth" (add $depth 1)) | int -}}
{{- if gt $w $max -}}{{- $max = $w -}}{{- end -}}
{{- end -}}
{{- end -}}
{{- add $max 1 -}}
{{- end -}}

{{/* 是否為 Job（1.58）：mode: job，或任何其他服務以 service_completed_successfully 依赖它。
    dependsOn 支援列（字串，condition 預設 service_started）與 map（{名稱: {condition: ...}}）。 */}}
{{- define "stack.isJob" -}}
{{- $services := .services -}}
{{- $name := .name -}}
{{- $svc := index $services $name -}}
{{- $job := eq ($svc.mode | default "service") "job" -}}
{{- range $otherName, $other := $services -}}
{{- $d := $other.dependsOn -}}
{{- if $d -}}
{{- if kindIs "map" $d -}}
{{- range $k, $v := $d -}}
{{- $cond := "service_started" -}}
{{- if kindIs "map" $v -}}
{{- $cond = $v.condition | default "service_started" -}}
{{- end -}}
{{- if and (eq $k $name) (eq $cond "service_completed_successfully") -}}
{{- $job = true -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- $job -}}
{{- end -}}

{{/* network_mode 正規化（1.60）：支援 "service:<名稱>" 字串或 {service: <名稱>} map；
     回傳 sidecar 要併入的目標服務名稱，非 sidecar 回傳空字串 */}}
{{- define "stack.networkModeService" -}}
{{- $nm := .networkMode -}}
{{- if $nm -}}
{{- if kindIs "string" $nm -}}
{{- if hasPrefix "service:" $nm -}}
{{- trimPrefix "service:" $nm -}}
{{- end -}}
{{- else if kindIs "map" $nm -}}
{{- $nm.service | default "" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* network_mode 全域驗證（1.60）：目標須存在、不得自我引用、不得 chain、目標不得是 Job、
     sidecar 不支援 dependsOn（依賴請宣告在主服務上）、sidecar 不能是 mode: job */}}
{{- define "stack.validateNetworkModes" -}}
{{- range $svcName, $svc := .Values.services -}}
{{- $t := include "stack.networkModeService" $svc -}}
{{- if $t -}}
{{- if not (hasKey $.Values.services $t) -}}
{{- fail (printf "stack chart: 服務 %q 的 network_mode 引用的服務 %q 不存在" $svcName $t) -}}
{{- end -}}
{{- if eq $t $svcName -}}
{{- fail (printf "stack chart: 服務 %q 的 network_mode 不得引用自己" $svcName) -}}
{{- end -}}
{{- if include "stack.networkModeService" (index $.Values.services $t) -}}
{{- fail (printf "stack chart: 服務 %q 的 network_mode 目標 %q 也是 sidecar；不支援 chain" $svcName $t) -}}
{{- end -}}
{{- if eq (include "stack.isJob" (dict "services" $.Values.services "name" $t)) "true" -}}
{{- fail (printf "stack chart: 服務 %q 的 network_mode 目標 %q 是 Job；sidecar 只能併入 Deployment 服務" $svcName $t) -}}
{{- end -}}
{{- if $svc.dependsOn -}}
{{- fail (printf "stack chart: sidecar 服務 %q 不支援 dependsOn；請把依賴宣告在主服務 %q 上" $svcName $t) -}}
{{- end -}}
{{- if eq ($svc.mode | default "service") "job" -}}
{{- fail (printf "stack chart: sidecar 服務 %q 不能是 mode: job" $svcName) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* configFiles 驗證（1.59 單檔 ConfigMap）：name/path 必填、path 須為絕對路徑且不得含 ..、單檔 ≤ 1 MiB */}}
{{/* 1.59：八進位 mode 字串（如 "0644"）→ 整數（420），K8s ConfigMap items[].mode 需為數字 */}}
{{- define "stack.octalToInt" -}}
{{- $m := . | toString -}}
{{- $n := len $m -}}
{{- $v := 0 -}}
{{- range $i := until $n -}}
{{- $v = int (add (mul $v 8) (atoi (substr $i (int (add1 $i)) $m))) -}}
{{- end -}}
{{- $v -}}
{{- end -}}

{{- define "stack.validateConfigFiles" -}}
{{- range $svcName, $svc := .Values.services -}}
{{- range $f := $svc.configFiles | default list -}}
{{- if not $f.name -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles 缺少 name" $svcName) -}}
{{- end -}}
{{- if not $f.path -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles[%q] 缺少 path" $svcName $f.name) -}}
{{- end -}}
{{- if not (hasPrefix "/" $f.path) -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles[%q] path 須為絕對路徑（%q）" $svcName $f.name $f.path) -}}
{{- end -}}
{{- if or (contains "/.." $f.path) (hasSuffix ".." $f.path) -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles[%q] path 不得含 ..（%q）" $svcName $f.name $f.path) -}}
{{- end -}}
{{- if eq (dir $f.path) "/" -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles[%q] 不得直接掛在根目錄（%q）" $svcName $f.name $f.path) -}}
{{- end -}}
{{- if gt (len ($f.content | default "" | toString)) 1048576 -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles[%q] 超過 1 MiB 上限" $svcName $f.name) -}}
{{- end -}}
{{- if $f.mode -}}
{{- if not (regexMatch "^[0-7]{3,4}$" ($f.mode | toString)) -}}
{{- fail (printf "stack chart: 服務 %q 的 configFiles[%q] mode 須為八進位字串（如 \"0644\"）" $svcName $f.name) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* dockerSocket 驗證（1.59）：dind sidecar 只支援 Deployment 服務；Job 暂不支援 */}}
{{- define "stack.validateDockerSocket" -}}
{{- range $svcName, $svc := .Values.services -}}
{{- if $svc.dockerSocket -}}
{{- if eq (include "stack.isJob" (dict "services" $.Values.services "name" $svcName)) "true" -}}
{{- fail (printf "stack chart: 服務 %q 設定 dockerSocket 但為 Job；dind sidecar 目前只支援 Deployment 服務" $svcName) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* resources：自動注入 ephemeral-storage 預設值（與 generic-app 相同約定，1.21） */}}
{{- define "stack.resources" -}}
{{- $res := . | default dict -}}
{{- $req := deepCopy ($res.requests | default dict) -}}
{{- if not (hasKey $req "ephemeral-storage") -}}
{{- $_ := set $req "ephemeral-storage" "1Gi" -}}
{{- end -}}
{{- $lim := deepCopy ($res.limits | default dict) -}}
{{- if not (hasKey $lim "ephemeral-storage") -}}
{{- $_ := set $lim "ephemeral-storage" "4Gi" -}}
{{- end -}}
resources:
  requests:
    {{- toYaml $req | nindent 4 }}
  limits:
    {{- toYaml $lim | nindent 4 }}
{{- end -}}

{{/*
LimitRange 的 default／defaultRequest 欄位：API schema 要求 flat 資源標量
（如 cpu: "1"、memory: 1Gi），不接受巢狀 {requests, limits}（WORKPKG-AW 問題 A）。
此 helper 把巢狀寫法 defensively 展平：
  - 有巢狀的 .prefer 鍵（default 用 "limits"、defaultRequest 用 "requests"）→ 取該巢狀 map
  - 沒有 prefer 鍵但只有一個巢狀 map → 取該巢狀 map
  - 其餘（flat 標量）→ 直接輸出，並剔除值為 null 的鍵（helm 深合并殘留）
*/}}
{{- define "stack.flatResource" -}}
{{- $res := .res | default dict -}}
{{- $prefer := .prefer | default "" -}}
{{- $flat := dict -}}
{{- $nested := dict -}}
{{- range $k, $v := $res -}}
{{- if kindIs "map" $v -}}
{{- $_ := set $nested $k $v -}}
{{- else if not (eq $v nil) -}}
{{- $_ := set $flat $k $v -}}
{{- end -}}
{{- end -}}
{{- if and $prefer (hasKey $nested $prefer) -}}
{{- toYaml (get $nested $prefer) -}}
{{- else if eq (len $nested) 1 -}}
{{- toYaml (first (values $nested)) -}}
{{- else -}}
{{- toYaml $flat -}}
{{- end -}}
{{- end -}}
