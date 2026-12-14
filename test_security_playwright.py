"""
Non-destructive Playwright security test suite for StudySprint.

Covers:
1. Unauthenticated access rejection (401/403) on /api/push, /api/solve, /api/ai, /api/sync.
2. Rejection of forged user_id payloads, invalid JWTs, and bad webhook secrets.
3. DOM XSS escaping & URL sanitization for task titles, descriptions, and external URLs
   using an isolated local test server (zero production mutation).
4. HTTP security headers verification (CSP, X-Frame-Options, X-Content-Type-Options,
   Referrer-Policy, Strict-Transport-Security).
"""

import os
import re
import socket
import threading
import time
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

import pytest
from playwright.sync_api import sync_playwright

import storage
from server import StudySprintHandler


LIVE_BASE_URL = os.environ.get("STUDYSPRINT_BASE_URL", "https://studysmart-dfn.pages.dev").rstrip("/")
STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: https:; "
    "connect-src 'self' https://ijzklsflxcwjvwjbpvcn.supabase.co wss://ijzklsflxcwjvwjbpvcn.supabase.co https://cdn.jsdelivr.net; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none';"
)


@pytest.fixture(scope="module")
def playwright_instance():
    with sync_playwright() as p:
        yield p


@pytest.fixture
def isolated_local_app(tmp_path, monkeypatch):
    """Spins up an isolated StudySprint local server backed by tmp_path."""
    workspace = str(tmp_path)
    monkeypatch.setattr(storage, "WORKSPACE_DIR", workspace)
    monkeypatch.setattr(storage, "SUBJECTS_FILE", os.path.join(workspace, "subjects.csv"))
    monkeypatch.setattr(storage, "TASKS_FILE", os.path.join(workspace, "tasks.csv"))
    monkeypatch.setattr(storage, "SETTINGS_FILE", os.path.join(workspace, "settings.json"))
    monkeypatch.setattr(storage, "CHAT_HISTORY_FILE", os.path.join(workspace, "chat_history.json"))

    storage.save_settings({"daily_study_hours": 4.0, "planning_horizon_days": 7})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), StudySprintHandler)
    port = srv.server_port
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.1)

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_api_routes_reject_unauthenticated_requests(playwright_instance):
    """All protected Cloudflare Pages API routes must reject unauthenticated POSTs with 401/403."""
    api = playwright_instance.request.new_context(base_url=LIVE_BASE_URL)
    try:
        routes_and_bodies = [
            ("/api/push", {"action": "test"}),
            ("/api/solve", {"task_id": "00000000-0000-0000-0000-000000000000"}),
            ("/api/ai", {"mode": "chat", "message": "hello"}),
            ("/api/sync", {"action": "sync"}),
        ]
        for path, payload in routes_and_bodies:
            resp = api.post(path, data=payload)
            assert resp.status in (401, 403), (
                f"{path} allowed unauthenticated request (HTTP {resp.status})"
            )
            body = resp.json()
            assert body.get("success") is False or body.get("ok") is False
    finally:
        api.dispose()


def test_api_routes_reject_forged_tokens_and_bad_webhook_secrets(playwright_instance):
    """Forged user_id, invalid Bearer tokens, and wrong X-Push-Secret values must be rejected."""
    api = playwright_instance.request.new_context(base_url=LIVE_BASE_URL)
    forged_uid = "00000000-0000-0000-0000-000000000001"
    try:
        # Bad webhook secret + forged user_id on /api/push
        push_resp = api.post(
            "/api/push",
            headers={"X-Push-Secret": "invalid-webhook-secret-test"},
            data={"user_id": forged_uid, "title": "Spoofed"},
        )
        assert push_resp.status in (401, 403), f"/api/push accepted bad secret: HTTP {push_resp.status}"

        # Forged JWT + forged user_id across JWT-protected routes
        for path, payload in [
            ("/api/push", {"user_id": forged_uid, "action": "test"}),
            ("/api/solve", {"task_id": "00000000-0000-0000-0000-000000000000", "user_id": forged_uid}),
            ("/api/ai", {"mode": "chat", "message": "hi", "context": {"user_id": forged_uid, "tasks": []}}),
            ("/api/sync", {"action": "sync", "user_id": forged_uid}),
        ]:
            resp = api.post(
                path,
                headers={"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmb3JnZWQifQ.invalid"},
                data=payload,
            )
            assert resp.status in (401, 403), (
                f"{path} accepted forged JWT (HTTP {resp.status})"
            )
    finally:
        api.dispose()


def test_xss_payloads_in_tasks_are_escaped_and_never_execute(playwright_instance, isolated_local_app):
    """XSS payloads in task titles/descriptions/subject colors and dangerous URLs must be escaped and inert."""
    ok, _, sub = storage.add_subject(
        "Security Test Subject",
        description="<b>desc</b>",
        color='#3B82F6" onmouseover="window.__xssDetected=true',
    )
    assert ok

    xss_payloads = [
        '<script>window.__xssDetected = true; alert("xss")</script>',
        '<img src="x" onerror="window.__xssDetected = true; alert(1)">',
        '"><svg onload="window.__xssDetected = true">',
    ]
    due = (date.today() + timedelta(days=1)).isoformat()

    for idx, payload in enumerate(xss_payloads):
        added_ok, _, _ = storage.add_task(
            subject_id=sub["subject_id"],
            subject_name=sub["name"],
            title=f"Task {idx}: {payload}",
            task_type="Assignment",
            deadline=due,
            personal_priority=5,
            difficulty=4,
            preparation_level=10.0,
            estimated_hours=2.0,
            description=f"Desc: {payload}",
        )
        assert added_ok

    browser = playwright_instance.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()
    csp_errors = []

    try:
        page.on(
            "console",
            lambda msg: csp_errors.append(msg.text)
            if "content security policy" in msg.text.lower()
            else None,
        )

        # Serve isolated responses with the strict CSP header from web/_headers
        def handle_local_routes(route):
            url = route.request.url
            if url.endswith("/js/config.js"):
                route.fulfill(
                    status=200,
                    content_type="application/javascript",
                    headers={"Content-Security-Policy": STRICT_CSP},
                    body="window.STUDYSPRINT_CONFIG = { SUPABASE_URL: '', SUPABASE_PUBLISHABLE_KEY: '' };",
                )
                return
            if url.startswith(isolated_local_app):
                resp = route.fetch()
                headers = dict(resp.headers)
                if "text/html" in headers.get("content-type", ""):
                    headers["Content-Security-Policy"] = STRICT_CSP
                route.fulfill(response=resp, headers=headers)
                return
            route.continue_()

        page.route("**/*", handle_local_routes)

        # Monitor XSS execution per playwright-best-practices/testing-patterns/security-testing.md
        page.add_init_script(
            """
            window.__xssDetected = false;
            window.alert = () => { window.__xssDetected = true; };
            window.confirm = () => { window.__xssDetected = true; return false; };
            window.prompt = () => { window.__xssDetected = true; return null; };
            """
        )

        page.goto(isolated_local_app, wait_until="networkidle")

        # Exercise delegated buttons across Dashboard, Tasks, Modals, Focus Timer, Subjects, and Scheduler under strict CSP
        page.locator('.nav-tab[data-tab="tasks"]').click()
        page.locator('[data-folder-id]').first.click()
        page.locator('.task-title-clickable').first.click()
        page.locator('#modal-task-detail [data-action="close-modal"]').click()
        page.locator('#tab-tasks [data-action="open-score-explain"]').first.click()
        page.locator('#modal-score-explain .modal-close-btn').click()
        page.locator('#tab-tasks [data-action="open-focus-timer"]').first.click()
        page.locator('#focus-close-btn').click()
        page.locator('#btn-tasks-mode-list').click()
        page.locator('.nav-tab[data-tab="subjects"]').click()
        page.locator('.nav-tab[data-tab="scheduler"]').click()

        assert csp_errors == [], f"Strict CSP blocked legitimate app actions: {csp_errors}"

        xss_detected = page.evaluate("() => window.__xssDetected")
        assert xss_detected is False, "XSS payload executed in browser context!"

        html = page.content()
        assert '<script>window.__xssDetected' not in html
        assert '<img src="x" onerror=' not in html
        assert '<svg onload=' not in html
        assert 'onmouseover="window.__xssDetected' not in html

        # Verify dangerous URI schemes are stripped by URL sanitizer
        bad_urls = [
            "javascript:alert(1)",
            "JAVASCRIPT:window.__xssDetected=true",
            "data:text/html,<script>alert(1)</script>",
            "vbscript:msgbox(1)",
        ]
        for bad_url in bad_urls:
            sanitized = page.evaluate("(u) => window.app.getSafeExternalUrl(u)", bad_url)
            assert sanitized == "", f"Dangerous URL was not blocked: {bad_url} -> {sanitized}"
    finally:
        context.close()
        browser.close()


def test_local_server_blocks_static_path_traversal(isolated_local_app):
    """Local HTTP server must block ../ traversal attempts outside web/."""
    parsed = urlparse(isolated_local_app)
    with socket.create_connection((parsed.hostname, parsed.port), timeout=5) as sock:
        sock.sendall(b"GET /../.env HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        raw_resp = sock.recv(4096).decode("utf-8", errors="replace")
    assert "HTTP/1.0 403" in raw_resp or "HTTP/1.1 403" in raw_resp, (
        f"Expected 403 for path traversal, got: {raw_resp.splitlines()[0] if raw_resp else raw_resp}"
    )


def test_security_headers_and_cors_on_live_responses(playwright_instance):
    """Verify required defensive HTTP headers and locked-down CORS on live responses."""
    browser = playwright_instance.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()
    api = playwright_instance.request.new_context(base_url=LIVE_BASE_URL)
    try:
        response = page.goto(LIVE_BASE_URL, wait_until="domcontentloaded")
        assert response is not None
        headers = {k.lower(): v for k, v in response.headers.items()}

        assert headers.get("x-content-type-options", "").lower() == "nosniff", (
            "Missing or invalid X-Content-Type-Options: nosniff"
        )
        assert headers.get("referrer-policy"), "Missing Referrer-Policy header"
        assert headers.get("content-security-policy"), "Missing Content-Security-Policy header"
        assert "script-src 'self'" in headers["content-security-policy"]
        assert "'unsafe-inline'" not in headers["content-security-policy"].split("style-src")[0]
        assert re.match(r"^(DENY|SAMEORIGIN)$", headers.get("x-frame-options", ""), re.I), (
            f"Missing or weak X-Frame-Options header: {headers.get('x-frame-options')!r}"
        )
        if LIVE_BASE_URL.startswith("https://"):
            assert headers.get("strict-transport-security"), "Missing Strict-Transport-Security header"

        for api_path in ("/api/ai", "/api/push", "/api/solve", "/api/sync"):
            opt_resp = api.fetch(api_path, method="OPTIONS")
            opt_headers = {k.lower(): v for k, v in opt_resp.headers.items()}
            assert opt_headers.get("access-control-allow-origin") == "https://studysmart-dfn.pages.dev", (
                f"{api_path} has overly permissive CORS: {opt_headers.get('access-control-allow-origin')!r}"
            )
    finally:
        api.dispose()
        context.close()
        browser.close()
