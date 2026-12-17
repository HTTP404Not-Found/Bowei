"""CLI entry: reconcile demo with mock backends, or diff-only against real ones later."""

from __future__ import annotations

import argparse
import json
import sys

from app_reconciler.mocks import FakeArgoCDClient, InMemoryAppStore
from app_reconciler.models import ActualApplication, AppSpec
from app_reconciler.reconciler import Reconciler


def _demo_store() -> InMemoryAppStore:
    return InMemoryAppStore(
        [
            AppSpec("web", "registry.local/web:1.2.0", 3, {"ingress": {"host": "web.local"}}),
            AppSpec("api", "registry.local/api:2.0.1", 2, {}),
            AppSpec("worker", "registry.local/worker:0.9.0", 1, {}),
        ]
    )


def _demo_argocd() -> FakeArgoCDClient:
    return FakeArgoCDClient(
        [
            ActualApplication("web", "registry.local/web:1.1.0", 3, {}),  # drift: image
            ActualApplication("api", "registry.local/api:2.0.1", 2, {}),  # in sync
            ActualApplication("old-legacy", "registry.local/legacy:1.0", 1, {}),  # orphan
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="app-reconciler (DB ↔ Argo CD)")
    parser.add_argument("--apply", action="store_true", help="execute actions (demo only)")
    args = parser.parse_args(argv)

    reconciler = Reconciler(_demo_store(), _demo_argocd())
    report = reconciler.reconcile(apply=args.apply)
    print(json.dumps({"summary": report.summary(), "report": report.to_dict()}, indent=2, ensure_ascii=False))
    if args.apply:
        client = reconciler.argocd_client
        print(json.dumps({"calls": client.calls}, ensure_ascii=False))
        print(f"converged={reconciler.is_converged()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
