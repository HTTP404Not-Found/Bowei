"""Kata 檢視 Job manifest 產生器（任務 1.36）。

設計：
- 檢視 Job 在 Kata microVM 內執行（``runtimeClassName: kata``），
  ``restartPolicy: Never``、``backoffLimit`` 小、``ttlSecondsAfterFinished``
  自動清理。
- 出網只允許網際網路：附帶的 NetworkPolicy 以 ``0.0.0.0/0`` minus
  私網網段（與 ``inspector.py`` 的 SSRF 黑名單同一份）擋掉所有私有位址，
  僅放行 443／80 與 kube-system 的 DNS（53）。
- Job 以 digest 釘選映像（``image@sha256:...``），inspect 結果以 JSON
  輸出到 stdout，由上層收集。
- 本模組只產生 YAML 字串；不做 kubectl、不連叢集、不含任何金鑰。
- 檢視映像（``inspector_image``）需內含 ``inspector inspect`` CLI，
  契約：``inspector inspect --image <ref> --format json [--platform os/arch]``
  （``<ref>`` 可帶 ``@sha256:...``），見 ``build_kata_inspection_job`` 預設 args。
  元件核心不含 CLI 入口（WORKPKG-JA §7-2／§7-3）：``inspector.inspect()`` 為
  純本地解析入口（manifest/config dict → ``ImageInfo``）；CLI 與 crane 抓取由
  映像建置端提供（實跑 glue：``lab/kata-ja-build/inspector/inspector_cli.py``；
  收编进元件屬產品化工作包）。
"""

from __future__ import annotations

import re
from typing import Optional

from inspector import DIGEST_RE

__all__ = [
    "EGRESS_BLOCKED_CIDRS",
    "DEFAULT_INSPECTOR_IMAGE",
    "build_kata_inspection_job",
    "build_egress_network_policy",
    "build_inspection_bundle",
]

DEFAULT_NAMESPACE = "hwyuan-inspect"
DEFAULT_INSPECTOR_IMAGE = "docker.io/hwyuan/image-inspector:1"  # 【佔位：部署時換成實際 ECR 位址】
DEFAULT_RUNTIME_CLASS = "kata"
DEFAULT_TTL_SECONDS = 600
DEFAULT_BACKOFF_LIMIT = 1

# 與 inspector.py 的 _PRIVATE_V4_NETWORKS 同一黑名單（test 會驗證一致性）。
# NetworkPolicy ipBlock 不支援 IPv6，IPv6 私網由 inspector 的 SSRF 守衛處理。
EGRESS_BLOCKED_CIDRS = [
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
]

# 宽松但安全的字元集：禁止引號、反斜線、空白、控制字元，
# 因此組 YAML 時以雙引號包裹即不會破壞結構。
_IMAGE_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
_JOB_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
_NAMESPACE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


def _q(value: str) -> str:
    """以雙引號包裹（輸入已驗證無引號／反斜線／控制字元）。"""
    return '"' + value + '"'


def _job_name_for(digest: str) -> str:
    return "inspect-" + digest.split(":", 1)[1][:12]


def _validate(image_ref: str, digest: str, job_name: Optional[str],
              namespace: str) -> str:
    if not isinstance(image_ref, str) or not _IMAGE_REF_RE.match(image_ref):
        raise ValueError(f"image_ref 不合法: {image_ref!r}")
    if not isinstance(digest, str) or not DIGEST_RE.match(digest):
        raise ValueError(f"digest 不合法: {digest!r}")
    if namespace and not _NAMESPACE_RE.match(namespace):
        raise ValueError(f"namespace 不合法: {namespace!r}")
    if job_name is None:
        job_name = _job_name_for(digest)
    elif not _JOB_NAME_RE.match(job_name) or len(job_name) > 63:
        raise ValueError(f"job_name 不合法: {job_name!r}")
    return job_name


def build_kata_inspection_job(
    image_ref: str,
    digest: str,
    *,
    job_name: Optional[str] = None,
    namespace: str = DEFAULT_NAMESPACE,
    inspector_image: str = DEFAULT_INSPECTOR_IMAGE,
    runtime_class: str = DEFAULT_RUNTIME_CLASS,
    cpu_request: str = "250m",
    cpu_limit: str = "1",
    memory_request: str = "256Mi",
    memory_limit: str = "1Gi",
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    backoff_limit: int = DEFAULT_BACKOFF_LIMIT,
    service_account: Optional[str] = None,
) -> str:
    """產生在 Kata microVM 內檢視映像的 Job manifest（YAML 字串）。

    ``image_ref`` 為倉庫位址（可帶 tag），``digest`` 為平台 manifest digest；
    Job 以 ``image_ref@digest`` 釘選。回傳字串為單一 YAML 文件，
    确定性輸出（相同輸入→相同字串）。
    """
    job_name = _validate(image_ref, digest, job_name, namespace)
    pinned = f"{image_ref}@{digest}"
    lines: list[str] = []
    add = lines.append
    add("apiVersion: batch/v1")
    add("kind: Job")
    add("metadata:")
    add(f"  name: {_q(job_name)}")
    add(f"  namespace: {_q(namespace)}")
    add("  labels:")
    add("    app.kubernetes.io/name: image-inspector")
    add("    app.kubernetes.io/component: inspector")
    add("spec:")
    add(f"  backoffLimit: {backoff_limit}")
    add(f"  ttlSecondsAfterFinished: {ttl_seconds}")
    add("  template:")
    add("    metadata:")
    add("      labels:")
    add("        app.kubernetes.io/name: image-inspector")
    add(f"        job-name: {_q(job_name)}")
    add("    spec:")
    add(f"      runtimeClassName: {_q(runtime_class)}")
    add("      restartPolicy: Never")
    add("      automountServiceAccountToken: false")
    add("      hostNetwork: false")
    if service_account:
        add(f"      serviceAccountName: {_q(service_account)}")
    add("      securityContext:")
    add("        runAsNonRoot: true")
    add("        runAsUser: 65534")
    add("        seccompProfile:")
    add("          type: RuntimeDefault")
    add("      containers:")
    add("        - name: inspector")
    add(f"          image: {_q(inspector_image)}")
    add("          imagePullPolicy: IfNotPresent")
    add('          command: ["inspector"]')
    add("          args:")
    add('            - "inspect"')
    add('            - "--image"')
    add(f"            - {_q(pinned)}")
    add('            - "--format"')
    add('            - "json"')
    add("          env:")
    add("            - name: HWYUAN_IMAGE_REF")
    add(f"              value: {_q(pinned)}")
    add("          resources:")
    add("            requests:")
    add(f"              cpu: {_q(cpu_request)}")
    add(f"              memory: {_q(memory_request)}")
    add("            limits:")
    add(f"              cpu: {_q(cpu_limit)}")
    add(f"              memory: {_q(memory_limit)}")
    add("          securityContext:")
    add("            allowPrivilegeEscalation: false")
    add("            readOnlyRootFilesystem: true")
    add("            capabilities:")
    add("              drop:")
    add("                - ALL")
    add("          volumeMounts:")
    add("            - name: tmp")
    add("              mountPath: /tmp")
    add("      volumes:")
    add("        - name: tmp")
    add("          emptyDir: {}")
    return "\n".join(lines) + "\n"


def build_egress_network_policy(job_name: str, *,
                                namespace: str = DEFAULT_NAMESPACE) -> str:
    """產生「只出不進、僅網際網路＋DNS」的 Egress NetworkPolicy。

    私網網段黑名單與 inspector.py 的 SSRF 守衛一致；DNS 放行到
    kube-system（cluster DNS 通常是私有 service IP，無法用 ipBlock
    表達「僅 DNS」，故以 namespaceSelector 限縮）。
    """
    if not _JOB_NAME_RE.match(job_name) or len(job_name) > 63:
        raise ValueError(f"job_name 不合法: {job_name!r}")
    if not _NAMESPACE_RE.match(namespace):
        raise ValueError(f"namespace 不合法: {namespace!r}")
    lines: list[str] = []
    add = lines.append
    add("apiVersion: networking.k8s.io/v1")
    add("kind: NetworkPolicy")
    add("metadata:")
    add(f"  name: {_q(job_name + '-egress')}")
    add(f"  namespace: {_q(namespace)}")
    add("spec:")
    add("  podSelector:")
    add("    matchLabels:")
    add("      app.kubernetes.io/name: image-inspector")
    add(f"      job-name: {_q(job_name)}")
    add("  policyTypes:")
    add("    - Egress")
    add("  egress:")
    add("    - to:")
    add("        - ipBlock:")
    add("            cidr: 0.0.0.0/0")
    add("            except:")
    for cidr in EGRESS_BLOCKED_CIDRS:
        add(f"              - {_q(cidr)}")
    add("      ports:")
    add("        - protocol: TCP")
    add("          port: 443")
    add("        - protocol: TCP")
    add("          port: 80")
    add("    - to:")
    add("        - namespaceSelector:")
    add("            matchLabels:")
    add("              kubernetes.io/metadata.name: kube-system")
    add("      ports:")
    add("        - protocol: UDP")
    add("          port: 53")
    add("        - protocol: TCP")
    add("          port: 53")
    return "\n".join(lines) + "\n"


def build_inspection_bundle(image_ref: str, digest: str, **kwargs) -> str:
    """回傳 Job＋NetworkPolicy 兩份文件（以 ``---`` 分隔）。

    ``kwargs`` 同 :func:`build_kata_inspection_job`；job_name／namespace
    亦套用到 NetworkPolicy。
    """
    job_name = kwargs.get("job_name") or _job_name_for(digest)
    namespace = kwargs.get("namespace", DEFAULT_NAMESPACE)
    job_yaml = build_kata_inspection_job(image_ref, digest, **kwargs)
    policy_yaml = build_egress_network_policy(job_name, namespace=namespace)
    return job_yaml + "---\n" + policy_yaml