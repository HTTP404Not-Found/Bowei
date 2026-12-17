"""派送矩陣測試（任務 1.37）：matrix.py 與 engine.decide() 一致性 + 配額規則。"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine import decide_dict
from matrix import (
    MATRIX_ROWS,
    PLAN_QUOTAS,
    check_resources,
    image_over_plan_limit,
    plan_quota,
)

GiB = 1024**3


@pytest.mark.parametrize("row", MATRIX_ROWS, ids=lambda r: r["id"])
def test_matrix_row_matches_engine(row):
    out = decide_dict(row["image_info"], row["run_options"], row["config"])
    assert out["pool"] == row["pool"], row["id"]
    assert out["status"] == row["status"], row["id"]
    assert isinstance(out["reasons"], list) and out["reasons"]


def test_matrix_covers_all_pools():
    pools = {r["pool"] for r in MATRIX_ROWS}
    assert pools == {
        "shared", "dedicated-x86", "dedicated-gpu",
        "dedicated-arm64", "dedicated-windows-2022", "reject",
    }


def test_plan_quotas_known_plans():
    assert set(PLAN_QUOTAS) == {"starter", "standard", "pro"}
    for quota in PLAN_QUOTAS.values():
        assert quota["cpu_millicores"] > 0
        assert quota["memory_mib"] > 0
        assert quota["image_bytes"] > 0


def test_unknown_plan_raises():
    with pytest.raises(KeyError):
        plan_quota("enterprise")
    with pytest.raises(KeyError):
        check_resources("enterprise", 100, 100)


def test_cpu_within_quota():
    assert check_resources("starter", cpu_millicores=500) == []
    assert check_resources("starter", cpu_millicores=250, memory_mib=512) == []


def test_cpu_exceeds_quota():
    violations = check_resources("starter", cpu_millicores=501)
    assert len(violations) == 1
    assert "501m" in violations[0] and "500m" in violations[0]


def test_memory_exceeds_quota():
    violations = check_resources("standard", memory_mib=2049)
    assert len(violations) == 1
    assert "2049Mi" in violations[0]


def test_both_violations_reported():
    violations = check_resources("starter", cpu_millicores=9999,
                                 memory_mib=9999)
    assert len(violations) == 2


def test_image_over_plan_limit():
    assert image_over_plan_limit("starter", 5 * GiB) is False
    assert image_over_plan_limit("starter", 5 * GiB + 1) is True
    assert image_over_plan_limit("pro", 20 * GiB) is False


def test_matrix_document_exists_and_covers_rules():
    doc = Path(__file__).parent / "DISPATCH-MATRIX.md"
    assert doc.exists()
    text = doc.read_text(encoding="utf-8")
    for pool in {r["pool"] for r in MATRIX_ROWS}:
        assert pool in text, pool
    assert "CPU" in text and "記憶體" in text
    assert "【推定】" in text  # 配額數值已標註推定