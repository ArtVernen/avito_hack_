import pytest

from scripts.run_contest import (
    MULTI_TASK_BUDGET_S,
    SINGLE_TASK_BUDGET_S,
    resolve_runtime_budget,
)


def test_default_budget_for_one_task_stays_below_six_minutes():
    assert resolve_runtime_budget(1) == 350.0
    assert resolve_runtime_budget(1) < 6 * 60


def test_default_budget_for_multiple_tasks_stays_below_thirty_minutes():
    assert resolve_runtime_budget(5) == 1740.0
    assert resolve_runtime_budget(5) < 30 * 60
    assert MULTI_TASK_BUDGET_S < 30 * 60


def test_custom_budget_can_only_reduce_the_hard_limit():
    assert resolve_runtime_budget(1, 120) == 120.0
    assert resolve_runtime_budget(5, 900) == 900.0
    with pytest.raises(ValueError):
        resolve_runtime_budget(1, SINGLE_TASK_BUDGET_S + 1)
    with pytest.raises(ValueError):
        resolve_runtime_budget(5, MULTI_TASK_BUDGET_S + 1)


def test_empty_selection_is_rejected():
    with pytest.raises(ValueError):
        resolve_runtime_budget(0)
