"""Automated Tests for Capacity-Constrained Greedy Scheduler."""

import pytest
from datetime import date, timedelta
from scheduler import generate_study_plan


def test_capacity_is_never_exceeded():
    ref = date(2026, 10, 25)
    tasks = [
        {"task_id": "T1", "title": "Large Task 1", "deadline": "2026-10-30", "remaining_hours": 8.0, "status": "pending", "difficulty": 4, "preparation_level": 30, "personal_priority": 5},
        {"task_id": "T2", "title": "Large Task 2", "deadline": "2026-10-30", "remaining_hours": 10.0, "status": "pending", "difficulty": 3, "preparation_level": 50, "personal_priority": 4},
    ]

    daily_cap = 3.5
    plan = generate_study_plan(tasks, daily_hours=daily_cap, horizon_days=5, reference_date=ref)

    for day in plan["daily_plan"]:
        # Allocated hours on each day must never exceed the daily capacity
        assert day["allocated_hours"] <= daily_cap + 0.001
        assert day["remaining_capacity"] >= -0.001


def test_task_splitting_across_days():
    ref = date(2026, 10, 25)
    # A single 6-hour task with a 3-day deadline and 2 hours/day capacity
    tasks = [
        {"task_id": "T1", "title": "Split Task", "deadline": "2026-10-28", "remaining_hours": 6.0, "status": "pending", "difficulty": 4, "preparation_level": 40, "personal_priority": 4}
    ]

    plan = generate_study_plan(tasks, daily_hours=2.0, horizon_days=4, reference_date=ref)

    # Should be scheduled as 2.0h on Day 0, 2.0h on Day 1, and 2.0h on Day 2
    day0_sessions = plan["daily_plan"][0]["sessions"]
    day1_sessions = plan["daily_plan"][1]["sessions"]
    day2_sessions = plan["daily_plan"][2]["sessions"]

    assert len(day0_sessions) == 1
    assert day0_sessions[0]["allocated_hours"] == 2.0
    assert day0_sessions[0]["is_split"] is True

    assert len(day1_sessions) == 1
    assert day1_sessions[0]["allocated_hours"] == 2.0
    assert day1_sessions[0]["is_split"] is True

    assert len(day2_sessions) == 1
    assert day2_sessions[0]["allocated_hours"] == 2.0
    assert day2_sessions[0]["is_split"] is True

    assert plan["total_allocated_hours"] == 6.0
    assert len(plan["infeasible_tasks"]) == 0


def test_completed_tasks_are_never_scheduled():
    ref = date(2026, 10, 25)
    tasks = [
        {"task_id": "T1", "title": "Done Task", "deadline": "2026-10-26", "remaining_hours": 0.0, "status": "completed", "difficulty": 4, "preparation_level": 100, "personal_priority": 4},
        {"task_id": "T2", "title": "Pending Task", "deadline": "2026-10-26", "remaining_hours": 2.0, "status": "pending", "difficulty": 3, "preparation_level": 50, "personal_priority": 3}
    ]

    plan = generate_study_plan(tasks, daily_hours=4.0, horizon_days=3, reference_date=ref)
    
    all_scheduled_ids = [
        s["task_id"]
        for day in plan["daily_plan"]
        for s in day["sessions"]
    ]

    assert "T1" not in all_scheduled_ids
    assert "T2" in all_scheduled_ids


def test_infeasible_task_detection():
    ref = date(2026, 10, 25)
    # Task requires 5 hours but is due tomorrow (so only Day 0 and Day 1 are available = 2 days * 2 hours = 4 hours capacity)
    tasks = [
        {"task_id": "T1", "title": "Heavy Crunch Task", "deadline": (ref + timedelta(days=1)).isoformat(), "remaining_hours": 5.0, "status": "pending", "difficulty": 5, "preparation_level": 10, "personal_priority": 5}
    ]

    plan = generate_study_plan(tasks, daily_hours=2.0, horizon_days=5, reference_date=ref)

    # 4 hours can be scheduled before deadline, 1 hour remains infeasible
    assert len(plan["infeasible_tasks"]) == 1
    inf = plan["infeasible_tasks"][0]
    assert inf["task"]["task_id"] == "T1"
    assert inf["remaining_unallocated_hours"] == 1.0


def test_empty_tasks_handled_cleanly():
    ref = date(2026, 10, 25)
    plan = generate_study_plan([], daily_hours=4.0, horizon_days=7, reference_date=ref)
    assert plan["total_allocated_hours"] == 0.0
    assert len(plan["infeasible_tasks"]) == 0
    assert len(plan["today_sessions"]) == 0
