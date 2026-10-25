"""StudySprint - Personal Analytics and Visualization Module.

Computes descriptive statistics using Pandas and NumPy, generates clean
Matplotlib/Seaborn figures, and produces automated data-backed insights.
"""

from datetime import date, datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

from utils import calculate_task_priority, get_deadline_category

# Set consistent clean aesthetic for Matplotlib/Seaborn
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Helvetica", "Arial"]
plt.rcParams["axes.edgecolor"] = "#E2E8F0"
plt.rcParams["axes.linewidth"] = 0.8
plt.rcParams["grid.color"] = "#F1F5F9"
plt.rcParams["grid.linestyle"] = "--"
plt.rcParams["grid.alpha"] = 0.7


def calculate_overall_metrics(tasks: List[Dict[str, Any]], reference_date: Optional[date] = None) -> Dict[str, Any]:
    """Calculates high-level progress metrics from active task records."""
    if reference_date is None:
        reference_date = date.today()

    total_tasks = len(tasks)
    if total_tasks == 0:
        return {
            "total_tasks": 0,
            "completed_tasks": 0,
            "pending_tasks": 0,
            "completion_percentage": 0.0,
            "overdue_pending_tasks": 0,
            "remaining_study_hours": 0.0,
            "due_today_tasks": 0,
            "due_this_week_tasks": 0
        }

    completed = 0
    pending = 0
    overdue_pending = 0
    remaining_hours = 0.0
    due_today = 0
    due_this_week = 0

    for t in tasks:
        status = str(t.get("status", "pending")).strip().lower()
        d_val = t.get("deadline", "")
        cat = get_deadline_category(d_val, reference_date=reference_date, is_completed=(status == "completed"))

        if status == "completed":
            completed += 1
        else:
            pending += 1
            rem = float(t.get("remaining_hours", t.get("estimated_hours", 0.0)))
            remaining_hours += max(0.0, rem)

            if cat == "overdue":
                overdue_pending += 1
            elif cat == "due_today":
                due_today += 1
            elif cat in ["due_tomorrow", "within_7_days"]:
                due_this_week += 1

    completion_pct = round((completed / total_tasks) * 100.0, 1) if total_tasks > 0 else 0.0

    return {
        "total_tasks": total_tasks,
        "completed_tasks": completed,
        "pending_tasks": pending,
        "completion_percentage": completion_pct,
        "overdue_pending_tasks": overdue_pending,
        "remaining_study_hours": round(remaining_hours, 1),
        "due_today_tasks": due_today,
        "due_this_week_tasks": due_this_week
    }


def calculate_subject_analytics(
    tasks: List[Dict[str, Any]],
    subjects: List[Dict[str, Any]],
    reference_date: Optional[date] = None
) -> pd.DataFrame:
    """Computes subject-wise task counts, completion rate, remaining hours, and average prep gap."""
    if not subjects:
        return pd.DataFrame(columns=[
            "subject_id", "subject_name", "total_tasks", "completed_tasks",
            "pending_tasks", "completion_pct", "remaining_hours", "avg_prep_gap"
        ])

    sub_map = {s["subject_id"]: s.get("name", "Unknown") for s in subjects}
    
    rows = []
    for sub_id, sub_name in sub_map.items():
        sub_tasks = [t for t in tasks if t.get("subject_id") == sub_id]
        total = len(sub_tasks)
        completed = sum(1 for t in sub_tasks if str(t.get("status")).lower() == "completed")
        pending = total - completed
        pct = round((completed / total) * 100.0, 1) if total > 0 else 0.0
        rem_hrs = sum(
            float(t.get("remaining_hours", t.get("estimated_hours", 0.0)))
            for t in sub_tasks if str(t.get("status")).lower() != "completed"
        )
        prep_gaps = [
            float(t.get("preparation_gap", 100.0 - float(t.get("preparation_level", 50.0))))
            for t in sub_tasks if str(t.get("status")).lower() != "completed"
        ]
        avg_gap = round(float(np.mean(prep_gaps)), 1) if prep_gaps else 0.0

        rows.append({
            "subject_id": sub_id,
            "subject_name": sub_name,
            "total_tasks": total,
            "completed_tasks": completed,
            "pending_tasks": pending,
            "completion_pct": pct,
            "remaining_hours": round(rem_hrs, 1),
            "avg_prep_gap": avg_gap
        })

    df = pd.DataFrame(rows)
    return df


def calculate_deadline_breakdown(tasks: List[Dict[str, Any]], reference_date: Optional[date] = None) -> Dict[str, int]:
    """Breakdown of pending tasks into deadline categories."""
    if reference_date is None:
        reference_date = date.today()

    categories = {
        "Overdue": 0,
        "Due Today": 0,
        "Due Tomorrow": 0,
        "Due in 2-7 Days": 0,
        "Later (> 7 Days)": 0
    }

    for t in tasks:
        if str(t.get("status", "")).lower() == "completed":
            continue
        cat = get_deadline_category(t.get("deadline"), reference_date=reference_date, is_completed=False)
        if cat == "overdue":
            categories["Overdue"] += 1
        elif cat == "due_today":
            categories["Due Today"] += 1
        elif cat == "due_tomorrow":
            categories["Due Tomorrow"] += 1
        elif cat == "within_7_days":
            categories["Due in 2-7 Days"] += 1
        else:
            categories["Later (> 7 Days)"] += 1

    return categories


def generate_automated_insights(
    tasks: List[Dict[str, Any]],
    subjects: List[Dict[str, Any]],
    reference_date: Optional[date] = None
) -> List[str]:
    """Generates concise, data-backed insights based on actual workload."""
    if reference_date is None:
        reference_date = date.today()

    if not tasks:
        return ["Your workspace is currently empty. Add your subjects and tasks to generate personal analytics."]

    metrics = calculate_overall_metrics(tasks, reference_date=reference_date)
    insights = []

    # 1. Workload status insight
    if metrics["pending_tasks"] == 0:
        insights.append("🎉 You have completed all recorded tasks! Excellent productivity.")
    else:
        insights.append(
            f"You have {metrics['pending_tasks']} pending tasks requiring approximately {metrics['remaining_study_hours']} study hours."
        )

    # 2. Urgent / Overdue insight
    if metrics["overdue_pending_tasks"] > 0:
        insights.append(
            f"⚠️ Attention: {metrics['overdue_pending_tasks']} pending task(s) are overdue. Prioritize these for immediate catch-up."
        )
    elif metrics["due_today_tasks"] > 0:
        insights.append(
            f"📅 You have {metrics['due_today_tasks']} task(s) due today. Focus your study sessions on these first."
        )

    # 3. Subject-wise heaviest workload insight
    sub_df = calculate_subject_analytics(tasks, subjects, reference_date=reference_date)
    if not sub_df.empty and sub_df["pending_tasks"].sum() > 0:
        heaviest = sub_df.sort_values(by="remaining_hours", ascending=False).iloc[0]
        if heaviest["remaining_hours"] > 0:
            insights.append(
                f"📚 Subject with heaviest remaining workload: {heaviest['subject_name']} ({heaviest['remaining_hours']}h across {heaviest['pending_tasks']} tasks)."
            )

        # Largest preparation gap
        gap_sorted = sub_df[sub_df["pending_tasks"] > 0].sort_values(by="avg_prep_gap", ascending=False)
        if not gap_sorted.empty and gap_sorted.iloc[0]["avg_prep_gap"] > 40:
            top_gap = gap_sorted.iloc[0]
            insights.append(
                f"💡 Highest preparation gap: {top_gap['subject_name']} has an average gap of {top_gap['avg_prep_gap']}%. Extra revision sessions recommended."
            )

    # 4. Overall completion rate insight
    if metrics["total_tasks"] > 0 and metrics["completed_tasks"] > 0:
        insights.append(
            f"📈 Current completion velocity: {metrics['completion_percentage']}% of all semester tasks are finished."
        )

    return insights


# ==============================================================================
# VISUALIZATION GENERATORS (Matplotlib & Seaborn)
# ==============================================================================

def plot_completion_status(metrics: Dict[str, Any]) -> plt.Figure:
    """Generates a clean donut chart showing Completed vs Pending tasks."""
    fig, ax = plt.subplots(figsize=(4.5, 3.2), dpi=100)
    
    completed = metrics.get("completed_tasks", 0)
    pending = metrics.get("pending_tasks", 0)

    if completed == 0 and pending == 0:
        ax.text(0.5, 0.5, "No tasks recorded", ha="center", va="center", color="#64748B", fontsize=11)
        ax.axis("off")
        fig.tight_layout()
        return fig

    labels = ["Completed", "Pending"]
    sizes = [completed, pending]
    colors = ["#10B981", "#3B82F6"]

    # Filter out 0 slices
    non_zero = [(l, s, c) for l, s, c in zip(labels, sizes, colors) if s > 0]
    p_labels = [x[0] for x in non_zero]
    p_sizes = [x[1] for x in non_zero]
    p_colors = [x[2] for x in non_zero]

    wedges, texts, autotexts = ax.pie(
        p_sizes,
        labels=p_labels,
        colors=p_colors,
        autopct="%1.0f%%",
        startangle=90,
        pctdistance=0.75,
        textprops={"fontsize": 10, "color": "#1E293B", "weight": "bold"}
    )
    for at in autotexts:
        at.set_color("#FFFFFF")
        at.set_weight("bold")

    # Center circle for donut
    centre_circle = plt.Circle((0, 0), 0.55, fc="white")
    ax.add_artist(centre_circle)
    ax.axis("equal")
    ax.set_title("Task Status Overview", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    fig.tight_layout()
    return fig


def plot_subject_workload(sub_df: pd.DataFrame) -> plt.Figure:
    """Generates a horizontal stacked bar chart of Pending vs Completed tasks by subject."""
    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=100)

    if sub_df.empty or sub_df["total_tasks"].sum() == 0:
        ax.text(0.5, 0.5, "No subject data available", ha="center", va="center", color="#64748B", fontsize=11)
        ax.axis("off")
        fig.tight_layout()
        return fig

    plot_data = sub_df.sort_values(by="total_tasks", ascending=True)
    y_pos = np.arange(len(plot_data))

    p_completed = plot_data["completed_tasks"].values
    p_pending = plot_data["pending_tasks"].values
    names = [n[:20] + "..." if len(n) > 20 else n for n in plot_data["subject_name"].values]

    ax.barh(y_pos, p_completed, label="Completed", color="#10B981", height=0.55, edgecolor="none")
    ax.barh(y_pos, p_pending, left=p_completed, label="Pending", color="#3B82F6", height=0.55, edgecolor="none")

    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=9, color="#1E293B")
    ax.set_xlabel("Number of Tasks", fontsize=9, color="#64748B")
    ax.set_title("Tasks by Subject", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    ax.xaxis.set_major_locator(ticker.MaxNLocator(integer=True))
    ax.grid(axis="x", linestyle="--", alpha=0.5)
    ax.legend(frameon=False, loc="lower right", fontsize=8)
    fig.tight_layout()
    return fig


def plot_subject_completion_pct(sub_df: pd.DataFrame) -> plt.Figure:
    """Generates bar chart of completion percentages per subject."""
    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=100)

    active_subs = sub_df[sub_df["total_tasks"] > 0].sort_values(by="completion_pct", ascending=True)
    if active_subs.empty:
        ax.text(0.5, 0.5, "No task activity recorded yet", ha="center", va="center", color="#64748B", fontsize=11)
        ax.axis("off")
        fig.tight_layout()
        return fig

    y_pos = np.arange(len(active_subs))
    names = [n[:20] + "..." if len(n) > 20 else n for n in active_subs["subject_name"].values]
    pcts = active_subs["completion_pct"].values

    colors = ["#10B981" if p == 100 else "#3B82F6" if p >= 50 else "#F59E0B" for p in pcts]
    bars = ax.barh(y_pos, pcts, color=colors, height=0.5, edgecolor="none")

    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=9, color="#1E293B")
    ax.set_xlim(0, 105)
    ax.set_xlabel("Completion %", fontsize=9, color="#64748B")
    ax.set_title("Subject Completion Progress", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    ax.grid(axis="x", linestyle="--", alpha=0.5)

    # Annotate bar percentages
    for bar in bars:
        w = bar.get_width()
        ax.text(w + 1.5, bar.get_y() + bar.get_height() / 2, f"{w:.0f}%", va="center", fontsize=8, color="#475569")

    fig.tight_layout()
    return fig


def plot_deadline_distribution(deadline_dict: Dict[str, int]) -> plt.Figure:
    """Generates a bar chart showing distribution of deadlines."""
    fig, ax = plt.subplots(figsize=(5.5, 3.2), dpi=100)

    labels = list(deadline_dict.keys())
    counts = list(deadline_dict.values())

    if sum(counts) == 0:
        ax.text(0.5, 0.5, "No pending deadlines", ha="center", va="center", color="#64748B", fontsize=11)
        ax.axis("off")
        fig.tight_layout()
        return fig

    colors = ["#EF4444", "#F59E0B", "#F97316", "#3B82F6", "#64748B"]
    bars = ax.bar(labels, counts, color=colors, width=0.55, edgecolor="none")

    ax.set_ylabel("Pending Tasks", fontsize=9, color="#64748B")
    ax.set_title("Deadline Proximity Breakdown", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    ax.set_xticklabels(labels, rotation=15, ha="right", fontsize=8, color="#1E293B")
    ax.yaxis.set_major_locator(ticker.MaxNLocator(integer=True))
    ax.grid(axis="y", linestyle="--", alpha=0.5)

    for bar in bars:
        h = bar.get_height()
        if h > 0:
            ax.text(bar.get_x() + bar.get_width() / 2, h + 0.1, str(int(h)), ha="center", va="bottom", fontsize=8, color="#475569")

    fig.tight_layout()
    return fig


def plot_priority_distribution(tasks: List[Dict[str, Any]]) -> plt.Figure:
    """Generates distribution histogram of priority scores for pending tasks."""
    fig, ax = plt.subplots(figsize=(5.5, 3.2), dpi=100)

    pending_scores = [
        float(t.get("priority_score", 0.0))
        for t in tasks
        if str(t.get("status", "")).lower() == "pending"
    ]

    if not pending_scores:
        ax.text(0.5, 0.5, "No pending tasks to score", ha="center", va="center", color="#64748B", fontsize=11)
        ax.axis("off")
        fig.tight_layout()
        return fig

    bins = [0, 40, 70, 100]
    labels = ["Low (<40)", "Medium (40-69)", "High (≥70)"]
    counts, _ = np.histogram(pending_scores, bins=bins)
    colors = ["#94A3B8", "#3B82F6", "#EF4444"]

    bars = ax.bar(labels, counts, color=colors, width=0.5, edgecolor="none")
    ax.set_ylabel("Number of Tasks", fontsize=9, color="#64748B")
    ax.set_title("Priority Tier Distribution", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    ax.yaxis.set_major_locator(ticker.MaxNLocator(integer=True))
    ax.grid(axis="y", linestyle="--", alpha=0.5)

    for bar in bars:
        h = bar.get_height()
        if h > 0:
            ax.text(bar.get_x() + bar.get_width() / 2, h + 0.1, str(int(h)), ha="center", va="bottom", fontsize=8, color="#475569")

    fig.tight_layout()
    return fig


def plot_preparation_gaps(sub_df: pd.DataFrame) -> plt.Figure:
    """Generates bar chart of average preparation gap by subject."""
    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=100)

    active_subs = sub_df[sub_df["pending_tasks"] > 0].sort_values(by="avg_prep_gap", ascending=True)
    if active_subs.empty:
        ax.text(0.5, 0.5, "No pending task gaps to analyze", ha="center", va="center", color="#64748B", fontsize=11)
        ax.axis("off")
        fig.tight_layout()
        return fig

    y_pos = np.arange(len(active_subs))
    names = [n[:20] + "..." if len(n) > 20 else n for n in active_subs["subject_name"].values]
    gaps = active_subs["avg_prep_gap"].values

    colors = ["#EF4444" if g >= 70 else "#F59E0B" if g >= 40 else "#10B981" for g in gaps]
    bars = ax.barh(y_pos, gaps, color=colors, height=0.5, edgecolor="none")

    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=9, color="#1E293B")
    ax.set_xlim(0, 105)
    ax.set_xlabel("Average Preparation Gap (100 - Prep Level)", fontsize=9, color="#64748B")
    ax.set_title("Preparation Gap by Subject", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    ax.grid(axis="x", linestyle="--", alpha=0.5)

    for bar in bars:
        w = bar.get_width()
        ax.text(w + 1.5, bar.get_y() + bar.get_height() / 2, f"{w:.0f}%", va="center", fontsize=8, color="#475569")

    fig.tight_layout()
    return fig


def plot_completion_history(tasks: List[Dict[str, Any]]) -> Optional[plt.Figure]:
    """Generates cumulative completion curve over time based on real completed_at timestamps.
    Returns None if fewer than 2 distinct completion events exist.
    """
    completed_tasks = [
        t for t in tasks
        if str(t.get("status", "")).lower() == "completed" and t.get("completed_at")
    ]

    dates = []
    for t in completed_tasks:
        ts = t["completed_at"]
        try:
            d = datetime.fromisoformat(ts).date()
            dates.append(d)
        except Exception:
            try:
                d = pd.to_datetime(ts).date()
                dates.append(d)
            except Exception:
                continue

    if len(set(dates)) < 2:
        return None

    df = pd.DataFrame({"date": sorted(dates)})
    df["count"] = 1
    daily_counts = df.groupby("date").sum().reset_index()
    daily_counts["cumulative"] = daily_counts["count"].cumsum()

    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=100)
    ax.plot(daily_counts["date"], daily_counts["cumulative"], marker="o", color="#10B981", linewidth=2.2, markersize=5)
    ax.fill_between(daily_counts["date"], daily_counts["cumulative"], color="#10B981", alpha=0.15)

    ax.set_title("Cumulative Task Completions Over Time", fontsize=11, fontweight="bold", pad=10, color="#0F172A")
    ax.set_xlabel("Date", fontsize=9, color="#64748B")
    ax.set_ylabel("Tasks Completed", fontsize=9, color="#64748B")
    ax.yaxis.set_major_locator(ticker.MaxNLocator(integer=True))
    ax.grid(True, linestyle="--", alpha=0.5)
    fig.autofmt_xdate(rotation=20)
    fig.tight_layout()
    return fig
