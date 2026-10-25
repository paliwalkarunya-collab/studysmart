"""Automated Tests for Storage and Persistence Layer."""

import os
import pytest
from datetime import date
from storage import (
    load_settings,
    save_settings,
    load_subjects,
    save_subjects,
    add_subject,
    update_subject,
    delete_subject,
    load_tasks,
    save_tasks,
    add_task,
    delete_task,
    seed_sample_data,
    reset_to_empty,
    load_chat_history,
    save_chat_history,
    clear_chat_history,
    DEFAULT_SETTINGS
)


@pytest.fixture
def temp_workspace(tmp_path):
    subjects_file = str(tmp_path / "subjects.csv")
    tasks_file = str(tmp_path / "study_tasks.csv")
    settings_file = str(tmp_path / "settings.json")
    chat_file = str(tmp_path / "chat_history.json")
    return {
        "subjects_file": subjects_file,
        "tasks_file": tasks_file,
        "settings_file": settings_file,
        "chat_file": chat_file
    }


def test_settings_persistence(temp_workspace):
    sf = temp_workspace["settings_file"]
    settings = load_settings(filepath=sf)
    assert settings["daily_study_hours"] == DEFAULT_SETTINGS["daily_study_hours"]
    
    settings["daily_study_hours"] = 6.0
    save_settings(settings, filepath=sf)

    reloaded = load_settings(filepath=sf)
    assert reloaded["daily_study_hours"] == 6.0


def test_subject_crud_operations(temp_workspace):
    sf = temp_workspace["subjects_file"]
    tf = temp_workspace["tasks_file"]

    # 1. Add Subject
    ok, msg, sub = add_subject("Computer Networks", "OSI model and protocols", filepath=sf)
    assert ok is True
    assert sub["subject_id"].startswith("SUB-")
    assert sub["name"] == "Computer Networks"

    # 2. Prevent duplicate subject
    ok2, msg2, _ = add_subject("computer networks", filepath=sf)
    assert ok2 is False
    assert "already exists" in msg2

    # 3. Update subject
    ok3, msg3 = update_subject(sub["subject_id"], "Computer Networks & IoT", filepath=sf, tasks_filepath=tf)
    assert ok3 is True
    subs = load_subjects(filepath=sf)
    assert subs[0]["name"] == "Computer Networks & IoT"

    # 4. Delete subject
    ok4, msg4 = delete_subject(sub["subject_id"], filepath=sf, tasks_filepath=tf)
    assert ok4 is True
    assert len(load_subjects(filepath=sf)) == 0


def test_delete_subject_with_existing_tasks_protection(temp_workspace):
    sf = temp_workspace["subjects_file"]
    tf = temp_workspace["tasks_file"]

    add_subject("Robotics", filepath=sf)
    sub = load_subjects(filepath=sf)[0]

    add_task(
        subject_id=sub["subject_id"],
        subject_name=sub["name"],
        title="Build Line Follower",
        task_type="Project",
        deadline="2026-11-01",
        personal_priority=4,
        difficulty=3,
        preparation_level=50.0,
        estimated_hours=4.0,
        filepath=tf
    )

    # Attempt delete without force
    ok, msg = delete_subject(sub["subject_id"], force=False, filepath=sf, tasks_filepath=tf)
    assert ok is False
    assert "associated task(s) exist" in msg

    # Force delete
    ok_f, msg_f = delete_subject(sub["subject_id"], force=True, filepath=sf, tasks_filepath=tf)
    assert ok_f is True
    assert len(load_subjects(filepath=sf)) == 0
    assert len(load_tasks(filepath=tf)) == 0


def test_seed_sample_data_and_reset(temp_workspace):
    sf = temp_workspace["subjects_file"]
    tf = temp_workspace["tasks_file"]
    stf = temp_workspace["settings_file"]

    # Seed
    ok, msg = seed_sample_data(force=True, subjects_file=sf, tasks_file=tf, settings_file=stf)
    assert ok is True
    tasks = load_tasks(filepath=tf)
    subjects = load_subjects(filepath=sf)
    assert len(subjects) >= 6
    assert len(tasks) >= 20

    # Reset
    reset_to_empty(subjects_file=sf, tasks_file=tf, settings_file=stf)
    assert len(load_subjects(filepath=sf)) == 0
    assert len(load_tasks(filepath=tf)) == 0


def test_chat_memory_preservation(temp_workspace):
    cf = temp_workspace["chat_file"]
    # 1. Missing file returns empty list
    assert load_chat_history(filepath=cf) == []

    # 2. Save conversation turns
    turns = [
        {"role": "user", "content": "What should I study today?", "timestamp": "2026-10-25T18:00:00"},
        {"role": "assistant", "content": "Focus on Machine Learning assignment first.", "timestamp": "2026-10-25T18:00:05"}
    ]
    save_chat_history(turns, filepath=cf)

    # 3. Preserved memory loaded cleanly
    reloaded = load_chat_history(filepath=cf)
    assert len(reloaded) == 2
    assert reloaded[0]["content"] == "What should I study today?"
    assert reloaded[1]["role"] == "assistant"

    # 4. Clear memory
    clear_chat_history(filepath=cf)
    assert load_chat_history(filepath=cf) == []
