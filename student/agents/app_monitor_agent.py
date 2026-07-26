"""
============================================================
  ClassGuardian AI — App & Tab Switch Monitor Agent

  Run directly (interactive):        asks for your name + session
    python app_monitor_agent.py

  Run with CLI flags (scripted):     no prompts
    python app_monitor_agent.py \
        --session_id session123 \
        --student_id student_002 \
        --student_name Arun
============================================================
"""

import argparse
import asyncio
import json
import time
import os
import sys
from datetime import datetime

import websockets
import aiohttp
import cv2
import numpy as np
import mss

# ── Optional win32 / pygetwindow imports ──────────────────
try:
    import win32gui
    import win32process
    import psutil
    WIN32_AVAILABLE = True
except ImportError:
    WIN32_AVAILABLE = False

try:
    import pygetwindow as gw
    PYGETWINDOW_AVAILABLE = True
except ImportError:
    PYGETWINDOW_AVAILABLE = False


# ════════════════════════════════════════════════════════════
#  ARGUMENT / INTERACTIVE SETUP
# ════════════════════════════════════════════════════════════

import re as _re

def _make_id(name: str) -> str:
    slug = _re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_") or "student"
    return f"{slug}_{datetime.now().strftime('%H%M%S')}"


def get_config() -> dict:
    """
    If the user passed CLI flags use them. Otherwise ask interactively.
    NO silent defaults — every required field must be entered.
    """
    parser = argparse.ArgumentParser(
        description="ClassGuardian AI — App/Tab Switch Monitor Agent",
        add_help=True,
    )
    parser.add_argument("--session_id",   default=None)
    parser.add_argument("--student_id",   default=None)
    parser.add_argument("--student_name", default=None)
    parser.add_argument("--backend_url",  default="ws://localhost:8000/ws/")
    parser.add_argument("--webcam",  action="store_true", help="Enable webcam YOLO")
    parser.add_argument("--screen",  action="store_true", help="Enable screen streaming")
    args = parser.parse_args()

    # ── Interactive mode when no flags given ──────────────
    if args.student_name is None or args.session_id is None:
        print()
        print(f"{BOLD}{'='*54}")
        print(f"   ClassGuardian AI — Student Monitor Agent")
        print(f"{'='*54}{RESET}\n")

        while True:
            name = input(f"  {BOLD}Your Name{RESET}                  : ").strip()
            if name:
                break
            print(f"  Name cannot be empty.")

        while True:
            session = input(f"  {BOLD}Session ID{RESET}                 : ").strip()
            if session:
                break
            print(f"  Session ID cannot be empty. Ask your faculty.")

        cam    = input(f"  {BOLD}Enable Camera?   (y/n){RESET}    : ").strip().lower()
        scr    = input(f"  {BOLD}Enable Screen?   (y/n){RESET}    : ").strip().lower()

        student_name  = name
        session_id    = session
        student_id    = args.student_id or _make_id(name)
        enable_webcam = cam == "y"
        enable_screen = scr == "y"
    else:
        student_name  = args.student_name
        session_id    = args.session_id
        student_id    = args.student_id or _make_id(args.student_name)
        enable_webcam = args.webcam
        enable_screen = args.screen

    host = args.backend_url.replace("ws://", "http://").replace("wss://", "https://")
    http_base = host.rstrip("/").rsplit("/ws", 1)[0]

    return {
        "session_id"   : session_id,
        "student_id"   : student_id,
        "student_name" : student_name,
        "backend_url"  : args.backend_url,
        "http_base"    : http_base,
        "enable_webcam": enable_webcam,
        "enable_screen": enable_screen,
    }


# ════════════════════════════════════════════════════════════
#  ALLOWED APPS — edit per exam policy
# ════════════════════════════════════════════════════════════

ALLOWED_APPS = [
    "ExamBrowser.exe",
    "chrome.exe",
    "msedge.exe",
]

POLL_INTERVAL_SEC   = 1.0   # polling frequency
VIOLATION_DELAY_SEC = 2.5   # grace period before confirming a violation
RECONNECT_DELAY_SEC = 5     # seconds to wait between reconnect attempts


# ════════════════════════════════════════════════════════════
#  CONSOLE COLOURS (Windows-safe ANSI)
# ════════════════════════════════════════════════════════════

os.system("")   # enable ANSI on Windows terminal

GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
CYAN   = "\033[96m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


def cprint(colour: str, tag: str, msg: str) -> None:
    """Colour-coded log with student_id prefix so multi-instance output is readable."""
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"{colour}{BOLD}[{ts}][{tag}] {msg}{RESET}")


# ════════════════════════════════════════════════════════════
#  WINDOW / PROCESS HELPERS
# ════════════════════════════════════════════════════════════

def get_active_window() -> dict:
    """
    Return { process_name, window_title } for the currently focused window.
    Strategy order: win32gui+psutil → pygetwindow → stub.
    """
    info = {"process_name": "unknown.exe", "window_title": "Unknown"}

    if WIN32_AVAILABLE:
        try:
            hwnd  = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            proc_name = psutil.Process(pid).name()
            info["process_name"] = proc_name
            info["window_title"] = title if title else proc_name
            return info
        except Exception:
            pass

    if PYGETWINDOW_AVAILABLE:
        try:
            active = gw.getActiveWindow()
            if active:
                info["window_title"] = active.title or "Unknown"
                info["process_name"] = "unknown.exe"
                return info
        except Exception:
            pass

    # Stub — no detection libraries present
    info["process_name"] = "chrome.exe"
    info["window_title"] = "Stub Window (install pywin32)"
    return info


def is_allowed_app(process_name: str) -> bool:
    """True when process_name is in the allowed list (case-insensitive)."""
    return any(process_name.lower() == a.lower() for a in ALLOWED_APPS)


# ════════════════════════════════════════════════════════════
#  PAYLOAD BUILDERS
# ════════════════════════════════════════════════════════════

def build_ai_alert(
    session_id: str,
    student_id: str,
    student_name: str,
    event_type: str,
    process_name: str,
    window_title: str,
) -> dict:
    """Build the standardised ai_alert payload (requirement §4)."""
    app_display = os.path.splitext(process_name)[0].capitalize()
    return {
        "type"         : "ai_alert",
        "session_id"   : session_id,
        "student_id"   : student_id,
        "student_name" : student_name,
        "event_type"   : event_type,      # "APP_SWITCH" | "TAB_SWITCH"
        "app_name"     : app_display,
        "window_title" : window_title,
        "timestamp"    : datetime.now().isoformat(),
        "status"       : "violation",
        "message"      : f"App Switch Detected — {app_display}",
    }


def build_student_warning(student_id: str) -> dict:
    return {
        "type"       : "student_warning",
        "student_id" : student_id,
        "message"    : "Do not switch tabs or applications during the exam!",
    }


# ════════════════════════════════════════════════════════════
#  MONITOR STATE  (one per agent instance)
# ════════════════════════════════════════════════════════════

class MonitorState:
    def __init__(self):
        self.prev_process       = None
        self.prev_title         = None
        self.switch_start       = None   # epoch time when app violation started
        self.violation_sent     = False  # de-dupe: send only once per app violation
        self.tab_switch_sent    = False  # de-dupe tab switch within same browser session
        self.alert_count        = 0

    def reset_violation(self):
        self.switch_start       = None
        self.violation_sent     = False
        self.tab_switch_sent    = False

    def record_switch_start(self):
        if self.switch_start is None:
            self.switch_start = time.time()

    def seconds_away(self) -> float:
        return 0.0 if self.switch_start is None else time.time() - self.switch_start


# ════════════════════════════════════════════════════════════
#  DETECTION LOGIC
# ════════════════════════════════════════════════════════════

def detect_switch(current: dict, prev_process, prev_title):
    """
    Returns:
        "APP_SWITCH"  — different process
        "TAB_SWITCH"  — same browser, different tab title
        None          — no change detected
    """
    proc  = current["process_name"]
    title = current["window_title"]

    if prev_process is None:
        return None   # first sample

    if proc.lower() != (prev_process or "").lower():
        return "APP_SWITCH"

    if title != prev_title:
        browser_set = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"}
        if proc.lower() in browser_set:
            return "TAB_SWITCH"

    return None


# ════════════════════════════════════════════════════════════
#  ALERT SENDER
# ════════════════════════════════════════════════════════════

async def send_alert(
    websocket,
    ws_lock: asyncio.Lock,
    state: MonitorState,
    session_id: str,
    student_id: str,
    student_name: str,
    event_type: str,
    process_name: str,
    window_title: str,
) -> None:
    """Send ai_alert + student_warning via the shared WebSocket (lock-protected)."""
    ai_payload      = build_ai_alert(session_id, student_id, student_name,
                                     event_type, process_name, window_title)
    warning_payload = build_student_warning(student_id)

    cprint(RED, student_id, f"VIOLATION — {event_type}")
    cprint(RED, student_id, f"   Sending student_id : {student_id}")
    cprint(RED, student_id, f"   App    : {process_name}")
    cprint(RED, student_id, f"   Window : {window_title}")

    async with ws_lock:
        await websocket.send(json.dumps(ai_payload))
    async with ws_lock:
        await websocket.send(json.dumps(warning_payload))

    state.alert_count += 1
    cprint(YELLOW, student_id, f"   Alert #{state.alert_count} sent to backend")


# ════════════════════════════════════════════════════════════
#  MONITOR LOOP
# ════════════════════════════════════════════════════════════

async def monitor_loop(
    websocket,
    ws_lock: asyncio.Lock,
    state: MonitorState,
    session_id: str,
    student_id: str,
    student_name: str,
) -> None:
    """
    Polls every POLL_INTERVAL_SEC.
    Applies a VIOLATION_DELAY_SEC grace period to ignore quick/accidental switches.
    """
    cprint(GREEN, student_id, f"App-monitor running | session: {session_id}")
    cprint(GREEN, student_id, f"   Allowed : {', '.join(ALLOWED_APPS)}")
    print()

    while True:
        current = get_active_window()
        proc    = current["process_name"]
        title   = current["window_title"]

        allowed = is_allowed_app(proc)
        icon = "OK " if allowed else "!!!"
        cprint(CYAN, student_id, f"[{icon}] App: {proc:<28} | Window: {title[:55]}")

        event_type = detect_switch(current, state.prev_process, state.prev_title)
        state.prev_process = proc
        state.prev_title   = title

        if allowed:
            # ── TAB_SWITCH inside browser — fire immediately (no grace period)
            if event_type == "TAB_SWITCH" and not state.tab_switch_sent:
                cprint(YELLOW, student_id, "   TAB SWITCH detected inside browser")
                await send_alert(
                    websocket, ws_lock, state,
                    session_id, student_id, student_name,
                    "TAB_SWITCH", proc, title
                )
                state.tab_switch_sent = True
            elif event_type != "TAB_SWITCH":
                # Reset tab-switch de-dupe when user is on the same tab again
                state.tab_switch_sent = False

            # Clear any app-switch grace timer
            if state.switch_start is not None:
                cprint(GREEN, student_id, "   Returned to allowed app — timer cleared")
            state.switch_start   = None
            state.violation_sent = False
        else:
            # ── APP_SWITCH — apply grace period
            state.tab_switch_sent = False
            state.record_switch_start()
            elapsed = state.seconds_away()

            if elapsed < VIOLATION_DELAY_SEC:
                cprint(YELLOW, student_id,
                       f"   Away {elapsed:.1f}s / {VIOLATION_DELAY_SEC}s — grace period ...")
            elif not state.violation_sent:
                ev = event_type if event_type else "APP_SWITCH"
                await send_alert(
                    websocket, ws_lock, state,
                    session_id, student_id, student_name,
                    ev, proc, title
                )
                state.violation_sent = True

        await asyncio.sleep(POLL_INTERVAL_SEC)


# ════════════════════════════════════════════════════════════
#  WEBCAM LOOP  — captures frames and POSTs to /webcam/{student_id}
#  Backend receives the frame and runs YOLO detection on it.
# ════════════════════════════════════════════════════════════

async def webcam_loop(student_id: str, http_base: str, stop: asyncio.Event) -> None:
    """Capture webcam frames at 1 FPS and POST to backend for YOLO detection."""
    cam_url = f"{http_base}/webcam/{student_id}"
    cap = cv2.VideoCapture(0)

    if not cap.isOpened():
        cprint(RED, student_id, "Camera not found — webcam disabled")
        return

    cprint(GREEN, student_id, f"Camera active — YOLO streaming to {cam_url}")

    async with aiohttp.ClientSession() as http:
        while not stop.is_set():
            ret, frame = cap.read()
            if not ret:
                await asyncio.sleep(0.5)
                continue

            frame = cv2.resize(frame, (640, 480))
            _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])

            form = aiohttp.FormData()
            form.add_field(
                "file", buf.tobytes(),
                filename="webcam.jpg", content_type="image/jpeg"
            )
            try:
                await http.post(cam_url, data=form)
                cprint(CYAN, student_id, "[CAM] Frame uploaded — YOLO running")
            except Exception as exc:
                cprint(RED, student_id, f"[CAM] Upload error: {exc}")

            await asyncio.sleep(1.0)   # 1 FPS — YOLO is heavy

    cap.release()
    cprint(YELLOW, student_id, "Camera released")


# ════════════════════════════════════════════════════════════
#  SCREEN LOOP  — captures screen frames and sends binary over WebSocket
#  Runs at 5 FPS. Uses ws_lock so it doesn't clash with monitor_loop sends.
# ════════════════════════════════════════════════════════════

async def screen_loop(
    websocket,
    ws_lock: asyncio.Lock,
    student_id: str,
    stop: asyncio.Event,
) -> None:
    """Capture primary screen at 5 FPS and send as binary JPEG over WebSocket."""
    cprint(GREEN, student_id, "Screen streaming started (5 FPS)")

    with mss.mss() as sct:
        monitor = sct.monitors[1]   # primary monitor

        while not stop.is_set():
            try:
                shot  = sct.grab(monitor)
                frame = cv2.cvtColor(np.array(shot), cv2.COLOR_BGRA2BGR)
                frame = cv2.resize(frame, (960, 540))
                _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 60])

                async with ws_lock:
                    await websocket.send(buf.tobytes())

                cprint(CYAN, student_id, "[SCR] Frame sent")

            except Exception as exc:
                cprint(RED, student_id, f"[SCR] Send error: {exc}")
                stop.set()
                return

            await asyncio.sleep(0.2)   # 5 FPS


# ════════════════════════════════════════════════════════════
#  WEBSOCKET MANAGER  (auto-reconnect)
# ════════════════════════════════════════════════════════════

async def run_agent(
    session_id: str,
    student_id: str,
    student_name: str,
    backend_url: str,
    http_base: str = "http://localhost:8000",
    enable_webcam: bool = False,
    enable_screen: bool = False,
) -> None:
    ws_url = f"{backend_url}{session_id}/{student_id}"
    state  = MonitorState()

    print(f"\n{BOLD}{'='*55}")
    print(f"  ClassGuardian AI — All-in-One Student Agent")
    print(f"  Session  : {session_id}")
    print(f"  Student  : {student_name} ({student_id})")
    print(f"  Backend  : {ws_url}")
    print(f"  Camera   : {'Enabled (YOLO)' if enable_webcam else 'Disabled'}")
    print(f"  Screen   : {'Enabled (5 FPS)' if enable_screen else 'Disabled'}")
    print(f"{'='*55}{RESET}\n")

    stop = asyncio.Event()

    while True:
        stop.clear()
        try:
            cprint(CYAN, student_id, f"Connecting to {ws_url} ...")
            async with websockets.connect(ws_url, ping_interval=20, ping_timeout=10) as ws:
                cprint(GREEN, student_id, "WebSocket connected!")

                ws_lock = asyncio.Lock()   # shared lock for all WS sends

                tasks = [monitor_loop(ws, ws_lock, state, session_id, student_id, student_name)]

                if enable_screen:
                    tasks.append(screen_loop(ws, ws_lock, student_id, stop))

                if enable_webcam:
                    tasks.append(webcam_loop(student_id, http_base, stop))

                await asyncio.gather(*tasks)

        except websockets.ConnectionClosedError as exc:
            cprint(RED, student_id, f"Connection closed ({exc}) — retry in {RECONNECT_DELAY_SEC}s")
        except ConnectionRefusedError:
            cprint(RED, student_id, f"Backend unreachable — retry in {RECONNECT_DELAY_SEC}s")
        except Exception as exc:
            cprint(RED, student_id, f"Error: {exc} — retry in {RECONNECT_DELAY_SEC}s")
        finally:
            stop.set()

        await asyncio.sleep(RECONNECT_DELAY_SEC)


# ════════════════════════════════════════════════════════════
#  ENTRY POINT
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    cfg = get_config()
    try:
        asyncio.run(run_agent(
            session_id    = cfg["session_id"],
            student_id    = cfg["student_id"],
            student_name  = cfg["student_name"],
            backend_url   = cfg["backend_url"],
            http_base     = cfg["http_base"],
            enable_webcam = cfg["enable_webcam"],
            enable_screen = cfg["enable_screen"],
        ))
    except KeyboardInterrupt:
        print(f"\n{YELLOW}{BOLD}Monitor stopped.{RESET}")
        sys.exit(0)
