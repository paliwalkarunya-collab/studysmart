"""StudySprint - Greedy Study Plan Scheduler.

Generates personalized study schedules based on:
- Prioritized eligible pending tasks (sorted by weighted priority score, deadline, title)
- Daily available study capacity
- Multi-day splitting for tasks larger than available capacity
- Deadline feasibility checks and explicit conflict reporting
- Zero scheduling for completed tasks
"""

from datetime import date, datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple

from utils import calculate_task_priority, generate_recommendation_reason, sort_tasks


def generate_study_plan(
    tasks: List[Dict[str, Any]],
    daily_hours: float = 4.0,
    horizon_days: int = 7,
    reference_date: Optional[date] = None,
    preferred_days: Optional[List[str]] = None
) -> Dict[str, Any]:
    """Generates a capacity-constrained greedy study plan over a given horizon.
    
    Returns:
        dict containing:
            - "daily_plan": List[dict] for each day in horizon
            - "infeasible_tasks": List[dict] of tasks that cannot fit before deadline
            - "overdue_tasks": List[dict] of tasks already past deadline
            - "today_sessions": List[dict] of sessions scheduled for today
            - "total_allocated_hours": float
            - "total_capacity_hours": float
    """
    if reference_date is None:
        reference_date = date.today()

    if daily_hours <= 0:
        daily_hours = 1.0

    if horizon_days <= 0:
        horizon_days = 7

    # Filter strictly for pending tasks
    pending_tasks = [
        t for t in tasks
        if str(t.get("status", "pending")).strip().lower() == "pending"
        and float(t.get("remaining_hours", t.get("estimated_hours", 0.0))) > 0
    ]

    # Sort tasks according to StudySprint deterministic sorting:
    # 1. Descending priority score
    # 2. Earliest deadline
    # 3. Title
    sorted_pending = sort_tasks(pending_tasks, reference_date=reference_date)

    # Initialize daily buckets
    days: List[Dict[str, Any]] = []
    day_capacities: List[float] = []

    for i in range(horizon_days):
        cur_d = reference_date + timedelta(days=i)
        day_name = cur_d.strftime("%A")
        # Check if study is enabled on this day
        is_active_day = True
        if preferred_days and len(preferred_days) > 0:
            is_active_day = day_name in preferred_days

        cap = daily_hours if is_active_day else 0.0

        days.append({
            "date": cur_d.isoformat(),
            "display_date": cur_d.strftime("%a, %b %d"),
            "day_name": day_name,
            "day_index": i,
            "capacity": cap,
            "allocated_hours": 0.0,
            "remaining_capacity": cap,
            "sessions": []
        })
        day_capacities.append(cap)

    infeasible_tasks: List[Dict[str, Any]] = []
    overdue_tasks: List[Dict[str, Any]] = []

    # Track remaining hours per task as we allocate
    task_remaining_work: Dict[str, float] = {}
    task_deadlines: Dict[str, date] = {}

    for t in sorted_pending:
        t_id = t["task_id"]
        rem = float(t.get("remaining_hours", t.get("estimated_hours", 2.0)))
        task_remaining_work[t_id] = rem

        d_str = t.get("deadline", "")
        try:
            if isinstance(d_str, str):
                d_obj = datetime.strptime(d_str, "%Y-%m-%d").date()
            elif isinstance(d_str, datetime):
                d_obj = d_str.date()
            elif isinstance(d_str, date):
                d_obj = d_str
            else:
                d_obj = reference_date + timedelta(days=365)
        except Exception:
            d_obj = reference_date + timedelta(days=365)
        task_deadlines[t_id] = d_obj

        # Check if overdue
        if d_obj < reference_date:
            overdue_tasks.append({
                "task": t,
                "days_overdue": (reference_date - d_obj).days,
                "remaining_hours": rem
            })

    # Greedy allocation:
    # Go through sorted pending tasks. For each task, find available slots starting from day 0.
    # We only allocate on days strictly on or before the task's deadline date.
    # If the task cannot finish before deadline, we allocate as much as possible before deadline
    # and flag the remaining portion as infeasible.
    for t in sorted_pending:
        t_id = t["task_id"]
        needed_hours = task_remaining_work[t_id]
        t_deadline = task_deadlines[t_id]
        scores = calculate_task_priority(
            deadline=t.get("deadline"),
            difficulty=t.get("difficulty", 3),
            preparation_level=t.get("preparation_level", 50),
            student_priority=t.get("personal_priority", 3),
            reference_date=reference_date,
            is_completed=False
        )
        rec_reason = generate_recommendation_reason(t, reference_date=reference_date)

        is_overdue = t_deadline < reference_date

        # If overdue, allow scheduling on Day 0/1 for immediate rescue, up to capacity
        # For non-overdue, can only schedule on days where day_date <= t_deadline
        for day_idx in range(horizon_days):
            if needed_hours <= 0.001:
                break

            day_obj = days[day_idx]
            cur_date = reference_date + timedelta(days=day_idx)

            # Deadline constraint check:
            # If not overdue, do not schedule past deadline!
            if not is_overdue and cur_date > t_deadline:
                # Cannot schedule past deadline
                break

            rem_cap = day_obj["remaining_capacity"]
            if rem_cap <= 0.01:
                continue

            # Allocate up to remaining capacity
            alloc = min(needed_hours, rem_cap)
            alloc = round(alloc, 2)
            if alloc <= 0.0:
                continue

            day_obj["sessions"].append({
                "date": day_obj["date"],
                "display_date": day_obj["display_date"],
                "day_name": day_obj["day_name"],
                "task_id": t_id,
                "title": t.get("title", ""),
                "subject_id": t.get("subject_id", ""),
                "subject_name": t.get("subject_name", ""),
                "task_type": t.get("task_type", "Assignment"),
                "allocated_hours": alloc,
                "deadline": t.get("deadline", ""),
                "priority_score": scores["priority_score"],
                "difficulty": t.get("difficulty", 3),
                "preparation_level": t.get("preparation_level", 50),
                "personal_priority": t.get("personal_priority", 3),
                "reason": rec_reason,
                "is_overdue": is_overdue,
                "status": "pending"
            })

            day_obj["allocated_hours"] = round(day_obj["allocated_hours"] + alloc, 2)
            day_obj["remaining_capacity"] = round(day_obj["remaining_capacity"] - alloc, 2)
            needed_hours = round(needed_hours - alloc, 2)

        task_remaining_work[t_id] = needed_hours

        # If needed_hours > 0, task couldn't fully fit before deadline or horizon
        if needed_hours > 0.01:
            total_est = float(t.get("remaining_hours", t.get("estimated_hours", 2.0)))
            allocated_so_far = round(total_est - needed_hours, 2)
            infeasible_tasks.append({
                "task": t,
                "deadline": str(t.get("deadline")),
                "remaining_unallocated_hours": needed_hours,
                "allocated_hours": allocated_so_far,
                "total_needed_hours": total_est,
                "reason": (
                    f"Needs {needed_hours}h more study time than available capacity "
                    f"before deadline ({t.get('deadline')}). Consider increasing daily study hours "
                    f"or extending the deadline."
                )
            })

    # Mark split sessions (if task appears multiple times across days)
    task_occurrences: Dict[str, int] = {}
    for day in days:
        for s in day["sessions"]:
            task_occurrences[s["task_id"]] = task_occurrences.get(s["task_id"], 0) + 1

    for day in days:
        for s in day["sessions"]:
            s["is_split"] = task_occurrences.get(s["task_id"], 1) > 1

    today_sessions = days[0]["sessions"] if days else []
    total_allocated = sum(d["allocated_hours"] for d in days)
    total_capacity = sum(d["capacity"] for d in days)

    return {
        "daily_plan": days,
        "infeasible_tasks": infeasible_tasks,
        "overdue_tasks": overdue_tasks,
        "today_sessions": today_sessions,
        "total_allocated_hours": round(total_allocated, 2),
        "total_capacity_hours": round(total_capacity, 2),
        "horizon_days": horizon_days,
        "daily_hours": daily_hours
    }
