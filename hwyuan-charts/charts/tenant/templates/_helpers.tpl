{{/*
tenant chart 共用範本（任務 1.19）。
注意：本 chart 不對租戶字串使用 tpl（避免樣板注入）。
*/}}

{{- define "tenant.name" -}}
{{- if .Values.name -}}
{{- .Values.name -}}
{{- else -}}
{{- printf "t-%s" .Values.tenant -}}
{{- end -}}
{{- end -}}

{{- define "tenant.labels" -}}
platform.hwyuan.uk/tenant: {{ .Values.tenant | quote }}
platform.hwyuan.uk/tier: {{ .Values.tier | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end -}}

{{/*
tenant.flatResource：把 LimitRange 資源值展平為 flat 標量 map（WORKPKG-CD 缺陷 B，
同 stack.flatResource／WORKPKG-AW 問題 A 的手法）。
k8s API 的 LimitRangeItem.default／defaultRequest 是扁平 map[string]Quantity；
巢狀 {requests:{...}, limits:{...}} 會被 server-side apply 拒收。
- .res：待展平的 values 子樹
- .prefer：巢狀時優先取的子鍵（default 用 "limits"、defaultRequest 用 "requests"）
巢狀鍵為 map 的收集到 $nested、純量收集到 $flat；nil 值（helm 深合并殘留）剔除。
*/}}
{{- define "tenant.flatResource" -}}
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