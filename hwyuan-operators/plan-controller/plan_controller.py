"""plan-controller（任務 2.22）：讀 plans.yaml → 產生／套用租戶 namespace 的 ResourceQuota＋LimitRange。

設計依據：docs/ops/plans-and-quotas.md（§3 ResourceQuota 模板、§4 LimitRange 模板、§6 變更方案自動套用）。
資料來源：hwyuan-portal/backend/data/plans.yaml（唯讀；backend 由其他工作包修改，本元件不寫 backend）。

模式（全部預設 dry-run，不碰叢集）：
  render  ：把每個方案的 ResourceQuota／LimitRange 渲染成 YAML（stdout 或 --out-dir）。
  patch   ：對指定 namespace 產生 kubectl strategic-merge patch payload（JSON，只印不出手）。
  apply   ：對 namespace（--namespaces 或 --discover 用 kubectl 找 t-* ns）實際套用；
            只有明確 --execute 才會呼叫 kubectl，否則等同 dry-run 並列出將執行的指令。

可測試性：所有核心邏輯為純函式；kubectl 執行器以 runner（可注入假物件）隔離。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import yaml

# repo 根（hwyuan-operators/plan-controller/ → 上兩層）
_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLANS_PATH = _REPO_ROOT / "hwyuan-portal" / "backend" / "data" / "plans.yaml"

VALID_TIERS = {"shared", "dedicated"}
QUOTA_NAME = "plan-quota"
LIMITRANGE_NAME = "plan-limits"
PLAN_LABEL = "platform.hwyuan.uk/plan"
NAMESPACE_PREFIX_DEFAULT = "t-"  # 租戶 namespace 前綴（任务指定 t-*；文件寫 tenant-<租戶>，见 WORKPKG-CJ.md）

# plans.yaml quota 欄位 → K8s ResourceQuota hard 鍵（memory/storage 單位轉換见函式）
QUOTA_KEY_MAP = {
    "requests_cpu": "requests.cpu",
    "requests_memory_mib": "requests.memory",
    "limits_cpu": "limits.cpu",
    "limits_memory_mib": "limits.memory",
    "pods": "pods",
    "services": "services",
    "services_nodeports": "services.nodeports",
    "services_loadbalancers": "services.loadbalancers",
    "persistentvolumeclaims": "persistentvolumeclaims",
    "requests_storage_gib": "requests.storage",
    "requests_nvidia_com_gpu": "requests.nvidia.com/gpu",
}

REQUIRED_QUOTA_KEYS = {
    "requests_cpu", "requests_memory_mib", "limits_cpu", "limits_memory_mib",
    "pods", "services", "services_nodeports", "services_loadbalancers",
    "persistentvolumeclaims", "requests_storage_gib",
}


class PlanError(Exception):
    """plans.yaml 驗證或轉譯錯誤。"""


# ---------- 載入與驗證 ----------

def load_plans(path: Path | str = DEFAULT_PLANS_PATH) -> dict[str, dict]:
    """讀 plans.yaml，回傳 {id: plan}。檔案不存在或格式錯誤拋 PlanError。"""
    p = Path(path)
    if not p.is_file():
        raise PlanError(f"找不到 plans.yaml：{p}")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise PlanError(f"plans.yaml 解析失敗：{e}") from e
    if not isinstance(data, dict) or "plans" not in data:
        raise PlanError("plans.yaml 缺少顶层 'plans' 欄位")
    plans = data["plans"]
    if not isinstance(plans, list) or not plans:
        raise PlanError("plans.yaml 'plans' 必須為非空列表")
    return {plan["id"]: plan for plan in plans}


def _mib_to_quantity(mib: int) -> str:
    """MiB → K8s 資源量：可整除 1024 用 Gi，否則保留 Mi。"""
    if mib % 1024 == 0:
        return f"{mib // 1024}Gi"
    return f"{mib}Mi"


def validate_plan(plan: dict) -> None:
    """單方案 schema／規則驗證（docs/ops/plans-and-quotas.md §1、§3）。"""
    pid = plan.get("id")
    if not isinstance(pid, str) or not pid:
        raise PlanError(f"方案缺少 id：{plan!r}")
    if plan.get("tier") not in VALID_TIERS:
        raise PlanError(f"{pid}: tier 必須為 {'/'.join(sorted(VALID_TIERS))}，實為 {plan.get('tier')!r}")
    quota = plan.get("quota")
    if not isinstance(quota, dict):
        raise PlanError(f"{pid}: 缺少 quota 區塊")
    missing = REQUIRED_QUOTA_KEYS - set(quota)
    if missing:
        raise PlanError(f"{pid}: quota 缺少欄位 {sorted(missing)}")
    if quota["services_loadbalancers"] != 0:
        raise PlanError(f"{pid}: services_loadbalancers 必須固定 0（租戶不得自建 LB）")
    # requests ≤ limits（CPU、記憶體）
    if _cpu_to_cores(quota["limits_cpu"]) < _cpu_to_cores(quota["requests_cpu"]):
        raise PlanError(f"{pid}: requests_cpu > limits_cpu")
    if quota["limits_memory_mib"] < quota["requests_memory_mib"]:
        raise PlanError(f"{pid}: requests_memory_mib > limits_memory_mib")
    # 信任分級：shared-mini 免驗證且 0 埠；其他方案需驗證
    if pid == "shared-mini":
        if plan.get("requires_verification") is not False:
            raise PlanError("shared-mini: requires_verification 必須為 false")
        if quota["services_nodeports"] != 0:
            raise PlanError("shared-mini: services_nodeports 必須為 0")
    elif plan.get("requires_verification") is not True:
        raise PlanError(f"{pid}: 非 shared-mini 方案 requires_verification 必須為 true")
    if plan.get("tier") == "shared" and plan.get("requires_verification") is False and quota["services_nodeports"] != 0:
        raise PlanError(f"{pid}: 未驗證共享方案不得開對外埠")


def _cpu_to_cores(v: Any) -> float:
    """CPU 量（'1'、'500m' 等字串或數字）→ 核心數，供比較用。"""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s.endswith("m"):
        return float(s[:-1]) / 1000.0
    return float(s)


def validate_plans(plans: dict[str, dict]) -> None:
    for pid, plan in plans.items():
        validate_plan(plan)


# ---------- 渲染（純函式，回傳 dict 可直接 dump 成 YAML/JSON） ----------

def build_quota_hard(plan: dict) -> dict[str, str]:
    """plans.yaml quota → ResourceQuota spec.hard（鍵映射＋單位轉換）。"""
    quota = plan["quota"]
    hard: dict[str, str] = {}
    for src, dst in QUOTA_KEY_MAP.items():
        if src not in quota:
            continue
        v = quota[src]
        if src in ("requests_memory_mib", "limits_memory_mib"):
            hard[dst] = _mib_to_quantity(int(v))
        elif src == "requests_storage_gib":
            hard[dst] = f"{int(v)}Gi"
        elif src.endswith("_cpu"):
            hard[dst] = str(v)
        else:
            hard[dst] = str(int(v))
    return hard


def build_resource_quota(plan: dict, namespace: str) -> dict:
    """Render a ResourceQuota manifest for one plan in one namespace."""
    return {
        "apiVersion": "v1",
        "kind": "ResourceQuota",
        "metadata": {
            "name": QUOTA_NAME,
            "namespace": namespace,
            "labels": {PLAN_LABEL: plan["id"]},
        },
        "spec": {"hard": build_quota_hard(plan)},
    }


def build_limit_range(plan: dict, namespace: str) -> dict:
    """Render a LimitRange manifest (Container + Pod) from the plan's limits block."""
    limits = plan.get("limits") or {}
    container = limits.get("container") or {}
    pod = limits.get("pod") or {}
    entry: dict[str, Any] = {"type": "Container"}
    for key in ("defaultRequest", "default", "max", "min"):
        src_key = {"defaultRequest": "default_request", "default": "default", "max": "max", "min": "min"}[key]
        if src_key in container:
            entry[key] = dict(container[src_key])
    items = [entry]
    if pod:
        items.append({"type": "Pod", **{k: dict(v) for k, v in pod.items()}})
    return {
        "apiVersion": "v1",
        "kind": "LimitRange",
        "metadata": {"name": LIMITRANGE_NAME, "namespace": namespace, "labels": {PLAN_LABEL: plan["id"]}},
        "spec": {"limits": items},
    }


def build_manifests(plan_id: str, plan: dict, namespace: str) -> list[dict]:
    return [build_resource_quota(plan, namespace), build_limit_range(plan, namespace)]


def build_patch_payload(plan: dict, namespace: str) -> dict:
    """kubectl strategic-merge patch payload（--patch 內容）。

    注意：strategic-merge 對 map 是遞迴合併而非覆蓋，降級時 spec.hard 的舊鍵會殘留；
    因此 execute 路徑不使用本 payload 做 patch，而是 delete 舊 ResourceQuota 後
    以完整 manifest apply。本函式僅供 dry-run 檢視與手動 patch 子命令使用。
    """
    return {
        "apiVersion": "v1",
        "kind": "ResourceQuota",
        "metadata": {"name": QUOTA_NAME, "namespace": namespace, "labels": {PLAN_LABEL: plan["id"]}},
        "spec": {"hard": build_quota_hard(plan)},
    }


def patch_command(namespace: str, payload: str | None = None) -> list[str]:
    """對單一 namespace patch ResourceQuota 的 kubectl 指令。

    kubectl v1.37 的 `--patch-file -` 不讀 stdin（會報 open -: no such file or directory），
    因此 payload 以內聯 `--patch=<json>` 傳遞。payload 為 None 時只回傳不含 payload 的前綴。
    """
    cmd = [
        "kubectl", "patch", "resourcequota", QUOTA_NAME,
        "--namespace", namespace, "--type", "strategic",
    ]
    if payload is not None:
        cmd.append(f"--patch={payload}")
    return cmd


def render_yaml(manifest: dict) -> str:
    return yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True)


# ---------- kubectl 探索與執行（可注入 runner） ----------

Runner = Callable[[list[str], str | None], subprocess.CompletedProcess]


def _real_runner(argv: list[str], stdin_text: str | None) -> subprocess.CompletedProcess:
    return subprocess.run(argv, input=stdin_text, capture_output=True, text=True)


def discover_namespaces(prefix: str = NAMESPACE_PREFIX_DEFAULT, runner: Runner = _real_runner) -> list[str]:
    """用 kubectl 找出符合前綴的租戶 namespace（t-*）。"""
    proc = runner(["kubectl", "get", "namespaces", "-o", "name"], None)
    if proc.returncode != 0:
        raise PlanError(f"kubectl get namespaces 失敗：{proc.stderr.strip()}")
    names = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("namespace/"):
            name = line.split("/", 1)[1]
            if name.startswith(prefix):
                names.append(name)
    return sorted(names)


def apply_namespace(plan: dict, namespace: str, execute: bool, runner: Runner = _real_runner) -> dict:
    """對一個 namespace 套用（execute=False 時只回傳指令與 payload，不執行）。

    execute 流程：先刪除既有 ResourceQuota（--ignore-not-found），再以完整 manifest
    apply ResourceQuota 與 LimitRange。完整重建可避免 strategic-merge 降級殘留舊鍵；
    任一步驟失敗即停止，executed 維持 False 並記錄 error，交由 CLI 回傳非 0。
    """
    payload = json.dumps(build_patch_payload(plan, namespace))
    quota_manifest = render_yaml(build_resource_quota(plan, namespace))
    limit_manifest = render_yaml(build_limit_range(plan, namespace))
    result: dict[str, Any] = {
        "namespace": namespace,
        "plan": plan["id"],
        "patch_payload": payload,
        "manifests": {"resourcequota": quota_manifest, "limitrange": limit_manifest},
        "executed": False,
        "commands": [],
        "error": None,
    }
    if not execute:
        return result

    steps: list[tuple[str, list[str], str | None]] = [
        (
            f"kubectl delete resourcequota {QUOTA_NAME} --namespace {namespace} --ignore-not-found",
            ["kubectl", "delete", "resourcequota", QUOTA_NAME, "--namespace", namespace, "--ignore-not-found"],
            None,
        ),
        ("kubectl apply -f - (resourcequota)", ["kubectl", "apply", "-f", "-"], quota_manifest),
        ("kubectl apply -f - (limitrange)", ["kubectl", "apply", "-f", "-"], limit_manifest),
    ]
    for label, argv, stdin_text in steps:
        proc = runner(argv, stdin_text)
        result["commands"].append({"cmd": label, "returncode": proc.returncode})
        if proc.returncode != 0:
            result["error"] = (proc.stderr or "").strip() or f"指令失敗：{label}"
            return result
    result["executed"] = True
    return result


# ---------- CLI ----------

def cmd_render(args, plans: dict[str, dict]) -> int:
    validate_plans(plans)
    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    for pid in sorted(plans):
        plan = plans[pid]
        ns = args.namespace or f"{NAMESPACE_PREFIX_DEFAULT}example"
        for manifest in build_manifests(pid, plan, ns):
            text = render_yaml(manifest)
            if out_dir:
                fname = out_dir / f"{pid}--{manifest['kind'].lower()}.yaml"
                fname.write_text(text, encoding="utf-8")
                print(f"wrote {fname}")
            else:
                print(f"# --- {pid} / {manifest['kind']} (namespace={ns}) ---")
                print(text)
    return 0


def cmd_patch(args, plans: dict[str, dict]) -> int:
    pid = args.plan
    if pid not in plans:
        raise PlanError(f"未知方案 {pid!r}；可選：{sorted(plans)}")
    validate_plan(plans[pid])
    payload = build_patch_payload(plans[pid], args.namespace)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    inline = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    print(
        f"# 套用（strategic-merge 僅新增／更新鍵；降級請用 apply --execute）："
        f"{' '.join(patch_command(args.namespace, inline))}",
        file=sys.stderr,
    )
    return 0


def cmd_apply(args, plans: dict[str, dict]) -> int:
    validate_plans(plans)
    if args.plan not in plans:
        raise PlanError(f"未知方案 {args.plan!r}；可選：{sorted(plans)}")
    plan = plans[args.plan]
    runner = _real_runner
    if args.namespaces:
        namespaces = [n.strip() for n in args.namespaces.split(",") if n.strip()]
    elif args.discover:
        namespaces = discover_namespaces(args.prefix, runner)
    else:
        raise PlanError("apply 需要 --namespaces 或 --discover（或改用 render／patch dry-run）")
    execute = bool(args.execute)
    if not execute:
        print("[dry-run] 未加 --execute，只列出將套用的內容，不动叢集。")
    failed = False
    for ns in namespaces:
        res = apply_namespace(plan, ns, execute, runner)
        print(json.dumps({k: v for k, v in res.items() if k != "manifests"}, indent=2, ensure_ascii=False))
        if execute and not res["executed"]:
            failed = True
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="plan-controller：plans.yaml → ResourceQuota／LimitRange")
    parser.add_argument("--plans", default=str(DEFAULT_PLANS_PATH), help="plans.yaml 路徑（唯讀）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="渲染所有方案的 ResourceQuota／LimitRange YAML")
    p_render.add_argument("--namespace", help="示例 namespace（預設 t-example）")
    p_render.add_argument("--out-dir", help="輸出目錄（預設印到 stdout）")

    p_patch = sub.add_parser("patch", help="產生單一方案的 kubectl patch payload（JSON）")
    p_patch.add_argument("--plan", required=True)
    p_patch.add_argument("--namespace", required=True)

    p_apply = sub.add_parser("apply", help="套用方案到租戶 namespace（預設 dry-run）")
    p_apply.add_argument("--plan", required=True)
    p_apply.add_argument("--namespaces", help="逗號分隔 namespace 清單")
    p_apply.add_argument("--discover", action="store_true", help="用 kubectl 找 t-* namespace")
    p_apply.add_argument("--prefix", default=NAMESPACE_PREFIX_DEFAULT, help="namespace 前綴（預設 t-）")
    p_apply.add_argument("--execute", action="store_true", help="真正執行 kubectl（預設 dry-run）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        plans = load_plans(args.plans)
    except PlanError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 2
    handlers = {"render": cmd_render, "patch": cmd_patch, "apply": cmd_apply}
    try:
        return handlers[args.command](args, plans)
    except PlanError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())