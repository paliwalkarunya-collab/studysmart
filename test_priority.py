"""Automated Tests for Weighted Priority Scoring Algorithm (Option A)."""

import pytest
from datetime import date, timedelta
from utils import (
    calculate_urgency_score,
    calculate_difficulty_score,
    calculate_preparation_gap,
    calculate_student_priority_score,
    calculate_task_priority,
    get_deadline_category,
    generate_recommendation_reason,
    sort_tasks
)


def test_urgency_mapping_deterministic():
    ref = date(2026, 10, 25)
    
    # Overdue
    assert calculate_urgency_score((ref - timedelta(days=2)).isoformat(), ref) == 100.0
    assert calculate_urgency_score((ref - timedelta(days=1)).isoformat(), ref) == 100.0
    
    # Due today
    assert calculate_urgency_score(ref.isoformat(), ref) == 100.0
    
    # Due in 1 day
    assert calculate_urgency_score((ref + timedelta(days=1)).isoformat(), ref) == 90.0
    
    # Due in 2 days
    assert calculate_urgency_score((ref + timedelta(days=2)).isoformat(), ref) == 80.0
    
    # Due in 3 days
    assert calculate_urgency_score((ref + timedelta(days=3)).isoformat(), ref) == 70.0
    
    # Due in 4 days
    assert calculate_urgency_score((ref + timedelta(days=4)).isoformat(), ref) == 60.0
    
    # Due in 5 days
    assert calculate_urgency_score((ref + timedelta(days=5)).isoformat(), ref) == 50.0
    
    # Due in 6 days
    assert calculate_urgency_score((ref + timedelta(days=6)).isoformat(), ref) == 40.0
    
    # Due in 7 days
    assert calculate_urgency_score((ref + timedelta(days=7)).isoformat(), ref) == 30.0
    
    # Due in 8 to 14 days
    assert calculate_urgency_score((ref + timedelta(days=8)).isoformat(), ref) == 20.0
    assert calculate_urgency_score((ref + timedelta(days=14)).isoformat(), ref) == 20.0
    
    # More than 14 days
    assert calculate_urgency_score((ref + timedelta(days=15)).isoformat(), ref) == 10.0
    assert calculate_urgency_score((ref + timedelta(days=30)).isoformat(), ref) == 10.0


def test_completed_task_urgency():
    ref = date(2026, 10, 25)
    # A completed task must never receive overdue urgency
    assert calculate_urgency_score((ref - timedelta(days=5)).isoformat(), ref, is_completed=True) == 0.0


def test_difficulty_normalization():
    assert calculate_difficulty_score(1) == 20.0
    assert calculate_difficulty_score(2) == 40.0
    assert calculate_difficulty_score(3) == 60.0
    assert calculate_difficulty_score(4) == 80.0
    assert calculate_difficulty_score(5) == 100.0
    # Clamping
    assert calculate_difficulty_score(0) == 20.0
    assert calculate_difficulty_score(6) == 100.0


def test_preparation_gap_calculation():
    assert calculate_preparation_gap(0.0) == 100.0
    assert calculate_preparation_gap(50.0) == 50.0
    assert calculate_preparation_gap(100.0) == 0.0
    # Clamping
    assert calculate_preparation_gap(-10.0) == 100.0
    assert calculate_preparation_gap(120.0) == 0.0


def test_student_priority_normalization():
    assert calculate_student_priority_score(1) == 20.0
    assert calculate_student_priority_score(3) == 60.0
    assert calculate_student_priority_score(5) == 100.0


def test_weighted_priority_formula_exact():
    ref = date(2026, 10, 25)
    # Case: Due today (100), difficulty 5 (100), prep 0% (gap 100), student priority 5 (100)
    # 0.30*100 + 0.20*100 + 0.20*100 + 0.30*100 = 100.0
    res_max = calculate_task_priority(
        deadline=ref.isoformat(),
        difficulty=5,
        preparation_level=0.0,
        student_priority=5,
        reference_date=ref
    )
    assert res_max["priority_score"] == 100.0

    # Case: Due >14 days (10), difficulty 1 (20), prep 100% (gap 0), student priority 1 (20)
    # 0.30*10 + 0.20*20 + 0.20*0 + 0.30*20 = 3 + 4 + 0 + 6 = 13.0
    res_min = calculate_task_priority(
        deadline=(ref + timedelta(days=20)).isoformat(),
        difficulty=1,
        preparation_level=100.0,
        student_priority=1,
        reference_date=ref
    )
    assert res_min["priority_score"] == 13.0

    # Case: Due in 2 days (80), difficulty 3 (60), prep 50% (gap 50), student priority 4 (80)
    # 0.30*80 + 0.20*60 + 0.20*50 + 0.30*80 = 24 + 12 + 10 + 24 = 70.0
    res_mid = calculate_task_priority(
        deadline=(ref + timedelta(days=2)).isoformat(),
        difficulty=3,
        preparation_level=50.0,
        student_priority=4,
        reference_date=ref
    )
    assert res_mid["priority_score"] == 70.0


def test_sorting_and_tie_breaking():
    ref = date(2026, 10, 25)
    tasks = [
        {"task_id": "T1", "title": "B Task", "deadline": "2026-10-27", "difficulty": 3, "preparation_level": 50, "personal_priority": 3},
        {"task_id": "T2", "title": "A Task", "deadline": "2026-10-27", "difficulty": 3, "preparation_level": 50, "personal_priority": 3},
        {"task_id": "T3", "title": "High Priority Task", "deadline": "2026-10-25", "difficulty": 5, "preparation_level": 10, "personal_priority": 5},
    ]

    sorted_tasks = sort_tasks(tasks, reference_date=ref)
    # T3 has highest score, must be first
    assert sorted_tasks[0]["task_id"] == "T3"
    # T1 and T2 have identical score and deadline; tie broken by title: "A Task" before "B Task"
    assert sorted_tasks[1]["task_id"] == "T2"
    assert sorted_tasks[2]["task_id"] == "T1"


def test_recommendation_reason_generation():
    ref = date(2026, 10, 25)
    urgent_task = {
        "title": "Exam Prep",
        "deadline": ref.isoformat(),
        "difficulty": 5,
        "preparation_level": 20.0,
        "personal_priority": 5,
        "status": "pending"
    }
    reason = generate_recommendation_reason(urgent_task, reference_date=ref)
    assert "due today" in reason or "approaching deadline" in reason
    assert "high personal priority" in reason
