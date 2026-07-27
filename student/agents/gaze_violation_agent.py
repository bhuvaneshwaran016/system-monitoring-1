# -*- coding: utf-8 -*-
"""
============================================================
  ClassGuardian AI — Gaze / Behaviour Violation Agent  v3

  Uses MediaPipe FaceLandmarker (Tasks API, mediapipe 0.10+)
  with a facial-transformation-matrix head pose approach.

  Violations detected:
    • LOOKING_DOWN   — chin dropped
    • LOOKING_LEFT   — face turned left
    • LOOKING_RIGHT  — face turned right
    • EYES_CLOSED    — Eye Aspect Ratio below threshold

  On sustained violation (≥ VIOLATION_DELAY_SEC):
    1. Saves JPEG snapshot → violations/<name>/<session>/...
    2. Sends gaze_alert JSON to backend WebSocket

  Run interactively:
      python gaze_violation_agent.py

  Run with flags (no prompts):
      python gaze_violation_agent.py --session_id exam1 --student_name Arun

  Offline (no backend, just detect + save):
      python gaze_violation_agent.py --offline
============================================================
"""

import argparse
import asyncio
import io
import json
import os
import re as _re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

# Force UTF-8 output on Windows terminals
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import cv2
import numpy as np

try:
    import websockets
    WS_AVAILABLE = True
except ImportError:
    WS_AVAILABLE = False

# ── MediaPipe Tasks API (mediapipe >= 0.10.13) ────────────
try:
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision as mp_vision
    MP_AVAILABLE = True
except ImportError:
    MP_AVAILABLE = False


# ════════════════════════════════════════════════════════════
#  CONSOLE COLOURS
# ════════════════════════════════════════════════════════════

os.system("")   # enable ANSI on Windows

GREEN   = "\033[92m"
YELLOW  = "\033[93m"
RED     = "\033[91m"
CYAN    = "\033[96m"
RESET   = "\033[0m"
BOLD    = "\033[1m"


def cprint(colour: str, tag: str, msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"{colour}{BOLD}[{ts}][{tag}] {msg}{RESET}", flush=True)


# ════════════════════════════════════════════════════════════
#  TUNING CONSTANTS
# ════════════════════════════════════════════════════════════

POLL_FPS            = 10      # frames analysed per second

# Grace period: sustained gaze-away before a violation is confirmed
VIOLATION_DELAY_SEC = 2.5

# Cooldown between consecutive alerts for the same student
COOLDOWN_SEC        = 5.0

# ── Landmark-ratio thresholds (fraction of face dimensions)──
# These are UNIT-LESS → work at any webcam distance.
# Increase the value → less sensitive (fewer false positives)
# Decrease the value → more sensitive (catches subtle turns)
PITCH_RATIO_THRESHOLD = 0.08   # pitch > this → LOOKING_DOWN
YAW_RATIO_THRESHOLD   = 0.10   # |yaw| > this → LOOKING LEFT/RIGHT

# Eye Aspect Ratio: both eyes average below this → EYES_CLOSED
EAR_CLOSED_THRESHOLD  = 0.18

RECONNECT_DELAY_SEC   = 5

# Model file (downloaded automatically if missing)
MODEL_PATH = Path("face_landmarker.task")
MODEL_URL  = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)


# ════════════════════════════════════════════════════════════
#  MEDIAPIPE LANDMARK INDICES  (478-point FaceMesh model)
# ════════════════════════════════════════════════════════════

LM_NOSE_TIP    = 1
LM_FOREHEAD    = 10    # mid-forehead
LM_CHIN        = 152   # chin bottom
LM_LEFT_FACE   = 234   # left ear area
LM_RIGHT_FACE  = 454   # right ear area

# 6-point eye landmarks for EAR (P1 outer, P4 inner, P2/P3 top, P5/P6 bottom)
LEFT_EYE_IDS  = [362, 385, 387, 263, 373, 380]
RIGHT_EYE_IDS = [33,  160, 158, 133, 153, 144]


# ════════════════════════════════════════════════════════════
#  MODEL AUTO-DOWNLOAD
# ════════════════════════════════════════════════════════════

def ensure_model() -> bool:
    """
    Make sure face_landmarker.task is present.
    Returns True if ready, False on download failure.
    """
    if MODEL_PATH.exists():
        return True

    print(f"{YELLOW}{BOLD}[MODEL] face_landmarker.task not found — downloading (~30 MB)...{RESET}",
          flush=True)
    try:
        urllib.request.urlretrieve(MODEL_URL, str(MODEL_PATH))
        print(f"{GREEN}{BOLD}[MODEL] Downloaded successfully.{RESET}", flush=True)
        return True
    except Exception as exc:
        print(f"{RED}{BOLD}[MODEL] Download failed: {exc}{RESET}", flush=True)
        return False


# ════════════════════════════════════════════════════════════
#  CLI / INTERACTIVE CONFIG
# ════════════════════════════════════════════════════════════

def _make_id(name: str) -> str:
    slug = _re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_") or "student"
    return f"{slug}_{datetime.now().strftime('%H%M%S')}"


def get_config() -> dict:
    parser = argparse.ArgumentParser(
        description="ClassGuardian AI — Gaze Violation Agent v3",
    )
    parser.add_argument("--session_id",   default=None)
    parser.add_argument("--student_id",   default=None)
    parser.add_argument("--student_name", default=None)
    parser.add_argument("--backend_url",  default="ws://localhost:8000/ws/")
    parser.add_argument("--offline", action="store_true",
                        help="Detect and save snapshots locally, no backend needed")
    args = parser.parse_args()

    if args.student_name is None or args.session_id is None:
        print()
        print(f"{BOLD}{'='*56}")
        print(f"   ClassGuardian AI — Gaze Violation Agent v3")
        print(f"{'='*56}{RESET}\n")

        while True:
            name = input(f"  {BOLD}Your Name{RESET}          : ").strip()
            if name: break
            print("  Name cannot be empty.")

        while True:
            session = input(f"  {BOLD}Session ID{RESET}         : ").strip()
            if session: break
            print("  Session ID cannot be empty.")

        student_name = name
        session_id   = session
        student_id   = args.student_id or _make_id(name)
    else:
        student_name = args.student_name
        session_id   = args.session_id
        student_id   = args.student_id or _make_id(args.student_name)

    return {
        "session_id"  : session_id,
        "student_id"  : student_id,
        "student_name": student_name,
        "backend_url" : args.backend_url,
        "offline"     : args.offline,
    }


# ════════════════════════════════════════════════════════════
#  SNAPSHOT UTILITIES
# ════════════════════════════════════════════════════════════

def _snapshot_dir(student_name: str, session_id: str) -> Path:
    safe_name    = _re.sub(r"[^a-zA-Z0-9_\-]", "_", student_name)
    safe_session = _re.sub(r"[^a-zA-Z0-9_\-]", "_", session_id)
    d = Path.cwd() / "violations" / safe_name / safe_session
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_snapshot(frame: np.ndarray, student_name: str,
                  session_id: str, direction: str) -> str:
    snap_dir  = _snapshot_dir(student_name, session_id)
    ts_str    = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    file_path = snap_dir / f"{ts_str}_{direction}.jpg"
    cv2.imwrite(str(file_path), frame)
    return str(file_path)


# ════════════════════════════════════════════════════════════
#  GAZE DETECTION  — landmark-ratio method
#
#  All ratios are normalised by face width/height, so they are
#  scale-invariant (work at any webcam distance).
#
#  Image-space coordinates: Y increases downward.
#
#  pitch_ratio > 0  →  nose BELOW face vertical centre  →  LOOKING_DOWN
#  yaw_ratio   > 0  →  nose RIGHT of face horizontal centre (mirror effect)
#                   →  person looking to THEIR LEFT  →  LOOKING_LEFT
#  yaw_ratio   < 0  →  LOOKING_RIGHT
# ════════════════════════════════════════════════════════════

def _lm(landmarks, idx: int, w: int, h: int):
    """Pixel (x, y) for landmark index."""
    p = landmarks[idx]
    return p.x * w, p.y * h


def _dist(a, b):
    return np.hypot(a[0] - b[0], a[1] - b[1])


def _ear(landmarks, ids, w: int, h: int) -> float:
    """Eye Aspect Ratio from 6 landmark indices."""
    pts = [_lm(landmarks, i, w, h) for i in ids]
    P1, P2, P3, P4, P5, P6 = pts
    return (_dist(P2, P6) + _dist(P3, P5)) / (2.0 * _dist(P1, P4) + 1e-6)


def classify_gaze(landmarks, w: int, h: int):
    """
    Returns (direction, yaw_ratio, pitch_ratio, avg_ear).
    direction ∈ {'LOOKING_AT_SCREEN','LOOKING_DOWN','LOOKING_LEFT',
                 'LOOKING_RIGHT','EYES_CLOSED'}
    """
    # ── EAR (eye-closed check) ───────────────────────────────
    left_ear  = _ear(landmarks, LEFT_EYE_IDS,  w, h)
    right_ear = _ear(landmarks, RIGHT_EYE_IDS, w, h)
    avg_ear   = (left_ear + right_ear) / 2.0

    if avg_ear < EAR_CLOSED_THRESHOLD:
        return "EYES_CLOSED", 0.0, 0.0, avg_ear

    # ── Key pixel coords ─────────────────────────────────────
    nose_x,    nose_y    = _lm(landmarks, LM_NOSE_TIP,  w, h)
    fore_x,    fore_y    = _lm(landmarks, LM_FOREHEAD,  w, h)
    chin_x,    chin_y    = _lm(landmarks, LM_CHIN,      w, h)
    left_fx,   _         = _lm(landmarks, LM_LEFT_FACE, w, h)
    right_fx,  _         = _lm(landmarks, LM_RIGHT_FACE,w, h)

    # ── Face bounding dimensions ─────────────────────────────
    face_w = abs(right_fx - left_fx) + 1e-6   # ear-to-ear width
    face_h = abs(chin_y   - fore_y)  + 1e-6   # forehead-to-chin height

    face_cx = (left_fx + right_fx) / 2.0      # horizontal face centre
    face_cy = (fore_y  + chin_y)   / 2.0      # vertical   face centre

    # ── Ratios ───────────────────────────────────────────────
    yaw_ratio   = (nose_x - face_cx) / face_w  # +ve = nose right in image
    pitch_ratio = (nose_y - face_cy) / face_h  # +ve = nose below centre (DOWN)

    # ── Classify ─────────────────────────────────────────────
    if pitch_ratio > PITCH_RATIO_THRESHOLD:
        return "LOOKING_DOWN",  yaw_ratio, pitch_ratio, avg_ear

    if yaw_ratio > YAW_RATIO_THRESHOLD:
        return "LOOKING_LEFT",  yaw_ratio, pitch_ratio, avg_ear

    if yaw_ratio < -YAW_RATIO_THRESHOLD:
        return "LOOKING_RIGHT", yaw_ratio, pitch_ratio, avg_ear

    return "LOOKING_AT_SCREEN", yaw_ratio, pitch_ratio, avg_ear


# ════════════════════════════════════════════════════════════
#  HUD OVERLAY
# ════════════════════════════════════════════════════════════

_GAZE_COLOURS = {
    "LOOKING_AT_SCREEN": (0,   210,  80),
    "LOOKING_DOWN"     : (0,   140, 255),
    "LOOKING_LEFT"     : (0,    80, 255),
    "LOOKING_RIGHT"    : (0,    80, 255),
    "EYES_CLOSED"      : (200,   0, 255),
    "NO_FACE"          : (100, 100, 100),
}
_GAZE_LABELS = {
    "LOOKING_AT_SCREEN": "OK  Looking at Screen",
    "LOOKING_DOWN"     : "!! LOOKING DOWN",
    "LOOKING_LEFT"     : "!! LOOKING LEFT",
    "LOOKING_RIGHT"    : "!! LOOKING RIGHT",
    "EYES_CLOSED"      : "!! EYES CLOSED",
    "NO_FACE"          : "-- No Face Detected --",
}


def draw_overlay(frame, gaze, elapsed, alert_count,
                 student_name, session_id,
                 yaw, pitch, ear) -> np.ndarray:
    h, w = frame.shape[:2]
    colour = _GAZE_COLOURS.get(gaze, (180, 180, 180))
    label  = _GAZE_LABELS.get(gaze,  gaze)

    # Dark top bar
    bar = frame.copy()
    cv2.rectangle(bar, (0, 0), (w, 68), (6, 6, 20), -1)
    cv2.addWeighted(bar, 0.78, frame, 0.22, 0, frame)

    # Row 1 — identity
    cv2.putText(frame,
                f"ClassGuardian | {student_name} | session: {session_id}",
                (10, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.44,
                (130, 175, 240), 1, cv2.LINE_AA)

    # Row 2 — status + timer
    status = label
    if gaze != "LOOKING_AT_SCREEN" and elapsed > 0:
        pct = min(elapsed / VIOLATION_DELAY_SEC, 1.0)
        bar_w = int((w - 20) * pct)
        cv2.rectangle(frame, (10, 44), (10 + bar_w, 52),
                      (0, 0, int(200 * pct)), -1)
        status += f"  [{elapsed:.1f}s / {VIOLATION_DELAY_SEC}s]"
    cv2.putText(frame, status,
                (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.70,
                colour, 2, cv2.LINE_AA)

    # Row 3 — raw debug values  (KEY for tuning!)
    cv2.putText(frame,
                f"pitch={pitch:+.3f}(thr>{PITCH_RATIO_THRESHOLD})  "
                f"yaw={yaw:+.3f}(thr+-{YAW_RATIO_THRESHOLD})  "
                f"EAR={ear:.3f}(thr<{EAR_CLOSED_THRESHOLD})  "
                f"alerts={alert_count}",
                (10, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.36,
                (150, 150, 200), 1, cv2.LINE_AA)

    # Red border when violation is confirmed
    if gaze != "LOOKING_AT_SCREEN" and elapsed >= VIOLATION_DELAY_SEC:
        cv2.rectangle(frame, (2, 2), (w - 2, h - 2), (0, 0, 220), 4)

    return frame


# ════════════════════════════════════════════════════════════
#  WEBSOCKET PAYLOAD BUILDER
# ════════════════════════════════════════════════════════════

def build_gaze_alert(session_id, student_id, student_name,
                     direction, snapshot_path) -> dict:
    return {
        "type"         : "gaze_alert",
        "session_id"   : session_id,
        "student_id"   : student_id,
        "student_name" : student_name,
        "event_type"   : "GAZE_VIOLATION",
        "direction"    : direction,
        "snapshot_path": snapshot_path,
        "timestamp"    : datetime.now().isoformat(),
        "status"       : "violation",
        "message"      : f"Gaze Violation — {direction.replace('_', ' ').title()}",
    }


# ════════════════════════════════════════════════════════════
#  AGENT STATE
# ════════════════════════════════════════════════════════════

class GazeState:
    def __init__(self):
        self.current_gaze    : str   = "LOOKING_AT_SCREEN"
        self.violation_start : float = None
        self.violation_sent  : bool  = False
        self.last_alert_time : float = 0.0
        self.alert_count     : int   = 0

    def record_off_start(self):
        if self.violation_start is None:
            self.violation_start = time.time()

    def seconds_off(self) -> float:
        return 0.0 if self.violation_start is None else time.time() - self.violation_start

    def reset_violation(self):
        self.violation_start = None
        self.violation_sent  = False

    def cooldown_ok(self) -> bool:
        return (time.time() - self.last_alert_time) >= COOLDOWN_SEC


# ════════════════════════════════════════════════════════════
#  CORE DETECTION LOOP
#  websocket=None → offline mode
# ════════════════════════════════════════════════════════════

async def gaze_loop(websocket, ws_lock, state: GazeState,
                    session_id, student_id, student_name,
                    stop: asyncio.Event) -> None:

    if not MP_AVAILABLE:
        cprint(RED, student_id, "MediaPipe is not installed! Run: pip install mediapipe")
        stop.set(); return

    if not ensure_model():
        cprint(RED, student_id,
               f"Cannot load face_landmarker.task — "
               f"download it manually from:\n  {MODEL_URL}")
        stop.set(); return

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        cprint(RED, student_id, "Webcam not found — cannot start.")
        stop.set(); return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    cprint(GREEN, student_id,
           f"Gaze detection started  |  session={session_id}")
    cprint(CYAN,  student_id,
           f"Thresholds → pitch>{PITCH_RATIO_THRESHOLD}  "
           f"|yaw|>{YAW_RATIO_THRESHOLD}  EAR<{EAR_CLOSED_THRESHOLD}  "
           f"grace={VIOLATION_DELAY_SEC}s")
    cprint(CYAN,  student_id,
           "Watch the preview window for live pitch/yaw/EAR values.")
    cprint(YELLOW, student_id, "Press  Q  in the preview window to quit.\n")

    interval = 1.0 / POLL_FPS

    # ── Create FaceLandmarker (new Tasks API) ────────────────
    base_opts = mp_python.BaseOptions(model_asset_path=str(MODEL_PATH))
    fl_opts   = mp_vision.FaceLandmarkerOptions(
        base_options                  = base_opts,
        running_mode                  = mp_vision.RunningMode.IMAGE,
        num_faces                     = 1,
        min_face_detection_confidence = 0.5,
        min_face_presence_confidence  = 0.5,
        min_tracking_confidence       = 0.5,
        output_face_blendshapes       = False,
        output_facial_transformation_matrixes = False,
    )

    with mp_vision.FaceLandmarker.create_from_options(fl_opts) as landmarker:

        while not stop.is_set():
            t0 = time.time()

            ret, frame = cap.read()
            if not ret:
                await asyncio.sleep(0.1)
                continue

            h, w = frame.shape[:2]

            # Convert frame for MediaPipe
            rgb     = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_img  = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result  = landmarker.detect(mp_img)

            # ── No face detected ──────────────────────────────
            if not result.face_landmarks:
                state.current_gaze = "NO_FACE"
                state.reset_violation()
                cprint(YELLOW, student_id, "[GAZE] No face detected — please face the camera")

                display = frame.copy()
                cv2.putText(display, "No face detected — please face the camera",
                            (10, h // 2), cv2.FONT_HERSHEY_SIMPLEX,
                            0.65, (0, 60, 255), 2, cv2.LINE_AA)
                cv2.imshow("ClassGuardian — Gaze Monitor", display)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    stop.set(); break
                await asyncio.sleep(max(0.0, interval - (time.time() - t0)))
                continue

            # ── Classify gaze ─────────────────────────────────
            landmarks = result.face_landmarks[0]   # list of NormalizedLandmark
            gaze, yaw_r, pitch_r, ear = classify_gaze(landmarks, w, h)
            state.current_gaze = gaze

            # Always print raw values — so you can verify detection is working
            icon = "OK " if gaze == "LOOKING_AT_SCREEN" else "!!!"
            cprint(
                GREEN if gaze == "LOOKING_AT_SCREEN" else YELLOW,
                student_id,
                f"[{icon}] {gaze:<22} "
                f"pitch={pitch_r:+.3f}(>{PITCH_RATIO_THRESHOLD})  "
                f"yaw={yaw_r:+.3f}(+-{YAW_RATIO_THRESHOLD})  "
                f"EAR={ear:.3f}(<{EAR_CLOSED_THRESHOLD})"
            )

            # ── Violation state machine ───────────────────────
            if gaze != "LOOKING_AT_SCREEN":
                state.record_off_start()
                elapsed = state.seconds_off()

                if (elapsed >= VIOLATION_DELAY_SEC
                        and not state.violation_sent
                        and state.cooldown_ok()):

                    # Save snapshot
                    snap_path = save_snapshot(
                        frame, student_name, session_id, gaze
                    )
                    cprint(RED, student_id, f"VIOLATION CONFIRMED — {gaze}")
                    cprint(RED, student_id, f"   Snapshot saved → {snap_path}")

                    # Send to backend (if online)
                    if websocket is not None:
                        payload = build_gaze_alert(
                            session_id, student_id, student_name,
                            gaze, snap_path,
                        )
                        try:
                            async with ws_lock:
                                await websocket.send(json.dumps(payload))
                            cprint(YELLOW, student_id,
                                   f"   Alert #{state.alert_count + 1} "
                                   f"sent to backend → Excel will be updated")
                        except Exception as exc:
                            cprint(RED, student_id,
                                   f"   WebSocket error: {exc}")
                            stop.set(); break
                    else:
                        cprint(YELLOW, student_id,
                               "   [OFFLINE] Snapshot saved locally only")

                    state.alert_count    += 1
                    state.violation_sent  = True
                    state.last_alert_time = time.time()

            else:
                if state.violation_start is not None:
                    cprint(GREEN, student_id, "   Returned to screen — timer cleared")
                state.reset_violation()

            # ── HUD ───────────────────────────────────────────
            display = draw_overlay(
                frame.copy(), gaze,
                elapsed      = state.seconds_off(),
                alert_count  = state.alert_count,
                student_name = student_name,
                session_id   = session_id,
                yaw          = yaw_r,
                pitch        = pitch_r,
                ear          = ear,
            )
            cv2.imshow("ClassGuardian — Gaze Monitor", display)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                cprint(YELLOW, student_id, "Quit via keyboard")
                stop.set(); break

            await asyncio.sleep(max(0.0, interval - (time.time() - t0)))

    cap.release()
    cv2.destroyAllWindows()
    cprint(YELLOW, student_id,
           f"Camera released. Total violations flagged: {state.alert_count}")


# ════════════════════════════════════════════════════════════
#  OFFLINE RUNNER
# ════════════════════════════════════════════════════════════

async def run_offline(session_id, student_id, student_name) -> None:
    cprint(CYAN, student_id, "OFFLINE mode -- no backend required")
    cprint(CYAN, student_id,
           f"Snapshots -> violations/{student_name}/{session_id}/")
    state = GazeState()
    stop  = asyncio.Event()
    await gaze_loop(None, None, state,
                    session_id, student_id, student_name, stop)


# ════════════════════════════════════════════════════════════
#  ONLINE RUNNER  (WebSocket + auto-reconnect)
# ════════════════════════════════════════════════════════════

async def run_online(session_id, student_id, student_name, backend_url) -> None:
    if not WS_AVAILABLE:
        cprint(RED, student_id,
               "websockets not installed — running in offline mode instead")
        await run_offline(session_id, student_id, student_name)
        return

    ws_url    = f"{backend_url}{session_id}/{student_id}"
    state     = GazeState()
    user_quit = False

    print(f"\n{BOLD}{'='*58}")
    print(f"  ClassGuardian AI — Gaze Violation Agent v3")
    print(f"  Student  : {student_name} ({student_id})")
    print(f"  Session  : {session_id}")
    print(f"  Backend  : {ws_url}")
    print(f"  Snapshots: violations/{student_name}/{session_id}/")
    print(f"{'='*58}{RESET}\n")

    while not user_quit:
        stop = asyncio.Event()
        try:
            cprint(CYAN, student_id, f"Connecting → {ws_url} ...")
            async with websockets.connect(
                ws_url, ping_interval=20, ping_timeout=10
            ) as ws:
                cprint(GREEN, student_id, "WebSocket connected!")
                ws_lock = asyncio.Lock()
                await gaze_loop(ws, ws_lock, state,
                                session_id, student_id, student_name, stop)
                # gaze_loop returned normally → user pressed Q
                user_quit = True

        except (websockets.ConnectionClosedError, ConnectionRefusedError) as exc:
            cprint(RED, student_id,
                   f"Connection issue ({exc}) — retrying in {RECONNECT_DELAY_SEC}s ...")
        except Exception as exc:
            cprint(RED, student_id,
                   f"Error: {exc} — retrying in {RECONNECT_DELAY_SEC}s ...")
        finally:
            stop.set()

        if not user_quit:
            await asyncio.sleep(RECONNECT_DELAY_SEC)


# ════════════════════════════════════════════════════════════
#  ENTRY POINT
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    cfg = get_config()

    print(f"\n{BOLD}{'='*58}")
    print(f"  ClassGuardian AI — Gaze Violation Agent v3")
    print(f"  Student  : {cfg['student_name']} ({cfg['student_id']})")
    print(f"  Session  : {cfg['session_id']}")
    mode = ("OFFLINE (local snapshots only)"
            if cfg["offline"] else f"ONLINE → {cfg['backend_url']}")
    print(f"  Mode     : {mode}")
    print(f"{'='*58}{RESET}\n")

    try:
        if cfg["offline"]:
            asyncio.run(run_offline(
                cfg["session_id"],
                cfg["student_id"],
                cfg["student_name"],
            ))
        else:
            asyncio.run(run_online(
                cfg["session_id"],
                cfg["student_id"],
                cfg["student_name"],
                cfg["backend_url"],
            ))
    except KeyboardInterrupt:
        print(f"\n{YELLOW}{BOLD}Gaze monitor stopped.{RESET}")
        sys.exit(0)
