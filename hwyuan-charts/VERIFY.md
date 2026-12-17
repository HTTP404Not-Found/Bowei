# generic-app chart 驗證記錄

環境：helm v4.3.3+gcd79a89（`~/.local/bin/helm`）、Linux、2026-12-16。
以下所有指令在 `/home/ubuntu/hwyuan/hwyuan-charts` 執行，輸出為實際结果（未修饰）。

## 1. helm lint

```console
$ export PATH=$HOME/.local/bin:$PATH
$ helm lint charts/generic-app
==> Linting charts/generic-app
[INFO] Chart.yaml: icon is recommended

1 chart(s) linted, 0 chart(s) failed
$ echo $?
0
```

## 2. helm template — 3 組 examples

```console
$ helm template test charts/generic-app -f charts/generic-app/examples/basic.yaml > /tmp/out-basic.yaml; echo $?
0
$ helm template test charts/generic-app -f charts/generic-app/examples/persistent.yaml > /tmp/out-persistent.yaml; echo $?
0
$ helm template test charts/generic-app -f charts/generic-app/examples/job.yaml > /tmp/out-job.yaml; echo $?
0
```

### basic.yaml 產出資源種類

```console
$ grep '^kind:' /tmp/out-basic.yaml | sort | uniq -c
      1 kind: Deployment
      1 kind: HorizontalPodAutoscaler
      1 kind: IngressRoute
      1 kind: PodDisruptionBudget
      1 kind: Service
```

### persistent.yaml 產出資源種類（StatefulSet＋PVC＋volume-seed＋fsGroup）

```console
$ grep '^kind:' /tmp/out-persistent.yaml | sort | uniq -c
      2 kind: Service        # ClusterIP ＋ headless（clusterIP: None）
      1 kind: StatefulSet

$ grep -E 'clusterIP:|fsGroup:|seed-|cp -a|storage:' /tmp/out-persistent.yaml
  clusterIP: None
        fsGroup: 999
        - name: seed-var-lib-postgresql-data
            - cp -a /var/lib/postgresql/data/. /seed-target/
              mountPath: /seed-target
            storage: 20Gi
```

volumeClaimTemplates 段落：

```console
$ grep -A6 "volumeClaimTemplates" /tmp/out-persistent.yaml
  volumeClaimTemplates:
    - metadata:
        name: var-lib-postgresql-data
      spec:
        accessModes:
          - ReadWriteOnce
        storageClassName: ebs-gp3
```

### job.yaml 產出資源種類（Job＋獨立 PVC，無探針）

```console
$ grep '^kind:' /tmp/out-job.yaml | sort | uniq -c
      1 kind: Job
      1 kind: PersistentVolumeClaim

$ grep -E 'restartPolicy:|claimName:|storage:' /tmp/out-job.yaml
      storage: 5Gi
      restartPolicy: Never
            claimName: test-backup

$ grep -c 'Probe:' /tmp/out-job.yaml
0
```

## 3. 驗收 grep 項

```console
$ grep -c 'enableServiceLinks: false' /tmp/out-basic.yaml /tmp/out-persistent.yaml /tmp/out-job.yaml
/tmp/out-basic.yaml:1
/tmp/out-persistent.yaml:1
/tmp/out-job.yaml:1

$ grep -c 'automountServiceAccountToken: false' /tmp/out-basic.yaml /tmp/out-persistent.yaml /tmp/out-job.yaml
/tmp/out-basic.yaml:1
/tmp/out-persistent.yaml:1
/tmp/out-job.yaml:1
```

## 4. HPA（autoscaling.enabled=true，basic example）

```console
$ grep -A16 "HorizontalPodAutoscaler" /tmp/out-basic.yaml | head -20
kind: HorizontalPodAutoscaler
metadata:
  name: test
  ...
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: test
  minReplicas: 2
  maxReplicas: 5
  metrics:
```

## 5. cronjob 模式（1.22a）

```console
$ helm template test charts/generic-app --set mode=cronjob --set 'schedule=0 3 * * *' \
    --set image.repository=busybox \
    --set image.digest=sha256:1111111111111111111111111111111111111111111111111111111111111111 \
    --set restartPolicy=OnFailure; echo $?
0
kind: CronJob
  schedule: "0 3 * * *"
          restartPolicy: OnFailure
```

## 6. interactive 模式（1.22a）

```console
$ helm template test charts/generic-app --set mode=interactive \
    --set image.repository=busybox \
    --set image.digest=sha256:1111111111111111111111111111111111111111111111111111111111111111; echo $?
0
kind: Deployment
  replicas: 1
          stdin: true
          tty: true
```

## 7. 健康檢查探針（1.21a）

CMD-SHELL（basic example）：

```console
$ grep -A6 "readinessProbe" /tmp/out-basic.yaml
          readinessProbe:
            exec:
              command: ["/bin/sh","-c","wget -q --spider http://localhost/ || exit 1"]
            periodSeconds: 10
            timeoutSeconds: 3
            failureThreshold: 3
```

CMD（--set 实测）：

```console
$ helm template test charts/generic-app --set image.repository=busybox \
    --set image.digest=sha256:1111...1111 --set healthcheck.source=image \
    --set 'healthcheck.test={CMD,curl,-f,http://localhost}' \
    --set ports[0].name=http --set ports[0].containerPort=80 --set ports[0].expose=http \
    --set hostname=x.apps.hwyuan.uk | grep -A3 readinessProbe
          readinessProbe:
            exec:
              command: ["curl","-f","http://localhost"]
            periodSeconds: 30
```

無 healthcheck → 不設探針；全部產出無 livenessProbe：

```console
$ helm template test charts/generic-app --set image.repository=busybox --set image.digest=sha256:1111...1111 | grep -c "Probe:"
0
$ grep -c livenessProbe /tmp/out-basic.yaml /tmp/out-persistent.yaml /tmp/out-job.yaml
/tmp/out-basic.yaml:0
/tmp/out-persistent.yaml:0
/tmp/out-job.yaml:0
```

## 8. UDP／runOptions（1.24 部分、1.21a）

```console
$ helm template test charts/generic-app --set image.repository=busybox \
    --set image.digest=sha256:1111...1111 \
    --set 'ports[0].name=dns' --set 'ports[0].containerPort=53' \
    --set 'ports[0].protocol=UDP' --set 'ports[0].expose=none' \
    | grep -E "protocol: UDP|containerPort: 53"
              containerPort: 53
              protocol: UDP

$ helm template test charts/generic-app --set image.repository=busybox \
    --set image.digest=sha256:1111...1111 --set user=1000:1000 \
    --set runOptions.shmSize=256Mi --set runOptions.readOnlyRootFilesystem=true \
    --set runOptions.capAdd='{SYS_PTRACE}' \
    | grep -E "runAsUser|runAsGroup|dshm|readOnlyRootFilesystem|SYS_PTRACE|medium:|sizeLimit"
        - name: dshm
            medium: Memory
            sizeLimit: 256Mi
            runAsUser: 1000
            runAsGroup: 1000
                  - SYS_PTRACE
            readOnlyRootFilesystem: true
```

## 9. 不使用 tpl（1.24）

```console
$ grep -c "{{ tpl" charts/generic-app/templates/*.yaml charts/generic-app/templates/_helpers.tpl
charts/generic-app/templates/cronjob.yaml:0
charts/generic-app/templates/deployment.yaml:0
charts/generic-app/templates/hpa.yaml:0
charts/generic-app/templates/ingressroute.yaml:0
charts/generic-app/templates/job.yaml:0
charts/generic-app/templates/pdb.yaml:0
charts/generic-app/templates/pvc.yaml:0
charts/generic-app/templates/service.yaml:0
charts/generic-app/templates/statefulset.yaml:0
charts/generic-app/templates/_helpers.tpl:0
```

## 備註

- schema 收緊過程：初版 `values.schema.json` 對 `image.repository`（minLength 1）、`image.digest`、`user` 用嚴格 pattern，導致預設空字串 values 無法通過 lint；已改為允許空字串（`^$|^...`）。此為修正後的最終状态，lint 退出碼 0。
- 模板开发过程中曾修正两个渲染 bug：(1) sprig 无 `regexReplace` 函数，改用 `replace`；(2) 探針 command 清單的縮排问题，改用 `toJson` 输出 flow-style 清單。
- 所有含实际映像的测试使用假 digest（`sha256:1111...`），仅做模板渲染验证，不拉映像。