"""
Automated unit and integration tests for the Smart Bot Groq API integration and Chat Memory.
Validates:
1. call_groq_api handles missing or invalid API keys gracefully.
2. call_groq_api passes system context with live student tasks and subjects.
3. Server handlers GET /api/chat/history, POST /api/chat, and DELETE /api/chat/history.
4. Preserved conversation memory survives across multiple conversation turns.
"""

import json
import pytest
from unittest.mock import patch, MagicMock
import urllib.error

import storage
from server import call_groq_api, StudySprintHandler


def test_call_groq_api_missing_key(monkeypatch):
    import server
    monkeypatch.setattr(server, "DEFAULT_BACKEND_GROQ_KEY", "")
    monkeypatch.setattr(storage, "load_settings", lambda *args, **kwargs: {})
    success, reply = call_groq_api("", "llama-3.3-70b-versatile", "Hello", [])
    assert success is False
    assert "error" in reply.lower() or "network" in reply.lower()


def test_call_groq_api_mock_success(monkeypatch, tmp_path):
    # Mock workspace data
    workspace = str(tmp_path)
    monkeypatch.setattr(storage, "WORKSPACE_DIR", workspace)
    monkeypatch.setattr(storage, "SUBJECTS_FILE", f"{workspace}/subjects.csv")
    monkeypatch.setattr(storage, "TASKS_FILE", f"{workspace}/tasks.csv")
    monkeypatch.setattr(storage, "SETTINGS_FILE", f"{workspace}/settings.json")

    storage.save_settings({"daily_study_hours": 5.0, "semester": "Semester 4"})
    storage.save_subjects([{"subject_id": "CS101", "name": "Intro to CS", "color": "#6366f1"}])
    storage.save_tasks([
        {
            "task_id": "T001",
            "subject_id": "CS101",
            "subject_name": "Intro to CS",
            "title": "Algorithms Lab",
            "task_type": "Assignment",
            "deadline": "2026-11-01",
            "status": "pending",
            "remaining_hours": 3.0,
            "priority_score": 85.5
        }
    ])

    fake_response = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "Hello student! I see you have an Algorithms Lab due on 2026-11-01."
                }
            }
        ]
    }

    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_response).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
        ok, reply = call_groq_api("gsk_fakekey123", "llama-3.3-70b-versatile", "What should I do?", [])
        assert ok is True
        assert "Algorithms Lab" in reply

        # Check request sent to Groq
        call_args = mock_urlopen.call_args[0]
        req = call_args[0]
        assert req.full_url == "https://api.groq.com/openai/v1/chat/completions"
        assert req.headers["Authorization"] == "Bearer gsk_fakekey123"

        body = json.loads(req.data.decode("utf-8"))
        assert len(body["messages"]) >= 2
        system_content = body["messages"][0]["content"]
        assert "Intro to CS" in system_content
        assert "Algorithms Lab" in system_content
        assert "Priority Score:" in system_content


def test_call_groq_api_handles_groq_http_error():
    fake_http_error = urllib.error.HTTPError(
        url="https://api.groq.com/openai/v1/chat/completions",
        code=401,
        msg="Unauthorized",
        hdrs={},
        fp=MagicMock(read=lambda: b'{"error":{"message":"Invalid API Key provided."}}')
    )

    with patch("urllib.request.urlopen", side_effect=fake_http_error):
        ok, msg = call_groq_api("invalid_key", "llama-3.3-70b-versatile", "Hello", [])
        assert ok is False
        assert "401" in msg
        assert "Invalid API Key provided" in msg


def test_chat_memory_multi_turn_persistence(tmp_path, monkeypatch):
    cf = str(tmp_path / "chat_history.json")
    monkeypatch.setattr(storage, "CHAT_HISTORY_FILE", cf)

    # Initial history is empty
    assert storage.load_chat_history() == []

    # Turn 1
    t1 = [
        {"role": "user", "content": "Hello, my name is Alex.", "timestamp": "2026-10-25T18:00:00"},
        {"role": "assistant", "content": "Hi Alex! How can I help with your studies today?", "timestamp": "2026-10-25T18:00:02"}
    ]
    storage.save_chat_history(t1)

    hist = storage.load_chat_history()
    assert len(hist) == 2
    assert hist[0]["content"] == "Hello, my name is Alex."

    # Turn 2 appended
    t2 = hist + [
        {"role": "user", "content": "What is my name?", "timestamp": "2026-10-25T18:01:00"},
        {"role": "assistant", "content": "Your name is Alex!", "timestamp": "2026-10-25T18:01:03"}
    ]
    storage.save_chat_history(t2)

    hist2 = storage.load_chat_history()
    assert len(hist2) == 4
    assert hist2[2]["content"] == "What is my name?"
    assert hist2[3]["content"] == "Your name is Alex!"

    # Clear chat
    storage.clear_chat_history()
    assert storage.load_chat_history() == []


def test_http_chat_endpoints(tmp_path, monkeypatch):
    import threading
    import time
    from http.server import HTTPServer

    cf = str(tmp_path / "chat_history.json")
    monkeypatch.setattr(storage, "CHAT_HISTORY_FILE", cf)

    # Start test server on random port
    server = HTTPServer(("127.0.0.1", 0), StudySprintHandler)
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    time.sleep(0.1)

    try:
        # 1. GET /api/chat/history when empty
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/chat/history")
        with urllib.request.urlopen(req) as r:
            assert r.status == 200
            data = json.loads(r.read().decode())
            assert data["history"] == []

        # 2. POST /api/chat with empty message returns 400
        post_data = json.dumps({"message": "   "}).encode()
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/chat",
            data=post_data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req2)
        assert exc_info.value.code == 400

        # 3. Save a message and verify GET returns it
        storage.save_chat_history([{"role": "user", "content": "Test turn", "timestamp": "2026-10-25T18:00:00"}])
        with urllib.request.urlopen(req) as r:
            assert r.status == 200
            data = json.loads(r.read().decode())
            assert len(data["history"]) == 1

        # 4. DELETE /api/chat/history clears it
        del_req = urllib.request.Request(f"http://127.0.0.1:{port}/api/chat/history", method="DELETE")
        with urllib.request.urlopen(del_req) as r_del:
            assert r_del.status == 200
            res = json.loads(r_del.read().decode())
            assert res["success"] is True

        # Verify empty again
        with urllib.request.urlopen(req) as r:
            data = json.loads(r.read().decode())
            assert len(data["history"]) == 0
    finally:
        server.shutdown()

