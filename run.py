"""StudySprint — One-Command High-End UI Launcher.

Starts the Vanguard Web Server and opens the application in your default browser.
Run:
    python run.py
"""

import sys
import os
import subprocess
import webbrowser
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

PORT = 5000
HOST = "127.0.0.1"
URL = f"http://{HOST}:{PORT}"


def _find_venv_python(base_dir=BASE_DIR):
    """Returns path to the local .venv Python interpreter if present."""
    candidates = [
        os.path.join(base_dir, ".venv", "Scripts", "python.exe"),
        os.path.join(base_dir, ".venv", "bin", "python"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def _can_import_playwright():
    """Returns True if playwright can be imported in the active interpreter."""
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


def _maybe_reexec_in_venv():
    """Re-executes run.py under .venv Python when playwright is missing globally."""
    if os.environ.get("STUDYSPRINT_REEXEC") == "1":
        return
    if _can_import_playwright():
        return

    venv_python = _find_venv_python(BASE_DIR)
    if not venv_python:
        return

    try:
        current_exe = os.path.normcase(os.path.realpath(sys.executable))
        target_exe = os.path.normcase(os.path.realpath(venv_python))
    except OSError:
        current_exe = os.path.normcase(os.path.abspath(sys.executable))
        target_exe = os.path.normcase(os.path.abspath(venv_python))

    if current_exe == target_exe:
        return

    print(f"[StudySprint] Playwright missing in global Python; switching to {venv_python}...", flush=True)
    env = os.environ.copy()
    env["STUDYSPRINT_REEXEC"] = "1"
    cmd = [venv_python, os.path.abspath(__file__), *sys.argv[1:]]

    if sys.platform.startswith("win"):
        proc = subprocess.Popen(cmd, env=env)
        try:
            rc = proc.wait()
        except KeyboardInterrupt:
            try:
                rc = proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                rc = proc.wait()
        raise SystemExit(rc)

    os.execve(venv_python, cmd, env)


def open_browser():
    time.sleep(0.8)
    print(f"[StudySprint] Opening {URL} in your default browser...")
    webbrowser.open(URL)


def main():
    _maybe_reexec_in_venv()

    from server import run_server

    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    print("=" * 64)
    print(" [StudySprint] Vanguard Modern Academic Platform")
    print("=" * 64)
    print(f" Serving at: {URL}")
    print(" Press Ctrl + C to stop the server.\n")

    # Launch browser in a background thread
    threading.Thread(target=open_browser, daemon=True).start()

    # Run HTTP server
    run_server(port=PORT, host=HOST)


if __name__ == "__main__":
    main()
