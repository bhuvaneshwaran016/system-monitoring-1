"""
============================================================
  ClassGuardian AI — Student Client
  Run:  python student/agents/streaming/stream_client.py

  Asks for:
    → Your Name
    → Session ID
    → Camera (y/n)

  For more students: open another terminal and run again.
============================================================
"""

import asyncio
import sys
import os
import re
import time
import json
import platform
from datetime import datetime

import websockets
import cv2
import mss
import numpy as np
import aiohttp

# ── Import app-monitor helpers ────────────────────────────
AGENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, AGENT_DIR)

try:
    from app_monitor_agent import (
        get_active_window,
        is_allowed_app,
        detect_switch,
        ALLOWED_APPS,
        POLL_INTERVAL_SEC,
        VIOLATION_DELAY_SEC,
    )
    MONITOR_OK = True
except ImportError:
    MONITOR_OK = False

# ════════════════════════════════════════════════════════════
#  COLOURS
# ════════════════════════════════════════════════════════════
os.system("")
GRN = "\033[92m"; YLW = "\033[93m"; RED = "\033[91m"
CYN = "\033[96m"; BLD = "\033[1m"; DIM = "\033[2m"; RST = "\033[0m"

BACKEND = "127.0.0.1:8000"   # change if server is on another machine


def log(colour, sid, msg):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"{colour}{BLD}[{ts}][{sid}] {msg}{RST}")


# ════════════════════════════════════════════════════════════
#  INTERACTIVE SETUP  (no defaults — must type every field)
# ════════════════════════════════════════════════════════════

def ask() -> dict:
    print()
    print(f"{CYN}{BLD}{'═'*52}{RST}")
    print(f"{CYN}{BLD}   🛡  ClassGuardian AI — Student Monitor{RST}")
    print(f"{CYN}{BLD}{'═'*52}{RST}\n")

    # ── Name ─────────────────────────────────────────────
    while True:
        name = input(f"  {YLW}Your Name{RST}           : ").strip()
        if name:
            break
        print(f"  {RED}  Name cannot be empty.{RST}")

    # ── Session ID ───────────────────────────────────────
    while True:
        session = input(f"  {YLW}Session ID{RST}          : ").strip()
        if session:
            break
        print(f"  {RED}  Session ID cannot be empty. Ask your faculty.{RST}")

    # ── Camera ───────────────────────────────────────────
    cam = input(f"  {YLW}Enable Camera? (y/n){RST} : ").strip().lower()

    # ── Auto student_id from name + timestamp ────────────
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    student_id = f"{slug}_{datetime.now().strftime('%H%M%S')}"

    print()
    print(f"{CYN}{'─'*52}{RST}")
    print(f"  {GRN}{BLD}Name      :{RST} {name}")
    print(f"  {GRN}{BLD}Student ID:{RST} {student_id}")
    print(f"  {GRN}{BLD}Session   :{RST} {session}")
    print(f"  {GRN}{BLD}Camera    :{RST} {'Yes' if cam == 'y' else 'No'}")
    print(f"{CYN}{'─'*52}{RST}\n")

    return {
        "name"      : name,
        "student_id": student_id,
        "session_id": session,
        "webcam"    : cam == "y",
        "ws_url"    : f"ws://{BACKEND}/ws/{session}/{student_id}",
        "cam_url"   : f"http://{BACKEND}/webcam/{student_id}",
    }


# ════════════════════════════════════════════════════════════
#  SCREEN LOOP  — sends binary JPEG frames every 0.2 s (5 FPS)
# ════════════════════════════════════════════════════════════

async def screen_loop(ws, lock: asyncio.Lock, cfg: dict, stop: asyncio.Event):
    sid = cfg["student_id"]
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        while not stop.is_set():
            try:
                frame = cv2.cvtColor(np.array(sct.grab(monitor)), cv2.COLOR_BGRA2BGR)
                frame = cv2.resize(frame, (960, 540))
                _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
                async with lock:
                    await ws.send(buf.tobytes())
            except Exception as e:
                log(RED, sid, f"Screen error: {e}")
                stop.set()
                return
            await asyncio.sleep(0.2)


# ════════════════════════════════════════════════════════════
#  APP-MONITOR LOOP  — sends JSON ai_alert when violation found
# ════════════════════════════════════════════════════════════

async def monitor_loop(ws, lock: asyncio.Lock, cfg: dict, stop: asyncio.Event):
    if not MONITOR_OK:
        log(YLW, cfg["student_id"], "App-monitor not available — skipping")
        return

    sid            = cfg["student_id"]
    prev_proc      = prev_title = switch_start = None
    violation_sent = False
    alert_n        = 0

    log(GRN, sid, f"App-monitor ON | allowed: {', '.join(ALLOWED_APPS)}")

    while not stop.is_set():
        try:
            win     = get_active_window()
            proc    = win["process_name"]
            title   = win["window_title"]
            allowed = is_allowed_app(proc)

            log(CYN, sid, f"{'[OK]' if allowed else '[!!]'} {proc:<26} | {title[:44]}")

            ev_type    = detect_switch(win, prev_proc, prev_title)
            prev_proc  = proc
            prev_title = title

            if allowed:
                if switch_start is not None:
                    log(GRN, sid, "Back on allowed app — timer cleared")
                switch_start   = None
                violation_sent = False
            else:
                if switch_start is None:
                    switch_start = time.time()
                elapsed = time.time() - switch_start

                if elapsed < VIOLATION_DELAY_SEC:
                    log(YLW, sid, f"Away {elapsed:.1f}s / {VIOLATION_DELAY_SEC}s ...")
                elif not violation_sent:
                    ev  = ev_type or "APP_SWITCH"
                    app = os.path.splitext(proc)[0].capitalize()

                    alert = {
                        "type"         : "ai_alert",
                        "session_id"   : cfg["session_id"],
                        "student_id"   : sid,
                        "student_name" : cfg["name"],
                        "event_type"   : ev,
                        "app_name"     : app,
                        "window_title" : title,
                        "timestamp"    : datetime.now().isoformat(),
                        "status"       : "violation",
                        "message"      : f"App Switch Detected — {app}",
                    }
                    warn = {
                        "type"       : "student_warning",
                        "student_id" : sid,
                        "message"    : "Do not switch tabs or applications!",
                    }

                    log(RED, sid, f"VIOLATION — {ev} | {proc}")
                    async with lock:
                        await ws.send(json.dumps(alert))
                    async with lock:
                        await ws.send(json.dumps(warn))

                    alert_n       += 1
                    violation_sent = True
                    log(YLW, sid, f"Alert #{alert_n} sent to backend")

        except Exception as e:
            log(RED, sid, f"Monitor error: {e}")
            stop.set()
            return

        await asyncio.sleep(POLL_INTERVAL_SEC)


# ════════════════════════════════════════════════════════════
#  WEBCAM LOOP  — HTTP POST to /webcam/{student_id} every 1 s
# ════════════════════════════════════════════════════════════

async def webcam_loop(cfg: dict, stop: asyncio.Event):
    sid = cfg["student_id"]
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        log(RED, sid, "Camera not found — webcam disabled")
        return

    log(GRN, sid, "Camera active")
    async with aiohttp.ClientSession() as session:
        while not stop.is_set():
            ret, frame = cap.read()
            if not ret:
                await asyncio.sleep(0.5)
                continue
            frame = cv2.resize(frame, (640, 480))
            _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
            form = aiohttp.FormData()
            form.add_field("file", buf.tobytes(),
                           filename="webcam.jpg", content_type="image/jpeg")
            try:
                await session.post(cfg["cam_url"], data=form)
            except Exception:
                pass
            await asyncio.sleep(1.0)

    cap.release()


# ════════════════════════════════════════════════════════════
#  MAIN STUDENT TASK  — ONE WebSocket for screen + app alerts
# ════════════════════════════════════════════════════════════

async def run(cfg: dict):
    sid = cfg["student_id"]
    url = cfg["ws_url"]

    while True:
        log(CYN, sid, f"Connecting → {url}")
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                log(GRN, sid, f"Connected as {cfg['name']} ({sid})")

                lock = asyncio.Lock()
                stop = asyncio.Event()

                tasks = [
                    screen_loop(ws, lock, cfg, stop),
                    monitor_loop(ws, lock, cfg, stop),
                ]
                if cfg["webcam"]:
                    tasks.append(webcam_loop(cfg, stop))

                await asyncio.gather(*tasks)

        except websockets.ConnectionClosedError as e:
            log(RED, sid, f"Disconnected — retry in 5s ({e})")
        except ConnectionRefusedError:
            log(RED, sid, "Backend not reachable — retry in 5s")
        except Exception as e:
            log(RED, sid, f"Error: {e} — retry in 5s")

        await asyncio.sleep(5)


# ════════════════════════════════════════════════════════════
#  ENTRY POINT
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    try:
        cfg = ask()
        log(GRN, cfg["student_id"], "Starting monitoring... Press Ctrl+C to stop.")
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        print(f"\n{YLW}{BLD}  Stopped.{RST}\n")
        sys.exit(0)