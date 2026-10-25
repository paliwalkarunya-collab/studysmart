"""StudySprint — High-End Web Experience Server.

Ultra-fast, zero-dependency multithreaded HTTP server serving the Awwwards-tier
StudySprint interface and REST API. Integrates directly with existing analytical,
storage, and scheduling modules.
"""

import os
import sys
import json
import re
import mimetypes
import urllib.request
import urllib.error
from urllib.parse import urlparse, parse_qs
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from datetime import date, datetime

# Ensure project root is in sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from storage import (
    load_settings,
    save_settings,
    load_subjects,
    add_subject,
    update_subject,
    delete_subject,
    load_tasks,
    save_tasks,
    add_task,
    update_task,
    complete_task,
    reopen_task,
    delete_task,
    seed_sample_data,
    reset_to_empty,
    load_chat_history,
    save_chat_history,
    clear_chat_history,
    SUBJECTS_FILE,
    TASKS_FILE,
    SETTINGS_FILE,
    CHAT_HISTORY_FILE
)
from scheduler import generate_study_plan
from analytics import (
    calculate_overall_metrics,
    calculate_subject_analytics,
    calculate_deadline_breakdown,
    generate_automated_insights
)
from utils import (
    calculate_task_priority,
    get_deadline_category,
    generate_recommendation_reason,
    sort_tasks
)

WEB_DIR = os.path.join(BASE_DIR, "web")


def parse_viva_questions():
    """Parses viva_questions.md into structured Q&A items."""
    viva_path = os.path.join(BASE_DIR, "viva_questions.md")
    if not os.path.exists(viva_path):
        return []
    with open(viva_path, "r", encoding="utf-8") as f:
        content = f.read()

    questions = []
    blocks = re.split(r'###\s+Q(\d+):', content)
    for i in range(1, len(blocks), 2):
        q_num = blocks[i].strip()
        body = blocks[i+1].strip()
        # Extract question title & answer
        lines = body.split("\n", 1)
        q_title = lines[0].strip()
        ans_text = ""
        if len(lines) > 1:
            ans_part = lines[1].strip()
            # Remove leading **Answer:**
            ans_part = re.sub(r'^\*\*Answer:\*\*\s*', '', ans_part)
            # Remove trailing horizontal rule
            ans_part = re.sub(r'\n---\s*$', '', ans_part).strip()
            ans_text = ans_part
        questions.append({
            "id": int(q_num),
            "number": f"Q{q_num}",
            "question": q_title,
            "answer": ans_text
        })
    return questions


def _load_env_file():
    """Loads environment variables from local .env file if present."""
    env_file = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v = v.strip().strip('"').strip("'")
                        if k and k not in os.environ:
                            os.environ[k] = v
        except Exception:
            pass

_load_env_file()

DEFAULT_BACKEND_GROQ_KEY = os.environ.get("GROQ_API_KEY", "").strip()


def call_groq_api(api_key: str, model: str, user_message: str, history: list) -> tuple:
    """Calls Groq Cloud API with full conversation memory and live student workspace context."""
    if not api_key:
        settings_temp = load_settings()
        api_key = (DEFAULT_BACKEND_GROQ_KEY or settings_temp.get("groq_api_key") or "").strip()

    cur_date = date.today().isoformat()
    subjects = load_subjects()
    tasks = load_tasks()
    settings = load_settings()
    daily_cap = settings.get("daily_study_hours", 4.0)
    semester = settings.get("semester", "Semester 4 - B.Tech CSE")

    pending_tasks = [t for t in tasks if t.get("status") == "pending"]
    completed_tasks = [t for t in tasks if t.get("status") == "completed"]

    total_tasks = len(tasks)
    num_completed = len(completed_tasks)
    num_pending = len(pending_tasks)
    completion_rate = round((num_completed / total_tasks * 100), 1) if total_tasks > 0 else 0.0
    total_pending_hours = sum(float(t.get("remaining_hours", 0) or 0) for t in pending_tasks)

    # Subject workload & prep gap calculation
    sub_workload = {}
    sub_prep_gaps = {}
    for t in pending_tasks:
        sname = t.get("subject_name", "General")
        sub_workload[sname] = sub_workload.get(sname, 0.0) + float(t.get("remaining_hours", 0) or 0)
        prep = float(t.get("preparation_level", 0) or 0)
        gap = max(0.0, 100.0 - prep)
        sub_prep_gaps.setdefault(sname, []).append(gap)

    highest_workload_sub = max(sub_workload.items(), key=lambda x: x[1])[0] if sub_workload else "None"
    avg_gaps = {s: sum(g)/len(g) for s, g in sub_prep_gaps.items()}
    highest_gap_sub = max(avg_gaps.items(), key=lambda x: x[1])[0] if avg_gaps else "None"

    # Enrolled subjects string
    sub_names = [f"{s.get('name')} ({s.get('subject_id')})" for s in subjects]
    sub_list_str = ", ".join(sub_names) if sub_names else "None enrolled"

    # Sort pending tasks by priority score descending
    sorted_pending = sorted(pending_tasks, key=lambda t: float(t.get("priority_score", 0) or 0), reverse=True)

    today_dt = date.today()
    pending_lines = []
    for t in sorted_pending:
        d_str = t.get("deadline", "")
        days_left_str = "N/A"
        try:
            d_obj = date.fromisoformat(d_str)
            delta = (d_obj - today_dt).days
            if delta < 0:
                days_left_str = f"OVERDUE by {-delta}d"
            elif delta == 0:
                days_left_str = "DUE TODAY"
            else:
                days_left_str = f"{delta}d left"
        except Exception:
            pass
        prep_gap = round(max(0.0, 100.0 - float(t.get("preparation_level", 0) or 0)), 1)
        score = round(float(t.get("priority_score", 0) or 0), 1)
        pending_lines.append(
            f"- [{t.get('task_id')}] '{t.get('title')}' for {t.get('subject_name')} | Type: {t.get('task_type')} | Due: {d_str} ({days_left_str}) | Remaining: {t.get('remaining_hours')}h | Difficulty: {t.get('difficulty')}/5 | Prep Gap: {prep_gap}% | Priority Score: {score}"
        )
    pending_str = "\n".join(pending_lines) if pending_lines else "No pending tasks."

    system_prompt = f"""You are StudySprint AI, the intelligent, dedicated academic copilot embedded directly into the StudySprint student productivity platform.

Student Academic State:
- Academic Program: {semester}
- Current Date: {cur_date}
- Enrolled Subjects: {sub_list_str}
- Task Status: {total_tasks} total tasks ({num_completed} completed, {num_pending} pending, {completion_rate}% completion rate)
- Total Work Remaining: {round(total_pending_hours, 1)} hours
- Daily Available Study Capacity: {daily_cap} hours/day
- Subject with Highest Workload: {highest_workload_sub} ({round(sub_workload.get(highest_workload_sub, 0), 1)}h pending)
- Subject Needing Most Attention (Largest Prep Gap): {highest_gap_sub}
- Priority Algorithm (Option A): Priority Score = 0.30*U + 0.20*D + 0.20*G + 0.30*P
  (U = Urgency from deadline, D = Difficulty 1-5, G = Prep Gap 0-100%, P = Personal Priority 1-5)

Pending Academic Tasks (Ranked by Option A Priority Score):
{pending_str}

Behavioral Directives:
1. Ground every recommendation strictly in the student's actual tasks, numbers, and deadlines above. Never hallucinate or invent assignments.
2. If the student asks what to study today/next: recommend tasks according to their Priority Score and daily capacity limit ({daily_cap}h/day).
3. If the student asks for a 2-hour plan or time allocation: suggest specific tasks broken into 25-minute Pomodoro or 45-minute blocks.
4. When recommending tasks, include a structured card block in this exact markdown format:
:::task-card
Title: [Exact Task Title]
Subject: [Subject Name]
Deadline: [Deadline date and days remaining]
Remaining: [Remaining hours]h | Priority Score: [Score]
Action: [Specific 1-sentence recommended action]
:::
5. If the student has zero tasks pending, celebrate their completion and guide them to add their next coursework in Subjects or Task Queue.
6. For general conceptual or exam questions, provide concise, high-yield college-level explanations.
7. Tone: Encouraging, efficient, organized, and scientifically sound."""

    # Build messages with memory
    messages = [{"role": "system", "content": system_prompt}]
    for turn in history[-14:]:
        r = turn.get("role")
        c = turn.get("content")
        if r in ["user", "assistant"] and c:
            messages.append({"role": r, "content": str(c)})

    messages.append({"role": "user", "content": user_message})

    # Default to qwen/qwen3.8-27b which is available on this Groq key
    active_model = model if model and "llama" not in model.lower() else (model or "qwen/qwen3.8-27b")

    payload = {
        "model": active_model,
        "messages": messages,
        "temperature": 0.6,
        "max_tokens": 1024
    }

    req_data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=req_data,
        headers={
            "Authorization": f"Bearer {api_key.strip()}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp_body = resp.read().decode("utf-8")
            res_json = json.loads(resp_body)
            reply = res_json["choices"][0]["message"]["content"]
            return True, reply
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(err_body)
            msg = err_json.get("error", {}).get("message", err_body)
        except Exception:
            msg = err_body

        # If chosen model returned 404 or decommissioned, retry with qwen/qwen3.8-27b
        if (e.code == 404 or "decommissioned" in err_body or "does not exist" in err_body) and active_model != "qwen/qwen3.8-27b":
            try:
                payload["model"] = "qwen/qwen3.8-27b"
                retry_req = urllib.request.Request(
                    "https://api.groq.com/openai/v1/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key.strip()}",
                        "Content-Type": "application/json",
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    }
                )
                with urllib.request.urlopen(retry_req, timeout=30) as retry_resp:
                    retry_json = json.loads(retry_resp.read().decode("utf-8"))
                    return True, retry_json["choices"][0]["message"]["content"]
            except Exception:
                pass

        return False, f"Groq API Error ({e.code}): {msg}"
    except urllib.error.URLError as e:
        return False, f"Network connection error: {str(e.reason)}"
    except Exception as e:
        return False, f"Error calling Groq API: {str(e)}"


class StudySprintHandler(BaseHTTPRequestHandler):
    server_version = "StudySprint/2.0"

    def _send_json(self, data, status=200):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, message, status=400):
        self._send_json({"success": False, "error": message}, status=status)

    def _read_json(self):
        content_len = int(self.headers.get("Content-Length", 0))
        if content_len == 0:
            return {}
        raw = self.rfile.read(content_len).decode("utf-8")
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        if not path:
            path = "/"

        # ------------------- API ROUTES -------------------
        if path == "/api/bootstrap":
            cur_date = date.today()
            settings = load_settings()
            subjects = load_subjects()
            tasks = load_tasks(reference_date=cur_date)

            metrics = calculate_overall_metrics(tasks, reference_date=cur_date)
            sub_analytics = calculate_subject_analytics(tasks, subjects, reference_date=cur_date).to_dict(orient="records")
            deadline_breakdown = calculate_deadline_breakdown(tasks, reference_date=cur_date)
            insights = generate_automated_insights(tasks, subjects, reference_date=cur_date)

            # Study Plan
            daily_hours = float(settings.get("daily_study_hours", 4.0))
            horizon_days = int(settings.get("planning_horizon_days", 7))
            study_plan = generate_study_plan(tasks, daily_hours=daily_hours, horizon_days=horizon_days, reference_date=cur_date)

            self._send_json({
                "success": True,
                "date": cur_date.isoformat(),
                "settings": settings,
                "subjects": subjects,
                "tasks": tasks,
                "metrics": metrics,
                "subject_analytics": sub_analytics,
                "deadline_breakdown": deadline_breakdown,
                "insights": insights,
                "study_plan": study_plan
            })
            return

        if path == "/api/viva":
            viva = parse_viva_questions()
            self._send_json({"success": True, "questions": viva})
            return

        if path == "/api/health":
            self._send_json({"status": "healthy", "service": "StudySprint Vanguard"})
            return

        if path == "/api/chat/history":
            history = load_chat_history()
            self._send_json({"success": True, "history": history})
            return

        # ------------------- STATIC ASSET SERVING -------------------
        # Normalize relative path to web directory
        rel_path = parsed.path.lstrip("/")
        if not rel_path or rel_path == "index.html":
            file_path = os.path.join(WEB_DIR, "index.html")
        else:
            file_path = os.path.join(WEB_DIR, rel_path.replace("/", os.sep))

        if os.path.exists(file_path) and os.path.isfile(file_path):
            content_type, _ = mimetypes.guess_type(file_path)
            if file_path.endswith(".js"):
                content_type = "application/javascript"
            elif file_path.endswith(".css"):
                content_type = "text/css"
            elif file_path.endswith(".svg"):
                content_type = "image/svg+xml"
            elif file_path.endswith(".html"):
                content_type = "text/html; charset=utf-8"

            try:
                with open(file_path, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", content_type or "application/octet-stream")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(content)
                return
            except Exception as e:
                self._send_error(f"Error reading file: {str(e)}", 500)
                return

        # Fallback to index.html for SPA client-side routes
        index_file = os.path.join(WEB_DIR, "index.html")
        if os.path.exists(index_file):
            with open(index_file, "rb") as f:
                content = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        body = self._read_json()
        cur_date = date.today()

        # Add Task
        if path == "/api/tasks":
            subject_id = body.get("subject_id", "")
            subjects = load_subjects()
            sub_map = {s["subject_id"]: s["name"] for s in subjects}
            subject_name = sub_map.get(subject_id, body.get("subject_name", ""))

            ok, msg, new_task = add_task(
                subject_id=subject_id,
                subject_name=subject_name,
                title=body.get("title", ""),
                task_type=body.get("task_type", "Assignment"),
                deadline=body.get("deadline", cur_date.isoformat()),
                personal_priority=int(body.get("personal_priority", 3)),
                difficulty=int(body.get("difficulty", 3)),
                preparation_level=float(body.get("preparation_level", 50.0)),
                estimated_hours=float(body.get("estimated_hours", 2.0)),
                description=body.get("description", ""),
                reference_date=cur_date
            )
            if ok:
                self._send_json({"success": True, "message": msg, "task": new_task}, 201)
            else:
                self._send_error(msg, 400)
            return

        # Complete Task: /api/tasks/{task_id}/complete
        m_comp = re.match(r"^/api/tasks/([^/]+)/complete$", path)
        if m_comp:
            task_id = m_comp.group(1)
            ok, msg = complete_task(task_id, reference_date=cur_date)
            if ok:
                self._send_json({"success": True, "message": msg})
            else:
                self._send_error(msg, 404)
            return

        # Reopen Task: /api/tasks/{task_id}/reopen
        m_reopen = re.match(r"^/api/tasks/([^/]+)/reopen$", path)
        if m_reopen:
            task_id = m_reopen.group(1)
            ok, msg = reopen_task(task_id, reference_date=cur_date)
            if ok:
                self._send_json({"success": True, "message": msg})
            else:
                self._send_error(msg, 404)
            return

        # Add Subject: /api/subjects
        if path == "/api/subjects":
            ok, msg, new_sub = add_subject(
                name=body.get("name", ""),
                description=body.get("description", ""),
                color=body.get("color", "#2563EB"),
                icon=body.get("icon", "📚")
            )
            if ok:
                self._send_json({"success": True, "message": msg, "subject": new_sub}, 201)
            else:
                self._send_error(msg, 400)
            return

        # Save Settings: /api/settings
        if path == "/api/settings":
            current = load_settings()
            current.update(body)
            save_settings(current)
            self._send_json({"success": True, "message": "Settings updated.", "settings": current})
            return

        # Seed Sample Data: /api/seed
        if path == "/api/seed":
            ok, msg = seed_sample_data(force=True)
            self._send_json({"success": ok, "message": msg})
            return

        # Reset to Empty: /api/reset
        if path == "/api/reset":
            reset_to_empty()
            self._send_json({"success": True, "message": "Workspace reset to empty state."})
            return

        # Chatbot: /api/chat
        if path == "/api/chat":
            user_msg = str(body.get("message", "")).strip()
            if not user_msg:
                self._send_error("Message cannot be empty.", 400)
                return

            api_key = (DEFAULT_BACKEND_GROQ_KEY or settings.get("groq_api_key") or body.get("groq_api_key") or "").strip()
            model = body.get("model") or settings.get("chat_model") or "qwen/qwen3.8-27b"

            history = load_chat_history()
            ok, reply = call_groq_api(api_key=api_key, model=model, user_message=user_msg, history=history)
            if not ok:
                self._send_json({
                    "success": False,
                    "error": "StudySprint AI is currently busy or unable to reach Groq Cloud. Please retry in a few moments.",
                    "details": reply
                }, 502)
                return

            # Append to preserved memory
            history.append({"role": "user", "content": user_msg, "timestamp": datetime.now().isoformat()})
            history.append({"role": "assistant", "content": reply, "timestamp": datetime.now().isoformat()})
            save_chat_history(history)

            self._send_json({"success": True, "reply": reply, "history": history})
            return

        self._send_error("Route not found", 404)

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        body = self._read_json()
        cur_date = date.today()

        # Update Task: /api/tasks/{task_id}
        m_task = re.match(r"^/api/tasks/([^/]+)$", path)
        if m_task:
            task_id = m_task.group(1)
            subject_id = body.get("subject_id", "")
            subjects = load_subjects()
            sub_map = {s["subject_id"]: s["name"] for s in subjects}
            subject_name = sub_map.get(subject_id, body.get("subject_name", ""))

            ok, msg, updated = update_task(
                task_id=task_id,
                subject_id=subject_id,
                subject_name=subject_name,
                title=body.get("title", ""),
                task_type=body.get("task_type", "Assignment"),
                deadline=body.get("deadline", cur_date.isoformat()),
                personal_priority=int(body.get("personal_priority", 3)),
                difficulty=int(body.get("difficulty", 3)),
                preparation_level=float(body.get("preparation_level", 50.0)),
                estimated_hours=float(body.get("estimated_hours", 2.0)),
                description=body.get("description", ""),
                remaining_hours=float(body["remaining_hours"]) if "remaining_hours" in body and body["remaining_hours"] != "" else None,
                status=body.get("status"),
                reference_date=cur_date
            )
            if ok:
                self._send_json({"success": True, "message": msg, "task": updated})
            else:
                self._send_error(msg, 400)
            return

        # Update Subject: /api/subjects/{subject_id}
        m_sub = re.match(r"^/api/subjects/([^/]+)$", path)
        if m_sub:
            subject_id = m_sub.group(1)
            ok, msg = update_subject(
                subject_id=subject_id,
                name=body.get("name", ""),
                description=body.get("description", ""),
                color=body.get("color", "#2563EB"),
                icon=body.get("icon", "📚")
            )
            if ok:
                self._send_json({"success": True, "message": msg})
            else:
                self._send_error(msg, 400)
            return

        self._send_error("Route not found", 404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        params = parse_qs(parsed.query)

        # Delete Task: /api/tasks/{task_id}
        m_task = re.match(r"^/api/tasks/([^/]+)$", path)
        if m_task:
            task_id = m_task.group(1)
            ok, msg = delete_task(task_id)
            if ok:
                self._send_json({"success": True, "message": msg})
            else:
                self._send_error(msg, 404)
            return

        # Delete Subject: /api/subjects/{subject_id}
        m_sub = re.match(r"^/api/subjects/([^/]+)$", path)
        if m_sub:
            subject_id = m_sub.group(1)
            force = params.get("force", ["false"])[0].lower() in ["true", "1", "yes"]
            ok, msg = delete_subject(subject_id, force=force)
            if ok:
                self._send_json({"success": True, "message": msg})
            else:
                self._send_error(msg, 400)
            return

        # Clear Chat History: /api/chat/history
        if path == "/api/chat/history":
            clear_chat_history()
            self._send_json({"success": True, "message": "Conversation memory cleared."})
            return

        self._send_error("Route not found", 404)

    def log_message(self, format, *args):
        # Clean terminal logging
        sys.stderr.write(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]} {args[1]} -> {args[2]}\n")


def run_server(port=5000, host="127.0.0.1"):
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    server_address = (host, port)
    httpd = ThreadingHTTPServer(server_address, StudySprintHandler)
    print(f"\n[StudySprint] Modern UI Server Running at: http://{host}:{port}")
    print(f"[StudySprint] Press Ctrl + C to stop the server.\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server cleanly...")
        httpd.server_close()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    run_server(port=port)
