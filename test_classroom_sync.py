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
    with open(os.path.join(profile_dir, "Cookies"), "w", encoding="utf-8") as f:
        f.write("session")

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
    with open(os.path.join(profile_dir, "Cookies"), "w", encoding="utf-8") as f:
        f.write("session")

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
        with open(os.path.join(profile_dir, "Cookies"), "w", encoding="utf-8") as f:
            f.write("fresh")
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
    with open(os.path.join(profile_dir, "Cookies"), "w", encoding="utf-8") as f:
        f.write("session")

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
    with open(os.path.join(profile_dir, "Cookies"), "w", encoding="utf-8") as f:
        f.write("session")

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
