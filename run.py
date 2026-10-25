"""StudySprint — One-Command High-End UI Launcher.

Starts the Vanguard Web Server and opens the application in your default browser.
Run:
    python run.py
"""

import sys
import os
import webbrowser
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from server import run_server

PORT = 5000
HOST = "127.0.0.1"
URL = f"http://{HOST}:{PORT}"


def open_browser():
    time.sleep(0.8)
    print(f"[StudySprint] Opening {URL} in your default browser...")
    webbrowser.open(URL)


def main():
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
