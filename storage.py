"""StudySprint - Storage and Persistence Module.

Handles CSV persistence for subjects and tasks, JSON persistence for settings,
thread-safe atomic updates, ID generation, validation, sample data loading,
Google Classroom upsert engine, and focus session logging.
"""

import os
import json
import copy
import math
import hashlib
import threading
from datetime import datetime, date, timedelta
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd

from utils import calculate_task_priority

_STORAGE_LOCK = threading.RLock()

WORKSPACE_DIR = os.path.dirname(os.path.abspath(__file__))
SUBJECTS_FILE = os.path.join(WORKSPACE_DIR, "subjects.csv")
TASKS_FILE = os.path.join(WORKSPACE_DIR, "study_tasks.csv")
SETTINGS_FILE = os.path.join(WORKSPACE_DIR, "settings.json")
CHAT_HISTORY_FILE = os.path.join(WORKSPACE_DIR, "chat_history.json")

DEFAULT_SETTINGS = {
    "daily_study_hours": 4.0,
    "preferred_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "planning_horizon_days": 7,
    "default_task_duration": 2.0,
    "semester": "Semester 4 - B.Tech CSE",
    "exam_period": "End-Term Exams 2026",
    "onboarding_completed": False,
    "groq_api_key": "",
    "chat_model": "llama-3.3-70b-versatile",
    # Classroom auto-sync settings
    "classroom_auto_sync": True,
    "classroom_sync_interval_min": 15,
    "classroom_auto_complete": True,
    "classroom_ai_estimate": True,
    "classroom_last_sync": "",
    "classroom_last_error": "",
    "classroom_subject_map": {}
}

SUBJECT_COLUMNS = ["subject_id", "name", "description", "color", "icon", "created_at"]

TASK_COLUMNS = [
    "task_id", "subject_id", "subject_name", "title", "task_type",
    "description", "deadline", "personal_priority", "difficulty",
    "preparation_level", "estimated_hours", "remaining_hours",
    "status", "created_at", "completed_at", "urgency_score",
    "preparation_gap", "priority_score",
    "source", "external_id", "external_url"
]

CLASSROOM_SUBJECT_COLORS = [
    "#3B82F6", "#8B5CF6", "#10B981", "#F59E0B", "#EC4899",
    "#06B6D4", "#6366F1", "#14B8A6", "#F97316", "#EF4444"
]
CLASSROOM_SUBJECT_ICONS = ["📘", "🧪", "💻", "📐", "🛰️", "🧬", "📊", "⚙️", "📝", "🎓"]


def _ensure_parent_dir(target: str) -> None:
    """Ensures the parent directory for a target file path exists."""
    parent = os.path.dirname(os.path.abspath(target))
    if parent:
        os.makedirs(parent, exist_ok=True)


def _temp_path_for(target: str) -> str:
    """Returns a thread-unique temporary file path alongside target."""
    return f"{target}.{threading.get_ident()}.tmp"


def _cleanup_temp(temp_file: str) -> None:
    """Removes a temporary file if it exists, ignoring cleanup errors."""
    try:
        if os.path.exists(temp_file):
            os.remove(temp_file)
    except OSError:
        pass


def _coerce_bounded_int(val: Any, default: int, min_val: int, max_val: int) -> int:
    """Coerces val to a finite int clamped to [min_val, max_val], returning default if invalid."""
    if val is None or val == "" or isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    return max(min_val, min(max_val, int(round(num))))


def _coerce_bounded_float(
    val: Any, default: float, min_val: float, max_val: Optional[float] = None
) -> float:
    """Coerces val to a finite float clamped to >= min_val (and <= max_val if set)."""
    if val is None or val == "" or isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(num):
        return default
    num = max(min_val, num)
    if max_val is not None:
        num = min(max_val, num)
    return num


# ==============================================================================
# SETTINGS
# ==============================================================================

def load_settings(filepath: Optional[str] = None) -> Dict[str, Any]:
    """Loads user settings from JSON file. Returns defaults if missing or invalid."""
    with _STORAGE_LOCK:
        target = filepath or SETTINGS_FILE
        if not os.path.exists(target):
            defaults = copy.deepcopy(DEFAULT_SETTINGS)
            save_settings(defaults, filepath=target)
            return copy.deepcopy(defaults)
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = copy.deepcopy(DEFAULT_SETTINGS)
            if isinstance(data, dict):
                merged.update(data)
            if not isinstance(merged.get("classroom_subject_map"), dict):
                merged["classroom_subject_map"] = {}
            if not isinstance(merged.get("preferred_days"), list):
                merged["preferred_days"] = list(DEFAULT_SETTINGS["preferred_days"])
            return merged
        except Exception:
            return copy.deepcopy(DEFAULT_SETTINGS)


def save_settings(settings: Dict[str, Any], filepath: Optional[str] = None) -> None:
    """Saves settings to JSON file atomically."""
    with _STORAGE_LOCK:
        target = filepath or SETTINGS_FILE
        _ensure_parent_dir(target)
        temp_file = _temp_path_for(target)
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(settings, f, indent=2)
                f.flush()
            os.replace(temp_file, target)
        except Exception:
            _cleanup_temp(temp_file)
            raise


# ==============================================================================
# SUBJECTS
# ==============================================================================

def load_subjects(filepath: Optional[str] = None) -> List[Dict[str, Any]]:
    """Loads subjects list from CSV file."""
    with _STORAGE_LOCK:
        target = filepath or SUBJECTS_FILE
        if not os.path.exists(target):
            save_subjects([], filepath=target)
            return []
        try:
            df = pd.read_csv(target, dtype=str, encoding="utf-8").fillna("")
            for col in SUBJECT_COLUMNS:
                if col not in df.columns:
                    df[col] = ""
            records = df.to_dict(orient="records")
            return records
        except Exception:
            return []


def save_subjects(subjects: List[Dict[str, Any]], filepath: Optional[str] = None) -> None:
    """Saves subjects list to CSV file atomically."""
    with _STORAGE_LOCK:
        target = filepath or SUBJECTS_FILE
        _ensure_parent_dir(target)
        df = pd.DataFrame(subjects)
        for col in SUBJECT_COLUMNS:
            if col not in df.columns:
                df[col] = ""
        df = df[SUBJECT_COLUMNS]
        temp_file = _temp_path_for(target)
        try:
            df.to_csv(temp_file, index=False, encoding="utf-8")
            os.replace(temp_file, target)
        except Exception:
            _cleanup_temp(temp_file)
            raise


def generate_subject_id(existing_subjects: List[Dict[str, Any]]) -> str:
    """Generates unique subject ID like SUB-101."""
    existing_ids = {s.get("subject_id") for s in existing_subjects if s.get("subject_id")}
    num = 101
    while f"SUB-{num}" in existing_ids:
        num += 1
    return f"SUB-{num}"


def add_subject(
    name: str,
    description: str = "",
    color: str = "#2563EB",
    icon: str = "📚",
    filepath: Optional[str] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Adds a new subject if name is not duplicate (case-insensitive)."""
    with _STORAGE_LOCK:
        sub_path = filepath or SUBJECTS_FILE
        name_clean = name.strip()
        if not name_clean:
            return False, "Subject name cannot be empty.", None

        subjects = load_subjects(filepath=sub_path)
        for s in subjects:
            if s.get("name", "").strip().lower() == name_clean.lower():
                return False, f"Subject '{name_clean}' already exists.", None

        sub_id = generate_subject_id(subjects)
        new_sub = {
            "subject_id": sub_id,
            "name": name_clean,
            "description": description.strip(),
            "color": color,
            "icon": icon,
            "created_at": datetime.now().isoformat()
        }
        subjects.append(new_sub)
        save_subjects(subjects, filepath=sub_path)
        return True, f"Subject '{name_clean}' added successfully.", new_sub


def update_subject(
    subject_id: str,
    name: str,
    description: str = "",
    color: str = "#2563EB",
    icon: str = "📚",
    filepath: Optional[str] = None,
    tasks_filepath: Optional[str] = None
) -> Tuple[bool, str]:
    """Updates an existing subject and cascades name change to existing tasks."""
    with _STORAGE_LOCK:
        sub_path = filepath or SUBJECTS_FILE
        t_path = tasks_filepath or TASKS_FILE
        name_clean = name.strip()
        if not name_clean:
            return False, "Subject name cannot be empty."

        subjects = load_subjects(filepath=sub_path)
        found = False
        for s in subjects:
            if s.get("subject_id") == subject_id:
                found = True
                s["name"] = name_clean
                s["description"] = description.strip()
                s["color"] = color
                s["icon"] = icon
                break
            elif s.get("name", "").strip().lower() == name_clean.lower():
                return False, f"Another subject with name '{name_clean}' already exists."

        if not found:
            return False, f"Subject with ID '{subject_id}' not found."

        save_subjects(subjects, filepath=sub_path)

        # Cascade subject name update to tasks
        tasks = load_tasks(filepath=t_path)
        changed = False
        for t in tasks:
            if t.get("subject_id") == subject_id:
                t["subject_name"] = name_clean
                changed = True
        if changed:
            save_tasks(tasks, filepath=t_path)

        return True, f"Subject '{name_clean}' updated successfully."


def delete_subject(
    subject_id: str,
    force: bool = False,
    filepath: Optional[str] = None,
    tasks_filepath: Optional[str] = None
) -> Tuple[bool, str]:
    """Deletes subject if no tasks exist, or if force=True."""
    with _STORAGE_LOCK:
        sub_path = filepath or SUBJECTS_FILE
        t_path = tasks_filepath or TASKS_FILE
        tasks = load_tasks(filepath=t_path)
        associated_tasks = [t for t in tasks if t.get("subject_id") == subject_id]

        if associated_tasks and not force:
            return (
                False,
                f"Cannot delete subject: {len(associated_tasks)} associated task(s) exist. Confirm deletion with force=True."
            )

        subjects = load_subjects(filepath=sub_path)
        filtered_subs = [s for s in subjects if s.get("subject_id") != subject_id]
        if len(filtered_subs) == len(subjects):
            return False, f"Subject ID '{subject_id}' not found."

        save_subjects(filtered_subs, filepath=sub_path)

        if associated_tasks and force:
            remaining_tasks = [t for t in tasks if t.get("subject_id") != subject_id]
            save_tasks(remaining_tasks, filepath=t_path)

        return True, "Subject deleted successfully."


# ==============================================================================
# TASKS
# ==============================================================================

def load_tasks(filepath: Optional[str] = None, reference_date: Optional[date] = None) -> List[Dict[str, Any]]:
    """Loads tasks from CSV and updates live priority scores."""
    with _STORAGE_LOCK:
        target = filepath or TASKS_FILE
        if not os.path.exists(target):
            save_tasks([], filepath=target)
            return []

        try:
            df = pd.read_csv(target, dtype=str, encoding="utf-8").fillna("")
            for col in TASK_COLUMNS:
                if col not in df.columns:
                    df[col] = ""

            records = df.to_dict(orient="records")
            # Ensure correct datatypes and update dynamic scores
            for r in records:
                r["personal_priority"] = int(float(r["personal_priority"])) if r.get("personal_priority") else 3
                r["difficulty"] = int(float(r["difficulty"])) if r.get("difficulty") else 3
                r["preparation_level"] = float(r["preparation_level"]) if r.get("preparation_level") != "" else 50.0
                r["estimated_hours"] = float(r["estimated_hours"]) if r.get("estimated_hours") != "" else 2.0
                r["remaining_hours"] = float(r["remaining_hours"]) if r.get("remaining_hours") != "" else r["estimated_hours"]
                r["status"] = str(r.get("status", "pending")).strip().lower()
                r["source"] = str(r.get("source", "") or "").strip().lower() or "manual"
                r["external_id"] = str(r.get("external_id", "") or "").strip()
                r["external_url"] = str(r.get("external_url", "") or "").strip()

                # Recalculate priority scores dynamically based on current reference date
                scores = calculate_task_priority(
                    deadline=r.get("deadline"),
                    difficulty=r["difficulty"],
                    preparation_level=r["preparation_level"],
                    student_priority=r["personal_priority"],
                    reference_date=reference_date,
                    is_completed=(r["status"] == "completed")
                )
                r["urgency_score"] = scores["urgency_score"]
                r["preparation_gap"] = scores["preparation_gap"]
                r["priority_score"] = scores["priority_score"]

            return records
        except Exception:
            return []


def save_tasks(tasks: List[Dict[str, Any]], filepath: Optional[str] = None) -> None:
    """Saves tasks to CSV file atomically."""
    with _STORAGE_LOCK:
        target = filepath or TASKS_FILE
        _ensure_parent_dir(target)
        df = pd.DataFrame(tasks)
        for col in TASK_COLUMNS:
            if col not in df.columns:
                df[col] = ""
        df = df[TASK_COLUMNS]
        temp_file = _temp_path_for(target)
        try:
            df.to_csv(temp_file, index=False, encoding="utf-8")
            os.replace(temp_file, target)
        except Exception:
            _cleanup_temp(temp_file)
            raise


def generate_task_id(existing_tasks: List[Dict[str, Any]]) -> str:
    """Generates unique task ID like TSK-1001."""
    existing_ids = {t.get("task_id") for t in existing_tasks if t.get("task_id")}
    num = 1001
    while f"TSK-{num}" in existing_ids:
        num += 1
    return f"TSK-{num}"


def add_task(
    subject_id: str,
    subject_name: str,
    title: str,
    task_type: str,
    deadline: str,
    personal_priority: int,
    difficulty: int,
    preparation_level: float,
    estimated_hours: float,
    description: str = "",
    remaining_hours: Optional[float] = None,
    filepath: Optional[str] = None,
    reference_date: Optional[date] = None,
    source: str = "manual",
    external_id: str = "",
    external_url: str = ""
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Validates and creates a new task."""
    with _STORAGE_LOCK:
        t_path = filepath or TASKS_FILE
        title_clean = title.strip()
        if not title_clean:
            return False, "Task title cannot be empty.", None

        if estimated_hours <= 0:
            return False, "Estimated hours must be greater than 0.", None

        rem_hours = estimated_hours if remaining_hours is None else float(remaining_hours)
        if rem_hours < 0:
            return False, "Remaining hours cannot be negative.", None

        tasks = load_tasks(filepath=t_path, reference_date=reference_date)
        task_id = generate_task_id(tasks)

        scores = calculate_task_priority(
            deadline=deadline,
            difficulty=difficulty,
            preparation_level=preparation_level,
            student_priority=personal_priority,
            reference_date=reference_date,
            is_completed=False
        )

        source_clean = str(source or "").strip().lower() or "manual"
        ext_id_clean = str(external_id or "").strip()
        ext_url_clean = str(external_url or "").strip()

        new_task = {
            "task_id": task_id,
            "subject_id": subject_id,
            "subject_name": subject_name,
            "title": title_clean,
            "task_type": task_type,
            "description": description.strip(),
            "deadline": str(deadline),
            "personal_priority": int(personal_priority),
            "difficulty": int(difficulty),
            "preparation_level": float(preparation_level),
            "estimated_hours": float(estimated_hours),
            "remaining_hours": float(rem_hours),
            "status": "pending",
            "created_at": datetime.now().isoformat(),
            "completed_at": "",
            "urgency_score": scores["urgency_score"],
            "preparation_gap": scores["preparation_gap"],
            "priority_score": scores["priority_score"],
            "source": source_clean,
            "external_id": ext_id_clean,
            "external_url": ext_url_clean
        }

        tasks.append(new_task)
        save_tasks(tasks, filepath=t_path)
        return True, f"Task '{title_clean}' created successfully.", new_task


def complete_task(
    task_id: str,
    filepath: Optional[str] = None,
    reference_date: Optional[date] = None
) -> Tuple[bool, str]:
    """Marks task as completed by unique ID.

    Records completion timestamp, sets status='completed', removes remaining workload,
    recalculates priority and urgency score, and persists immediately.
    """
    with _STORAGE_LOCK:
        t_path = filepath or TASKS_FILE
        tasks = load_tasks(filepath=t_path, reference_date=reference_date)
        found = False
        task_title = ""
        for t in tasks:
            if t.get("task_id") == task_id:
                found = True
                task_title = t.get("title", "")
                t["status"] = "completed"
                t["completed_at"] = datetime.now().isoformat()
                t["remaining_hours"] = 0.0
                scores = calculate_task_priority(
                    deadline=t.get("deadline"),
                    difficulty=t.get("difficulty", 3),
                    preparation_level=t.get("preparation_level", 50),
                    student_priority=t.get("personal_priority", 3),
                    reference_date=reference_date,
                    is_completed=True
                )
                t["urgency_score"] = scores["urgency_score"]
                t["preparation_gap"] = scores["preparation_gap"]
                t["priority_score"] = scores["priority_score"]
                break

        if not found:
            return False, f"Task ID '{task_id}' not found."

        save_tasks(tasks, filepath=t_path)
        return True, f"Completed: '{task_title}'"


def reopen_task(
    task_id: str,
    filepath: Optional[str] = None,
    reference_date: Optional[date] = None
) -> Tuple[bool, str]:
    """Reopens a completed task, setting status='pending', restoring remaining hours if zero,
    clearing completed_at timestamp, and recalculating priority score.
    """
    with _STORAGE_LOCK:
        t_path = filepath or TASKS_FILE
        tasks = load_tasks(filepath=t_path, reference_date=reference_date)
        found = False
        task_title = ""
        for t in tasks:
            if t.get("task_id") == task_id:
                found = True
                task_title = t.get("title", "")
                t["status"] = "pending"
                t["completed_at"] = ""
                if float(t.get("remaining_hours", 0.0)) <= 0:
                    t["remaining_hours"] = float(t.get("estimated_hours", 2.0))
                scores = calculate_task_priority(
                    deadline=t.get("deadline"),
                    difficulty=t.get("difficulty", 3),
                    preparation_level=t.get("preparation_level", 50),
                    student_priority=t.get("personal_priority", 3),
                    reference_date=reference_date,
                    is_completed=False
                )
                t["urgency_score"] = scores["urgency_score"]
                t["preparation_gap"] = scores["preparation_gap"]
                t["priority_score"] = scores["priority_score"]
                break

        if not found:
            return False, f"Task ID '{task_id}' not found."

        save_tasks(tasks, filepath=t_path)
        return True, f"Reopened: '{task_title}'"


def delete_task(task_id: str, filepath: Optional[str] = None) -> Tuple[bool, str]:
    """Permanently deletes a task by unique ID."""
    with _STORAGE_LOCK:
        t_path = filepath or TASKS_FILE
        tasks = load_tasks(filepath=t_path)
        new_tasks = [t for t in tasks if t.get("task_id") != task_id]
        if len(new_tasks) == len(tasks):
            return False, f"Task ID '{task_id}' not found."
        save_tasks(new_tasks, filepath=t_path)
        return True, "Task deleted successfully."


def update_task(
    task_id: str,
    subject_id: str,
    subject_name: str,
    title: str,
    task_type: str,
    deadline: str,
    personal_priority: int,
    difficulty: int,
    preparation_level: float,
    estimated_hours: float,
    description: str = "",
    remaining_hours: Optional[float] = None,
    status: Optional[str] = None,
    filepath: Optional[str] = None,
    reference_date: Optional[date] = None,
    source: Optional[str] = None,
    external_id: Optional[str] = None,
    external_url: Optional[str] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Updates an existing task and recalculates live priority scores."""
    with _STORAGE_LOCK:
        t_path = filepath or TASKS_FILE
        title_clean = title.strip()
        if not title_clean:
            return False, "Task title cannot be empty.", None

        if estimated_hours <= 0:
            return False, "Estimated hours must be greater than 0.", None

        tasks = load_tasks(filepath=t_path, reference_date=reference_date)
        target = None
        for t in tasks:
            if t.get("task_id") == task_id:
                target = t
                break

        if target is None:
            return False, f"Task ID '{task_id}' not found.", None

        rem_hours = float(target.get("remaining_hours", estimated_hours)) if remaining_hours is None else float(remaining_hours)
        if rem_hours < 0:
            rem_hours = 0.0

        task_status = target.get("status", "pending") if status is None else str(status).strip().lower()

        scores = calculate_task_priority(
            deadline=deadline,
            difficulty=int(difficulty),
            preparation_level=float(preparation_level),
            student_priority=int(personal_priority),
            reference_date=reference_date,
            is_completed=(task_status == "completed")
        )

        target["subject_id"] = subject_id
        target["subject_name"] = subject_name
        target["title"] = title_clean
        target["task_type"] = task_type
        target["description"] = description.strip()
        target["deadline"] = str(deadline)
        target["personal_priority"] = int(personal_priority)
        target["difficulty"] = int(difficulty)
        target["preparation_level"] = float(preparation_level)
        target["estimated_hours"] = float(estimated_hours)
        target["remaining_hours"] = rem_hours
        target["status"] = task_status
        target["urgency_score"] = scores["urgency_score"]
        target["preparation_gap"] = scores["preparation_gap"]
        target["priority_score"] = scores["priority_score"]

        if source is not None:
            target["source"] = str(source).strip().lower() or "manual"
        else:
            target["source"] = str(target.get("source", "manual") or "").strip().lower() or "manual"

        if external_id is not None:
            target["external_id"] = str(external_id).strip()
        else:
            target["external_id"] = str(target.get("external_id", "") or "").strip()

        if external_url is not None:
            target["external_url"] = str(external_url).strip()
        else:
            target["external_url"] = str(target.get("external_url", "") or "").strip()

        save_tasks(tasks, filepath=t_path)
        return True, f"Task '{title_clean}' updated successfully.", target


def recalculate_all_priorities(
    filepath: Optional[str] = None,
    reference_date: Optional[date] = None
) -> List[Dict[str, Any]]:
    """Loads all tasks, recalculates priority scores for reference_date, and persists if non-empty."""
    with _STORAGE_LOCK:
        target = filepath or TASKS_FILE
        tasks = load_tasks(filepath=target, reference_date=reference_date)
        if tasks:
            save_tasks(tasks, filepath=target)
        return tasks


# ==============================================================================
# CLASSROOM UPSERT ENGINE & FOCUS SESSION LOGGING
# ==============================================================================

def compute_assignment_external_id(
    course_name: str,
    title: str,
    deadline: str,
    external_id: str = ""
) -> str:
    """Returns trimmed external_id if present, else deterministic SHA-256 hex digest of 'course_name|title|deadline'."""
    ext_clean = str(external_id or "").strip()
    if ext_clean:
        return ext_clean
    raw_key = f"{str(course_name or '').strip()}|{str(title or '').strip()}|{str(deadline or '').strip()}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def upsert_classroom_assignments(
    assignments: List[Dict[str, Any]],
    auto_complete_missing: bool = True,
    reference_date: Optional[date] = None,
    verified_scrape: bool = True,
    tasks_filepath: Optional[str] = None,
    subjects_filepath: Optional[str] = None,
    settings_filepath: Optional[str] = None
) -> Dict[str, Any]:
    """Idempotently upserts scraped Google Classroom assignments into subjects & tasks."""
    with _STORAGE_LOCK:
        t_path = tasks_filepath or TASKS_FILE
        sub_path = subjects_filepath or SUBJECTS_FILE
        set_path = settings_filepath or SETTINGS_FILE

        if reference_date is None:
            reference_date = date.today()

        settings = load_settings(filepath=set_path)
        subjects = load_subjects(filepath=sub_path)
        tasks = load_tasks(filepath=t_path, reference_date=reference_date)

        subject_map = settings.get("classroom_subject_map") or {}
        if not isinstance(subject_map, dict):
            subject_map = {}
        subject_map_lower = {
            str(k).strip().lower(): str(v).strip()
            for k, v in subject_map.items()
            if str(k).strip() and str(v).strip()
        }

        subjects_by_id: Dict[str, Dict[str, Any]] = {
            s["subject_id"]: s for s in subjects if s.get("subject_id")
        }
        subjects_by_name_lower: Dict[str, Dict[str, Any]] = {
            s["name"].strip().lower(): s for s in subjects if s.get("name")
        }
        tasks_by_ext_id: Dict[str, Dict[str, Any]] = {
            t["external_id"]: t for t in tasks if t.get("external_id")
        }

        added = 0
        updated = 0
        completed = 0
        skipped = 0
        subjects_created = 0
        seen_ext_ids = set()

        for item in assignments:
            if not isinstance(item, dict):
                continue

            title = str(item.get("title", "") or "").strip()
            if not title:
                continue

            course_name = str(item.get("course_name", "") or "").strip() or "Google Classroom"
            deadline = str(item.get("deadline", "") or "").strip() or (reference_date + timedelta(days=7)).isoformat()
            ext_url = str(item.get("external_url", "") or "").strip()
            ext_id = compute_assignment_external_id(
                course_name, title, deadline, str(item.get("external_id", "") or "").strip()
            )
            seen_ext_ids.add(ext_id)

            # 1-3. Subject Resolution
            matched_sub: Optional[Dict[str, Any]] = None
            mapped_val = subject_map_lower.get(course_name.lower())
            if mapped_val:
                matched_sub = subjects_by_id.get(mapped_val) or subjects_by_name_lower.get(mapped_val.lower())

            if matched_sub is None:
                matched_sub = subjects_by_name_lower.get(course_name.lower())

            if matched_sub is None:
                used_colors = {str(s.get("color", "")).strip().upper() for s in subjects}
                color = next(
                    (c for c in CLASSROOM_SUBJECT_COLORS if c.upper() not in used_colors),
                    CLASSROOM_SUBJECT_COLORS[len(subjects) % len(CLASSROOM_SUBJECT_COLORS)]
                )
                icon = CLASSROOM_SUBJECT_ICONS[len(subjects) % len(CLASSROOM_SUBJECT_ICONS)]
                ok_sub, _sub_msg, created_sub = add_subject(
                    name=course_name,
                    description="Synced automatically from Google Classroom.",
                    color=color,
                    icon=icon,
                    filepath=sub_path
                )
                if ok_sub and created_sub is not None:
                    subjects.append(created_sub)
                    subjects_by_id[created_sub["subject_id"]] = created_sub
                    subjects_by_name_lower[created_sub["name"].strip().lower()] = created_sub
                    matched_sub = created_sub
                    subjects_created += 1
                else:
                    # Fallback reload in case of race or normalization collision
                    subjects = load_subjects(filepath=sub_path)
                    subjects_by_id = {s["subject_id"]: s for s in subjects if s.get("subject_id")}
                    subjects_by_name_lower = {s["name"].strip().lower(): s for s in subjects if s.get("name")}
                    matched_sub = subjects_by_name_lower.get(course_name.lower())

            sub_id = matched_sub["subject_id"] if matched_sub else ""
            sub_name = matched_sub["name"] if matched_sub else course_name

            # Deduplication & Upsert
            if ext_id in tasks_by_ext_id:
                existing = tasks_by_ext_id[ext_id]
                if existing.get("status") != "pending":
                    skipped += 1
                else:
                    incoming_desc = str(item.get("description", "") or "").strip()
                    changed = False

                    if deadline != existing.get("deadline", ""):
                        existing["deadline"] = deadline
                        changed = True
                    if title != existing.get("title", ""):
                        existing["title"] = title
                        changed = True
                    if incoming_desc and incoming_desc != existing.get("description", ""):
                        existing["description"] = incoming_desc
                        changed = True
                    if ext_url and ext_url != existing.get("external_url", ""):
                        existing["external_url"] = ext_url
                        changed = True
                    if sub_id != existing.get("subject_id", "") or sub_name != existing.get("subject_name", ""):
                        existing["subject_id"] = sub_id
                        existing["subject_name"] = sub_name
                        changed = True

                    if changed:
                        scores = calculate_task_priority(
                            deadline=existing.get("deadline"),
                            difficulty=int(existing.get("difficulty", 3)),
                            preparation_level=float(existing.get("preparation_level", 0.0)),
                            student_priority=int(existing.get("personal_priority", 3)),
                            reference_date=reference_date,
                            is_completed=False
                        )
                        existing["urgency_score"] = scores["urgency_score"]
                        existing["preparation_gap"] = scores["preparation_gap"]
                        existing["priority_score"] = scores["priority_score"]
                        updated += 1
                    else:
                        skipped += 1
            else:
                difficulty = _coerce_bounded_int(item.get("difficulty"), 3, 1, 5)
                estimated_hours = _coerce_bounded_float(item.get("estimated_hours"), 2.0, 0.5)
                remaining_hours = _coerce_bounded_float(item.get("remaining_hours"), estimated_hours, 0.0)
                default_pp = 4 if item.get("is_missing") else 3
                personal_priority = _coerce_bounded_int(item.get("personal_priority"), default_pp, 1, 5)
                preparation_level = 0.0
                task_type = str(item.get("task_type", "Assignment") or "Assignment").strip()
                description = str(item.get("description", "") or "").strip()

                scores = calculate_task_priority(
                    deadline=deadline,
                    difficulty=difficulty,
                    preparation_level=preparation_level,
                    student_priority=personal_priority,
                    reference_date=reference_date,
                    is_completed=False
                )

                new_task = {
                    "task_id": generate_task_id(tasks),
                    "subject_id": sub_id,
                    "subject_name": sub_name,
                    "title": title,
                    "task_type": task_type,
                    "description": description,
                    "deadline": deadline,
                    "personal_priority": personal_priority,
                    "difficulty": difficulty,
                    "preparation_level": preparation_level,
                    "estimated_hours": estimated_hours,
                    "remaining_hours": remaining_hours,
                    "status": "pending",
                    "created_at": datetime.now().isoformat(),
                    "completed_at": "",
                    "urgency_score": scores["urgency_score"],
                    "preparation_gap": scores["preparation_gap"],
                    "priority_score": scores["priority_score"],
                    "source": "classroom",
                    "external_id": ext_id,
                    "external_url": ext_url
                }
                tasks.append(new_task)
                tasks_by_ext_id[ext_id] = new_task
                added += 1

        # Auto-Complete Missing (ONLY when auto_complete_missing is True and verified_scrape is True)
        if auto_complete_missing is True and verified_scrape is True:
            for t in tasks:
                if (
                    t.get("source") == "classroom"
                    and t.get("status") == "pending"
                    and t.get("external_id") not in seen_ext_ids
                ):
                    t["status"] = "completed"
                    t["completed_at"] = datetime.now().isoformat()
                    t["remaining_hours"] = 0.0
                    scores = calculate_task_priority(
                        deadline=t.get("deadline"),
                        difficulty=int(t.get("difficulty", 3)),
                        preparation_level=float(t.get("preparation_level", 0.0)),
                        student_priority=int(t.get("personal_priority", 3)),
                        reference_date=reference_date,
                        is_completed=True
                    )
                    t["urgency_score"] = scores["urgency_score"]
                    t["preparation_gap"] = scores["preparation_gap"]
                    t["priority_score"] = scores["priority_score"]
                    completed += 1

        if added > 0 or updated > 0 or completed > 0:
            save_tasks(tasks, filepath=t_path)

        synced_at = datetime.now().isoformat()
        return {
            "added": added,
            "updated": updated,
            "completed": completed,
            "skipped": skipped,
            "subjects_created": subjects_created,
            "synced_at": synced_at
        }


def log_study_session(
    task_id: str,
    minutes: float,
    filepath: Optional[str] = None,
    reference_date: Optional[date] = None
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Logs a completed focus session against a task, deducting remaining hours and boosting prep level."""
    with _STORAGE_LOCK:
        t_path = filepath or TASKS_FILE

        if isinstance(minutes, bool):
            return False, "Focus session duration must be between 1 and 720 minutes.", None
        try:
            mins = float(minutes)
        except (TypeError, ValueError):
            return False, "Focus session duration must be between 1 and 720 minutes.", None

        if not math.isfinite(mins) or mins < 1.0 or mins > 720.0:
            return False, "Focus session duration must be between 1 and 720 minutes.", None

        tasks = load_tasks(filepath=t_path, reference_date=reference_date)
        target = None
        for t in tasks:
            if t.get("task_id") == task_id:
                target = t
                break

        if target is None:
            return False, f"Task ID '{task_id}' not found.", None

        hours_logged = round(mins / 60.0, 2)
        old_rem = float(target.get("remaining_hours", target.get("estimated_hours", 0.0)))
        new_rem = round(max(0.0, old_rem - hours_logged), 2)

        est = max(0.5, float(target.get("estimated_hours", 2.0)))
        old_prep = float(target.get("preparation_level", 0.0))
        prep_gain = max(5.0, (hours_logged / est) * 50.0)
        new_prep = round(min(100.0, old_prep + prep_gain), 1)

        target["remaining_hours"] = new_rem
        target["preparation_level"] = new_prep

        scores = calculate_task_priority(
            deadline=target.get("deadline"),
            difficulty=int(target.get("difficulty", 3)),
            preparation_level=new_prep,
            student_priority=int(target.get("personal_priority", 3)),
            reference_date=reference_date,
            is_completed=(target.get("status") == "completed")
        )
        target["urgency_score"] = scores["urgency_score"]
        target["preparation_gap"] = scores["preparation_gap"]
        target["priority_score"] = scores["priority_score"]

        save_tasks(tasks, filepath=t_path)
        return True, f"Logged {int(round(mins))}m focus session on '{target.get('title', '')}'.", target


# ==============================================================================
# SAMPLE DATA SEEDING
# ==============================================================================

SAMPLE_SUBJECTS = [
    {
        "subject_id": "SUB-101",
        "name": "Data Analytics & Visualization",
        "description": "Exploratory data analysis, statistical modeling, and visual insights.",
        "color": "#2563EB",
        "icon": "📊",
        "created_at": "2026-10-01T09:00:00"
    },
    {
        "subject_id": "SUB-102",
        "name": "Machine Learning",
        "description": "Supervised & unsupervised learning, classification, evaluation metrics.",
        "color": "#7C3AED",
        "icon": "🤖",
        "created_at": "2026-10-01T09:05:00"
    },
    {
        "subject_id": "SUB-103",
        "name": "Data Structures & Algorithms",
        "description": "Trees, graphs, dynamic programming, algorithmic complexity.",
        "color": "#059669",
        "icon": "⚡",
        "created_at": "2026-10-01T09:10:00"
    },
    {
        "subject_id": "SUB-104",
        "name": "Cloud Computing",
        "description": "Virtualization, distributed systems, microservices, AWS/Azure.",
        "color": "#0284C7",
        "icon": "☁️",
        "created_at": "2026-10-01T09:15:00"
    },
    {
        "subject_id": "SUB-105",
        "name": "Software Engineering",
        "description": "Agile methodologies, system architecture, testing and CI/CD.",
        "color": "#D97706",
        "icon": "🛠️",
        "created_at": "2026-10-01T09:20:00"
    },
    {
        "subject_id": "SUB-106",
        "name": "Applied Mathematics",
        "description": "Linear algebra, probability theory, multivariate calculus.",
        "color": "#DC2626",
        "icon": "📐",
        "created_at": "2026-10-01T09:25:00"
    }
]


def generate_sample_tasks(reference_date: Optional[date] = None) -> List[Dict[str, Any]]:
    """Generates 22 realistic fictional tasks with varied deadlines and attributes."""
    if reference_date is None:
        reference_date = date.today()

    def d_offset(days: int) -> str:
        return (reference_date + timedelta(days=days)).isoformat()

    raw_tasks = [
        # Overdue tasks
        {
            "task_id": "TSK-1001",
            "subject_id": "SUB-101",
            "subject_name": "Data Analytics & Visualization",
            "title": "Submit EDA Assignment on Housing Dataset",
            "task_type": "Assignment",
            "description": "Complete Pandas data cleaning and Seaborn pairplot analysis.",
            "deadline": d_offset(-2),
            "personal_priority": 4,
            "difficulty": 3,
            "preparation_level": 75.0,
            "estimated_hours": 3.0,
            "remaining_hours": 1.5,
            "status": "pending",
            "created_at": d_offset(-10) + "T10:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1002",
            "subject_id": "SUB-103",
            "subject_name": "Data Structures & Algorithms",
            "title": "Implement Dijkstra's Algorithm Lab Practical",
            "task_type": "Lab Practical",
            "description": "Code shortest path algorithm using priority queues in C++.",
            "deadline": d_offset(-1),
            "personal_priority": 5,
            "difficulty": 4,
            "preparation_level": 50.0,
            "estimated_hours": 3.5,
            "remaining_hours": 2.0,
            "status": "pending",
            "created_at": d_offset(-8) + "T14:30:00",
            "completed_at": ""
        },
        # Due today
        {
            "task_id": "TSK-1003",
            "subject_id": "SUB-102",
            "subject_name": "Machine Learning",
            "title": "Prepare Gradient Descent Mini-Quiz",
            "task_type": "Exam",
            "description": "Review cost functions, learning rate schedules, and backpropagation.",
            "deadline": d_offset(0),
            "personal_priority": 5,
            "difficulty": 4,
            "preparation_level": 40.0,
            "estimated_hours": 2.5,
            "remaining_hours": 2.5,
            "status": "pending",
            "created_at": d_offset(-5) + "T11:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1004",
            "subject_id": "SUB-105",
            "subject_name": "Software Engineering",
            "title": "Submit Sprint 2 User Story Backlog",
            "task_type": "Project",
            "description": "Format acceptance criteria and Jira board exports for team submission.",
            "deadline": d_offset(0),
            "personal_priority": 3,
            "difficulty": 2,
            "preparation_level": 80.0,
            "estimated_hours": 1.5,
            "remaining_hours": 1.5,
            "status": "pending",
            "created_at": d_offset(-4) + "T16:00:00",
            "completed_at": ""
        },
        # Due tomorrow (1 day)
        {
            "task_id": "TSK-1005",
            "subject_id": "SUB-103",
            "subject_name": "Data Structures & Algorithms",
            "title": "Binary Search Tree Balancing Assignment",
            "task_type": "Assignment",
            "description": "Implement AVL tree rotations and benchmark traversal efficiency.",
            "deadline": d_offset(1),
            "personal_priority": 4,
            "difficulty": 5,
            "preparation_level": 30.0,
            "estimated_hours": 4.0,
            "remaining_hours": 4.0,
            "status": "pending",
            "created_at": d_offset(-6) + "T09:15:00",
            "completed_at": ""
        },
        # Due in 2-3 days
        {
            "task_id": "TSK-1006",
            "subject_id": "SUB-104",
            "subject_name": "Cloud Computing",
            "title": "Dockerize Microservices Architecture",
            "task_type": "Project",
            "description": "Write multi-stage Dockerfiles and docker-compose orchestration.",
            "deadline": d_offset(2),
            "personal_priority": 4,
            "difficulty": 4,
            "preparation_level": 45.0,
            "estimated_hours": 3.0,
            "remaining_hours": 3.0,
            "status": "pending",
            "created_at": d_offset(-3) + "T12:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1007",
            "subject_id": "SUB-106",
            "subject_name": "Applied Mathematics",
            "title": "Eigenvalues & SVD Problem Set 4",
            "task_type": "Assignment",
            "description": "Solve spectral decomposition problems and verify in NumPy.",
            "deadline": d_offset(3),
            "personal_priority": 3,
            "difficulty": 4,
            "preparation_level": 60.0,
            "estimated_hours": 2.5,
            "remaining_hours": 2.5,
            "status": "pending",
            "created_at": d_offset(-2) + "T15:00:00",
            "completed_at": ""
        },
        # Due in 4-6 days
        {
            "task_id": "TSK-1008",
            "subject_id": "SUB-101",
            "subject_name": "Data Analytics & Visualization",
            "title": "Interactive Dashboard Wireframe Review",
            "task_type": "Project",
            "description": "Finalize layout cards, color palette, and metric card KPI structure.",
            "deadline": d_offset(4),
            "personal_priority": 5,
            "difficulty": 3,
            "preparation_level": 70.0,
            "estimated_hours": 2.0,
            "remaining_hours": 2.0,
            "status": "pending",
            "created_at": d_offset(-3) + "T08:30:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1009",
            "subject_id": "SUB-102",
            "subject_name": "Machine Learning",
            "title": "Logistic Regression vs SVM Performance Report",
            "task_type": "Assignment",
            "description": "Generate ROC curves, confusion matrices, and F1-scores.",
            "deadline": d_offset(5),
            "personal_priority": 4,
            "difficulty": 4,
            "preparation_level": 55.0,
            "estimated_hours": 3.5,
            "remaining_hours": 3.5,
            "status": "pending",
            "created_at": d_offset(-4) + "T10:45:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1010",
            "subject_id": "SUB-104",
            "subject_name": "Cloud Computing",
            "title": "Kubernetes Pod Deployment Lab Exam",
            "task_type": "Lab Practical",
            "description": "Configure ingress controllers, replica sets, and persistent volumes.",
            "deadline": d_offset(6),
            "personal_priority": 3,
            "difficulty": 4,
            "preparation_level": 35.0,
            "estimated_hours": 3.0,
            "remaining_hours": 3.0,
            "status": "pending",
            "created_at": d_offset(-5) + "T13:20:00",
            "completed_at": ""
        },
        # Due in 7-14 days
        {
            "task_id": "TSK-1011",
            "subject_id": "SUB-105",
            "subject_name": "Software Engineering",
            "title": "Design Patterns Case Study Revision",
            "task_type": "Revision",
            "description": "Revise Factory, Observer, and Singleton patterns with UML diagrams.",
            "deadline": d_offset(7),
            "personal_priority": 2,
            "difficulty": 3,
            "preparation_level": 65.0,
            "estimated_hours": 2.0,
            "remaining_hours": 2.0,
            "status": "pending",
            "created_at": d_offset(-1) + "T11:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1012",
            "subject_id": "SUB-106",
            "subject_name": "Applied Mathematics",
            "title": "Markov Chains and Transition Matrices Reading",
            "task_type": "Reading",
            "description": "Read Chapter 7 on stationary probability distributions.",
            "deadline": d_offset(9),
            "personal_priority": 2,
            "difficulty": 3,
            "preparation_level": 50.0,
            "estimated_hours": 1.5,
            "remaining_hours": 1.5,
            "status": "pending",
            "created_at": d_offset(-1) + "T17:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1013",
            "subject_id": "SUB-103",
            "subject_name": "Data Structures & Algorithms",
            "title": "Dynamic Programming LeetCode Practice Set",
            "task_type": "Revision",
            "description": "Solve 0/1 Knapsack, Coin Change, and Longest Common Subsequence.",
            "deadline": d_offset(11),
            "personal_priority": 4,
            "difficulty": 5,
            "preparation_level": 20.0,
            "estimated_hours": 5.0,
            "remaining_hours": 5.0,
            "status": "pending",
            "created_at": d_offset(-2) + "T18:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1014",
            "subject_id": "SUB-101",
            "subject_name": "Data Analytics & Visualization",
            "title": "Mid-Semester DAV Comprehensive Examination",
            "task_type": "Exam",
            "description": "Written theory and analytical coding paper on statistical visualization.",
            "deadline": d_offset(14),
            "personal_priority": 5,
            "difficulty": 5,
            "preparation_level": 30.0,
            "estimated_hours": 6.0,
            "remaining_hours": 6.0,
            "status": "pending",
            "created_at": d_offset(-7) + "T09:00:00",
            "completed_at": ""
        },
        # Due in > 14 days
        {
            "task_id": "TSK-1015",
            "subject_id": "SUB-102",
            "subject_name": "Machine Learning",
            "title": "Deep Neural Networks Transfer Learning Term Project",
            "task_type": "Project",
            "description": "Fine-tune ResNet on custom biomedical image classification dataset.",
            "deadline": d_offset(21),
            "personal_priority": 4,
            "difficulty": 5,
            "preparation_level": 25.0,
            "estimated_hours": 8.0,
            "remaining_hours": 8.0,
            "status": "pending",
            "created_at": d_offset(-3) + "T14:00:00",
            "completed_at": ""
        },
        {
            "task_id": "TSK-1016",
            "subject_id": "SUB-104",
            "subject_name": "Cloud Computing",
            "title": "Serverless AWS Lambda Pipeline Report",
            "task_type": "Assignment",
            "description": "Write report on API Gateway integration and DynamoDB triggers.",
            "deadline": d_offset(25),
            "personal_priority": 2,
            "difficulty": 2,
            "preparation_level": 70.0,
            "estimated_hours": 2.0,
            "remaining_hours": 2.0,
            "status": "pending",
            "created_at": d_offset(-4) + "T11:00:00",
            "completed_at": ""
        },
        # Already completed tasks for realistic history and progress tracking
        {
            "task_id": "TSK-1017",
            "subject_id": "SUB-101",
            "subject_name": "Data Analytics & Visualization",
            "title": "Setup Jupyter Environment and Python Libraries",
            "task_type": "Lab Practical",
            "description": "Configure Anaconda environment with Pandas, NumPy, Matplotlib.",
            "deadline": d_offset(-12),
            "personal_priority": 3,
            "difficulty": 1,
            "preparation_level": 100.0,
            "estimated_hours": 1.5,
            "remaining_hours": 0.0,
            "status": "completed",
            "created_at": d_offset(-15) + "T10:00:00",
            "completed_at": d_offset(-13) + "T16:30:00"
        },
        {
            "task_id": "TSK-1018",
            "subject_id": "SUB-102",
            "subject_name": "Machine Learning",
            "title": "Linear Regression from Scratch in Python",
            "task_type": "Assignment",
            "description": "Implement cost function gradient calculation without Scikit-Learn.",
            "deadline": d_offset(-8),
            "personal_priority": 4,
            "difficulty": 3,
            "preparation_level": 95.0,
            "estimated_hours": 3.0,
            "remaining_hours": 0.0,
            "status": "completed",
            "created_at": d_offset(-14) + "T11:00:00",
            "completed_at": d_offset(-9) + "T18:00:00"
        },
        {
            "task_id": "TSK-1019",
            "subject_id": "SUB-103",
            "subject_name": "Data Structures & Algorithms",
            "title": "Recursion and Backtracking Problem Sheet",
            "task_type": "Assignment",
            "description": "Solve N-Queens, Sudoku Solver, and subset sum recursion trees.",
            "deadline": d_offset(-6),
            "personal_priority": 5,
            "difficulty": 4,
            "preparation_level": 90.0,
            "estimated_hours": 4.0,
            "remaining_hours": 0.0,
            "status": "completed",
            "created_at": d_offset(-12) + "T14:00:00",
            "completed_at": d_offset(-7) + "T19:45:00"
        },
        {
            "task_id": "TSK-1020",
            "subject_id": "SUB-105",
            "subject_name": "Software Engineering",
            "title": "Software Requirements Specification (SRS) Draft",
            "task_type": "Project",
            "description": "Write IEEE 830 standard compliant SRS document for semester project.",
            "deadline": d_offset(-4),
            "personal_priority": 3,
            "difficulty": 2,
            "preparation_level": 90.0,
            "estimated_hours": 2.5,
            "remaining_hours": 0.0,
            "status": "completed",
            "created_at": d_offset(-10) + "T15:30:00",
            "completed_at": d_offset(-5) + "T14:15:00"
        },
        {
            "task_id": "TSK-1021",
            "subject_id": "SUB-106",
            "subject_name": "Applied Mathematics",
            "title": "Matrix Multiplication & Inversion Quiz",
            "task_type": "Exam",
            "description": "Gaussian elimination and LU decomposition rapid quiz.",
            "deadline": d_offset(-3),
            "personal_priority": 4,
            "difficulty": 3,
            "preparation_level": 95.0,
            "estimated_hours": 2.0,
            "remaining_hours": 0.0,
            "status": "completed",
            "created_at": d_offset(-8) + "T09:00:00",
            "completed_at": d_offset(-3) + "T11:30:00"
        },
        {
            "task_id": "TSK-1022",
            "subject_id": "SUB-104",
            "subject_name": "Cloud Computing",
            "title": "Linux Shell Scripting for Cloud Automation",
            "task_type": "Lab Practical",
            "description": "Write bash scripts for automated log rotation and disk monitoring.",
            "deadline": d_offset(-2),
            "personal_priority": 3,
            "difficulty": 2,
            "preparation_level": 100.0,
            "estimated_hours": 2.0,
            "remaining_hours": 0.0,
            "status": "completed",
            "created_at": d_offset(-7) + "T16:00:00",
            "completed_at": d_offset(-2) + "T17:00:00"
        }
    ]

    for t in raw_tasks:
        scores = calculate_task_priority(
            deadline=t["deadline"],
            difficulty=t["difficulty"],
            preparation_level=t["preparation_level"],
            student_priority=t["personal_priority"],
            reference_date=reference_date,
            is_completed=(t["status"] == "completed")
        )
        t["urgency_score"] = scores["urgency_score"]
        t["preparation_gap"] = scores["preparation_gap"]
        t["priority_score"] = scores["priority_score"]
        t["source"] = "manual"
        t["external_id"] = ""
        t["external_url"] = ""

    return raw_tasks


def seed_sample_data(
    force: bool = False,
    subjects_file: Optional[str] = None,
    tasks_file: Optional[str] = None,
    settings_file: Optional[str] = None,
    reference_date: Optional[date] = None
) -> Tuple[bool, str]:
    """Populates workspace with high quality sample data.

    If data already exists, only overwrites if force=True.
    """
    with _STORAGE_LOCK:
        sub_path = subjects_file or SUBJECTS_FILE
        t_path = tasks_file or TASKS_FILE
        set_path = settings_file or SETTINGS_FILE

        if not force:
            existing_tasks = load_tasks(filepath=t_path)
            existing_subs = load_subjects(filepath=sub_path)
            if existing_tasks or existing_subs:
                return False, "Data already exists. Use force=True to reset to sample data."

        save_subjects(SAMPLE_SUBJECTS, filepath=sub_path)
        sample_tasks = generate_sample_tasks(reference_date=reference_date)
        save_tasks(sample_tasks, filepath=t_path)

        settings = load_settings(filepath=set_path)
        settings["onboarding_completed"] = True
        save_settings(settings, filepath=set_path)

        return True, f"Successfully seeded {len(SAMPLE_SUBJECTS)} subjects and {len(sample_tasks)} sample tasks."


def reset_to_empty(
    subjects_file: Optional[str] = None,
    tasks_file: Optional[str] = None,
    settings_file: Optional[str] = None
) -> None:
    """Resets workspace to clean empty state."""
    with _STORAGE_LOCK:
        sub_path = subjects_file or SUBJECTS_FILE
        t_path = tasks_file or TASKS_FILE
        set_path = settings_file or SETTINGS_FILE

        save_subjects([], filepath=sub_path)
        save_tasks([], filepath=t_path)
        settings = copy.deepcopy(DEFAULT_SETTINGS)
        settings["onboarding_completed"] = True
        save_settings(settings, filepath=set_path)


# ==============================================================================
# CHAT MEMORY PERSISTENCE
# ==============================================================================

def load_chat_history(filepath: Optional[str] = None) -> List[Dict[str, Any]]:
    """Loads preserved chat conversation memory from JSON."""
    with _STORAGE_LOCK:
        target = filepath if filepath is not None else CHAT_HISTORY_FILE
        if not os.path.exists(target):
            return []
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []


def save_chat_history(history: List[Dict[str, Any]], filepath: Optional[str] = None) -> None:
    """Atomically saves chat conversation memory to JSON."""
    with _STORAGE_LOCK:
        target = filepath if filepath is not None else CHAT_HISTORY_FILE
        _ensure_parent_dir(target)
        temp_file = _temp_path_for(target)
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(history, f, indent=2, ensure_ascii=False)
                f.flush()
            os.replace(temp_file, target)
        except Exception:
            _cleanup_temp(temp_file)
            raise


def clear_chat_history(filepath: Optional[str] = None) -> None:
    """Resets preserved chat conversation memory."""
    with _STORAGE_LOCK:
        target = filepath if filepath is not None else CHAT_HISTORY_FILE
        save_chat_history([], filepath=target)
