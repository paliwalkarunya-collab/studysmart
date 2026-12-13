"""StudySprint — Google Classroom Headless Sync, AI Estimator & Auto-Sync Daemon.

Provides:
- Lazy Playwright availability inspection and persistent browser context launching
- Resilient Google Classroom due-date parsing
- One-time interactive Classroom sign-in (launch_classroom_login)
- Dual-page headless Classroom assignment scraping (/not-turned-in/all & /missing/all)
- Batch Groq AI assignment difficulty/hours/type estimation with heuristic fallback
- Thread-safe background ClassroomAutoSyncDaemon
"""

import os
import re
import sys
import json
import copy
import math
import time
import shutil
import inspect
import threading
import importlib.util
import urllib.request
import urllib.error
from datetime import datetime, date, timedelta
from typing import Any, Callable, Dict, List, Optional

from storage import (
    WORKSPACE_DIR,
    load_settings,
    save_settings,
    load_tasks,
    upsert_classroom_assignments,
    compute_assignment_external_id,
)

PROFILE_DIR = os.path.join(WORKSPACE_DIR, ".classroom_profile")
CONNECTED_MARKER_NAME = ".connected"
ALLOWED_TASK_TYPES = ("Assignment", "Lab Practical", "Project", "Exam")
DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

_BROWSER_CHECK_LOCK = threading.Lock()
_BROWSER_LOCK = threading.RLock()
_cached_setup_hint: str = ""


def _connected_marker_path(profile_dir: str) -> str:
    return os.path.join(profile_dir, CONNECTED_MARKER_NAME)


def is_profile_connected(profile_dir: str) -> bool:
    """Returns True only when interactive Classroom login wrote the .connected marker."""
    try:
        return os.path.isfile(_connected_marker_path(profile_dir))
    except OSError:
        return False


def _write_connected_marker(profile_dir: str) -> None:
    """Persists the .connected marker after Classroom sign-in is verified."""
    os.makedirs(profile_dir, exist_ok=True)
    marker_path = _connected_marker_path(profile_dir)
    with open(marker_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"connected_at": datetime.now().isoformat()}))
        f.flush()


class PlaywrightSetupError(RuntimeError):
    """Raised when Playwright or its browser binaries are missing or unusable."""

    def __init__(self, message: str, install_hint: str = "playwright install chromium"):
        super().__init__(message)
        self.install_hint = install_hint


def _record_setup_hint(hint: str) -> None:
    global _cached_setup_hint
    with _BROWSER_CHECK_LOCK:
        _cached_setup_hint = hint


def _clear_setup_hint() -> None:
    global _cached_setup_hint
    with _BROWSER_CHECK_LOCK:
        _cached_setup_hint = ""


def _get_cached_setup_hint() -> str:
    with _BROWSER_CHECK_LOCK:
        return _cached_setup_hint


def _is_missing_browser_error(exc: Exception) -> bool:
    msg = str(exc or "").lower()
    markers = (
        "executable doesn't exist",
        "playwright install",
        "no such file or directory",
        "cannot find the file",
        "cannot find chrome",
    )
    return any(m in msg for m in markers)


def _is_profile_lock_error(exc: Exception) -> bool:
    msg = str(exc or "").lower()
    markers = (
        "processsingleton",
        "singletonlock",
        "lockfile",
        "0x20",
        "exitcode=21",
        "exit code 21",
        "already in use",
        "used by another process",
    )
    return any(m in msg for m in markers)


def _get_playwright_browser_cache_dirs(spec: Any) -> List[str]:
    """Determines Playwright browser cache directories honoring PLAYWRIGHT_BROWSERS_PATH."""
    env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    dirs: List[str] = []

    if env_path == "0":
        pkg_roots: List[str] = []
        if spec is not None:
            if getattr(spec, "submodule_search_locations", None):
                pkg_roots.extend(list(spec.submodule_search_locations))
            elif getattr(spec, "origin", None):
                pkg_roots.append(os.path.dirname(spec.origin))
        for root in pkg_roots:
            dirs.append(os.path.join(root, "driver", "package", ".local-browsers"))
            dirs.append(os.path.join(root, ".local-browsers"))
        return dirs

    if env_path:
        dirs.append(env_path)
        return dirs

    if sys.platform.startswith("win"):
        local_app_data = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Local"
        )
        dirs.append(os.path.join(local_app_data, "ms-playwright"))
    elif sys.platform == "darwin":
        dirs.append(os.path.expanduser("~/Library/Caches/ms-playwright"))
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        dirs.append(os.path.join(xdg_cache, "ms-playwright"))

    return dirs


def _has_cached_playwright_chromium(cache_dirs: List[str]) -> bool:
    for d in cache_dirs:
        if not d or not (os.path.exists(d) and os.path.isdir(d)):
            continue
        try:
            for entry in os.listdir(d):
                full_path = os.path.join(d, entry)
                if os.path.exists(full_path) and os.path.isdir(full_path) and (
                    entry.startswith("chromium-") or entry.startswith("chromium_headless_shell-")
                ):
                    return True
        except OSError:
            continue
    return False


def _has_system_chrome() -> bool:
    candidates: List[str] = []
    if sys.platform.startswith("win"):
        for env_var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_var, "")
            if base:
                candidates.append(
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
                )
        candidates.extend(
            [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ]
        )
    elif sys.platform == "darwin":
        candidates.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    else:
        candidates.extend(
            [
                "/usr/bin/google-chrome",
                "/usr/bin/google-chrome-stable",
                "/usr/bin/chromium",
                "/usr/bin/chromium-browser",
            ]
        )
        for cmd in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
            found = shutil.which(cmd)
            if found:
                candidates.append(found)

    return any(p and os.path.exists(p) and os.path.isfile(p) for p in candidates)


def check_playwright_availability() -> Dict[str, Any]:
    """Checks fast filesystem/module indicators for Playwright and browser availability."""
    spec = importlib.util.find_spec("playwright")
    if spec is None:
        return {
            "playwright_ready": False,
            "install_hint": "pip install playwright && playwright install chromium",
        }

    cached_hint = _get_cached_setup_hint()
    if cached_hint:
        if cached_hint.startswith("pip install"):
            _clear_setup_hint()
        else:
            return {"playwright_ready": False, "install_hint": cached_hint}

    cache_dirs = _get_playwright_browser_cache_dirs(spec)
    if _has_cached_playwright_chromium(cache_dirs) or _has_system_chrome():
        return {"playwright_ready": True, "install_hint": ""}

    return {
        "playwright_ready": False,
        "install_hint": "playwright install chromium",
    }


def _import_sync_playwright():
    """Lazily imports sync_playwright so module import never fails without Playwright."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore

        return sync_playwright
    except ImportError as exc:
        hint = "pip install playwright && playwright install chromium"
        _record_setup_hint(hint)
        raise PlaywrightSetupError(
            "Playwright Python package is not installed. Run: pip install playwright && playwright install chromium",
            install_hint=hint,
        ) from exc


def _launch_persistent_context(p: Any, profile_dir: str, headless: bool):
    """Launches a persistent Chromium context using Chrome channel first, then bundled Chromium."""
    os.makedirs(profile_dir, exist_ok=True)
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    launch_kwargs = {
        "user_data_dir": profile_dir,
        "headless": headless,
        "args": launch_args,
        "ignore_default_args": ["--enable-automation"],
        "viewport": {"width": 1280, "height": 860},
        "timeout": 15000,
    }

    try:
        ctx = p.chromium.launch_persistent_context(
            channel="chrome",
            **launch_kwargs,
        )
        _clear_setup_hint()
        return ctx
    except Exception as chrome_exc:
        print(
            f"[ClassroomSync] Chrome channel launch failed ({chrome_exc})",
            file=sys.stderr,
            flush=True,
        )
        if _is_profile_lock_error(chrome_exc):
            raise RuntimeError(
                "Classroom profile is locked by another browser process (ProcessSingleton / lockfile). "
                "Close any open Classroom browser window and retry, or click Disconnect to reset the profile."
            ) from chrome_exc

        print(
            "[ClassroomSync] Falling back to Playwright bundled Chromium...",
            file=sys.stderr,
            flush=True,
        )
        try:
            ctx = p.chromium.launch_persistent_context(**launch_kwargs)
            _clear_setup_hint()
            return ctx
        except Exception as fallback_exc:
            print(
                f"[ClassroomSync] Bundled Chromium launch failed ({fallback_exc})",
                file=sys.stderr,
                flush=True,
            )
            if _is_missing_browser_error(fallback_exc):
                hint = "playwright install chromium"
                _record_setup_hint(hint)
                raise PlaywrightSetupError(
                    "Playwright browser binaries are not installed. Run: playwright install chromium",
                    install_hint=hint,
                ) from fallback_exc
            if _is_profile_lock_error(fallback_exc):
                raise RuntimeError(
                    "Classroom profile is locked by another browser process (ProcessSingleton / lockfile). "
                    "Close any open Classroom browser window and retry, or click Disconnect to reset the profile."
                ) from fallback_exc
            raise


# ==============================================================================
# DATE PARSING
# ==============================================================================

_WEEKDAY_MAP = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}


def _safe_date_construct(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _resolve_yearless_date(month: int, day: int, reference_date: date) -> date:
    """Resolves month/day without year using +-180 day rollover and Feb 29 safety."""
    cand = _safe_date_construct(reference_date.year, month, day)
    if cand is not None:
        diff = (cand - reference_date).days
        if diff < -180:
            target_year = reference_date.year + 1
        elif diff > 180:
            target_year = reference_date.year - 1
        else:
            target_year = reference_date.year

        resolved = _safe_date_construct(target_year, month, day)
        if resolved is not None:
            return resolved
        # Feb 29 target year is not leap: clamp day safely to Feb 28
        return date(target_year, month, min(day, 28))

    # Candidate failed in reference_date.year (e.g., Feb 29 in non-leap year)
    valid_adjacent: List[date] = []
    for y in (reference_date.year - 1, reference_date.year + 1):
        adj = _safe_date_construct(y, month, day)
        if adj is not None:
            valid_adjacent.append(adj)

    if valid_adjacent:
        best = min(valid_adjacent, key=lambda d: abs((d - reference_date).days))
        if abs((best - reference_date).days) <= 185:
            return best

    # Neither adjacent year yields a close leap-day match; resolve with Feb 28 in target year
    clamped_day = 28 if month == 2 and day == 29 else day
    fallback_cand = date(reference_date.year, month, clamped_day)
    diff = (fallback_cand - reference_date).days
    if diff < -180:
        return date(reference_date.year + 1, month, clamped_day)
    if diff > 180:
        return date(reference_date.year - 1, month, clamped_day)
    return fallback_cand


def parse_classroom_due_date(
    due_text: Optional[str],
    reference_date: Optional[date] = None,
) -> str:
    """Parses Google Classroom due date strings into ISO YYYY-MM-DD."""
    if reference_date is None:
        reference_date = date.today()

    default_due = (reference_date + timedelta(days=7)).isoformat()
    if due_text is None:
        return default_due

    text = str(due_text).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return default_due

    # Strip leading "Due " / "Due:" prefix
    text = re.sub(r"^\s*due\s*:?\s*", "", text, flags=re.IGNORECASE).strip()

    # Strip trailing time expressions such as ", 11:59 PM", "at 11:59 PM", ", 23:59"
    text = re.sub(
        r"(?:,?\s*(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?)\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    text = text.rstrip(",").strip()

    if not text:
        return default_due

    lower = text.lower()
    if lower.startswith("posted ") or lower == "posted":
        return default_due
    if lower in {"no due date", "no due time", "none", "n/a", "-"} or "no due" in lower:
        return default_due
    if lower == "today":
        return reference_date.isoformat()
    if lower == "tomorrow":
        return (reference_date + timedelta(days=1)).isoformat()
    if lower == "yesterday":
        return (reference_date - timedelta(days=1)).isoformat()

    # Explicit ISO YYYY-MM-DD
    iso_match = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if iso_match:
        y, m, d = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
        parsed = _safe_date_construct(y, m, d)
        if parsed is not None:
            return parsed.isoformat()

    # Normalize weekday prefixes when followed by another date token (e.g. "Mon, Dec 18")
    cleaned = re.sub(
        r"^(?:mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?),?\s+(?=\d|[a-z]{3,})",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    # Normalize "Sept" -> "Sep" and strip ordinal suffixes ("18th" -> "18")
    cleaned = re.sub(r"\bsept\b", "Sep", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Formats with explicit 4-digit year
    year_formats = (
        "%b %d, %Y",
        "%b %d %Y",
        "%B %d, %Y",
        "%B %d %Y",
        "%d %b %Y",
        "%d %b, %Y",
        "%d %B %Y",
        "%d %B, %Y",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
    )
    for fmt in year_formats:
        try:
            dt = datetime.strptime(cleaned, fmt).date()
            return dt.isoformat()
        except ValueError:
            continue

    # Formats without year (parse via dummy leap year 2000 so Feb 29 succeeds!)
    yearless_formats = (
        "%b %d",
        "%b %d,",
        "%B %d",
        "%B %d,",
        "%d %b",
        "%d %B",
        "%m/%d",
        "%d/%m",
    )
    for fmt in yearless_formats:
        try:
            dt = datetime.strptime(f"{cleaned} 2000", f"{fmt} %Y").date()
            return _resolve_yearless_date(dt.month, dt.day, reference_date).isoformat()
        except ValueError:
            continue

    # Standalone weekday name ("Monday", "Fri", etc.)
    cleaned_lower = cleaned.lower()
    if cleaned_lower in _WEEKDAY_MAP:
        target_wd = _WEEKDAY_MAP[cleaned_lower]
        days_ahead = (target_wd - reference_date.weekday()) % 7 or 7
        return (reference_date + timedelta(days=days_ahead)).isoformat()

    return default_due


# ==============================================================================
# INTERACTIVE LOGIN & HEADLESS SCRAPER
# ==============================================================================

def launch_classroom_login(
    profile_dir: str = PROFILE_DIR,
    timeout_sec: int = 180,
) -> Dict[str, Any]:
    """Opens a visible browser window for 1-time Google Classroom sign-in."""
    try:
        sync_playwright = _import_sync_playwright()
    except PlaywrightSetupError as exc:
        print(f"[ClassroomSync] {exc}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "connected": is_profile_connected(profile_dir),
            "error": str(exc),
            "install_hint": exc.install_hint,
        }

    if not _BROWSER_LOCK.acquire(timeout=10.0):
        err = "Google Classroom browser session is currently busy. Wait a moment and try again."
        print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "connected": is_profile_connected(profile_dir),
            "error": err,
            "install_hint": "",
        }

    try:
        with sync_playwright() as p:
            context = _launch_persistent_context(p, profile_dir, headless=False)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                try:
                    page.goto(
                        "https://classroom.google.com/a/not-turned-in/all",
                        wait_until="domcontentloaded",
                        timeout=30000,
                    )
                except Exception as nav_exc:
                    print(
                        f"[ClassroomSync] Initial login navigation warning: {nav_exc}",
                        file=sys.stderr,
                        flush=True,
                    )

                try:
                    page.bring_to_front()
                except Exception as focus_exc:
                    print(
                        f"[ClassroomSync] Failed to bring login window to front: {focus_exc}",
                        file=sys.stderr,
                        flush=True,
                    )

                deadline = time.monotonic() + max(1, int(timeout_sec))
                stable_hits = 0
                first_match_time: Optional[float] = None

                while time.monotonic() < deadline:
                    try:
                        if not context.pages or page.is_closed():
                            err = "Login window was closed before completing sign-in."
                            print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
                            return {
                                "ok": False,
                                "connected": is_profile_connected(profile_dir),
                                "error": err,
                                "install_hint": "",
                            }

                        current_url = (page.url or "").lower()
                        url_ok = (
                            current_url.startswith("https://classroom.google.com")
                            and "accounts.google.com" not in current_url
                            and "servicelogin" not in current_url
                        )
                        dom_ok = False
                        if url_ok:
                            dom_ok = bool(
                                page.evaluate(
                                    """() => {
                                        const shell = document.querySelector('main, [role="main"], header');
                                        const emailInput = document.querySelector('input[type="email"]');
                                        const loginForm = document.querySelector('form[action*="accounts.google.com"]');
                                        return Boolean(shell) && !emailInput && !loginForm;
                                    }"""
                                )
                            )

                        if url_ok and dom_ok:
                            stable_hits += 1
                            if first_match_time is None:
                                first_match_time = time.monotonic()
                            if stable_hits >= 2 and (time.monotonic() - first_match_time) >= 1.5:
                                page.wait_for_timeout(1500)
                                _write_connected_marker(profile_dir)
                                _clear_setup_hint()
                                return {
                                    "ok": True,
                                    "connected": True,
                                    "error": "",
                                    "install_hint": "",
                                }
                        else:
                            stable_hits = 0
                            first_match_time = None
                    except Exception as poll_exc:
                        err_text = str(poll_exc).lower()
                        if "closed" in err_text or "target page, context or browser has been closed" in err_text:
                            err = "Login window was closed before completing sign-in."
                            print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
                            return {
                                "ok": False,
                                "connected": is_profile_connected(profile_dir),
                                "error": err,
                                "install_hint": "",
                            }
                        stable_hits = 0
                        first_match_time = None

                    time.sleep(1.0)

                err = "Timed out waiting for Google Classroom sign-in (3 minutes)."
                print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
                return {
                    "ok": False,
                    "connected": is_profile_connected(profile_dir),
                    "error": err,
                    "install_hint": "",
                }
            finally:
                try:
                    context.close()
                except Exception as close_exc:
                    print(
                        f"[ClassroomSync] Login browser context close warning: {close_exc}",
                        file=sys.stderr,
                        flush=True,
                    )
    except PlaywrightSetupError as exc:
        print(f"[ClassroomSync] {exc}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "connected": is_profile_connected(profile_dir),
            "error": str(exc),
            "install_hint": exc.install_hint,
        }
    except Exception as exc:
        err_text = str(exc).lower()
        if "closed" in err_text:
            err = "Login window was closed before completing sign-in."
        else:
            err = f"Failed to launch Google Classroom login: {str(exc)}"
        print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "connected": is_profile_connected(profile_dir),
            "error": err,
            "install_hint": "",
        }
    finally:
        _BROWSER_LOCK.release()


def _canonicalize_classroom_url(raw_url: str) -> str:
    url = str(raw_url or "").strip()
    if not url:
        return ""
    if url.startswith("/"):
        return f"https://classroom.google.com{url}"
    return url


def _extract_canonical_external_id(raw_url: str, course_name: str, title: str, deadline: str) -> str:
    url = _canonicalize_classroom_url(raw_url)
    # Match canonical Classroom assignment paths like /c/<cid>/a/<aid> (ignoring /u/<idx>)
    m = re.search(r"(/c/[^/?#]+/a/[^/?#]+)", url)
    if m:
        return m.group(1)
    m_item = re.search(r"(/c/[^/?#]+/(?:sa|details|p)/[^/?#]+)", url)
    if m_item:
        return m_item.group(1)
    return compute_assignment_external_id(course_name, title, deadline, "")


_SCRAPE_EXTRACT_JS = """() => {
    const results = [];
    const seenHref = new Set();

    const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();
    const ICON_WORDS = new Set([
        'assignment',
        'quiz',
        'article',
        'assignment_turned_in',
        'assignment_late',
        'keyboard_arrow_down',
        'keyboard_arrow_up',
        'more_vert',
        'expand',
        'collapse'
    ]);
    const STATUS_WORDS = new Set([
        'assigned',
        'missing',
        'turned in',
        'done',
        'not accepting work',
        'this week',
        'next week',
        'later',
        'no due date',
        'last week',
        'earlier'
    ]);
    const isDueDateLine = (line) => {
        if (!line) return false;
        const lower = line.toLowerCase();
        if (/^posted\\b/i.test(lower)) return false;
        if (STATUS_WORDS.has(lower)) return false;
        if (/^(due\\b|today\\b|tomorrow\\b|yesterday\\b|no due)/i.test(lower)) return true;
        if (/\\b(jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|sep|sept|september|oct|october|nov|november|dec|december)\\b/i.test(lower)) {
            return true;
        }
        if (/\\b\\d{4}-\\d{1,2}-\\d{1,2}\\b/.test(lower) || /\\b\\d{1,2}\\/\\d{1,2}(?:\\/\\d{2,4})?\\b/.test(lower)) {
            return true;
        }
        return false;
    };

    const extractVisibleLines = (root) => {
        if (!root) return [];
        const rawText = root.innerText || '';
        return rawText
            .split('\\n')
            .map(l => clean(l))
            .filter(Boolean)
            .filter(l => !ICON_WORDS.has(l.toLowerCase()));
    };

    const extractFromContainer = (anchor, container) => {
        const href = anchor.getAttribute('href') || anchor.href || '';
        if (!href) return null;

        const cleanLines = extractVisibleLines(container);
        const anchorLines = extractVisibleLines(anchor);

        let title = '';
        const titleSelectors = [
            '[role="heading"]',
            'h2',
            'h3',
            '.asQXV',
            '.oDLUVd',
            '.YVvGBb',
            '[data-title]'
        ];
        for (const sel of titleSelectors) {
            const els = Array.from(container.querySelectorAll(sel));
            for (const el of els) {
                if (el.closest('[aria-hidden="true"], .google-symbols, .material-icons')) continue;
                const txt = clean(el.getAttribute('data-title') || el.innerText);
                if (txt && !ICON_WORDS.has(txt.toLowerCase()) && !STATUS_WORDS.has(txt.toLowerCase())) {
                    title = txt;
                    break;
                }
            }
            if (title) break;
        }
        if (!title && anchorLines.length > 0) {
            title = anchorLines[0];
        }
        if (!title && cleanLines.length > 0) {
            title = cleanLines[0];
        }
        if (!title && anchor.getAttribute('aria-label')) {
            title = clean(anchor.getAttribute('aria-label'));
        }
        if (!title) return null;

        let courseName = '';
        const courseSelectors = [
            '[data-course-name]',
            '.course-name',
            '.dDKhE',
            '.kO13Ld',
            '.tUJKGd',
            '.Mdb1Xb',
            'p.tWeh6.YVvGBb'
        ];
        for (const sel of courseSelectors) {
            const els = Array.from(container.querySelectorAll(sel));
            for (const el of els) {
                if (el.closest('[aria-hidden="true"], .google-symbols, .material-icons')) continue;
                const txt = clean(el.getAttribute('data-course-name') || el.innerText);
                if (txt && txt.toLowerCase() !== title.toLowerCase() && !ICON_WORDS.has(txt.toLowerCase())) {
                    courseName = txt;
                    break;
                }
            }
            if (courseName) break;
        }

        let dueRaw = '';
        let hasPostedOnly = false;
        const dueSelectors = [
            '[data-due-date]',
            '.due-date',
            '.j35B3',
            '.s8kOBc',
            '.A6dC2c',
            'time'
        ];
        for (const sel of dueSelectors) {
            const el = container.querySelector(sel);
            if (el) {
                const txt = clean(el.getAttribute('data-due-date') || el.getAttribute('datetime') || el.innerText);
                if (txt) {
                    if (/^posted\\b/i.test(txt)) {
                        hasPostedOnly = true;
                    } else {
                        dueRaw = txt;
                        break;
                    }
                }
            }
        }

        if (!dueRaw) {
            for (const line of cleanLines) {
                if (line.toLowerCase() === title.toLowerCase()) continue;
                if (/^posted\\b/i.test(line)) {
                    hasPostedOnly = true;
                    continue;
                }
                if (isDueDateLine(line)) {
                    dueRaw = line;
                    break;
                }
            }
        }
        if (!dueRaw && hasPostedOnly) {
            dueRaw = 'No due date';
        }

        if (!courseName) {
            for (const line of cleanLines) {
                const lower = line.toLowerCase();
                if (lower === title.toLowerCase()) continue;
                if (dueRaw && lower === dueRaw.toLowerCase()) continue;
                if (/^posted\\b/i.test(lower)) continue;
                if (STATUS_WORDS.has(lower)) continue;
                if (isDueDateLine(line)) continue;
                courseName = line;
                break;
            }
        }

        return {
            title,
            course_name: courseName || 'Google Classroom',
            due_raw: dueRaw,
            external_url: href,
        };
    };

    const isAssignmentHref = (href) => {
        if (!href) return false;
        return /\\/c\\/[^/?#]+\\/(?:a|sa)\\/[^/?#]+/.test(href) || (href.includes('/c/') && href.includes('/a/'));
    };

    const anchors = Array.from(document.querySelectorAll('a[href*="/c/"]'));
    for (const anchor of anchors) {
        const href = anchor.getAttribute('href') || anchor.href || '';
        if (!isAssignmentHref(href)) continue;
        if (seenHref.has(href)) continue;
        const container = anchor.closest('[role="listitem"], li, [data-stream-item-id], article, div[jsaction]') || anchor.parentElement || anchor;
        const item = extractFromContainer(anchor, container);
        if (item) {
            seenHref.add(href);
            results.push(item);
        }
    }

    if (results.length === 0) {
        const listItems = Array.from(document.querySelectorAll('[role="listitem"], li'));
        for (const li of listItems) {
            const anchor = li.querySelector('a[href*="/c/"]');
            if (!anchor) continue;
            const href = anchor.getAttribute('href') || anchor.href || '';
            if (!isAssignmentHref(href) || seenHref.has(href)) continue;
            const item = extractFromContainer(anchor, li);
            if (item) {
                seenHref.add(href);
                results.push(item);
            }
        }
    }

    return results;
}"""


def _check_login_redirect(page: Any) -> bool:
    current_url = (page.url or "").lower()
    if "accounts.google.com" in current_url or "servicelogin" in current_url:
        return True
    try:
        return bool(
            page.evaluate(
                """() => {
                    const isVisible = (el) => {
                        if (!el) return false;
                        const style = window.getComputedStyle(el);
                        return style.display !== 'none' && style.visibility !== 'hidden' && (el.offsetWidth > 0 || el.offsetHeight > 0);
                    };
                    const selectors = [
                        'input[type="email"]',
                        'form[action*="accounts.google.com"]',
                        'a[href*="accounts.google.com/ServiceLogin"]'
                    ];
                    return selectors.some(sel => Array.from(document.querySelectorAll(sel)).some(isVisible));
                }"""
            )
        )
    except Exception:
        return False


def _verify_classroom_loaded(page: Any) -> bool:
    current_url = (page.url or "").lower()
    if "classroom.google.com" not in current_url:
        return False
    if "accounts.google.com" in current_url or "servicelogin" in current_url:
        return False
    try:
        return bool(
            page.evaluate(
                """() => {
                    const bodyText = (document.body && document.body.innerText ? document.body.innerText : '').trim();
                    if (!bodyText) return false;

                    const mainEl = document.querySelector('[role="main"], main');
                    const scopeEl = mainEl || document.body;

                    const hasItems = Boolean(
                        scopeEl.querySelector('a[href*="/c/"][href*="/a/"], a[href*="/c/"][href*="/sa/"]')
                    );
                    const hasTodoSectionToggle = Array.from(
                        document.querySelectorAll('button[aria-expanded][aria-label], [role="button"][aria-expanded][aria-label]')
                    ).some((el) => /^(this week|next week|later|no due date|last week|earlier)\\b/i.test((el.getAttribute('aria-label') || '').trim()));
                    const hasTodoTabs = Boolean(
                        document.querySelector('a[href*="/a/not-turned-in"]') &&
                        document.querySelector('a[href*="/a/missing"]')
                    );
                    const hasSectionHeaders = /\\b(this week|next week|later|no due date|last week|earlier)\\b/i.test(bodyText);
                    const hasEmptyState = /(woohoo|no work due|nothing due|no missing work|all caught up)/i.test(bodyText);

                    if (hasItems || hasTodoSectionToggle || hasEmptyState) return true;
                    if (hasTodoTabs && (hasSectionHeaders || /\\ball classes\\b/i.test(bodyText))) return true;
                    if (mainEl && /\\b(assigned|missing|done|turned in)\\b/i.test(bodyText)) return true;

                    return false;
                }"""
            )
        )
    except Exception:
        return False


def _wait_for_classroom_hydration(page: Any, timeout_ms: int = 12000) -> None:
    """Waits for the Classroom To-do SPA to hydrate sections, items, empty state, or login redirect."""
    try:
        page.wait_for_function(
            """() => {
                const href = (window.location && window.location.href ? window.location.href : '').toLowerCase();
                if (href.includes('accounts.google.com') || href.includes('servicelogin')) return true;
                if (document.querySelector('input[type="email"], form[action*="accounts.google.com"]')) return true;
                if (document.querySelector('a[href*="/c/"][href*="/a/"], a[href*="/c/"][href*="/sa/"]')) return true;
                const toggles = Array.from(document.querySelectorAll('button[aria-expanded][aria-label], [role="button"][aria-expanded][aria-label]'));
                if (toggles.some(el => /^(this week|next week|later|no due date|last week|earlier)\\b/i.test((el.getAttribute('aria-label') || '').trim()))) {
                    return true;
                }
                const bodyText = (document.body && document.body.innerText ? document.body.innerText : '');
                if (/(woohoo|no work due|nothing due|no missing work|all caught up)/i.test(bodyText)) return true;
                const mainEl = document.querySelector('[role="main"], main');
                if (mainEl && /\\b(this week|next week|later|no due date|last week|earlier|missing|assigned|done|turned in)\\b/i.test(bodyText)) return true;
                return false;
            }""",
            timeout=timeout_ms,
        )
    except Exception:
        pass


def _expand_collapsed_sections(page: Any) -> None:
    def _click_unexpanded(locator: Any, max_clicks: int) -> int:
        offset = 0
        clicks = 0
        max_scan = max_clicks * 2
        scanned = 0
        while clicks < max_clicks and scanned < max_scan:
            cnt = locator.count()
            if cnt == 0 or offset >= cnt:
                break
            scanned += 1
            el = locator.first if offset == 0 else locator.nth(offset)
            try:
                if not el.is_visible():
                    offset += 1
                    continue
                el.click(timeout=1500)
                page.wait_for_timeout(350)
                clicks += 1
                if locator.count() >= cnt:
                    offset += 1
            except Exception:
                offset += 1
        return clicks

    section_labels = ("This week", "Next week", "Later", "No due date", "Last week", "Earlier", "Missing")
    clicked_any = 0
    for label in section_labels:
        try:
            btns = page.locator(
                f'button[aria-expanded="false"][aria-label*="{label}" i], '
                f'[role="button"][aria-expanded="false"][aria-label*="{label}" i], '
                f'button[aria-expanded="false"]:has-text("{label}"), '
                f'[role="button"][aria-expanded="false"]:has-text("{label}")'
            )
            clicked_any += _click_unexpanded(btns, 5)
        except Exception:
            continue

    if clicked_any > 0:
        try:
            page.wait_for_timeout(400)
        except Exception:
            pass


def _scroll_to_load_all(page: Any, max_scrolls: int = 10) -> None:
    prev_height = -1
    for _ in range(max_scrolls):
        try:
            curr_height = int(page.evaluate("() => document.body ? document.body.scrollHeight : 0"))
            if curr_height == prev_height:
                break
            prev_height = curr_height
            page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(350)
        except Exception:
            break


def fetch_classroom_assignments(
    profile_dir: str = PROFILE_DIR,
    reference_date: Optional[date] = None,
    timeout_ms: int = 25000,
) -> Dict[str, Any]:
    """Scrapes both /a/not-turned-in/all and /a/missing/all using the persistent Classroom session."""
    if not is_profile_connected(profile_dir):
        return {
            "ok": False,
            "verified": False,
            "needs_login": True,
            "assignments": [],
            "error": "Google Classroom is not connected yet.",
            "install_hint": "",
        }

    try:
        sync_playwright = _import_sync_playwright()
    except PlaywrightSetupError as exc:
        print(f"[ClassroomSync] {exc}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "verified": False,
            "needs_login": False,
            "assignments": [],
            "error": str(exc),
            "install_hint": exc.install_hint,
        }

    if not _BROWSER_LOCK.acquire(blocking=False):
        err = "Google Classroom browser session is busy (login or another sync is active)."
        print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "verified": False,
            "needs_login": False,
            "assignments": [],
            "error": err,
            "install_hint": "",
        }

    if reference_date is None:
        reference_date = date.today()

    merged: Dict[str, Dict[str, Any]] = {}
    targets = (
        ("https://classroom.google.com/a/not-turned-in/all", False),
        ("https://classroom.google.com/a/missing/all", True),
    )

    try:
        with sync_playwright() as p:
            context = _launch_persistent_context(p, profile_dir, headless=True)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                for target_url, is_missing in targets:
                    page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    _wait_for_classroom_hydration(page, timeout_ms=12000)
                    page.wait_for_timeout(500)

                    if _check_login_redirect(page):
                        return {
                            "ok": False,
                            "verified": False,
                            "needs_login": True,
                            "assignments": [],
                            "error": "Google Classroom session expired. Reconnect Google Classroom.",
                            "install_hint": "",
                        }

                    if not _verify_classroom_loaded(page):
                        err = f"Failed to verify Google Classroom content at {target_url}."
                        print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
                        return {
                            "ok": False,
                            "verified": False,
                            "needs_login": False,
                            "assignments": [],
                            "error": err,
                            "install_hint": "",
                        }

                    _expand_collapsed_sections(page)
                    _scroll_to_load_all(page)

                    raw_items = page.evaluate(_SCRAPE_EXTRACT_JS) or []
                    for raw in raw_items:
                        if not isinstance(raw, dict):
                            continue
                        title = str(raw.get("title", "") or "").strip()
                        if not title:
                            continue
                        course_name = str(raw.get("course_name", "") or "").strip() or "Google Classroom"
                        due_raw = str(raw.get("due_raw", "") or "").strip()
                        deadline = parse_classroom_due_date(due_raw, reference_date=reference_date)
                        ext_url = _canonicalize_classroom_url(raw.get("external_url", ""))
                        ext_id = _extract_canonical_external_id(ext_url, course_name, title, deadline)

                        if ext_id in merged:
                            if is_missing:
                                merged[ext_id]["is_missing"] = True
                            if ext_url and not merged[ext_id].get("external_url"):
                                merged[ext_id]["external_url"] = ext_url
                        else:
                            merged[ext_id] = {
                                "title": title,
                                "course_name": course_name,
                                "deadline": deadline,
                                "external_url": ext_url,
                                "external_id": ext_id,
                                "is_missing": bool(is_missing),
                            }

                _clear_setup_hint()
                return {
                    "ok": True,
                    "verified": True,
                    "needs_login": False,
                    "assignments": list(merged.values()),
                    "error": "",
                    "install_hint": "",
                }
            finally:
                try:
                    context.close()
                except Exception as close_exc:
                    print(
                        f"[ClassroomSync] Headless browser context close warning: {close_exc}",
                        file=sys.stderr,
                        flush=True,
                    )
    except PlaywrightSetupError as exc:
        print(f"[ClassroomSync] {exc}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "verified": False,
            "needs_login": False,
            "assignments": [],
            "error": str(exc),
            "install_hint": exc.install_hint,
        }
    except Exception as exc:
        err = f"Classroom scrape failed: {str(exc)}"
        print(f"[ClassroomSync] {err}", file=sys.stderr, flush=True)
        return {
            "ok": False,
            "verified": False,
            "needs_login": False,
            "assignments": [],
            "error": err,
            "install_hint": "",
        }
    finally:
        _BROWSER_LOCK.release()


# ==============================================================================
# GROQ AI BATCH ESTIMATOR
# ==============================================================================

def _heuristic_estimate(item: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic fallback estimator when Groq API is unavailable or disabled."""
    enriched = dict(item)
    title_lower = str(enriched.get("title", "") or "").lower()

    if re.search(r"\b(exam|quiz|test|midterm|viva)\b", title_lower):
        task_type = "Exam"
        difficulty = 4
        estimated_hours = 3.0
    elif re.search(r"\b(lab|practical)\b", title_lower):
        task_type = "Lab Practical"
        difficulty = 3
        estimated_hours = 2.0
    elif re.search(r"\b(project|capstone|sprint)\b", title_lower):
        task_type = "Project"
        difficulty = 4
        estimated_hours = 3.0
    else:
        task_type = "Assignment"
        difficulty = 3
        estimated_hours = 2.0

    enriched["task_type"] = task_type
    enriched["difficulty"] = difficulty
    enriched["estimated_hours"] = estimated_hours
    if enriched.get("remaining_hours") is None or enriched.get("remaining_hours") == "":
        enriched["remaining_hours"] = estimated_hours
    return enriched


def _parse_groq_json_payload(raw_text: str) -> Any:
    text = str(raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        obj_match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
        if obj_match:
            return json.loads(obj_match.group(1))
        raise


def _normalize_estimated_entry(
    raw_entry: Any,
    fallback: Dict[str, Any],
) -> Dict[str, Any]:
    out = dict(fallback)
    if not isinstance(raw_entry, dict):
        return out

    raw_diff = raw_entry.get("difficulty")
    if not isinstance(raw_diff, bool) and raw_diff is not None and raw_diff != "":
        try:
            diff_val = float(raw_diff)
            if math.isfinite(diff_val):
                out["difficulty"] = max(1, min(5, int(round(diff_val))))
        except (TypeError, ValueError, OverflowError):
            pass

    raw_hrs = raw_entry.get("estimated_hours")
    if not isinstance(raw_hrs, bool) and raw_hrs is not None and raw_hrs != "":
        try:
            hrs_val = float(raw_hrs)
            if math.isfinite(hrs_val):
                out["estimated_hours"] = round(max(0.5, min(20.0, hrs_val)), 1)
        except (TypeError, ValueError, OverflowError):
            pass

    t_type = str(raw_entry.get("task_type", "") or "").strip()
    if t_type in ALLOWED_TASK_TYPES:
        out["task_type"] = t_type

    out["remaining_hours"] = out["estimated_hours"]
    return out


def estimate_assignments_with_groq(
    new_assignments: List[Dict[str, Any]],
    api_key: str = "",
    model: str = "",
) -> List[Dict[str, Any]]:
    """Batch-estimates difficulty, estimated_hours, and task_type via Groq with safe fallback."""
    if not new_assignments:
        return []

    settings: Optional[Dict[str, Any]] = None

    def _get_settings() -> Dict[str, Any]:
        nonlocal settings
        if settings is None:
            try:
                settings = load_settings()
            except Exception:
                settings = {}
        return settings

    resolved_key = str(api_key or "").strip()
    if not resolved_key:
        resolved_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not resolved_key:
        resolved_key = str(_get_settings().get("groq_api_key", "") or "").strip()

    fallbacks = [_heuristic_estimate(item) for item in new_assignments]
    if not resolved_key:
        return fallbacks

    resolved_model = str(model or "").strip()
    if not resolved_model:
        resolved_model = str(_get_settings().get("chat_model", "") or "").strip()
    if not resolved_model or "llama" in resolved_model.lower():
        resolved_model = DEFAULT_GROQ_MODEL

    compact_items = [
        {
            "index": idx,
            "title": str(item.get("title", "") or ""),
            "course_name": str(item.get("course_name", "") or ""),
            "deadline": str(item.get("deadline", "") or ""),
            "is_missing": bool(item.get("is_missing", False)),
        }
        for idx, item in enumerate(new_assignments)
    ]

    system_msg = (
        "You are an academic workload estimator. Given a JSON list of student assignments, "
        "return ONLY a valid JSON object mapping each string index ('0', '1', ...) to "
        '{"difficulty": <int 1-5>, "estimated_hours": <float 0.5-20.0>, '
        '"task_type": <"Assignment"|"Lab Practical"|"Project"|"Exam">}. '
        "No markdown, no commentary."
    )
    user_msg = f"Estimate these assignments:\n{json.dumps(compact_items, ensure_ascii=False)}"

    def _send_groq(chosen_model: str) -> str:
        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.2,
            "max_tokens": 1024,
        }
        req = urllib.request.Request(
            GROQ_API_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {resolved_key}",
                "Content-Type": "application/json",
                "User-Agent": GROQ_USER_AGENT,
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8")

    try:
        try:
            resp_body = _send_groq(resolved_model)
        except urllib.error.HTTPError as http_err:
            err_body = http_err.read().decode("utf-8", errors="replace")
            if (
                http_err.code == 404
                or "decommissioned" in err_body.lower()
                or "does not exist" in err_body.lower()
            ) and resolved_model != DEFAULT_GROQ_MODEL:
                resp_body = _send_groq(DEFAULT_GROQ_MODEL)
            else:
                raise

        resp_json = json.loads(resp_body)
        content = resp_json["choices"][0]["message"]["content"]
        parsed = _parse_groq_json_payload(content)

        # Normalize either dict keyed by index or list of items
        mapped: Dict[int, Any] = {}
        if isinstance(parsed, dict):
            for k, v in parsed.items():
                try:
                    mapped[int(str(k).strip())] = v
                except (TypeError, ValueError):
                    continue
        elif isinstance(parsed, list):
            for idx, v in enumerate(parsed):
                if isinstance(v, dict) and "index" in v:
                    try:
                        mapped[int(v["index"])] = v
                    except (TypeError, ValueError):
                        mapped[idx] = v
                else:
                    mapped[idx] = v

        results: List[Dict[str, Any]] = []
        for idx, fb in enumerate(fallbacks):
            results.append(_normalize_estimated_entry(mapped.get(idx), fb))
        return results
    except Exception:
        return fallbacks


# ==============================================================================
# BACKGROUND AUTO-SYNC DAEMON
# ==============================================================================

def _call_with_supported_kwargs(fn: Callable[..., Any], **kwargs: Any) -> Any:
    """Invokes fn forwarding only kwargs accepted by fn unless fn accepts **kwargs."""
    try:
        sig = inspect.signature(fn)
        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return fn(**kwargs)
        filtered = {k: v for k, v in kwargs.items() if k in params}
        return fn(**filtered)
    except (TypeError, ValueError):
        return fn(**kwargs)


class ClassroomAutoSyncDaemon:
    """Coordinates periodic Classroom scraping, AI estimation, and interactive login."""

    def __init__(
        self,
        profile_dir: str = PROFILE_DIR,
        boot_delay_sec: float = 5.0,
        tasks_filepath: Optional[str] = None,
        subjects_filepath: Optional[str] = None,
        settings_filepath: Optional[str] = None,
        fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
        upserter: Optional[Callable[..., Dict[str, Any]]] = None,
        estimator: Optional[Callable[..., List[Dict[str, Any]]]] = None,
        login_launcher: Optional[Callable[..., Dict[str, Any]]] = None,
    ):
        self.profile_dir = profile_dir
        self.boot_delay_sec = float(boot_delay_sec)
        self.tasks_filepath = tasks_filepath
        self.subjects_filepath = subjects_filepath
        self.settings_filepath = settings_filepath

        self._fetcher = fetcher or fetch_classroom_assignments
        self._upserter = upserter or upsert_classroom_assignments
        self._estimator = estimator or estimate_assignments_with_groq
        self._login_launcher = login_launcher or launch_classroom_login

        self._state_lock = threading.Lock()
        self._sync_lock = threading.Lock()
        self._connect_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._connect_thread: Optional[threading.Thread] = None
        self._connecting_started_at: Optional[float] = None
        self._login_timeout_sec: float = 180.0

        initial_last_sync = ""
        initial_last_error = ""
        if self._is_connected():
            try:
                s = load_settings(filepath=self.settings_filepath)
                initial_last_sync = str(s.get("classroom_last_sync", "") or "")
                initial_last_error = str(s.get("classroom_last_error", "") or "")
            except Exception:
                pass

        self._connecting: bool = False
        self._syncing: bool = False
        self._needs_login: bool = False
        self._last_sync: str = initial_last_sync
        self._last_summary: Optional[Dict[str, Any]] = None
        self._last_error: str = initial_last_error
        self._next_sync_at: str = ""
        self._revision: int = 0
        self._last_install_hint: str = ""
        self._playwright_ready_override: Optional[bool] = None

    def _is_connected(self) -> bool:
        return is_profile_connected(self.profile_dir)

    def _clear_stale_connecting_unlocked(self) -> None:
        if not self._connecting:
            return
        thread_dead = self._connect_thread is not None and not self._connect_thread.is_alive()
        timed_out = (
            self._connecting_started_at is not None
            and (time.monotonic() - self._connecting_started_at) > (self._login_timeout_sec + 15.0)
        )
        no_thread_and_unlocked = self._connect_thread is None and not self._connect_lock.locked()
        if thread_dead or timed_out or no_thread_and_unlocked:
            self._connecting = False
            self._connecting_started_at = None
            self._connect_thread = None
            if timed_out and not self._last_error:
                self._last_error = "Previous Google Classroom login attempt timed out. Please try connecting again."

    def set_last_error(self, error: str) -> None:
        err_text = str(error or "")
        with self._state_lock:
            self._last_error = err_text
        self._persist_sync_settings(last_error=err_text)

    def _load_settings_safe(self) -> Dict[str, Any]:
        try:
            return load_settings(filepath=self.settings_filepath)
        except Exception:
            return {}

    def _persist_sync_settings(self, last_sync: Optional[str] = None, last_error: Optional[str] = None) -> None:
        try:
            settings = load_settings(filepath=self.settings_filepath)
            if last_sync is not None:
                settings["classroom_last_sync"] = last_sync
            if last_error is not None:
                settings["classroom_last_error"] = last_error
            save_settings(settings, filepath=self.settings_filepath)
        except Exception:
            pass

    def bump_revision(self) -> int:
        with self._state_lock:
            self._revision += 1
            return self._revision

    def get_status(self) -> Dict[str, Any]:
        avail = check_playwright_availability()
        pw_ready = bool(avail.get("playwright_ready", False))
        install_hint = str(avail.get("install_hint", "") or "")

        with self._state_lock:
            self._clear_stale_connecting_unlocked()
            if self._playwright_ready_override is False and self._last_install_hint:
                pw_ready = False
                install_hint = self._last_install_hint

            return {
                "connected": self._is_connected(),
                "connecting": self._connecting,
                "syncing": self._syncing,
                "needs_login": self._needs_login,
                "last_sync": self._last_sync,
                "last_summary": copy.deepcopy(self._last_summary),
                "last_error": self._last_error,
                "next_sync_at": self._next_sync_at,
                "revision": self._revision,
                "playwright_ready": pw_ready,
                "install_hint": install_hint,
            }

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="ClassroomAutoSyncDaemon",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _run_loop(self) -> None:
        if self._stop_event.wait(self.boot_delay_sec):
            return

        settings = self._load_settings_safe()
        with self._state_lock:
            is_connecting = self._connecting
        if settings.get("classroom_auto_sync", True) and self._is_connected() and not is_connecting:
            self.sync_now()

        while not self._stop_event.is_set():
            cycle_start = time.monotonic()
            wall_start = datetime.now()

            while not self._stop_event.is_set():
                settings = self._load_settings_safe()
                try:
                    interval_min = max(1, int(settings.get("classroom_sync_interval_min", 15) or 15))
                except (TypeError, ValueError):
                    interval_min = 15

                target_wall = wall_start + timedelta(minutes=interval_min)
                with self._state_lock:
                    self._next_sync_at = target_wall.isoformat()

                if (time.monotonic() - cycle_start) >= interval_min * 60:
                    break

                if self._stop_event.wait(1.0):
                    return

            if self._stop_event.is_set():
                break

            settings = self._load_settings_safe()
            with self._state_lock:
                is_connecting = self._connecting
                needs_login = self._needs_login

            if (
                settings.get("classroom_auto_sync", True)
                and self._is_connected()
                and not needs_login
                and not is_connecting
            ):
                self.sync_now()

    def sync_now(self, force: bool = False) -> Dict[str, Any]:
        with self._state_lock:
            self._clear_stale_connecting_unlocked()
            if self._connecting:
                return {
                    "started": False,
                    "already_connecting": True,
                    "status": self._snapshot_status_unlocked(),
                }

        if not self._sync_lock.acquire(blocking=False):
            return {
                "started": False,
                "already_syncing": True,
                "status": self.get_status(),
            }

        browser_acquired = False
        try:
            browser_acquired = _BROWSER_LOCK.acquire(blocking=False)
            if not browser_acquired:
                return {
                    "started": False,
                    "already_connecting": True,
                    "error": "Google Classroom browser session is currently busy.",
                    "status": self.get_status(),
                }

            with self._state_lock:
                self._clear_stale_connecting_unlocked()
                if self._connecting:
                    return {
                        "started": False,
                        "already_connecting": True,
                        "status": self._snapshot_status_unlocked(),
                    }
                self._syncing = True
                self._last_error = ""

            try:
                res = _call_with_supported_kwargs(
                    self._fetcher,
                    profile_dir=self.profile_dir,
                )
            except PlaywrightSetupError as exc:
                res = {
                    "ok": False,
                    "verified": False,
                    "needs_login": False,
                    "assignments": [],
                    "error": str(exc),
                    "install_hint": exc.install_hint,
                }
            except Exception as exc:
                res = {
                    "ok": False,
                    "verified": False,
                    "needs_login": False,
                    "assignments": [],
                    "error": f"Classroom sync error: {str(exc)}",
                    "install_hint": "",
                }

            if res.get("needs_login"):
                err = str(res.get("error", "") or "Google Classroom session expired. Reconnect Google Classroom.")
                with self._state_lock:
                    self._needs_login = True
                    self._last_error = err
                self._persist_sync_settings(last_error=err)
                return {
                    "started": True,
                    "ok": False,
                    "needs_login": True,
                    "status": self.get_status(),
                }

            if not res.get("ok") or not res.get("verified"):
                err = str(res.get("error", "") or "Sync failed")
                hint = str(res.get("install_hint", "") or "")
                with self._state_lock:
                    self._last_error = err
                    if hint:
                        self._last_install_hint = hint
                        self._playwright_ready_override = False
                self._persist_sync_settings(last_error=err)
                return {
                    "started": True,
                    "ok": False,
                    "status": self.get_status(),
                }

            assignments = [dict(item) for item in (res.get("assignments") or []) if isinstance(item, dict)]
            settings = self._load_settings_safe()
            existing_tasks = load_tasks(filepath=self.tasks_filepath)
            existing_ext_ids = {t.get("external_id") for t in existing_tasks if t.get("external_id")}

            new_items: List[Dict[str, Any]] = []
            for item in assignments:
                ext_id = compute_assignment_external_id(
                    item.get("course_name", ""),
                    item.get("title", ""),
                    item.get("deadline", ""),
                    str(item.get("external_id", "") or ""),
                )
                item["external_id"] = ext_id
                if ext_id not in existing_ext_ids:
                    new_items.append(dict(item))

            if new_items and settings.get("classroom_ai_estimate", True):
                try:
                    estimated = _call_with_supported_kwargs(
                        self._estimator,
                        new_assignments=new_items,
                    )
                except TypeError:
                    estimated = self._estimator(new_items)
                except Exception:
                    estimated = []

                if isinstance(estimated, list) and estimated:
                    est_by_ext_id: Dict[str, Dict[str, Any]] = {}
                    for est_item in estimated:
                        if not isinstance(est_item, dict):
                            continue
                        eid = compute_assignment_external_id(
                            est_item.get("course_name", ""),
                            est_item.get("title", ""),
                            est_item.get("deadline", ""),
                            str(est_item.get("external_id", "") or ""),
                        )
                        est_by_ext_id[eid] = est_item

                    for item in assignments:
                        eid = item.get("external_id", "")
                        if eid in est_by_ext_id:
                            est = est_by_ext_id[eid]
                            for key in ("difficulty", "estimated_hours", "remaining_hours", "task_type"):
                                if key in est and est[key] is not None:
                                    item[key] = est[key]

            summary = _call_with_supported_kwargs(
                self._upserter,
                assignments=assignments,
                auto_complete_missing=bool(settings.get("classroom_auto_complete", True)),
                verified_scrape=True,
                tasks_filepath=self.tasks_filepath,
                subjects_filepath=self.subjects_filepath,
                settings_filepath=self.settings_filepath,
            )

            synced_at = str(summary.get("synced_at", "") or datetime.now().isoformat())
            changed_count = (
                int(summary.get("added", 0) or 0)
                + int(summary.get("updated", 0) or 0)
                + int(summary.get("completed", 0) or 0)
                + int(summary.get("subjects_created", 0) or 0)
            )

            with self._state_lock:
                self._last_sync = synced_at
                self._last_summary = summary
                self._needs_login = False
                self._last_error = ""
                self._last_install_hint = ""
                self._playwright_ready_override = None
                if changed_count > 0:
                    self._revision += 1

            self._persist_sync_settings(last_sync=synced_at, last_error="")
            return {
                "started": True,
                "ok": True,
                "summary": summary,
                "status": self.get_status(),
            }
        finally:
            if browser_acquired:
                _BROWSER_LOCK.release()
            with self._state_lock:
                self._syncing = False
            self._sync_lock.release()

    def _snapshot_status_unlocked(self) -> Dict[str, Any]:
        avail = check_playwright_availability()
        pw_ready = bool(avail.get("playwright_ready", False))
        install_hint = str(avail.get("install_hint", "") or "")
        if self._playwright_ready_override is False and self._last_install_hint:
            pw_ready = False
            install_hint = self._last_install_hint
        return {
            "connected": self._is_connected(),
            "connecting": self._connecting,
            "syncing": self._syncing,
            "needs_login": self._needs_login,
            "last_sync": self._last_sync,
            "last_summary": copy.deepcopy(self._last_summary),
            "last_error": self._last_error,
            "next_sync_at": self._next_sync_at,
            "revision": self._revision,
            "playwright_ready": pw_ready,
            "install_hint": install_hint,
        }

    def connect_async(self, force: bool = False) -> Dict[str, Any]:
        with self._state_lock:
            self._clear_stale_connecting_unlocked()
            if self._login_launcher is launch_classroom_login:
                avail = check_playwright_availability()
                if not avail.get("playwright_ready", False):
                    hint = str(avail.get("install_hint", "") or "playwright install chromium")
                    err = f"Playwright browser is not ready. Run: {hint}"
                    self._last_error = err
                    self._last_install_hint = hint
                    self._playwright_ready_override = False
                    self._persist_sync_settings(last_error=err)
                    return {
                        "started": False,
                        "playwright_missing": True,
                        "error": err,
                        "install_hint": hint,
                        "status": self._snapshot_status_unlocked(),
                    }

            connect_lock = self._connect_lock
            if not connect_lock.acquire(blocking=False):
                thread_alive = self._connect_thread is not None and self._connect_thread.is_alive()
                if force and not thread_alive:
                    self._connecting = False
                    self._connecting_started_at = None
                    self._connect_thread = None
                    self._connect_lock = threading.Lock()
                    connect_lock = self._connect_lock
                    connect_lock.acquire()
                else:
                    return {
                        "started": False,
                        "already_connecting": True,
                        "error": "Google Classroom login window is already open. Complete sign-in or close that window.",
                        "status": self._snapshot_status_unlocked(),
                    }

            self._connecting = True
            self._connecting_started_at = time.monotonic()
            self._last_error = ""

        def _worker() -> None:
            login_ok = False
            sync_acquired = False
            browser_acquired = False
            try:
                sync_acquired = self._sync_lock.acquire(timeout=10.0)
                if not sync_acquired:
                    err = "Classroom sync is currently running. Please retry Connect in a moment."
                    with self._state_lock:
                        self._last_error = err
                    self._persist_sync_settings(last_error=err)
                    return

                browser_acquired = _BROWSER_LOCK.acquire(timeout=10.0)
                if not browser_acquired:
                    err = "Classroom browser session is currently busy. Please retry Connect in a moment."
                    with self._state_lock:
                        self._last_error = err
                    self._persist_sync_settings(last_error=err)
                    return

                try:
                    res = _call_with_supported_kwargs(
                        self._login_launcher,
                        profile_dir=self.profile_dir,
                    )
                except PlaywrightSetupError as exc:
                    res = {
                        "ok": False,
                        "connected": False,
                        "error": str(exc),
                        "install_hint": exc.install_hint,
                    }
                except Exception as exc:
                    print(f"[ClassroomSync] Connect worker exception: {exc}", file=sys.stderr, flush=True)
                    res = {
                        "ok": False,
                        "connected": False,
                        "error": str(exc),
                        "install_hint": "",
                    }

                if res.get("ok"):
                    login_ok = True
                    _write_connected_marker(self.profile_dir)
                    with self._state_lock:
                        self._needs_login = False
                        self._last_error = ""
                        self._last_install_hint = ""
                        self._playwright_ready_override = None
                        self._revision += 1
                    self._persist_sync_settings(last_error="")
                else:
                    err = str(res.get("error", "") or "Google Classroom sign-in did not complete.")
                    hint = str(res.get("install_hint", "") or "")
                    with self._state_lock:
                        self._last_error = err
                        if hint:
                            self._last_install_hint = hint
                            self._playwright_ready_override = False
                    self._persist_sync_settings(last_error=err)
            finally:
                if browser_acquired:
                    _BROWSER_LOCK.release()
                if sync_acquired:
                    self._sync_lock.release()
                with self._state_lock:
                    self._connecting = False
                    self._connecting_started_at = None
                    self._connect_thread = None
                connect_lock.release()

            if login_ok:
                self.sync_now(force=True)

        try:
            t = threading.Thread(target=_worker, name="ClassroomLoginWorker", daemon=True)
            with self._state_lock:
                self._connect_thread = t
            t.start()
        except Exception:
            with self._state_lock:
                self._connecting = False
                self._connecting_started_at = None
                self._connect_thread = None
            connect_lock.release()
            raise

        return {
            "started": True,
            "already_connecting": False,
            "status": self.get_status(),
        }

    def disconnect(self) -> Dict[str, Any]:
        with self._state_lock:
            self._clear_stale_connecting_unlocked()
            if self._connecting:
                return {
                    "success": False,
                    "error": "Cannot disconnect while Classroom login window is open. Close it first.",
                    "status": self._snapshot_status_unlocked(),
                }

        with self._sync_lock:
            if not _BROWSER_LOCK.acquire(timeout=2.0):
                return {
                    "success": False,
                    "error": "Classroom browser is busy; please try disconnecting again in a moment.",
                    "status": self.get_status(),
                }
            try:
                with self._state_lock:
                    self._clear_stale_connecting_unlocked()
                    if self._connecting:
                        return {
                            "success": False,
                            "error": "Cannot disconnect while Classroom login window is open. Close it first.",
                            "status": self._snapshot_status_unlocked(),
                        }

                shutil.rmtree(self.profile_dir, ignore_errors=True)

                with self._state_lock:
                    self._needs_login = False
                    self._last_sync = ""
                    self._last_summary = None
                    self._last_error = ""
                    self._next_sync_at = ""
                    self._revision += 1

                self._persist_sync_settings(last_sync="", last_error="")
                return self.get_status()
            finally:
                _BROWSER_LOCK.release()
