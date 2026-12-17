"""Tenant chart 的 Calico GNP apiGroup 探測／注入（BL-061／WORKPKG-GC）。

tenant chart 的 ``calicoGlobalPolicy.apiGroup`` 決定 GlobalNetworkPolicy 資源的
apiVersion（chart 側可配置機制見 WORKPKG-ED）：

- **canal**（rke2-canal 內嵌 calico CRD）：``crd.projectcalico.org/v1``
- **標準 Calico**（Tigera operator／Calico API server）：``projectcalico.org/v3``

本模組提供 portal-api 側的接線：

1. :func:`probe_gnp_api_group`：讀叢集 CRD（``kubectl get crd -o json``）的
   ``spec.group`` 與 served versions，得到叢集實際可用的 apiVersion，不寫死
   叢集類型。
2. :func:`resolve_gnp_api_group`：決定最終注入值——顯式覆寫／環境變數
   ``TENANT_GNP_API_GROUP`` 優先，其次叢集探測，最後回落 chart 預設
   （``projectcalico.org/v3``）；``strict=True`` 時探測失敗直接拋錯，避免
   在 canal 叢集靜默注入錯誤 apiVersion。
3. :func:`prepare_tenant_chart_command`：一步完成「探測 → 選擇 → 組出 helm
   召喚參數」，回傳 ``(argv, decision)``，decision 可寫入 audit log。
   :func:`tenant_chart_values` 則給走 values 物件（如 Argo CD／values.yaml）
   的呼叫端使用。

環境變數：``TENANT_GNP_API_GROUP`` 可設 ``canal``／``calico`` 或完整
apiVersion 字串；未設時自動探測。本模組只讀叢集資訊，不修改任何資源，
也不含任何金鑰或憑證；kubeconfig 路徑由呼叫端／環境提供。

CLI（運維自檢，唯讀）::

    python -m app.services.tenant_chart
    python -m app.services.tenant_chart --override canal --helm-args
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

# 兩個已知叢集類型的 apiGroup（channel：canal／calico）。
CANAL_GNP_API_GROUP = "crd.projectcalico.org/v1"
CALICO_GNP_API_GROUP = "projectcalico.org/v3"
SUPPORTED_GNP_API_GROUPS: tuple[str, ...] = (CANAL_GNP_API_GROUP, CALICO_GNP_API_GROUP)
# 與 tenant chart values.yaml 的 calicoGlobalPolicy.apiGroup 預設一致。
DEFAULT_GNP_API_GROUP = CALICO_GNP_API_GROUP
ENV_GNP_API_GROUP = "TENANT_GNP_API_GROUP"

_CHART_VALUE_PATH = "calicoGlobalPolicy.apiGroup"

_ALIASES: dict[str, str] = {
    "canal": CANAL_GNP_API_GROUP,
    "crd.projectcalico.org": CANAL_GNP_API_GROUP,
    "crd.projectcalico.org/v1": CANAL_GNP_API_GROUP,
    "calico": CALICO_GNP_API_GROUP,
    "projectcalico.org": CALICO_GNP_API_GROUP,
    "projectcalico.org/v3": CALICO_GNP_API_GROUP,
}

# Kubernetes apiVersion 形狀：<group>/v<n>（可帶 alpha/beta 後綴）。
_API_VERSION_RE = re.compile(r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?/v[0-9]+([a-z0-9]+)?$")


class GnpProbeError(RuntimeError):
    """探測叢集 GlobalNetworkPolicy CRD 失敗（kubectl 不存在／失敗／無 CRD）。"""


class KubectlRunner(Protocol):
    """執行 kubectl 並回傳 stdout 的可注入介面（測試用 fake runner）。"""

    def __call__(self, argv: Sequence[str]) -> str: ...


@dataclass(frozen=True)
class GnpApiGroupDecision:
    """最終注入 tenant chart 的 GNP apiGroup 決策。"""

    api_group: str
    source: str  # config | probe | fallback
    detail: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"apiGroup": self.api_group, "source": self.source, "detail": self.detail}


def normalize_gnp_api_group(value: str) -> str:
    """把設定值正規化為 apiVersion 字串。

    接受 ``canal``／``calico`` 別名、group 簡寫（``crd.projectcalico.org``／
    ``projectcalico.org``）與完整 apiVersion（``.../v1``、``.../v3``）。
    不合法或空白字串拋 ``ValueError``——寧可部署前失敗，不要把壞值塞進 chart。
    """
    if not isinstance(value, str):
        raise ValueError("GNP apiGroup 必須是字串")
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError("GNP apiGroup 不可為空")
    cleaned = _ALIASES.get(cleaned, cleaned)
    if not _API_VERSION_RE.match(cleaned):
        raise ValueError(
            f"不支援的 GNP apiGroup：{value!r}（可用：canal、calico、"
            f"{CANAL_GNP_API_GROUP}、{CALICO_GNP_API_GROUP}）"
        )
    return cleaned


def _default_runner(argv: Sequence[str], *, timeout: float = 15.0) -> str:
    """預設 kubectl 執行器：只讀 stdin，不互動；失敗轉 GnpProbeError。"""
    try:
        proc = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GnpProbeError(f"找不到 kubectl（{argv[0]}）") from exc
    except subprocess.TimeoutExpired as exc:
        raise GnpProbeError(f"kubectl 逾時（{timeout:g}s）：{' '.join(argv)}") from exc
    except OSError as exc:
        raise GnpProbeError(f"kubectl 無法執行：{exc}") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().replace("\n", " ")
        raise GnpProbeError(f"kubectl 失敗（rc={proc.returncode}）：{stderr[:300]}")
    return proc.stdout


def _extract_gnp_apiversions(raw_json: str) -> list[str]:
    """從 ``kubectl get crd -o json`` 輸出取出 GlobalNetworkPolicy 的 apiVersion。

    回傳依偏好排序：標準 Calico（``projectcalico.org``）優先，其次 canal
    （``crd.projectcalico.org``），再來其他 group；同一 group 取 served version。
    """
    try:
        doc = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise GnpProbeError("kubectl get crd -o json 輸出不是合法 JSON") from exc
    items = doc.get("items") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise GnpProbeError("CRD 清單 JSON 缺少 items 陣列")

    found: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        spec = item.get("spec") or {}
        if not isinstance(spec, dict):
            continue
        names = spec.get("names") or {}
        if not isinstance(names, dict) or names.get("kind") != "GlobalNetworkPolicy":
            continue
        group = spec.get("group")
        versions = spec.get("versions") or []
        served = [
            v.get("name")
            for v in versions
            if isinstance(v, dict) and v.get("served") and isinstance(v.get("name"), str)
        ]
        if not isinstance(group, str) or not group or not served:
            continue
        api_version = f"{group}/{served[0]}"
        if api_version not in found:
            found.append(api_version)

    if not found:
        raise GnpProbeError(
            "叢集中找不到 GlobalNetworkPolicy CRD（crd.projectcalico.org 或 projectcalico.org）"
        )

    def _rank(api_version: str) -> int:
        if api_version.startswith("projectcalico.org/"):
            return 0
        if api_version.startswith("crd.projectcalico.org/"):
            return 1
        return 2

    found.sort(key=_rank)
    return found


def probe_gnp_api_group(
    *,
    runner: KubectlRunner | None = None,
    kubectl_bin: str = "kubectl",
    kubeconfig: str | None = None,
    timeout: float = 15.0,
) -> GnpApiGroupDecision:
    """探測叢集 GlobalNetworkPolicy 的 CRD group，回傳應注入的 apiVersion。

    執行 ``kubectl get crd -o json``（唯讀），解析 spec.group 與 served
    versions。runner 可注入（測試用 fake）；production 預設走 subprocess。
    找不到 CRD／kubectl 失敗皆拋 :class:`GnpProbeError`。
    """
    argv: list[str] = [kubectl_bin, "get", "crd", "-o", "json"]
    if kubeconfig:
        argv.extend(["--kubeconfig", str(kubeconfig)])
    _runner = runner or (lambda cmd: _default_runner(cmd, timeout=timeout))
    try:
        raw = _runner(argv)
    except GnpProbeError:
        raise
    except Exception as exc:  # fake runner 的任意例外一律轉探測錯誤
        raise GnpProbeError(f"kubectl 執行失敗：{exc}") from exc
    versions = _extract_gnp_apiversions(raw)
    chosen = versions[0]
    return GnpApiGroupDecision(
        api_group=chosen,
        source="probe",
        detail=f"由叢集 CRD 探測（{chosen}）",
    )


def resolve_gnp_api_group(
    *,
    override: str | None = None,
    env: Mapping[str, str] | None = None,
    probe_runner: KubectlRunner | None = None,
    kubectl_bin: str = "kubectl",
    kubeconfig: str | None = None,
    strict: bool = False,
    timeout: float = 15.0,
) -> GnpApiGroupDecision:
    """決定 tenant chart 要注入的 GNP apiGroup。

    優先序：``override`` 參數 → 環境變數 ``TENANT_GNP_API_GROUP`` → 叢集
    CRD 探測 → chart 預設（``projectcalico.org/v3``）。``strict=True`` 時
    探測失敗改為拋 :class:`GnpProbeError`（部署路徑建議開啟，避免 canal
    叢集靜默拿到 v3 而在 helm install 才失敗）。
    """
    source_env = os.environ if env is None else env
    raw = override if override is not None else source_env.get(ENV_GNP_API_GROUP)
    if raw is not None and str(raw).strip() != "":
        api_group = normalize_gnp_api_group(str(raw))
        label = "override 參數" if override is not None else f"環境變數 {ENV_GNP_API_GROUP}"
        return GnpApiGroupDecision(api_group=api_group, source="config", detail=f"來自{label}")

    try:
        return probe_gnp_api_group(
            runner=probe_runner,
            kubectl_bin=kubectl_bin,
            kubeconfig=kubeconfig,
            timeout=timeout,
        )
    except GnpProbeError as exc:
        if strict:
            raise
        return GnpApiGroupDecision(
            api_group=DEFAULT_GNP_API_GROUP,
            source="fallback",
            detail=f"探測失敗，回落 chart 預設：{exc}",
        )


def build_gnp_helm_args(api_group: str) -> list[str]:
    """回傳注入 GNP apiGroup 的 helm 參數片段（``--set`` 形式）。"""
    group = normalize_gnp_api_group(api_group)
    return ["--set", f"{_CHART_VALUE_PATH}={group}"]


def tenant_chart_values(
    tenant: str,
    *,
    api_group: str,
    tier: str | None = None,
    base_values: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """組出 tenant chart 的 values dict（含 calicoGlobalPolicy.apiGroup）。

    不修改傳入的 base_values（deep copy）；``tenant`` 為必填。供走
    values 物件（而非 ``--set``）的部署路徑使用。
    """
    if not isinstance(tenant, str) or not tenant.strip():
        raise ValueError("tenant 不可為空（tenant chart 必要參數）")
    group = normalize_gnp_api_group(api_group)
    values: dict[str, Any] = copy.deepcopy(dict(base_values or {}))
    policy = values.get("calicoGlobalPolicy")
    if policy is None:
        policy = {}
    elif not isinstance(policy, dict):
        raise ValueError("base_values.calicoGlobalPolicy 必須是 mapping")
    policy["apiGroup"] = group
    values["calicoGlobalPolicy"] = policy
    values["tenant"] = tenant
    if tier is not None:
        values["tier"] = tier
    return values


def tenant_chart_helm_command(
    tenant: str,
    *,
    chart_path: str,
    api_group: str,
    tier: str | None = None,
    release: str | None = None,
    namespace: str = "default",
    helm_bin: str = "helm",
    action: str = "upgrade",
    extra_args: Sequence[str] | None = None,
) -> list[str]:
    """組出帶入 GNP apiGroup 的 tenant chart helm 召喚指令（argv 清單）。

    - ``action="upgrade"``：``helm upgrade --install <release> <chart>``
    - ``action="template"``：``helm template <release> <chart>``
    - 一定帶 ``--set tenant=<tenant>`` 與 ``--set calicoGlobalPolicy.apiGroup=<...>``；
      ``tier`` 有給才帶 ``--set tier=<tier>``。
    """
    if not isinstance(tenant, str) or not tenant.strip():
        raise ValueError("tenant 不可為空（tenant chart 必要參數）")
    if action not in ("upgrade", "template"):
        raise ValueError("action 只能是 upgrade 或 template")
    group = normalize_gnp_api_group(api_group)
    rel = release or f"tenant-{tenant}"
    if action == "upgrade":
        cmd = [helm_bin, "upgrade", "--install", rel, chart_path]
    else:
        cmd = [helm_bin, "template", rel, chart_path]
    cmd.extend(["--namespace", namespace])
    cmd.extend(["--set", f"tenant={tenant}"])
    if tier:
        cmd.extend(["--set", f"tier={tier}"])
    cmd.extend(["--set", f"{_CHART_VALUE_PATH}={group}"])
    if extra_args:
        cmd.extend(str(a) for a in extra_args)
    return cmd


def prepare_tenant_chart_command(
    tenant: str,
    *,
    chart_path: str,
    tier: str | None = None,
    release: str | None = None,
    namespace: str = "default",
    helm_bin: str = "helm",
    action: str = "upgrade",
    override: str | None = None,
    env: Mapping[str, str] | None = None,
    probe_runner: KubectlRunner | None = None,
    kubectl_bin: str = "kubectl",
    kubeconfig: str | None = None,
    strict: bool = False,
    timeout: float = 15.0,
    extra_args: Sequence[str] | None = None,
) -> tuple[list[str], GnpApiGroupDecision]:
    """portal-api 部署租戶 chart 的單一入口：探測／選擇 apiGroup 並組指令。

    回傳 ``(helm_argv, decision)``；``decision`` 含 apiGroup 與來源，呼叫端
    可寫入 AuditLog（例如 action ``tenant.chart.render``）。
    """
    decision = resolve_gnp_api_group(
        override=override,
        env=env,
        probe_runner=probe_runner,
        kubectl_bin=kubectl_bin,
        kubeconfig=kubeconfig,
        strict=strict,
        timeout=timeout,
    )
    command = tenant_chart_helm_command(
        tenant,
        chart_path=chart_path,
        api_group=decision.api_group,
        tier=tier,
        release=release,
        namespace=namespace,
        helm_bin=helm_bin,
        action=action,
        extra_args=extra_args,
    )
    return command, decision


def main(argv: Sequence[str] | None = None) -> int:
    """運維自檢 CLI：輸出目前叢集／設定對 tenant chart 的 apiGroup 決策。"""
    parser = argparse.ArgumentParser(
        prog="python -m app.services.tenant_chart",
        description="探測／顯示 tenant chart 的 calicoGlobalPolicy.apiGroup 決策（唯讀）",
    )
    parser.add_argument("--override", default=None, help="覆寫值：canal／calico／完整 apiVersion")
    parser.add_argument("--kubectl-bin", default=os.environ.get("KUBECTL_BIN", "kubectl"))
    parser.add_argument("--kubeconfig", default=os.environ.get("KUBECONFIG") or None)
    parser.add_argument("--strict", action="store_true", help="探測失敗時直接報錯，不回落預設")
    parser.add_argument(
        "--helm-args",
        action="store_true",
        help="只輸出 helm --set 參數（可直接貼到 helm 指令）",
    )
    args = parser.parse_args(argv)
    decision = resolve_gnp_api_group(
        override=args.override,
        kubectl_bin=args.kubectl_bin,
        kubeconfig=args.kubeconfig,
        strict=args.strict,
    )
    if args.helm_args:
        print(" ".join(shlex.quote(a) for a in build_gnp_helm_args(decision.api_group)))
    else:
        print(json.dumps(decision.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    raise SystemExit(main())
