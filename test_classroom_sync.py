"""Comprehensive automated unit and integration tests for Google Classroom Sync,
thread-safe storage, AI estimation, daemon lifecycle, and StudySprint productivity APIs.
"""

import builtins
import hashlib
import importlib.util
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

import classroom_sync
import server
import storage


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    """Creates an isolated workspace in tmp_path and monkeypatches storage globals."""
    workspace = str(tmp_path)
    subjects_file = str(tmp_path / "subjects.csv")
    tasks_file = str(tmp_path / "study_tasks.csv")
    settings_file = str(tmp_path / "settings.json")
    chat_file = str(tmp_path / "chat_history.json")
    profile_dir = str(tmp_path / ".classroom_profile")

    monkeypatch.setattr(storage, "WORKSPACE_DIR", workspace)
    monkeypatch.setattr(storage, "SUBJECTS_FILE", subjects_file)
    monkeypatch.setattr(storage, "TASKS_FILE", tasks_file)
    monkeypatch.setattr(storage, "SETTINGS_FILE", settings_file)
    monkeypatch.setattr(storage, "CHAT_HISTORY_FILE", chat_file)

    return {
        "workspace": workspace,
        "subjects_file": subjects_file,
        "tasks_file": tasks_file,
        "settings_file": settings_file,
        "chat_file": chat_file,
        "profile_dir": profile_dir,
    }


def _http_json(url: str, method: str = "GET", payload=None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, dict(resp.headers), json.loads(raw)


def _http_raw(url: str, method: str = "GET"):
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, dict(resp.headers), raw


# ==============================================================================
# 1. STORAGE CONCURRENCY, DEFAULTS, & BACKWARD COMPATIBILITY
# ==============================================================================


def test_storage_rlock_and_default_settings_non_mutation(isolated_env):
    assert isinstance(storage._STORAGE_LOCK, type(threading.RLock()))

    settings_path = isolated_env["settings_file"]
    s1 = storage.load_settings(filepath=settings_path)

    assert s1["classroom_auto_sync"] is True
    assert s1["classroom_sync_interval_min"] == 15
    assert s1["classroom_auto_complete"] is True
    assert s1["classroom_ai_estimate"] is True
    assert s1["classroom_last_sync"] == ""
    assert s1["classroom_last_error"] == ""
    assert s1["classroom_subject_map"] == {}

    # Mutating returned mutable containers must NOT mutate DEFAULT_SETTINGS
    s1["classroom_subject_map"]["CS101"] = "SUB-101"
    s1["preferred_days"].append("Holiday")
    assert storage.DEFAULT_SETTINGS["classroom_subject_map"] == {}
    assert "Holiday" not in storage.DEFAULT_SETTINGS["preferred_days"]

    # Non-dict classroom_subject_map in JSON resets cleanly to {}
    with open(settings_path, "w", encoding="utf-8") as f:
        json.dump({"classroom_subject_map": ["invalid", "list"]}, f)
    reloaded = storage.load_settings(filepath=settings_path)
    assert reloaded["classroom_subject_map"] == {}


def test_backward_compatible_legacy_csv_load(isolated_env):
    tf = isolated_env["tasks_file"]
    legacy_columns = [
        "task_id", "subject_id", "subject_name", "title", "task_type",
        "description", "deadline", "personal_priority", "difficulty",
        "preparation_level", "estimated_hours", "remaining_hours",
        "status", "created_at", "completed_at", "urgency_score",
        "preparation_gap", "priority_score",
    ]
    ref = date(2026, 12, 12)
    row = {
        "task_id": "TSK-0001",
        "subject_id": "SUB-101",
        "subject_name": "Algorithms",
        "title": "Legacy Manual Task",
        "task_type": "Assignment",
        "description": "From older schema",
        "deadline": "2026-12-15",
        "personal_priority": 4,
        "difficulty": 3,
        "preparation_level": 25.0,
        "estimated_hours": 3.0,
        "remaining_hours": 3.0,
        "status": "pending",
        "created_at": "2026-12-01T10:00:00",
        "completed_at": "",
        "urgency_score": 70.0,
        "preparation_gap": 75.0,
        "priority_score": 72.0,
    }
    pd.DataFrame([row], columns=legacy_columns).to_csv(tf, index=False, encoding="utf-8")

    tasks = storage.load_tasks(filepath=tf, reference_date=ref)
    assert len(tasks) == 1
    t = tasks[0]
    assert t["task_id"] == "TSK-0001"
    assert t["source"] == "manual"
    assert t["external_id"] == ""
    assert t["external_url"] == ""
    assert t["urgency_score"] == 70.0


def test_concurrent_storage_rlock_stress(isolated_env):
    sf = isolated_env["subjects_file"]
    tf = isolated_env["tasks_file"]
    stf = isolated_env["settings_file"]

    ok, _, sub = storage.add_subject("Distributed Systems", filepath=sf)
    assert ok is True

    num_threads = 8
    barrier = threading.Barrier(num_threads)
    errors = []

    def worker(idx: int):
        try:
            barrier.wait(timeout=10)
            for step in range(4):
                storage.add_task(
                    subject_id=sub["subject_id"],
                    subject_name=sub["name"],
                    title=f"Manual Concurrent {idx}-{step}",
                    task_type="Assignment",
                    deadline="2026-12-20",
                    personal_priority=3,
                    difficulty=3,
                    preparation_level=10.0,
                    estimated_hours=2.0,
                    filepath=tf,
                    reference_date=date(2026, 12, 12),
                )
                storage.upsert_classroom_assignments(
                    [
                        {
                            "title": f"Classroom Concurrent {idx}",
                            "course_name": "Distributed Systems",
                            "deadline": "2026-12-21",
                            "external_id": f"gc-concurrent-{idx}",
                            "external_url": f"https://classroom.google.com/c/1/a/{idx}",
                        }
                    ],
                    auto_complete_missing=False,
                    reference_date=date(2026, 12, 12),
                    verified_scrape=True,
                    tasks_filepath=tf,
                    subjects_filepath=sf,
                    settings_filepath=stf,
                )
                s = storage.load_settings(filepath=stf)
                s["classroom_last_sync"] = f"2026-12-12T10:0{step}:00"
                storage.save_settings(s, filepath=stf)
                _ = storage.load_tasks(filepath=tf, reference_date=date(2026, 12, 12))
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_threads)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=30)
        assert not th.is_alive()

    assert errors == []

    # Verify zero leftover .tmp files and intact CSV/JSON state
    leftover_tmp = [
        fn for fn in os.listdir(isolated_env["workspace"])
        if fn.endswith(".tmp")
    ]
    assert leftover_tmp == []

    final_tasks = storage.load_tasks(filepath=tf, reference_date=date(2026, 12, 12))
    manual_tasks = [t for t in final_tasks if t["source"] == "manual"]
    classroom_tasks = [t for t in final_tasks if t["source"] == "classroom"]
    assert len(manual_tasks) == num_threads * 4
    assert len(classroom_tasks) == num_threads
    assert len({t["task_id"] for t in final_tasks}) == len(final_tasks)


# ==============================================================================
# 2. CLASSROOM UPSERT ENGINE
# ==============================================================================


def test_upsert_idempotent_zero_duplicates_and_sha256_fallback(isolated_env):
    ref = date(2026, 12, 12)
    assignments = [
        {
            "title": "Lab 1: Sockets",
            "course_name": "Computer Networks",
            "deadline": "2026-12-16",
            "external_id": "gc-net-1",
            "external_url": "https://classroom.google.com/c/net/a/1",
            "description": "TCP echo server",
        },
        {
            "title": "Quiz 2",
            "course_name": "Linear Algebra",
            "deadline": "2026-12-18",
            "external_id": "",
            "external_url": "https://classroom.google.com/c/la/a/2",
        },
    ]

    res1 = storage.upsert_classroom_assignments(
        assignments,
        auto_complete_missing=True,
        reference_date=ref,
        verified_scrape=True,
    )
    assert res1["added"] == 2
    assert res1["updated"] == 0
    assert res1["completed"] == 0
    assert res1["skipped"] == 0
    assert res1["subjects_created"] == 2
    assert res1["synced_at"] != ""

    tasks = storage.load_tasks(reference_date=ref)
    assert len(tasks) == 2
    for t in tasks:
        assert t["status"] == "pending"
        assert t["source"] == "classroom"
        assert t["preparation_level"] == 0.0

    quiz_task = next(t for t in tasks if t["title"] == "Quiz 2")
    expected_sha = hashlib.sha256(b"Linear Algebra|Quiz 2|2026-12-18").hexdigest()
    assert quiz_task["external_id"] == expected_sha
    assert storage.compute_assignment_external_id("Linear Algebra", "Quiz 2", "2026-12-18") == expected_sha

    # Second identical sync must be 100% idempotent
    res2 = storage.upsert_classroom_assignments(
        assignments,
        auto_complete_missing=True,
        reference_date=ref,
        verified_scrape=True,
    )
    assert res2["added"] == 0
    assert res2["updated"] == 0
    assert res2["completed"] == 0
    assert res2["skipped"] == 2
    assert res2["subjects_created"] == 0
    assert len(storage.load_tasks(reference_date=ref)) == 2


def test_upsert_auto_subject_creation_and_subject_map_resolution(isolated_env):
    ref = date(2026, 12, 12)
    ok1, _, sub_os = storage.add_subject("Operating Systems", color="#3B82F6", icon="💻")
    ok2, _, sub_ml = storage.add_subject("Machine Learning", color="#8B5CF6", icon="🤖")
    assert ok1 and ok2

    settings = storage.load_settings()
    settings["classroom_subject_map"] = {
        "CS301 Fall 2026": sub_os["subject_id"],   # mapped by subject_id
        "ml lab section a": "Machine Learning",     # mapped by subject_name (case-insensitive)
    }
    storage.save_settings(settings)

    assignments = [
        {
            "title": "Kernel Threads",
            "course_name": "cs301 fall 2026",
            "deadline": "2026-12-15",
            "external_id": "gc-os-1",
        },
        {
            "title": "Regression Notebook",
            "course_name": "ML Lab Section A",
            "deadline": "2026-12-16",
            "external_id": "gc-ml-1",
        },
        {
            "title": "Scheduling Notes",
            "course_name": "operating systems",  # direct case-insensitive name match
            "deadline": "2026-12-17",
            "external_id": "gc-os-2",
        },
        {
            "title": "Qubit Gates",
            "course_name": "Quantum Computing",  # auto-created
            "deadline": "2026-12-19",
            "external_id": "gc-qc-1",
        },
        {
            "title": "Lexical Analyzer",
            "course_name": "Compiler Design",    # auto-created
            "deadline": "2026-12-20",
            "external_id": "gc-cd-1",
        },
    ]

    res = storage.upsert_classroom_assignments(assignments, reference_date=ref, verified_scrape=True)
    assert res["added"] == 5
    assert res["subjects_created"] == 2

    subjects = storage.load_subjects()
    assert len(subjects) == 4
    qc_sub = next(s for s in subjects if s["name"] == "Quantum Computing")
    cd_sub = next(s for s in subjects if s["name"] == "Compiler Design")
    assert qc_sub["color"] in storage.CLASSROOM_SUBJECT_COLORS
    assert cd_sub["color"] in storage.CLASSROOM_SUBJECT_COLORS
    assert qc_sub["color"] != cd_sub["color"]
    assert qc_sub["color"] not in ("#3B82F6", "#8B5CF6")
    assert qc_sub["icon"] != "" and cd_sub["icon"] != ""

    tasks = storage.load_tasks(reference_date=ref)
    by_ext = {t["external_id"]: t for t in tasks}
    assert by_ext["gc-os-1"]["subject_id"] == sub_os["subject_id"]
    assert by_ext["gc-os-2"]["subject_id"] == sub_os["subject_id"]
    assert by_ext["gc-ml-1"]["subject_id"] == sub_ml["subject_id"]
    assert by_ext["gc-qc-1"]["subject_id"] == qc_sub["subject_id"]


def test_upsert_updates_pending_task_and_recalculates_priority(isolated_env):
    ref = date(2026, 12, 10)
    storage.upsert_classroom_assignments(
        [
            {
                "title": "HW 1",
                "course_name": "Databases",
                "deadline": "2026-12-20",
                "external_id": "gc-db-1",
                "description": "Initial schema",
                "external_url": "https://classroom.google.com/c/db/a/1",
            }
        ],
        reference_date=ref,
        verified_scrape=True,
    )
    initial = storage.load_tasks(reference_date=ref)[0]
    old_urgency = initial["urgency_score"]
    old_priority = initial["priority_score"]

    # Update deadline closer, title, and description
    res = storage.upsert_classroom_assignments(
        [
            {
                "title": "HW 1 (Final)",
                "course_name": "Databases",
                "deadline": "2026-12-11",
                "external_id": "gc-db-1",
                "description": "Updated schema + BCNF",
                "external_url": "https://classroom.google.com/c/db/a/1",
            }
        ],
        reference_date=ref,
        verified_scrape=True,
    )
    assert res["updated"] == 1
    assert res["added"] == 0

    updated = storage.load_tasks(reference_date=ref)[0]
    assert updated["title"] == "HW 1 (Final)"
    assert updated["deadline"] == "2026-12-11"
    assert updated["description"] == "Updated schema + BCNF"
    assert updated["urgency_score"] > old_urgency
    assert updated["priority_score"] > old_priority

    # Completed task must be skipped, not overwritten
    storage.complete_task(updated["task_id"], reference_date=ref)
    res_comp = storage.upsert_classroom_assignments(
        [
            {
                "title": "HW 1 (Should Not Overwrite)",
                "course_name": "Databases",
                "deadline": "2026-12-12",
                "external_id": "gc-db-1",
            }
        ],
        reference_date=ref,
        verified_scrape=True,
    )
    assert res_comp["skipped"] == 1
    assert res_comp["updated"] == 0
    final = storage.load_tasks(reference_date=ref)[0]
    assert final["status"] == "completed"
    assert final["title"] == "HW 1 (Final)"


def test_auto_complete_missing_leaves_manual_untouched_and_respects_verified_flag(isolated_env):
    ref = date(2026, 12, 12)
    storage.add_subject("Physics")
    sub = storage.load_subjects()[0]

    _, _, manual_task = storage.add_task(
        subject_id=sub["subject_id"],
        subject_name=sub["name"],
        title="Manual Textbook Reading",
        task_type="Assignment",
        deadline="2026-12-15",
        personal_priority=3,
        difficulty=2,
        preparation_level=20.0,
        estimated_hours=2.0,
        reference_date=ref,
    )

    storage.upsert_classroom_assignments(
        [
            {"title": "Lab Report 1", "course_name": "Physics", "deadline": "2026-12-14", "external_id": "gc-p1"},
            {"title": "Lab Report 2", "course_name": "Physics", "deadline": "2026-12-16", "external_id": "gc-p2"},
        ],
        auto_complete_missing=True,
        reference_date=ref,
        verified_scrape=True,
    )

    # Unverified empty scrape MUST NOT auto-complete anything
    res_unverified = storage.upsert_classroom_assignments(
        [],
        auto_complete_missing=True,
        reference_date=ref,
        verified_scrape=False,
    )
    assert res_unverified["completed"] == 0
    tasks_after_unverified = storage.load_tasks(reference_date=ref)
    assert all(t["status"] == "pending" for t in tasks_after_unverified)

    # Verified scrape where gc-p2 disappeared -> gc-p2 auto-completed, gc-p1 & manual remain pending
    res_verified = storage.upsert_classroom_assignments(
        [
            {"title": "Lab Report 1", "course_name": "Physics", "deadline": "2026-12-14", "external_id": "gc-p1"},
        ],
        auto_complete_missing=True,
        reference_date=ref,
        verified_scrape=True,
    )
    assert res_verified["completed"] == 1

    tasks_final = {t["task_id"]: t for t in storage.load_tasks(reference_date=ref)}
    manual_after = tasks_final[manual_task["task_id"]]
    assert manual_after["status"] == "pending"
    assert manual_after["source"] == "manual"
    assert manual_after["remaining_hours"] == 2.0

    p1 = next(t for t in tasks_final.values() if t["external_id"] == "gc-p1")
    p2 = next(t for t in tasks_final.values() if t["external_id"] == "gc-p2")
    assert p1["status"] == "pending"
    assert p2["status"] == "completed"
    assert p2["remaining_hours"] == 0.0
    assert p2["urgency_score"] == 0.0
    assert p2["completed_at"] != ""


# ==============================================================================
# 3. DATE PARSER EDGE CASES
# ==============================================================================


@pytest.mark.parametrize(
    "raw_due, ref_date, expected",
    [
        ("Today", date(2026, 12, 12), "2026-12-12"),
        ("Due Today, 11:59 PM", date(2026, 12, 12), "2026-12-12"),
        ("Tomorrow", date(2026, 12, 12), "2026-12-13"),
        ("Due tomorrow at 23:59", date(2026, 12, 12), "2026-12-13"),
        ("Yesterday", date(2026, 12, 12), "2026-12-11"),
        ("Dec 18", date(2026, 12, 12), "2026-12-18"),
        ("Due Dec 18, 11:59 PM", date(2026, 12, 12), "2026-12-18"),
        ("18 Dec", date(2026, 12, 12), "2026-12-18"),
        ("18 December", date(2026, 12, 12), "2026-12-18"),
        ("No due date", date(2026, 12, 12), "2026-12-19"),
        ("", date(2026, 12, 12), "2026-12-19"),
        (None, date(2026, 12, 12), "2026-12-19"),
        ("2026-12-25", date(2026, 12, 12), "2026-12-25"),
        # Year-boundary rollovers
        ("Jan 5", date(2026, 12, 28), "2027-01-05"),
        ("5 Jan", date(2026, 12, 28), "2027-01-05"),
        ("Dec 28", date(2026, 1, 3), "2025-12-28"),
    ],
)
def test_parse_classroom_due_date_edge_cases(raw_due, ref_date, expected):
    assert classroom_sync.parse_classroom_due_date(raw_due, reference_date=ref_date) == expected


# ==============================================================================
# 4. GROQ AI BATCH ESTIMATOR
# ==============================================================================


def test_estimate_assignments_with_groq_mock_success():
    items = [
        {"title": "Docker Lab", "course_name": "Cloud", "deadline": "2026-12-18"},
        {"title": "Final Exam Prep", "course_name": "OS", "deadline": "2026-12-20"},
    ]
    fake_json = {
        "choices": [
            {
                "message": {
                    "content": '```json\n{"0": {"difficulty": 5, "estimated_hours": 4.5, "task_type": "Lab Practical"}, "1": {"difficulty": 4, "estimated_hours": 6.0, "task_type": "Exam"}}\n```'
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_json).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
        enriched = classroom_sync.estimate_assignments_with_groq(items, api_key="gsk_test_123", model="qwen/qwen3.8-27b")
        assert mock_open.call_count == 1
        req = mock_open.call_args[0][0]
        assert req.headers["Authorization"] == "Bearer gsk_test_123"

    assert enriched[0]["difficulty"] == 5
    assert enriched[0]["estimated_hours"] == 4.5
    assert enriched[0]["task_type"] == "Lab Practical"
    assert enriched[1]["difficulty"] == 4
    assert enriched[1]["estimated_hours"] == 6.0
    assert enriched[1]["task_type"] == "Exam"


def test_estimate_assignments_with_groq_fallback_missing_key_and_error(isolated_env, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    storage.save_settings({"groq_api_key": ""})

    items = [
        {"title": "Midterm Exam", "course_name": "Math", "deadline": "2026-12-18"},
        {"title": "Networks Lab Practical", "course_name": "CN", "deadline": "2026-12-19"},
        {"title": "Capstone Project", "course_name": "SE", "deadline": "2026-12-20"},
        {"title": "Homework Sheet 3", "course_name": "Algo", "deadline": "2026-12-21"},
    ]

    with patch("urllib.request.urlopen") as mock_open:
        no_key_res = classroom_sync.estimate_assignments_with_groq(items, api_key="")
        assert mock_open.call_count == 0

    assert no_key_res[0]["task_type"] == "Exam"
    assert no_key_res[1]["task_type"] == "Lab Practical"
    assert no_key_res[2]["task_type"] == "Project"
    assert no_key_res[3]["task_type"] == "Assignment"

    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Network down")):
        err_res = classroom_sync.estimate_assignments_with_groq(items, api_key="gsk_valid")
    assert len(err_res) == 4
    assert err_res[0]["task_type"] == "Exam"
    assert err_res[3]["estimated_hours"] >= 0.5


# ==============================================================================
# 5. CLASSROOM AUTO SYNC DAEMON & PLAYWRIGHT AVAILABILITY
# ==============================================================================


def test_daemon_revision_lifecycle_and_needs_login(isolated_env):
    profile_dir = isolated_env["profile_dir"]
    os.makedirs(profile_dir, exist_ok=True)
    with open(os.path.join(profile_dir, classroom_sync.CONNECTED_MARKER_NAME), "w", encoding="utf-8") as f:
        f.write("connected")

    scrape_mode = {"mode": "one"}

    def fake_fetcher(profile_dir=None, reference_date=None):
        if scrape_mode["mode"] == "one":
            return {
                "ok": True,
                "verified": True,
                "needs_login": False,
                "assignments": [
                    {
                        "title": "Graph Theory HW",
                        "course_name": "Discrete Math",
                        "deadline": "2026-12-18",
                        "external_id": "gc-dm-1",
                        "external_url": "https://classroom.google.com/c/dm/a/1",
                    }
                ],
                "error": "",
                "install_hint": "",
            }
        return {
            "ok": False,
            "verified": False,
            "needs_login": True,
            "assignments": [],
            "error": "Google Classroom session expired. Reconnect Google Classroom.",
            "install_hint": "",
        }

    daemon = classroom_sync.ClassroomAutoSyncDaemon(
        profile_dir=profile_dir,
        boot_delay_sec=60.0,
        tasks_filepath=isolated_env["tasks_file"],
        subjects_filepath=isolated_env["subjects_file"],
        settings_filepath=isolated_env["settings_file"],
        fetcher=fake_fetcher,
        estimator=lambda items, **kw: [
            {**it, "difficulty": 4, "estimated_hours": 3.5, "task_type": "Assignment"}
            for it in items
        ],
    )

    assert daemon.get_status()["revision"] == 0

    # Sync 1: adds 1 assignment -> revision increments to 1
    r1 = daemon.sync_now(force=True)
    assert r1["started"] is True
    st1 = daemon.get_status()
    assert st1["revision"] == 1
    assert st1["needs_login"] is False
    assert st1["last_summary"]["added"] == 1
    assert st1["last_sync"] != ""
    tasks = storage.load_tasks()
    assert len(tasks) == 1
    assert tasks[0]["estimated_hours"] == 3.5
    assert tasks[0]["difficulty"] == 4

    # Sync 2: identical assignment -> no-op, revision MUST NOT increment
    daemon.sync_now(force=True)
    st2 = daemon.get_status()
    assert st2["revision"] == 1
    assert st2["last_summary"]["skipped"] == 1

    # Sync 3: needs_login -> revision MUST NOT increment, tasks NOT auto-completed
    scrape_mode["mode"] = "needs_login"
    daemon.sync_now(force=True)
    st3 = daemon.get_status()
    assert st3["revision"] == 1
    assert st3["needs_login"] is True
    assert "expired" in st3["last_error"].lower()
    assert storage.load_tasks()[0]["status"] == "pending"
    assert "expired" in storage.load_settings()["classroom_last_error"].lower()


def test_daemon_single_flight_and_connecting_coordination(isolated_env):
    profile_dir = isolated_env["profile_dir"]
    os.makedirs(profile_dir, exist_ok=True)
    with open(os.path.join(profile_dir, classroom_sync.CONNECTED_MARKER_NAME), "w", encoding="utf-8") as f:
        f.write("connected")

    sync_entered = threading.Event()
    sync_release = threading.Event()
    fetch_calls = {"count": 0}

    def slow_fetcher(profile_dir=None, reference_date=None):
        fetch_calls["count"] += 1
        sync_entered.set()
        sync_release.wait(timeout=5)
        return {
            "ok": True,
            "verified": True,
            "needs_login": False,
            "assignments": [],
            "error": "",
            "install_hint": "",
        }

    login_entered = threading.Event()
    login_release = threading.Event()

    def slow_login(profile_dir=None):
        login_entered.set()
        login_release.wait(timeout=5)
        os.makedirs(profile_dir, exist_ok=True)
        with open(os.path.join(profile_dir, classroom_sync.CONNECTED_MARKER_NAME), "w", encoding="utf-8") as f:
            f.write("connected")
        return {"ok": True, "connected": True, "error": "", "install_hint": ""}

    daemon = classroom_sync.ClassroomAutoSyncDaemon(
        profile_dir=profile_dir,
        boot_delay_sec=60.0,
        tasks_filepath=isolated_env["tasks_file"],
        subjects_filepath=isolated_env["subjects_file"],
        settings_filepath=isolated_env["settings_file"],
        fetcher=slow_fetcher,
        login_launcher=slow_login,
    )

    # Single-flight sync lock
    t1 = threading.Thread(target=daemon.sync_now, kwargs={"force": True})
    t1.start()
    assert sync_entered.wait(timeout=5)
    concurrent_res = daemon.sync_now(force=True)
    assert concurrent_res["started"] is False
    assert concurrent_res.get("already_syncing") is True
    sync_release.set()
    t1.join(timeout=5)
    assert fetch_calls["count"] == 1

    # Connecting blocks sync_now and disconnect cleanly
    sync_release.set()
    conn_res = daemon.connect_async()
    assert conn_res["started"] is True
    assert login_entered.wait(timeout=5)

    blocked_sync = daemon.sync_now(force=True)
    assert blocked_sync["started"] is False
    assert blocked_sync.get("already_connecting") is True

    blocked_disc = daemon.disconnect()
    assert blocked_disc["success"] is False

    login_release.set()
    # Wait briefly for connect worker + post-login sync to settle
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        st = daemon.get_status()
        if not st["connecting"] and not st["syncing"] and st["revision"] >= 1:
            break
        time.sleep(0.05)

    assert daemon.get_status()["connected"] is True
    disc_ok = daemon.disconnect()
    assert disc_ok["connected"] is False
    assert not os.path.exists(profile_dir)


def test_daemon_boot_sync_and_dynamic_interval_wake(isolated_env):
    profile_dir = isolated_env["profile_dir"]
    os.makedirs(profile_dir, exist_ok=True)
    with open(os.path.join(profile_dir, classroom_sync.CONNECTED_MARKER_NAME), "w", encoding="utf-8") as f:
        f.write("connected")

    storage.save_settings({"classroom_auto_sync": True, "classroom_sync_interval_min": 60})
    synced = threading.Event()

    def fast_fetcher(profile_dir=None, reference_date=None):
        synced.set()
        return {
            "ok": True,
            "verified": True,
            "needs_login": False,
            "assignments": [],
            "error": "",
            "install_hint": "",
        }

    daemon = classroom_sync.ClassroomAutoSyncDaemon(
        profile_dir=profile_dir,
        boot_delay_sec=0.05,
        tasks_filepath=isolated_env["tasks_file"],
        subjects_filepath=isolated_env["subjects_file"],
        settings_filepath=isolated_env["settings_file"],
        fetcher=fast_fetcher,
    )
    daemon.start()
    try:
        assert synced.wait(timeout=5)
        time.sleep(0.15)
        first_next = daemon.get_status()["next_sync_at"]
        assert first_next != ""

        # Lower interval from 60 -> 5 min; next_sync_at updates within ~1.5s
        s = storage.load_settings()
        s["classroom_sync_interval_min"] = 5
        storage.save_settings(s)

        updated_next = first_next
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            updated_next = daemon.get_status()["next_sync_at"]
            if updated_next and updated_next != first_next:
                break
            time.sleep(0.1)
        assert updated_next != first_next
    finally:
        daemon.stop(timeout=3.0)


def test_playwright_missing_surfaces_install_hint_without_crashing(isolated_env, monkeypatch):
    monkeypatch.setattr(classroom_sync, "_cached_setup_hint", "", raising=False)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None if name == "playwright" else importlib.util.find_spec.__wrapped__(name) if hasattr(importlib.util.find_spec, "__wrapped__") else object())

    avail = classroom_sync.check_playwright_availability()
    assert avail["playwright_ready"] is False
    assert "playwright install chromium" in avail["install_hint"]

    daemon = classroom_sync.ClassroomAutoSyncDaemon(
        profile_dir=isolated_env["profile_dir"],
        boot_delay_sec=60.0,
        tasks_filepath=isolated_env["tasks_file"],
        subjects_filepath=isolated_env["subjects_file"],
        settings_filepath=isolated_env["settings_file"],
    )
    st = daemon.get_status()
    assert st["playwright_ready"] is False
    assert "playwright install chromium" in st["install_hint"]

    # Also verify missing browser cache when playwright package exists
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(isolated_env["workspace"]))
    real_exists = os.path.exists
    monkeypatch.setattr(os.path, "exists", lambda p: False if "chrome" in str(p).lower() or "chromium" in str(p).lower() else real_exists(p))
    avail2 = classroom_sync.check_playwright_availability()
    assert avail2["playwright_ready"] is False
    assert avail2["install_hint"] == "playwright install chromium"


# ==============================================================================
# 6. HTTP SERVER API ENDPOINTS
# ==============================================================================


@pytest.fixture
def live_test_server(isolated_env, monkeypatch):
    profile_dir = isolated_env["profile_dir"]
    os.makedirs(profile_dir, exist_ok=True)
    with open(os.path.join(profile_dir, classroom_sync.CONNECTED_MARKER_NAME), "w", encoding="utf-8") as f:
        f.write("connected")

    state = {"calls": 0}

    def mock_fetcher(profile_dir=None, reference_date=None):
        state["calls"] += 1
        return {
            "ok": True,
            "verified": True,
            "needs_login": False,
            "assignments": [
                {
                    "title": "HTTP Synced Lab with Very Long Title for RFC5545 Line Folding Verification Check Ω",
                    "course_name": "Software Engineering",
                    "deadline": (date.today() + timedelta(days=2)).isoformat(),
                    "external_id": "gc-http-1",
                    "external_url": "https://classroom.google.com/c/se/a/1",
                    "estimated_hours": 4.0,
                    "difficulty": 4,
                }
            ],
            "error": "",
            "install_hint": "",
        }

    daemon = classroom_sync.ClassroomAutoSyncDaemon(
        profile_dir=profile_dir,
        boot_delay_sec=999.0,
        tasks_filepath=isolated_env["tasks_file"],
        subjects_filepath=isolated_env["subjects_file"],
        settings_filepath=isolated_env["settings_file"],
        fetcher=mock_fetcher,
    )

    if hasattr(server, "classroom_daemon"):
        monkeypatch.setattr(server, "classroom_daemon", daemon)
    if hasattr(server, "get_classroom_daemon"):
        monkeypatch.setattr(server, "get_classroom_daemon", lambda: daemon)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.StudySprintHandler)
    port = httpd.server_port
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        yield f"http://127.0.0.1:{port}", daemon, isolated_env
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_classroom_status_sync_and_disconnect(live_test_server):
    base_url, daemon, env = live_test_server

    code, _, status_data = _http_json(f"{base_url}/api/classroom/status")
    assert code == 200
    assert status_data["success"] is True
    assert status_data["connected"] is True
    assert status_data["revision"] == 0
    assert "playwright_ready" in status_data
    assert "install_hint" in status_data

    # Trigger sync synchronously via ?wait=1 or wait for background sync completion
    code_s, _, sync_res = _http_json(f"{base_url}/api/classroom/sync?wait=1", method="POST", payload={"wait": True})
    assert code_s in (200, 202)
    assert sync_res["success"] is True

    # Poll briefly if server ran asynchronously
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        _, _, st = _http_json(f"{base_url}/api/classroom/status")
        if not st["syncing"] and st["revision"] >= 1:
            break
        time.sleep(0.05)

    _, _, boot = _http_json(f"{base_url}/api/bootstrap")
    assert any(t["external_id"] == "gc-http-1" for t in boot["tasks"])

    # Disconnect
    code_d, _, disc_res = _http_json(f"{base_url}/api/classroom/disconnect", method="POST", payload={})
    assert code_d == 200
    assert disc_res["success"] is True
    assert not os.path.exists(env["profile_dir"])
    _, _, st_after = _http_json(f"{base_url}/api/classroom/status")
    assert st_after["connected"] is False


def test_http_log_session_validation_and_persistence(live_test_server):
    base_url, _, _ = live_test_server
    storage.add_subject("Algorithms")
    sub = storage.load_subjects()[0]
    _, _, task = storage.add_task(
        subject_id=sub["subject_id"],
        subject_name=sub["name"],
        title="DP Problem Set",
        task_type="Assignment",
        deadline=(date.today() + timedelta(days=3)).isoformat(),
        personal_priority=4,
        difficulty=4,
        preparation_level=20.0,
        estimated_hours=4.0,
    )
    tid = task["task_id"]

    # Valid log-session (60 minutes = 1.0 hour)
    code, _, data = _http_json(f"{base_url}/api/tasks/{tid}/log-session", method="POST", payload={"minutes": 60})
    assert code == 200
    assert data["success"] is True
    assert data["task"]["remaining_hours"] == 3.0
    assert data["task"]["preparation_level"] > 20.0

    # Invalid payloads -> 400
    for bad_payload in [{"minutes": True}, {"minutes": 0}, {"minutes": -5}, {"minutes": 800}, {"minutes": "NaN"}, {}]:
        with pytest.raises(urllib.error.HTTPError) as exc:
            _http_json(f"{base_url}/api/tasks/{tid}/log-session", method="POST", payload=bad_payload)
        assert exc.value.code == 400

    # Unknown task -> 404
    with pytest.raises(urllib.error.HTTPError) as exc404:
        _http_json(f"{base_url}/api/tasks/TSK-NOPE/log-session", method="POST", payload={"minutes": 25})
    assert exc404.value.code == 404


def test_http_ics_export_and_schedule_preview_non_mutating(live_test_server):
    base_url, _, _ = live_test_server
    storage.save_settings({"daily_study_hours": 2.0, "planning_horizon_days": 7})
    storage.add_subject("Software Engineering")
    sub = storage.load_subjects()[0]
    storage.add_task(
        subject_id=sub["subject_id"],
        subject_name=sub["name"],
        title="Very Long Architecture Document & Sequence Diagram Deliverable For Verification Ω",
        task_type="Project",
        deadline=(date.today() + timedelta(days=1)).isoformat(),
        personal_priority=5,
        difficulty=5,
        preparation_level=0.0,
        estimated_hours=6.0,  # Infeasible at 2.0h/day over 2 days (max 4.0h), feasible at 6.0h/day
    )

    # 1. ICS export
    code_ics, headers_ics, body_ics = _http_raw(f"{base_url}/api/schedule/export.ics")
    assert code_ics == 200
    ct = headers_ics.get("Content-Type", "")
    cd = headers_ics.get("Content-Disposition", "")
    assert "text/calendar" in ct.lower()
    assert "studysprint-plan.ics" in cd
    assert "\r\n" in body_ics
    assert "BEGIN:VCALENDAR" in body_ics
    assert "VERSION:2.0" in body_ics
    assert "BEGIN:VEVENT" in body_ics
    assert "END:VEVENT" in body_ics
    assert "END:VCALENDAR" in body_ics

    physical_lines = body_ics.split("\r\n")
    dtstamps = [ln for ln in physical_lines if ln.startswith("DTSTAMP:")]
    uids = [ln for ln in physical_lines if ln.startswith("UID:")]
    assert len(dtstamps) >= 1 and all(ln.endswith("Z") for ln in dtstamps)
    assert len(uids) >= 1
    # RFC 5545 §3.1: every folded physical line <= 75 UTF-8 octets
    for ln in physical_lines:
        assert len(ln.encode("utf-8")) <= 75, f"Line exceeds 75 octets: {ln}"

    # 2. What-If preview: 2h/day has infeasible task, 6h/day resolves it, settings stay 2.0h/day
    code_p1, _, prev_low = _http_json(f"{base_url}/api/schedule/preview?daily_hours=2.0&horizon_days=7")
    assert code_p1 == 200
    assert len(prev_low["study_plan"]["infeasible_tasks"]) == 1

    code_p2, _, prev_high = _http_json(f"{base_url}/api/schedule/preview?daily_hours=6.0&horizon_days=10")
    assert code_p2 == 200
    assert prev_high["daily_hours"] == 6.0
    assert prev_high["horizon_days"] == 10
    assert len(prev_high["study_plan"]["infeasible_tasks"]) == 0

    # Verify non-mutating
    persisted = storage.load_settings()
    assert persisted["daily_study_hours"] == 2.0
    assert persisted["planning_horizon_days"] == 7

    # Invalid preview params -> 400
    with pytest.raises(urllib.error.HTTPError) as exc_bad:
        _http_json(f"{base_url}/api/schedule/preview?daily_hours=0&horizon_days=7")
    assert exc_bad.value.code == 400


# ==============================================================================
# 7. CHALLENGE REGRESSION TESTS (NON-FINITE / MALFORMED INPUTS & ERROR CLASSIFIER)
# ==============================================================================


def test_estimate_assignments_with_groq_non_finite_bool_and_per_item_fallback():
    items = [
        {"title": "Homework 1", "course_name": "Math", "deadline": "2026-12-18"},
        {"title": "Docker Lab", "course_name": "Cloud", "deadline": "2026-12-19"},
    ]

    # Direct _normalize_estimated_entry checks for Infinity, -Infinity, NaN, bool, and non-numeric
    fallback = {"title": "Homework 1", "task_type": "Assignment", "difficulty": 3, "estimated_hours": 2.0}
    norm_inf = classroom_sync._normalize_estimated_entry(
        {"difficulty": float("inf"), "estimated_hours": float("nan"), "task_type": "Assignment"},
        fallback,
    )
    assert norm_inf["difficulty"] == 3
    assert norm_inf["estimated_hours"] == 2.0
    assert norm_inf["remaining_hours"] == 2.0

    norm_neg_bool = classroom_sync._normalize_estimated_entry(
        {"difficulty": True, "estimated_hours": float("-inf"), "task_type": "InvalidType"},
        fallback,
    )
    assert norm_neg_bool["difficulty"] == 3
    assert norm_neg_bool["estimated_hours"] == 2.0
    assert norm_neg_bool["task_type"] == "Assignment"

    norm_str = classroom_sync._normalize_estimated_entry(
        {"difficulty": "NaN", "estimated_hours": "Infinity"},
        fallback,
    )
    assert norm_str["difficulty"] == 3
    assert norm_str["estimated_hours"] == 2.0

    # Batch Groq response: item 0 has Infinity/NaN, item 1 has valid estimates
    fake_resp = {
        "choices": [
            {
                "message": {
                    "content": (
                        '{"0": {"difficulty": Infinity, "estimated_hours": NaN, "task_type": "Assignment"}, '
                        '"1": {"difficulty": 5, "estimated_hours": 4.5, "task_type": "Lab Practical"}}'
                    )
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_resp).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=mock_resp):
        enriched = classroom_sync.estimate_assignments_with_groq(
            items, api_key="gsk_test_123", model="qwen/qwen3.8-27b"
        )

    assert len(enriched) == 2
    assert enriched[0]["difficulty"] == 3
    assert enriched[0]["estimated_hours"] == 2.0
    assert enriched[0]["remaining_hours"] == 2.0
    assert enriched[1]["difficulty"] == 5
    assert enriched[1]["estimated_hours"] == 4.5
    assert enriched[1]["task_type"] == "Lab Practical"


def test_upsert_malformed_numeric_fields_safe_defaults(isolated_env):
    ref = date(2026, 12, 12)
    res = storage.upsert_classroom_assignments(
        [
            {
                "title": "Malformed Numbers Assignment",
                "course_name": "Systems",
                "deadline": "2026-12-18",
                "external_id": "gc-malformed-1",
                "difficulty": "not_a_num",
                "estimated_hours": float("nan"),
                "remaining_hours": float("inf"),
                "personal_priority": True,
            }
        ],
        reference_date=ref,
        verified_scrape=True,
    )
    assert res["added"] == 1

    tasks = storage.load_tasks(reference_date=ref)
    assert len(tasks) == 1
    t = tasks[0]
    assert t["difficulty"] == 3
    assert t["estimated_hours"] == 2.0
    assert t["remaining_hours"] == 2.0
    assert t["personal_priority"] == 3


def test_is_missing_browser_error_classifier():
    assert classroom_sync._is_missing_browser_error(
        RuntimeError("BrowserType.launch_persistent_context: failed to launch due to SingletonLock")
    ) is False
    assert classroom_sync._is_missing_browser_error(
        RuntimeError("Executable doesn't exist at C:\\ms-playwright\\chromium\\chrome.exe")
    ) is True
    assert classroom_sync._is_missing_browser_error(
        RuntimeError("Please run playwright install chromium")
    ) is True


# ==============================================================================
# 8. CONNECTED MARKER, LOCK EXCLUSION, LAUNCH FALLBACK, & CONNECT ERROR TESTS
# ==============================================================================


def test_connected_marker_required_and_incomplete_profile_skips_sync(isolated_env):
    profile_dir = isolated_env["profile_dir"]
    os.makedirs(profile_dir, exist_ok=True)
    # Simulate an incomplete Chromium profile dir without .connected marker
    for fname in ("Local State", "lockfile", "Cookies"):
        with open(os.path.join(profile_dir, fname), "w", encoding="utf-8") as f:
            f.write("partial")

    assert classroom_sync.is_profile_connected(profile_dir) is False

    fetch_calls = {"count": 0}

    def unexpected_fetcher(profile_dir=None, reference_date=None):
        fetch_calls["count"] += 1
        return {"ok": True, "verified": True, "needs_login": False, "assignments": []}

    daemon = classroom_sync.ClassroomAutoSyncDaemon(
        profile_dir=profile_dir,
        boot_delay_sec=0.05,
        tasks_filepath=isolated_env["tasks_file"],
        subjects_filepath=isolated_env["subjects_file"],
        settings_filepath=isolated_env["settings_file"],
        fetcher=unexpected_fetcher,
    )
    assert daemon.get_status()["connected"] is False

    # Boot delay passes, daemon MUST skip boot sync because .connected does not exist
    daemon.start()
    try:
        time.sleep(0.25)
    finally:
        daemon.stop(timeout=2.0)

    assert fetch_calls["count"] == 0

    # Calling fetch_classroom_assignments directly without .connected reports needs_login cleanly
    res = classroom_sync.fetch_classroom_assignments(profile_dir=profile_dir)
    assert res["ok"] is False
    assert res["needs_login"] is True


def test_shared_browser_lock_prevents_concurrent_login_and_scrape(isolated_env):
    profile_dir = isolated_env["profile_dir"]
    classroom_sync._write_connected_marker(profile_dir)

    lock_acquired_in_worker = threading.Event()
    release_lock = threading.Event()

    def hold_browser_lock():
        with classroom_sync._BROWSER_LOCK:
            lock_acquired_in_worker.set()
            release_lock.wait(timeout=5.0)

    holder = threading.Thread(target=hold_browser_lock)
    holder.start()
    assert lock_acquired_in_worker.wait(timeout=5.0)
    try:
        # Both direct fetch_classroom_assignments and daemon.sync_now must refuse immediately
        scrape_res = classroom_sync.fetch_classroom_assignments(profile_dir=profile_dir)
        assert scrape_res["ok"] is False
        assert "busy" in scrape_res["error"].lower()

        daemon = classroom_sync.ClassroomAutoSyncDaemon(
            profile_dir=profile_dir,
            boot_delay_sec=60.0,
            tasks_filepath=isolated_env["tasks_file"],
            subjects_filepath=isolated_env["subjects_file"],
            settings_filepath=isolated_env["settings_file"],
            fetcher=lambda **kw: {"ok": True, "verified": True, "assignments": []},
        )
        sync_res = daemon.sync_now(force=True)
        assert sync_res["started"] is False
        assert sync_res.get("already_connecting") is True
    finally:
        release_lock.set()
        holder.join(timeout=5.0)


def test_launch_persistent_context_fallback_and_profile_lock_error(isolated_env, capsys):
    profile_dir = isolated_env["profile_dir"]
    calls = []

    class FakePW:
        class chromium:
            @staticmethod
            def launch_persistent_context(**kwargs):
                calls.append(kwargs)
                if kwargs.get("channel") == "chrome":
                    raise RuntimeError("Chrome channel timed out after 15000ms")
                return "BUNDLED_CTX"

    ctx = classroom_sync._launch_persistent_context(FakePW(), profile_dir, headless=False)
    assert ctx == "BUNDLED_CTX"
    assert len(calls) == 2
    assert calls[0]["channel"] == "chrome"
    assert calls[0]["timeout"] == 15000
    assert calls[0]["ignore_default_args"] == ["--enable-automation"]
    assert "channel" not in calls[1]
    assert calls[1]["timeout"] == 15000
    assert calls[1]["ignore_default_args"] == ["--enable-automation"]

    err_out = capsys.readouterr().err
    assert "Chrome channel launch failed" in err_out

    # ProcessSingleton / lockfile (0x20) surfaces clear error immediately without fallback hang
    lock_calls = []

    class LockedPW:
        class chromium:
            @staticmethod
            def launch_persistent_context(**kwargs):
                lock_calls.append(kwargs)
                raise RuntimeError("Failed to create a ProcessSingleton for your profile directory (0x20)")

    with pytest.raises(RuntimeError) as exc_info:
        classroom_sync._launch_persistent_context(LockedPW(), profile_dir, headless=False)
    assert "locked" in str(exc_info.value).lower()
    assert len(lock_calls) == 1


def test_launch_classroom_login_brings_to_front_and_writes_connected_marker(isolated_env, monkeypatch):
    profile_dir = isolated_env["profile_dir"]
    events = {"goto": [], "bring_to_front": 0, "closed": 0}

    class FakePage:
        url = "https://classroom.google.com/a/not-turned-in/all"

        def goto(self, url, **kwargs):
            events["goto"].append(url)

        def bring_to_front(self):
            events["bring_to_front"] += 1

        def is_closed(self):
            return False

        def evaluate(self, script):
            return True

        def wait_for_timeout(self, ms):
            pass

    fake_page = FakePage()

    class FakeContext:
        pages = [fake_page]

        def close(self):
            events["closed"] += 1

    class FakePW:
        chromium = object()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(classroom_sync, "_import_sync_playwright", lambda: FakePW)
    monkeypatch.setattr(classroom_sync, "_launch_persistent_context", lambda p, d, headless: FakeContext())

    res = classroom_sync.launch_classroom_login(profile_dir=profile_dir, timeout_sec=10)
    assert res["ok"] is True
    assert res["connected"] is True
    assert events["bring_to_front"] == 1
    assert events["closed"] == 1
    assert classroom_sync.is_profile_connected(profile_dir) is True


def test_http_connect_returns_400_when_playwright_missing_and_recovers_stale_connecting(live_test_server, monkeypatch):
    base_url, daemon, env = live_test_server

    # 1. Missing Playwright -> HTTP 400 with clear error and persisted last_error
    monkeypatch.setattr(
        classroom_sync,
        "check_playwright_availability",
        lambda: {"playwright_ready": False, "install_hint": "pip install playwright && playwright install chromium"},
    )
    with pytest.raises(urllib.error.HTTPError) as exc_400:
        _http_json(f"{base_url}/api/classroom/connect", method="POST", payload={})
    assert exc_400.value.code == 400
    err_body = json.loads(exc_400.value.read().decode("utf-8"))
    assert err_body["success"] is False
    assert "playwright install chromium" in err_body["error"]

    _, _, st_err = _http_json(f"{base_url}/api/classroom/status")
    assert "playwright install chromium" in st_err["last_error"]

    # 2. Stale connecting state (e.g. unlocked/dead worker) recovers cleanly on status / connect(force=True)
    with daemon._state_lock:
        daemon._connecting = True
        daemon._connecting_started_at = time.monotonic() - 1000.0

    _, _, st_recovered = _http_json(f"{base_url}/api/classroom/status")
    assert st_recovered["connecting"] is False

    # 3. Also test POST /api/classroom/connect with force=True when ready
    monkeypatch.setattr(
        classroom_sync,
        "check_playwright_availability",
        lambda: {"playwright_ready": True, "install_hint": ""},
    )
    launched = threading.Event()

    def quick_login(profile_dir=None):
        launched.set()
        return {"ok": True, "connected": True, "error": "", "install_hint": ""}

    monkeypatch.setattr(daemon, "_login_launcher", quick_login)
    code_ok, _, conn_data = _http_json(f"{base_url}/api/classroom/connect", method="POST", payload={"force": True})
    assert code_ok == 202
    assert conn_data["success"] is True
    assert conn_data["started"] is True
    assert launched.wait(timeout=5.0)

    # Wait for login worker + post-login sync to reset connecting=False
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        _, _, st_done = _http_json(f"{base_url}/api/classroom/status")
        if not st_done["connecting"] and not st_done["syncing"]:
            break
        time.sleep(0.05)
    assert st_done["connecting"] is False
    assert st_done["connected"] is True


def test_run_py_reexec_switches_to_venv_when_playwright_missing(tmp_path, monkeypatch):
    import run as run_mod

    venv_dir = tmp_path / ".venv" / "Scripts"
    venv_dir.mkdir(parents=True)
    fake_venv_py = venv_dir / "python.exe"
    fake_venv_py.write_text("", encoding="utf-8")

    monkeypatch.delenv("STUDYSPRINT_REEXEC", raising=False)
    monkeypatch.setattr(run_mod, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(run_mod, "_can_import_playwright", lambda: False)
    monkeypatch.setattr(run_mod.sys, "platform", "win32")

    spawned = {}

    class FakeProc:
        def wait(self, timeout=None):
            return 0

    def fake_popen(cmd, env=None):
        spawned["cmd"] = cmd
        spawned["env"] = env
        return FakeProc()

    monkeypatch.setattr(run_mod.subprocess, "Popen", fake_popen)

    with pytest.raises(SystemExit) as exit_info:
        run_mod._maybe_reexec_in_venv()

    assert exit_info.value.code == 0
    assert os.path.normcase(spawned["cmd"][0]) == os.path.normcase(str(fake_venv_py))
    assert spawned["env"]["STUDYSPRINT_REEXEC"] == "1"

    # Guard prevents infinite re-exec loop when STUDYSPRINT_REEXEC=1
    spawned.clear()
    monkeypatch.setenv("STUDYSPRINT_REEXEC", "1")
    run_mod._maybe_reexec_in_venv()
    assert spawned == {}


# ==============================================================================
# 9. LIVE CLASSROOM DOM / HYDRATION / EMPTY-STATE / /u/1/ REDIRECT TESTS
# ==============================================================================


def test_parse_classroom_due_date_treats_posted_dates_as_no_due_date():
    ref = date(2026, 12, 13)
    expected = (ref + timedelta(days=7)).isoformat()
    assert classroom_sync.parse_classroom_due_date("Posted Saturday, Aug 1", reference_date=ref) == expected
    assert classroom_sync.parse_classroom_due_date("Posted Oct 28", reference_date=ref) == expected
    assert classroom_sync.parse_classroom_due_date("Saturday, Oct 31", reference_date=ref) == "2026-10-31"
    assert classroom_sync.parse_classroom_due_date("Wednesday, Jul 8", reference_date=ref) == "2026-07-08"


def test_live_dom_verification_section_expansion_empty_state_and_u1_redirect(isolated_env):
    avail = classroom_sync.check_playwright_availability()
    if not avail.get("playwright_ready"):
        pytest.skip("Playwright browser not installed in this environment")

    from playwright.sync_api import sync_playwright

    not_turned_in_html = """<!doctype html>
    <html><head><title>To-do - Classroom</title></head>
    <body>
      <nav>
        <a aria-expanded="false" aria-label="Google apps" href="#apps">Apps</a>
        <a aria-expanded="false" aria-label="Google Account: Student" href="#acct">Acct</a>
        <button aria-expanded="false" aria-label="Help and Feedback">?</button>
        <div role="listitem"><a href="/u/1/a/not-turned-in/all">Assigned</a></div>
        <div role="listitem"><a href="/u/1/a/missing/all">Missing</a></div>
        <div role="listitem"><a href="/u/1/a/turned-in/all">Done</a></div>
      </nav>
      <div>
        <button id="sec-no-due" aria-expanded="true" aria-label="No due date 1">keyboard_arrow_up</button>
        <ul>
          <li class="MHxtic">
            <a href="/u/1/c/COURSE1/a/ASSIGN1/details">
              <i class="google-symbols" aria-hidden="true">assignment</i>
              <p class="VjRxGc oDLUVd YVvGBb">Assesment-1</p>
              <p class="tWeh6 YVvGBb">V SEM PE-I</p>
              <p class="tWeh6 iiWxqc">Posted Saturday, Aug 1</p>
            </a>
          </li>
        </ul>
        <button id="sec-next-week" aria-expanded="false" aria-label="Next week 1"
          onclick="this.setAttribute('aria-expanded','true'); document.getElementById('next-week-list').style.display='block';">
          keyboard_arrow_down
        </button>
        <ul id="next-week-list" style="display:none">
          <li class="MHxtic">
            <a href="/u/1/c/COURSE2/a/ASSIGN2/details">
              <i class="google-symbols" aria-hidden="true">assignment</i>
              <p class="VjRxGc oDLUVd YVvGBb">Lab 6 RIP, OSPF, BGP</p>
              <p class="tWeh6 YVvGBb">CN Lab</p>
              <p class="tWeh6 iiWxqc">Tomorrow</p>
            </a>
          </li>
        </ul>
      </div>
    </body></html>"""

    missing_empty_html = """<!doctype html>
    <html><head><title>To-do - Classroom</title></head>
    <body>
      <nav>
        <div role="listitem"><a href="/u/1/a/not-turned-in/all">Assigned</a></div>
        <div role="listitem"><a href="/u/1/a/missing/all">Missing</a></div>
        <div role="listitem"><a href="/u/1/a/turned-in/all">Done</a></div>
      </nav>
      <div>
        <div>All classes</div>
        <button aria-expanded="false" aria-label="This week 0">keyboard_arrow_down</button>
        <button aria-expanded="false" aria-label="Last week 0">keyboard_arrow_down</button>
        <p>Woohoo, no missing work!</p>
      </div>
    </body></html>"""

    unhydrated_html = """<!doctype html>
    <html><head><title>Classroom</title></head>
    <body><div>Classroom</div></body></html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context()
            page = ctx.new_page()

            def handle_route(route):
                url = route.request.url
                if url == "https://classroom.google.com/a/not-turned-in/all":
                    route.fulfill(
                        status=200,
                        content_type="text/html",
                        body='<script>window.location.replace("https://classroom.google.com/u/1/a/not-turned-in/all");</script>',
                    )
                elif url == "https://classroom.google.com/u/1/a/not-turned-in/all":
                    route.fulfill(status=200, content_type="text/html", body=not_turned_in_html)
                elif url == "https://classroom.google.com/u/1/a/missing/all":
                    route.fulfill(status=200, content_type="text/html", body=missing_empty_html)
                elif url == "https://classroom.google.com/blank-shell":
                    route.fulfill(status=200, content_type="text/html", body=unhydrated_html)
                else:
                    route.abort()

            page.route("**/*", handle_route)

            # 1. Verify /u/1/ To-do DOM without <main> or [role="main"] loads, expands Next week, and ignores icon/Posted dates
            page.goto("https://classroom.google.com/a/not-turned-in/all", wait_until="domcontentloaded")
            page.wait_for_url("**/u/1/a/not-turned-in/all", timeout=5000)
            classroom_sync._wait_for_classroom_hydration(page, timeout_ms=5000)
            assert page.url == "https://classroom.google.com/u/1/a/not-turned-in/all"
            assert classroom_sync._check_login_redirect(page) is False
            assert classroom_sync._verify_classroom_loaded(page) is True

            classroom_sync._expand_collapsed_sections(page)
            # Google apps / Account / Help toggles must NOT have been clicked
            assert page.locator('a[aria-label="Google apps"]').get_attribute("aria-expanded") == "false"
            assert page.locator('button[aria-label="Help and Feedback"]').get_attribute("aria-expanded") == "false"
            assert page.locator("#sec-next-week").get_attribute("aria-expanded") == "true"

            extracted = page.evaluate(classroom_sync._SCRAPE_EXTRACT_JS)
            assert len(extracted) == 2
            by_title = {item["title"]: item for item in extracted}
            assert "Assesment-1" in by_title
            assert by_title["Assesment-1"]["course_name"] == "V SEM PE-I"
            ref = date(2026, 12, 13)
            assert classroom_sync.parse_classroom_due_date(by_title["Assesment-1"]["due_raw"], reference_date=ref) == "2026-12-20"
            assert classroom_sync._extract_canonical_external_id(by_title["Assesment-1"]["external_url"], "", "", "") == "/c/COURSE1/a/ASSIGN1"

            assert "Lab 6 RIP, OSPF, BGP" in by_title
            assert by_title["Lab 6 RIP, OSPF, BGP"]["course_name"] == "CN Lab"
            assert classroom_sync.parse_classroom_due_date(by_title["Lab 6 RIP, OSPF, BGP"]["due_raw"], reference_date=ref) == "2026-12-14"

            # 2. Verify empty To-do / Missing page verifies cleanly with 0 items
            page.goto("https://classroom.google.com/u/1/a/missing/all", wait_until="domcontentloaded")
            classroom_sync._wait_for_classroom_hydration(page, timeout_ms=5000)
            assert classroom_sync._verify_classroom_loaded(page) is True
            assert page.evaluate(classroom_sync._SCRAPE_EXTRACT_JS) == []

            # 3. Verify unhydrated blank Classroom shell fails verification cleanly
            page.goto("https://classroom.google.com/blank-shell", wait_until="domcontentloaded")
            assert classroom_sync._verify_classroom_loaded(page) is False
        finally:
            browser.close()
