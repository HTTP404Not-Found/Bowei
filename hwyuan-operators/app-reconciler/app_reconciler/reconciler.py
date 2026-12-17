"""Core reconciliation logic: desired (DB) vs actual (Argo CD)."""

from __future__ import annotations

from app_reconciler.models import (
    Action,
    ActionKind,
    ActualApplication,
    AppSpec,
    DiffReport,
    DriftItem,
)

_TRACKED_FIELDS = ("image", "replicas", "values")


def _field_diffs(desired: AppSpec, actual: ActualApplication) -> dict[str, dict[str, object]]:
    diffs: dict[str, dict[str, object]] = {}
    for field_name in _TRACKED_FIELDS:
        d = getattr(desired, field_name)
        a = getattr(actual, field_name)
        if field_name == "values":
            if dict(d) != dict(a):
                diffs[field_name] = {"desired": dict(d), "actual": dict(a)}
        elif d != a:
            diffs[field_name] = {"desired": d, "actual": a}
    return diffs


def diff_desired_vs_actual(
    desired: list[AppSpec], actual: list[ActualApplication]
) -> DiffReport:
    """Compare two app lists and return drift report + correction actions.

    - missing: app exists in the DB but has no Argo CD Application → CREATE
    - orphan:  Application exists in Argo CD but no DB row → DELETE
    - drift:   both exist but image/replicas/values differ → UPDATE
    """
    desired_by_name = {spec.name: spec for spec in desired}
    actual_by_name = {app.name: app for app in actual}

    if len(desired_by_name) != len(desired) or len(actual_by_name) != len(actual):
        raise ValueError("duplicate app names in desired or actual list")

    missing: list[DriftItem] = []
    drift: list[DriftItem] = []
    orphan: list[DriftItem] = []
    actions: list[Action] = []

    for name, spec in desired_by_name.items():
        actual_app = actual_by_name.get(name)
        if actual_app is None:
            missing.append(
                DriftItem(
                    kind="missing",
                    name=name,
                    details={"image": spec.image, "replicas": spec.replicas},
                )
            )
            actions.append(Action(ActionKind.CREATE, name, spec))
        else:
            diffs = _field_diffs(spec, actual_app)
            if diffs:
                drift.append(
                    DriftItem(kind="drift", name=name, details={"diffs": diffs})
                )
                actions.append(Action(ActionKind.UPDATE, name, spec))

    for name, app in actual_by_name.items():
        if name not in desired_by_name:
            orphan.append(
                DriftItem(
                    kind="orphan",
                    name=name,
                    details={"image": app.image, "sync_status": app.sync_status},
                )
            )
            actions.append(Action(ActionKind.DELETE, name))

    return DiffReport(
        missing=tuple(missing),
        orphan=tuple(orphan),
        drift=tuple(drift),
        actions=tuple(actions),
    )


class Reconciler:
    """Runs reconcile passes through injectable AppStore / ArgoCDClient."""

    def __init__(self, app_store, argocd_client) -> None:
        self.app_store = app_store
        self.argocd_client = argocd_client

    def diff(self) -> DiffReport:
        """Pure comparison pass — no mutations."""
        return diff_desired_vs_actual(
            self.app_store.list_apps(), self.argocd_client.list_applications()
        )

    def reconcile(self, apply: bool = True) -> DiffReport:
        """Diff, then (optionally) execute correction actions via Argo CD."""
        report = self.diff()
        if not apply:
            return report
        for action in report.actions:
            if action.kind is ActionKind.CREATE:
                self.argocd_client.create_application(action.spec)
            elif action.kind is ActionKind.UPDATE:
                self.argocd_client.update_application(action.spec)
            elif action.kind is ActionKind.DELETE:
                self.argocd_client.delete_application(action.name)
        return report

    def is_converged(self) -> bool:
        return self.diff().clean
