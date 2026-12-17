"""Unit tests for app-reconciler: diff logic + injected mocks + actions."""

import pytest

from app_reconciler.mocks import FakeArgoCDClient, InMemoryAppStore
from app_reconciler.models import ActionKind, ActualApplication, AppSpec
from app_reconciler.reconciler import Reconciler, diff_desired_vs_actual


# ---------- fixtures ----------

@pytest.fixture
def desired():
    return [
        AppSpec("web", "registry.local/web:1.2.0", 3, {"ingress": {"host": "web.local"}}),
        AppSpec("api", "registry.local/api:2.0.1", 2, {}),
    ]


@pytest.fixture
def actual():
    return [
        ActualApplication("web", "registry.local/web:1.1.0", 3, {}),  # drift: image
        ActualApplication("old-legacy", "registry.local/legacy:1.0", 1, {}),  # orphan
    ]


# ---------- pure diff logic ----------

def test_missing_app_detected(desired, actual):
    report = diff_desired_vs_actual(desired, actual)
    assert [d.name for d in report.missing] == ["api"]
    assert report.missing[0].kind == "missing"


def test_orphan_app_detected(desired, actual):
    report = diff_desired_vs_actual(desired, actual)
    assert [d.name for d in report.orphan] == ["old-legacy"]


def test_drift_detected_on_image_mismatch(desired, actual):
    report = diff_desired_vs_actual(desired, actual)
    assert [d.name for d in report.drift] == ["web"]
    diffs = report.drift[0].details["diffs"]
    assert diffs["image"] == {"desired": "registry.local/web:1.2.0", "actual": "registry.local/web:1.1.0"}


def test_drift_detected_on_replicas_and_values(desired):
    actual = [ActualApplication("web", "registry.local/web:1.2.0", 1, {"ingress": {}})]
    report = diff_desired_vs_actual(desired, actual)
    diffs = report.drift[0].details["diffs"]
    assert "replicas" in diffs and "values" in diffs


def test_no_diff_when_identical():
    specs = [AppSpec("web", "img:1", 2, {"a": 1})]
    apps = [ActualApplication("web", "img:1", 2, {"a": 1}, sync_status="Synced")]
    report = diff_desired_vs_actual(specs, apps)
    assert report.clean
    assert report.summary() == {"missing": 0, "orphan": 0, "drift": 0, "actions": 0}


def test_values_key_order_does_not_matter():
    specs = [AppSpec("web", "img:1", 1, {"a": 1, "b": 2})]
    apps = [ActualApplication("web", "img:1", 1, {"b": 2, "a": 1})]
    assert diff_desired_vs_actual(specs, apps).clean


def test_duplicate_names_rejected():
    with pytest.raises(ValueError):
        diff_desired_vs_actual([AppSpec("a", "i"), AppSpec("a", "i")], [])


def test_empty_both_sides_clean():
    report = diff_desired_vs_actual([], [])
    assert report.clean and report.actions == ()


# ---------- action generation ----------

def test_actions_match_drift_categories(desired, actual):
    report = diff_desired_vs_actual(desired, actual)
    kinds = {a.name: a.kind for a in report.actions}
    assert kinds == {"api": ActionKind.CREATE, "web": ActionKind.UPDATE, "old-legacy": ActionKind.DELETE}


def test_action_to_dict_shape():
    report = diff_desired_vs_actual([AppSpec("api", "img:1", 2, {"x": 1})], [])
    payload = report.actions[0].to_dict()
    assert payload == {
        "kind": "create",
        "name": "api",
        "spec": {"name": "api", "image": "img:1", "replicas": 2, "values": {"x": 1}},
    }


# ---------- reconciler with injected mocks ----------

def test_reconcile_diff_only_does_not_mutate(desired, actual):
    store, client = InMemoryAppStore(desired), FakeArgoCDClient(actual)
    reconciler = Reconciler(store, client)
    report = reconciler.reconcile(apply=False)
    assert report.actions
    assert client.calls == []


def test_reconcile_apply_creates_updates_deletes():
    store = InMemoryAppStore([AppSpec("web", "img:2", 1, {})])
    client = FakeArgoCDClient(
        [ActualApplication("web", "img:1", 1, {}), ActualApplication("ghost", "img:9", 1, {})]
    )
    reconciler = Reconciler(store, client)
    reconciler.reconcile(apply=True)
    assert sorted(client.calls) == [("delete", "ghost"), ("update", "web")]
    # after apply, live state matches desired → converged
    assert reconciler.is_converged()


def test_is_converged_false_when_drift_present(desired, actual):
    reconciler = Reconciler(InMemoryAppStore(desired), FakeArgoCDClient(actual))
    assert not reconciler.is_converged()


def test_reconcile_is_idempotent_after_apply():
    store = InMemoryAppStore([AppSpec("api", "img:1", 1, {})])
    client = FakeArgoCDClient([])
    reconciler = Reconciler(store, client)
    reconciler.reconcile(apply=True)
    client.calls.clear()
    reconciler.reconcile(apply=True)
    assert client.calls == []  # nothing to do on second pass
