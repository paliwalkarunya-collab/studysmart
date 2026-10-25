"""Automated Tests for Task Completion and Reopen Workflow."""

import pytest
from datetime import date, timedelta
from storage import (
    load_tasks,
    save_tasks,
    add_task,
    complete_task,
    reopen_task
)
from analytics import calculate_overall_metrics


@pytest.fixture
def tasks_file(tmp_path):
    return str(tmp_path / "study_tasks.csv")


def test_complete_task_lifecycle(tasks_file):
    ref = date(2026, 10, 25)
    
    # 1. Create two tasks
    _, _, t1 = add_task(
        subject_id="SUB-1",
        subject_name="ML",
        title="Prepare Exam",
        task_type="Exam",
        deadline=(ref + timedelta(days=2)).isoformat(),
        personal_priority=5,
        difficulty=4,
        preparation_level=40.0,
        estimated_hours=3.0,
        filepath=tasks_file,
        reference_date=ref
    )
    _, _, t2 = add_task(
        subject_id="SUB-2",
        subject_name="DSA",
        title="LeetCode Graphs",
        task_type="Assignment",
        deadline=(ref + timedelta(days=5)).isoformat(),
        personal_priority=4,
        difficulty=3,
        preparation_level=60.0,
        estimated_hours=2.0,
        filepath=tasks_file,
        reference_date=ref
    )

    initial_tasks = load_tasks(filepath=tasks_file, reference_date=ref)
    assert len(initial_tasks) == 2
    metrics_init = calculate_overall_metrics(initial_tasks, reference_date=ref)
    assert metrics_init["pending_tasks"] == 2
    assert metrics_init["completed_tasks"] == 0
    assert metrics_init["completion_percentage"] == 0.0

    # 2. Complete Task 1 by unique ID
    ok, msg = complete_task(t1["task_id"], filepath=tasks_file, reference_date=ref)
    assert ok is True

    updated_tasks = load_tasks(filepath=tasks_file, reference_date=ref)
    t1_updated = next(t for t in updated_tasks if t["task_id"] == t1["task_id"])
    t2_updated = next(t for t in updated_tasks if t["task_id"] == t2["task_id"])

    # Task 1 must be completed with timestamp and 0 remaining hours
    assert t1_updated["status"] == "completed"
    assert t1_updated["completed_at"] != ""
    assert t1_updated["remaining_hours"] == 0.0
    assert t1_updated["urgency_score"] == 0.0

    # Task 2 must remain untouched
    assert t2_updated["status"] == "pending"
    assert t2_updated["remaining_hours"] == 2.0

    # Metrics update
    metrics_post = calculate_overall_metrics(updated_tasks, reference_date=ref)
    assert metrics_post["pending_tasks"] == 1
    assert metrics_post["completed_tasks"] == 1
    assert metrics_post["completion_percentage"] == 50.0
    assert metrics_post["remaining_study_hours"] == 2.0


def test_reopen_task_workflow(tasks_file):
    ref = date(2026, 10, 25)

    _, _, t = add_task(
        subject_id="SUB-1",
        subject_name="Cloud",
        title="Deploy Cluster",
        task_type="Lab Practical",
        deadline=ref.isoformat(),
        personal_priority=4,
        difficulty=3,
        preparation_level=50.0,
        estimated_hours=3.5,
        filepath=tasks_file,
        reference_date=ref
    )

    # Complete
    complete_task(t["task_id"], filepath=tasks_file, reference_date=ref)
    tasks_comp = load_tasks(filepath=tasks_file, reference_date=ref)
    assert tasks_comp[0]["status"] == "completed"

    # Reopen
    ok, msg = reopen_task(t["task_id"], filepath=tasks_file, reference_date=ref)
    assert ok is True

    reopened_tasks = load_tasks(filepath=tasks_file, reference_date=ref)
    reopened = reopened_tasks[0]

    assert reopened["status"] == "pending"
    assert reopened["completed_at"] == ""
    assert reopened["remaining_hours"] == 3.5
    assert reopened["urgency_score"] == 100.0  # Due today
    assert reopened["priority_score"] > 0

    metrics = calculate_overall_metrics(reopened_tasks, reference_date=ref)
    assert metrics["pending_tasks"] == 1
    assert metrics["completed_tasks"] == 0
    assert metrics["completion_percentage"] == 0.0


def test_completed_overdue_task_does_not_count_as_overdue_pending(tasks_file):
    ref = date(2026, 10, 25)
    # Create task with past deadline
    _, _, t = add_task(
        subject_id="SUB-1",
        subject_name="Math",
        title="Past Assignment",
        task_type="Assignment",
        deadline=(ref - timedelta(days=3)).isoformat(),
        personal_priority=3,
        difficulty=3,
        preparation_level=50.0,
        estimated_hours=2.0,
        filepath=tasks_file,
        reference_date=ref
    )

    tasks_before = load_tasks(filepath=tasks_file, reference_date=ref)
    metrics_before = calculate_overall_metrics(tasks_before, reference_date=ref)
    assert metrics_before["overdue_pending_tasks"] == 1

    # Now mark completed
    complete_task(t["task_id"], filepath=tasks_file, reference_date=ref)
    tasks_after = load_tasks(filepath=tasks_file, reference_date=ref)
    metrics_after = calculate_overall_metrics(tasks_after, reference_date=ref)

    # Critical requirement: completed task must NOT count as overdue pending!
    assert metrics_after["overdue_pending_tasks"] == 0
    assert metrics_after["completed_tasks"] == 1
