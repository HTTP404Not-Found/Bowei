"""Data models for desired (DB) and actual (Argo CD) application state."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class AppSpec:
    """Desired application state as persisted in the portal DB."""

    name: str
    image: str
    replicas: int = 1
    values: dict[str, Any] = field(default_factory=dict)

    def normalized(self) -> tuple[str, str, int, tuple[tuple[str, Any], ...]]:
        """Stable representation for equality comparison."""
        return (
            self.name,
            self.image,
            int(self.replicas),
            tuple(sorted((str(k), v) for k, v in self.values.items())),
        )


@dataclass(frozen=True)
class ActualApplication:
    """Actual Argo CD Application observed from the cluster."""

    name: str
    image: str
    replicas: int = 1
    values: dict[str, Any] = field(default_factory=dict)
    # Extra metadata carried from the live Application object (informational).
    sync_status: str = "OutOfSync"
    health_status: str = "Unknown"


@dataclass(frozen=True)
class DriftItem:
    """One discrepancy between desired and actual."""

    kind: str  # "missing" | "orphan" | "drift"
    name: str
    details: dict[str, Any] = field(default_factory=dict)


class ActionKind(str, Enum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


@dataclass(frozen=True)
class Action:
    """A correction action derived from drift."""

    kind: ActionKind
    name: str
    spec: AppSpec | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": self.kind.value, "name": self.name}
        if self.spec is not None:
            payload["spec"] = {
                "name": self.spec.name,
                "image": self.spec.image,
                "replicas": self.spec.replicas,
                "values": dict(self.spec.values),
            }
        return payload


CreateAction = Action  # semantic aliases
UpdateAction = Action
DeleteAction = Action


@dataclass(frozen=True)
class DiffReport:
    """Full result of one reconcile pass."""

    missing: tuple[DriftItem, ...] = ()  # in DB, not in Argo CD
    orphan: tuple[DriftItem, ...] = ()  # in Argo CD, not in DB
    drift: tuple[DriftItem, ...] = ()  # present in both, but different
    actions: tuple[Action, ...] = ()

    @property
    def clean(self) -> bool:
        return not (self.missing or self.orphan or self.drift)

    def summary(self) -> dict[str, int]:
        return {
            "missing": len(self.missing),
            "orphan": len(self.orphan),
            "drift": len(self.drift),
            "actions": len(self.actions),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "missing": [d.details | {"name": d.name, "kind": d.kind} for d in self.missing],
            "orphan": [d.details | {"name": d.name, "kind": d.kind} for d in self.orphan],
            "drift": [d.details | {"name": d.name, "kind": d.kind} for d in self.drift],
            "actions": [a.to_dict() for a in self.actions],
        }
