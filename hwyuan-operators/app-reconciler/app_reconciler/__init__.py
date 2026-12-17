"""app-reconciler: DB desired state ↔ Argo CD actual state reconciliation.

Compares the portal DB app list (desired) against the Argo CD Application
list (actual), produces a drift report (missing / orphan / drift) and
concrete correction actions (create / update / delete Application).
"""

from app_reconciler.models import (
    ActualApplication,
    Action,
    AppSpec,
    CreateAction,
    DeleteAction,
    DiffReport,
    DriftItem,
    UpdateAction,
    ActionKind,
)
from app_reconciler.interfaces import AppStore, ArgoCDClient
from app_reconciler.reconciler import Reconciler, diff_desired_vs_actual
from app_reconciler.mocks import InMemoryAppStore, FakeArgoCDClient

__all__ = [
    "ActualApplication",
    "Action",
    "ActionKind",
    "AppSpec",
    "AppStore",
    "ArgoCDClient",
    "CreateAction",
    "DeleteAction",
    "DiffReport",
    "DriftItem",
    "FakeArgoCDClient",
    "InMemoryAppStore",
    "Reconciler",
    "UpdateAction",
    "diff_desired_vs_actual",
]
