"""StudySprint - Utility Functions & Priority Scoring Engine.

Implements the Option A Weighted Priority Scoring Algorithm:
    Priority Score = 0.30 * Urgency + 0.20 * Difficulty Score + 0.20 * Preparation Gap + 0.30 * Student Priority Score
"""

from datetime import date, datetime
from typing import Dict, Any, Optional, Tuple, List
import pandas as pd


def calculate_urgency_score(deadline: Any, reference_date: Optional[date] = None, is_completed: bool = False) -> float:
    """Calculates deterministic urgency score on a 0-100 scale.
    
    Mapping based on days remaining:
        - Overdue (< 0 days): 100.0 (if not completed)
        - Due today (0 days): 100.0
        - Due in 1 day: 90.0
        - Due in 2 days: 80.0
        - Due in 3 days: 70.0
        - Due in 4 days: 60.0
        - Due in 5 days: 50.0
        - Due in 6 days: 40.0
        - Due in 7 days: 30.0
        - Due in 8-14 days: 20.0
        - More than 14 days: 10.0
        
    Note: Completed tasks do not have overdue urgency penalty.
    """
    if is_completed:
        return 0.0

    if reference_date is None:
        reference_date = date.today()

    if isinstance(deadline, str):
        try:
            deadline_date = datetime.strptime(deadline, "%Y-%m-%d").date()
        except ValueError:
            try:
                deadline_date = pd.to_datetime(deadline).date()
            except Exception:
                return 50.0
    elif isinstance(deadline, datetime):
        deadline_date = deadline.date()
    elif isinstance(deadline, date):
        deadline_date = deadline
    else:
        return 50.0

    days_remaining = (deadline_date - reference_date).days

    if days_remaining < 0:
        return 100.0
    elif days_remaining == 0:
        return 100.0
    elif days_remaining == 1:
        return 90.0
    elif days_remaining == 2:
        return 80.0
    elif days_remaining == 3:
        return 70.0
    elif days_remaining == 4:
        return 60.0
    elif days_remaining == 5:
        return 50.0
    elif days_remaining == 6:
        return 40.0
    elif days_remaining == 7:
        return 30.0
    elif 8 <= days_remaining <= 14:
        return 20.0
    else:
        return 10.0


def calculate_difficulty_score(difficulty: float) -> float:
    """Normalizes difficulty (1 to 5) to 0-100 scale: (Difficulty / 5) * 100."""
    clamped = max(1.0, min(5.0, float(difficulty)))
    return (clamped / 5.0) * 100.0


def calculate_preparation_gap(preparation_level: float) -> float:
    """Calculates preparation gap (0-100 scale): 100 - Preparation Level."""
    clamped = max(0.0, min(100.0, float(preparation_level)))
    return 100.0 - clamped


def calculate_student_priority_score(student_priority: float) -> float:
    """Normalizes student priority (1 to 5) to 0-100 scale: (Student Priority / 5) * 100."""
    clamped = max(1.0, min(5.0, float(student_priority)))
    return (clamped / 5.0) * 100.0


def calculate_task_priority(
    deadline: Any,
    difficulty: float,
    preparation_level: float,
    student_priority: float,
    reference_date: Optional[date] = None,
    is_completed: bool = False
) -> Dict[str, float]:
    """Computes all sub-scores and the final weighted priority score.
    
    Formula:
        Priority Score = 0.30 * Urgency + 0.20 * Difficulty Score + 0.20 * Preparation Gap + 0.30 * Student Priority Score
    """
    urgency = calculate_urgency_score(deadline, reference_date=reference_date, is_completed=is_completed)
    diff_score = calculate_difficulty_score(difficulty)
    prep_gap = calculate_preparation_gap(preparation_level)
    student_score = calculate_student_priority_score(student_priority)

    priority_score = (
        0.30 * urgency +
        0.20 * diff_score +
        0.20 * prep_gap +
        0.30 * student_score
    )

    return {
        "urgency_score": round(urgency, 2),
        "difficulty_score": round(diff_score, 2),
        "preparation_gap": round(prep_gap, 2),
        "student_priority_score": round(student_score, 2),
        "priority_score": round(priority_score, 2),
        "priority_score_raw": priority_score
    }


def get_deadline_category(deadline: Any, reference_date: Optional[date] = None, is_completed: bool = False) -> str:
    """Categorizes deadline into: overdue, due_today, due_tomorrow, within_7_days, later, completed."""
    if is_completed:
        return "completed"

    if reference_date is None:
        reference_date = date.today()

    if isinstance(deadline, str):
        try:
            d_date = datetime.strptime(deadline, "%Y-%m-%d").date()
        except Exception:
            return "later"
    elif isinstance(deadline, datetime):
        d_date = deadline.date()
    elif isinstance(deadline, date):
        d_date = deadline
    else:
        return "later"

    days = (d_date - reference_date).days
    if days < 0:
        return "overdue"
    elif days == 0:
        return "due_today"
    elif days == 1:
        return "due_tomorrow"
    elif 2 <= days <= 7:
        return "within_7_days"
    else:
        return "later"


def generate_recommendation_reason(task: Dict[str, Any], reference_date: Optional[date] = None) -> str:
    """Generates an intuitive, readable explanation of why this task was prioritized."""
    if task.get("status") == "completed":
        return "Task has already been completed."

    reasons: List[str] = []
    scores = calculate_task_priority(
        deadline=task.get("deadline"),
        difficulty=float(task.get("difficulty", 3)),
        preparation_level=float(task.get("preparation_level", 50)),
        student_priority=float(task.get("personal_priority", 3)),
        reference_date=reference_date,
        is_completed=False
    )

    urgency = scores["urgency_score"]
    diff = scores["difficulty_score"]
    prep_gap = scores["preparation_gap"]
    student = scores["student_priority_score"]

    category = get_deadline_category(task.get("deadline"), reference_date=reference_date)

    if category == "overdue":
        reasons.append("deadline has passed")
    elif category == "due_today":
        reasons.append("due today")
    elif category == "due_tomorrow":
        reasons.append("due tomorrow")
    elif urgency >= 60:
        reasons.append("approaching deadline")

    if student >= 80:
        reasons.append("high personal priority")

    if diff >= 80:
        reasons.append("demanding difficulty")

    if prep_gap >= 70:
        reasons.append("substantial preparation remaining")

    if not reasons:
        if urgency > 30:
            reasons.append("upcoming timeline")
        else:
            reasons.append("steady study progression")

    joined = ", ".join(reasons)
    return f"Prioritized due to {joined}."


def sort_tasks(tasks: List[Dict[str, Any]], reference_date: Optional[date] = None) -> List[Dict[str, Any]]:
    """Sorts tasks by:
    1. Descending priority score
    2. Earliest deadline
    3. Task title (case-insensitive)
    """
    def sort_key(t: Dict[str, Any]):
        scores = calculate_task_priority(
            deadline=t.get("deadline"),
            difficulty=float(t.get("difficulty", 3)),
            preparation_level=float(t.get("preparation_level", 50)),
            student_priority=float(t.get("personal_priority", 3)),
            reference_date=reference_date,
            is_completed=(t.get("status") == "completed")
        )
        score = scores["priority_score_raw"]
        
        # Deadline key
        d_val = t.get("deadline", "9999-12-31")
        try:
            if isinstance(d_val, str):
                d_key = datetime.strptime(d_val, "%Y-%m-%d").date()
            elif isinstance(d_val, datetime):
                d_key = d_val.date()
            elif isinstance(d_val, date):
                d_key = d_val
            else:
                d_key = date(9999, 12, 31)
        except Exception:
            d_key = date(9999, 12, 31)

        title_key = str(t.get("title", "")).lower()

        # Descending score (-score), ascending deadline (d_key), ascending title
        return (-score, d_key, title_key)

    return sorted(tasks, key=sort_key)
