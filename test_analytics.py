"""Automated Tests for Analytics, Metrics, and Chart Generation."""

import pytest
from datetime import date, timedelta
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from analytics import (
    calculate_overall_metrics,
    calculate_subject_analytics,
    calculate_deadline_breakdown,
    generate_automated_insights,
    plot_completion_status,
    plot_subject_workload,
    plot_subject_completion_pct,
    plot_deadline_distribution,
    plot_priority_distribution,
    plot_preparation_gaps,
    plot_completion_history
)


def test_empty_dataset_metrics_and_charts():
    metrics = calculate_overall_metrics([])
    assert metrics["total_tasks"] == 0
    assert metrics["completion_percentage"] == 0.0
    assert metrics["remaining_study_hours"] == 0.0

    sub_df = calculate_subject_analytics([], [])
    assert sub_df.empty

    insights = generate_automated_insights([], [])
    assert len(insights) >= 1

    # Verify that chart generators handle empty data safely without raising exceptions
    fig1 = plot_completion_status(metrics)
    assert isinstance(fig1, plt.Figure)
    plt.close(fig1)

    fig2 = plot_subject_workload(sub_df)
    assert isinstance(fig2, plt.Figure)
    plt.close(fig2)

    fig3 = plot_priority_distribution([])
    assert isinstance(fig3, plt.Figure)
    plt.close(fig3)


def test_all_tasks_completed_metrics():
    ref = date(2026, 10, 25)
    tasks = [
        {"task_id": "T1", "status": "completed", "deadline": "2026-10-20", "remaining_hours": 0.0, "estimated_hours": 3.0},
        {"task_id": "T2", "status": "completed", "deadline": "2026-10-22", "remaining_hours": 0.0, "estimated_hours": 2.0}
    ]
    metrics = calculate_overall_metrics(tasks, reference_date=ref)
    assert metrics["total_tasks"] == 2
    assert metrics["completed_tasks"] == 2
    assert metrics["pending_tasks"] == 0
    assert metrics["completion_percentage"] == 100.0
    assert metrics["overdue_pending_tasks"] == 0
    assert metrics["remaining_study_hours"] == 0.0


def test_subject_analytics_aggregation():
    ref = date(2026, 10, 25)
    subjects = [
        {"subject_id": "SUB-1", "name": "ML"},
        {"subject_id": "SUB-2", "name": "DSA"}
    ]
    tasks = [
        {"task_id": "T1", "subject_id": "SUB-1", "status": "completed", "remaining_hours": 0.0, "estimated_hours": 2.0, "preparation_gap": 10.0},
        {"task_id": "T2", "subject_id": "SUB-1", "status": "pending", "remaining_hours": 3.0, "estimated_hours": 3.0, "preparation_gap": 60.0},
        {"task_id": "T3", "subject_id": "SUB-2", "status": "pending", "remaining_hours": 4.0, "estimated_hours": 4.0, "preparation_gap": 80.0}
    ]

    df = calculate_subject_analytics(tasks, subjects, reference_date=ref)
    ml_row = df[df["subject_id"] == "SUB-1"].iloc[0]
    dsa_row = df[df["subject_id"] == "SUB-2"].iloc[0]

    assert ml_row["total_tasks"] == 2
    assert ml_row["completed_tasks"] == 1
    assert ml_row["pending_tasks"] == 1
    assert ml_row["completion_pct"] == 50.0
    assert ml_row["remaining_hours"] == 3.0

    assert dsa_row["total_tasks"] == 1
    assert dsa_row["completed_tasks"] == 0
    assert dsa_row["pending_tasks"] == 1
    assert dsa_row["completion_pct"] == 0.0
    assert dsa_row["remaining_hours"] == 4.0


def test_deadline_breakdown():
    ref = date(2026, 10, 25)
    tasks = [
        {"deadline": (ref - timedelta(days=2)).isoformat(), "status": "pending"},  # overdue
        {"deadline": ref.isoformat(), "status": "pending"},                         # today
        {"deadline": (ref + timedelta(days=1)).isoformat(), "status": "pending"},  # tomorrow
        {"deadline": (ref + timedelta(days=4)).isoformat(), "status": "pending"},  # 2-7 days
        {"deadline": (ref + timedelta(days=20)).isoformat(), "status": "pending"}, # >7 days
        {"deadline": (ref - timedelta(days=5)).isoformat(), "status": "completed"} # completed (ignored)
    ]

    breakdown = calculate_deadline_breakdown(tasks, reference_date=ref)
    assert breakdown["Overdue"] == 1
    assert breakdown["Due Today"] == 1
    assert breakdown["Due Tomorrow"] == 1
    assert breakdown["Due in 2-7 Days"] == 1
    assert breakdown["Later (> 7 Days)"] == 1


def test_completion_history_chart_distinguishes_real_data():
    # Only 1 completion event -> should return None (not fabricate chart)
    tasks_sparse = [
        {"status": "completed", "completed_at": "2026-10-20T10:00:00"}
    ]
    assert plot_completion_history(tasks_sparse) is None

    # 3 completions across 2 different dates -> returns real Figure
    tasks_valid = [
        {"status": "completed", "completed_at": "2026-10-20T10:00:00"},
        {"status": "completed", "completed_at": "2026-10-21T11:00:00"},
        {"status": "completed", "completed_at": "2026-10-21T15:00:00"}
    ]
    fig = plot_completion_history(tasks_valid)
    assert isinstance(fig, plt.Figure)
    plt.close(fig)
