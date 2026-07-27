from fastapi import FastAPI, WebSocket, UploadFile, File, Request, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from ultralytics import YOLO

import cv2
import numpy as np
import json
import io
from datetime import datetime
import openpyxl
from openpyxl.styles import (
    PatternFill, Font, Alignment, Border, Side
)
from openpyxl.utils import get_column_letter


app = FastAPI(
    title="Multi-Agent Secure Exam Monitoring System",
    version="2.0.0"
)

app.mount(
    "/static",
    StaticFiles(directory="backend/static"),
    name="static"
)

templates = Jinja2Templates(directory="backend/templates")


# ════════════════════════════════════════════════════════════
#  GLOBAL STATE
# ════════════════════════════════════════════════════════════

# Session registry  →  { session_id: { student_id: { name, ... } } }
sessions: dict[str, dict] = {}

# Live connected student sockets  →  { student_id: runtime_dict }
students: dict[str, dict] = {}

# Faculty dashboard WebSocket clients (all sessions share one dashboard)
faculty_clients: list[WebSocket] = []

# App-switch violation log — last 100 events across all students
app_switch_log: list[dict] = []

# Browser tab-switch log — last 100 events across all students
tab_switch_log: list[dict] = []

# Gaze violation log — last 200 events across all students
gaze_violation_log: list[dict] = []

# ── Master activity log — every event timestamped, used for Excel export
activity_log: list[dict] = []

# Summary stats per student (persists after disconnect for the report)
student_summary: dict[str, dict] = {}

# YOLO model (loaded once)
model = YOLO("yolov8n.pt")


# ════════════════════════════════════════════════════════════
#  HELPERS
# ════════════════════════════════════════════════════════════

def make_student_runtime(websocket: WebSocket, session_id: str, student_id: str) -> dict:
    """Create the runtime dict stored per connected student."""
    return {
        "websocket"             : websocket,
        "session_id"            : session_id,
        "student_id"            : student_id,
        "name"                  : _session_student_name(session_id, student_id),
        "latest_frame"          : None,
        "latest_webcam"         : None,
        "processed_webcam"      : None,
        "status"                : "online",
        "ai_status"             : "🟢 Safe",
        "alert_count"           : 0,
        "app_switch_count"      : 0,
        "tab_switch_count"      : 0,
        "last_alert"            : None,
        # YOLO flags
        "phone_alert_active"    : False,
        "multiple_person_active": False,
        "no_person_active"      : False,
        # App-switch flag
        "app_switch_active"     : False,
        # Gaze-violation fields
        "gaze_violation_count"  : 0,
        "last_gaze_direction"   : None,
    }


def _session_student_name(session_id: str, student_id: str) -> str:
    """Look up display name from session registry, fall back to student_id."""
    return (
        sessions
        .get(session_id, {})
        .get(student_id, {})
        .get("name", student_id)
    )


def raise_yolo_alert(student: dict, alert_key: str, alert_message: str) -> None:
    if not student[alert_key]:
        student["alert_count"] += 1
        student["last_alert"] = alert_message
        student[alert_key] = True


def log_activity(
    event_type: str,
    student_id: str,
    session_id: str,
    student_name: str = "",
    detail: str = "",
    severity: str = "info",        # info | warning | danger
) -> None:
    """Append one row to the master activity_log."""
    activity_log.append({
        "timestamp"   : datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "session_id"  : session_id,
        "student_id"  : student_id,
        "student_name": student_name,
        "event_type"  : event_type,
        "detail"      : detail,
        "severity"    : severity,
    })


async def broadcast_to_faculty(payload: dict) -> None:
    """
    Push a JSON event to every connected faculty dashboard.
    Debug print included (requirement §9).
    """
    msg = json.dumps(payload)
    print(
        f"[BROADCAST → FACULTY] type={payload.get('type')} "
        f"student={payload.get('student_id', '—')}"
    )
    dead: list[WebSocket] = []
    for ws in faculty_clients:
        try:
            await ws.send_text(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        faculty_clients.remove(ws)


# ════════════════════════════════════════════════════════════
#  SESSION MANAGEMENT ENDPOINTS
# ════════════════════════════════════════════════════════════

@app.post("/session/create")
async def create_session(request: Request):
    """
    Create or update an exam session with a roster of students.

    Body (JSON):
    {
        "session_id": "session123",
        "students": {
            "student_001": {"name": "Deepan"},
            "student_002": {"name": "Arun"},
            "student_003": {"name": "Giri"}
        }
    }
    """
    body = await request.json()
    session_id = body.get("session_id")
    student_list = body.get("students", {})

    if not session_id:
        return JSONResponse({"error": "session_id required"}, status_code=400)

    sessions[session_id] = student_list
    print(f"[SESSION CREATED] {session_id} — {list(student_list.keys())}")

    # Notify faculty dashboard that a session was created
    await broadcast_to_faculty({
        "type"      : "session_created",
        "session_id": session_id,
        "students"  : student_list,
        "timestamp" : datetime.now().isoformat(),
    })

    return {"status": "ok", "session_id": session_id, "students": student_list}


@app.get("/session/{session_id}")
def get_session(session_id: str):
    """Return the roster for a session."""
    if session_id not in sessions:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    return {"session_id": session_id, "students": sessions[session_id]}


@app.get("/sessions")
def list_sessions():
    """Return all registered sessions and their student rosters."""
    return sessions


# ════════════════════════════════════════════════════════════
#  DASHBOARD
# ════════════════════════════════════════════════════════════

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="dashboard.html", context={})


# ════════════════════════════════════════════════════════════
#  HOME
# ════════════════════════════════════════════════════════════

@app.get("/")
def home():
    return {"message": "ClassGuardian AI Backend v2 — Running 🚀"}


# ════════════════════════════════════════════════════════════
#  STUDENTS REST API  (used by dashboard polling)
# ════════════════════════════════════════════════════════════

@app.get("/students")
def get_students():
    """Return runtime state for all currently-connected students."""
    return [
        {
            "id"                  : sid,
            "session_id"          : data["session_id"],
            "name"                : data["name"],
            "status"              : data["status"],
            "ai_status"           : data["ai_status"],
            "alert_count"         : data["alert_count"],
            "app_switch_count"    : data["app_switch_count"],
            "tab_switch_count"    : data["tab_switch_count"],
            "last_alert"          : data["last_alert"],
            "gaze_violation_count": data.get("gaze_violation_count", 0),
            "last_gaze_direction" : data.get("last_gaze_direction"),
        }
        for sid, data in students.items()
    ]


# ════════════════════════════════════════════════════════════
#  LIVE SCREEN FRAME ENDPOINTS
# ════════════════════════════════════════════════════════════

@app.get("/frame/{student_id}")
def get_frame(student_id: str):
    if student_id not in students:
        return JSONResponse({"error": "Student Not Found"}, status_code=404)
    frame = students[student_id]["latest_frame"]
    if frame is None:
        return JSONResponse({"error": "Frame Not Available"}, status_code=404)
    _, jpeg = cv2.imencode(".jpg", frame)
    return Response(content=jpeg.tobytes(), media_type="image/jpeg")


@app.get("/webcam_frame/{student_id}")
def get_webcam_frame(student_id: str):
    if student_id not in students:
        return JSONResponse({"error": "Student Not Found"}, status_code=404)
    frame = students[student_id]["processed_webcam"]
    if frame is None:
        return JSONResponse({"error": "Frame Not Available"}, status_code=404)
    _, jpeg = cv2.imencode(".jpg", frame)
    return Response(content=jpeg.tobytes(), media_type="image/jpeg")


# ════════════════════════════════════════════════════════════
#  WEBCAM UPLOAD + YOLO
# ════════════════════════════════════════════════════════════

@app.post("/webcam/{student_id}")
async def upload_webcam(student_id: str, file: UploadFile = File(...)):
    if student_id not in students:
        return {"status": "student not found"}

    image_bytes = await file.read()
    students[student_id]["latest_webcam"] = image_bytes

    np_array = np.frombuffer(image_bytes, np.uint8)
    frame    = cv2.imdecode(np_array, cv2.IMREAD_COLOR)
    if frame is None:
        return {"status": "invalid image"}

    results        = model(frame, verbose=False)
    annotated      = results[0].plot()
    students[student_id]["processed_webcam"] = annotated

    phone_detected = False
    person_count   = 0

    for result in results:
        for box in result.boxes:
            class_name = model.names[int(box.cls[0])]
            if class_name == "cell phone":
                phone_detected = True
            elif class_name == "person":
                person_count += 1

    student = students[student_id]

    if phone_detected:
        student["ai_status"] = "🔴 Phone Detected"
        raise_yolo_alert(student, "phone_alert_active", "Phone Detected")
        student["multiple_person_active"] = False
        student["no_person_active"]       = False

    elif person_count == 0:
        student["ai_status"] = "🟡 No Person"
        raise_yolo_alert(student, "no_person_active", "No Person")
        student["phone_alert_active"]     = False
        student["multiple_person_active"] = False

    elif person_count > 1:
        student["ai_status"] = "🟠 Multiple Persons"
        raise_yolo_alert(student, "multiple_person_active", "Multiple Persons")
        student["phone_alert_active"] = False
        student["no_person_active"]   = False

    else:
        student["ai_status"]             = "🟢 Safe"
        student["last_alert"]            = None
        student["phone_alert_active"]    = False
        student["multiple_person_active"]= False
        student["no_person_active"]      = False

    print(f"[YOLO] {student_id} | Persons: {person_count} | Phone: {phone_detected}")
    return {"status": "ok"}


# ════════════════════════════════════════════════════════════
#  WEBSOCKET — Faculty Dashboard  (/ws/faculty)
# ════════════════════════════════════════════════════════════

@app.websocket("/ws/faculty")
async def faculty_websocket(websocket: WebSocket):
    await websocket.accept()
    faculty_clients.append(websocket)
    print("[WS] Faculty dashboard connected")

    # Send current snapshot immediately so the dashboard is up-to-date on load
    snapshot = {
        "type"     : "snapshot",
        "sessions" : sessions,
        "students" : [
            {
                "id"              : sid,
                "session_id"      : d["session_id"],
                "name"            : d["name"],
                "status"          : d["status"],
                "ai_status"       : d["ai_status"],
                "alert_count"     : d["alert_count"],
                "app_switch_count": d["app_switch_count"],
                "last_alert"      : d["last_alert"],
            }
            for sid, d in students.items()
        ],
    }
    try:
        await websocket.send_text(json.dumps(snapshot))
    except Exception:
        pass

    try:
        while True:
            await websocket.receive_text()  # keep connection alive
    except (WebSocketDisconnect, Exception):
        if websocket in faculty_clients:
            faculty_clients.remove(websocket)
        print("[WS] Faculty dashboard disconnected")


# ════════════════════════════════════════════════════════════
#  WEBSOCKET — Student Agent  (/ws/{session_id}/{student_id})
# ════════════════════════════════════════════════════════════

@app.websocket("/ws/{session_id}/{student_id}")
async def student_websocket(websocket: WebSocket, session_id: str, student_id: str):
    await websocket.accept()

    # Auto-register student in session if not pre-registered
    if session_id not in sessions:
        sessions[session_id] = {}
    if student_id not in sessions[session_id]:
        sessions[session_id][student_id] = {"name": student_id}

    students[student_id] = make_student_runtime(websocket, session_id, student_id)
    student_name = students[student_id]["name"]

    print(f"[WS] {student_id} connected | session: {session_id}")

    # Log to activity master log
    log_activity(
        event_type   = "CONNECTED",
        student_id   = student_id,
        session_id   = session_id,
        student_name = student_name,
        detail       = f"Student joined session {session_id}",
        severity     = "info",
    )

    # Notify faculty of connection
    await broadcast_to_faculty({
        "type"       : "student_connected",
        "session_id" : session_id,
        "student_id" : student_id,
        "name"       : student_name,
        "timestamp"  : datetime.now().isoformat(),
    })

    try:
        while True:
            message = await websocket.receive()

            # ── Text JSON — ai_alert / student_warning ────────
            if (
                message["type"] == "websocket.receive"
                and message.get("text")
            ):
                try:
                    payload = json.loads(message["text"])
                except json.JSONDecodeError:
                    continue

                msg_type   = payload.get("type", "")
                # IMPORTANT: always use the student_id from the URL, not the payload,
                # to prevent spoofing / routing confusion.
                payload["student_id"] = student_id

                # ── DEBUG §9: print event received in backend ──
                print(
                    f"[EVENT RECEIVED] student={student_id} "
                    f"| type={msg_type} "
                    f"| app={payload.get('app_name','—')} "
                    f"| window={payload.get('window_title','—')}"
                )

                if msg_type == "ai_alert":
                    student = students[student_id]
                    event_type = payload.get("event_type", "APP_SWITCH")
                    sname = student.get("name", student_id)

                    if event_type == "TAB_SWITCH":
                        student["ai_status"]        = "🟡 Tab Switch"
                        student["alert_count"]      += 1
                        student["tab_switch_count"] += 1
                        student["last_alert"]        = "TAB_SWITCH"
                        student["app_switch_active"] = True

                        # Keep tab-switch log (max 100)
                        tab_switch_log.append(payload)
                        if len(tab_switch_log) > 100:
                            tab_switch_log.pop(0)

                        log_activity(
                            event_type   = "TAB_SWITCH",
                            student_id   = student_id,
                            session_id   = session_id,
                            student_name = sname,
                            detail       = payload.get("message", "Browser tab switched"),
                            severity     = "warning",
                        )
                    else:
                        student["ai_status"]        = "🔴 App Switch"
                        student["alert_count"]      += 1
                        student["app_switch_count"] += 1
                        student["last_alert"]        = payload.get("event_type", "APP_SWITCH")
                        student["app_switch_active"] = True

                        # Keep global app-switch log (max 100)
                        app_switch_log.append(payload)
                        if len(app_switch_log) > 100:
                            app_switch_log.pop(0)

                        log_activity(
                            event_type   = "APP_SWITCH",
                            student_id   = student_id,
                            session_id   = session_id,
                            student_name = sname,
                            detail       = f"App: {payload.get('app_name','?')} | Window: {payload.get('window_title','?')}",
                            severity     = "danger",
                        )

                    # Push to ALL faculty dashboards
                    await broadcast_to_faculty(payload)

                elif msg_type == "gaze_alert":
                    # ── Gaze Violation ─────────────────────────────
                    student   = students[student_id]
                    sname     = student.get("name", student_id)
                    direction = payload.get("direction", "UNKNOWN")

                    student["alert_count"]          += 1
                    student["gaze_violation_count"] += 1
                    student["last_gaze_direction"]   = direction
                    student["last_alert"]            = f"GAZE: {direction}"
                    student["ai_status"]             = f"👁 Gaze Violation"

                    # Append to gaze log (capped at 200)
                    gaze_violation_log.append(payload)
                    if len(gaze_violation_log) > 200:
                        gaze_violation_log.pop(0)

                    print(
                        f"[GAZE] {student_id} | direction={direction} "
                        f"| snapshot={payload.get('snapshot_path', '—')}"
                    )

                    log_activity(
                        event_type   = "GAZE_VIOLATION",
                        student_id   = student_id,
                        session_id   = session_id,
                        student_name = sname,
                        detail       = (
                            f"Direction: {direction} | "
                            f"Snapshot: {payload.get('snapshot_path', '—')}"
                        ),
                        severity     = "danger",
                    )

                    await broadcast_to_faculty(payload)

                elif msg_type == "student_warning":
                    print(f"[WARNING] {student_id}: {payload.get('message')}")

            # ── Binary — screen frame ─────────────────────────
            elif (
                message["type"] == "websocket.receive"
                and message.get("bytes")
            ):
                data   = message["bytes"]
                np_arr = np.frombuffer(data, np.uint8)
                frame  = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
                if frame is not None:
                    students[student_id]["latest_frame"] = frame
                    if students[student_id].get("app_switch_active"):
                        students[student_id]["app_switch_active"] = False

    except (WebSocketDisconnect, Exception) as exc:
        print(f"[WS] {student_id} disconnected ({type(exc).__name__})")
        s = students.pop(student_id, None)

        # Persist a summary snapshot for the Excel report
        if s:
            student_summary[student_id] = {
                "session_id"          : s["session_id"],
                "student_id"          : student_id,
                "student_name"        : s.get("name", student_id),
                "alert_count"         : s["alert_count"],
                "app_switch_count"    : s["app_switch_count"],
                "tab_switch_count"    : s["tab_switch_count"],
                "gaze_violation_count": s.get("gaze_violation_count", 0),
                "last_alert"          : s.get("last_alert") or "None",
                "disconnected_at"     : datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

        sname = s.get("name", student_id) if s else student_id
        log_activity(
            event_type   = "DISCONNECTED",
            student_id   = student_id,
            session_id   = session_id,
            student_name = sname,
            detail       = "Student left the session",
            severity     = "info",
        )

        await broadcast_to_faculty({
            "type"       : "student_disconnected",
            "session_id" : session_id,
            "student_id" : student_id,
            "timestamp"  : datetime.now().isoformat(),
        })


# ════════════════════════════════════════════════════════════
#  APP-SWITCH LOG API
# ════════════════════════════════════════════════════════════

@app.get("/app_switch_log")
def get_app_switch_log():
    """Return the last 100 app-switch violation events (all students)."""
    return app_switch_log


@app.get("/app_switch_log/{student_id}")
def get_student_app_switch_log(student_id: str):
    """Return app-switch events for a single student."""
    return [e for e in app_switch_log if e.get("student_id") == student_id]


# ════════════════════════════════════════════════════════════
#  TAB-SWITCH LOG API  (browser-side tab visibility events)
# ════════════════════════════════════════════════════════════

@app.get("/tab_switch_log")
def get_tab_switch_log():
    """Return the last 100 browser tab-switch events (all students)."""
    return tab_switch_log


@app.get("/tab_switch_log/{student_id}")
def get_student_tab_switch_log(student_id: str):
    """Return browser tab-switch events for a single student."""
    return [e for e in tab_switch_log if e.get("student_id") == student_id]


# ════════════════════════════════════════════════════════════
#  EXCEL EXPORT  (/export/excel)
# ════════════════════════════════════════════════════════════

def _apply_header(ws, headers: list[str], fill_hex: str = "1E3352") -> None:
    """Write a bold, coloured header row."""
    fill   = PatternFill("solid", fgColor=fill_hex)
    font   = Font(bold=True, color="FFFFFF", size=11)
    border = Border(
        bottom=Side(style="medium", color="3B82F6"),
    )
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill      = fill
        cell.font      = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border    = border
    ws.row_dimensions[1].height = 28


def _auto_width(ws, min_w: int = 12, max_w: int = 55) -> None:
    """Auto-fit column widths based on content."""
    for col in ws.columns:
        length = max(
            (len(str(cell.value)) if cell.value is not None else 0 for cell in col),
            default=min_w,
        )
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(
            max(length + 4, min_w), max_w
        )


SEVERITY_FILLS = {
    "info"   : PatternFill("solid", fgColor="1A2E4A"),
    "warning": PatternFill("solid", fgColor="3D2E00"),
    "danger" : PatternFill("solid", fgColor="3D0A0A"),
}
SEVERITY_FONTS = {
    "info"   : Font(color="C0D0E8", size=10),
    "warning": Font(color="FFD966", size=10),
    "danger" : Font(color="FF8080", size=10),
}


@app.get("/export/excel")
def export_excel():
    """
    Generate and stream a styled Excel workbook containing:
      Sheet 1 — Session Info
      Sheet 2 — Full Activity Log (all events)
      Sheet 3 — Violations only (TAB_SWITCH + APP_SWITCH)
      Sheet 4 — Student Summary
    """
    wb = openpyxl.Workbook()

    # ── 1. Session Info ──────────────────────────────────────
    ws_info = wb.active
    ws_info.title = "Session Info"
    ws_info.sheet_view.showGridLines = False

    title_font  = Font(bold=True, size=14, color="3B82F6")
    label_font  = Font(bold=True, size=11, color="C0D0E8")
    value_font  = Font(size=11, color="E2E8F0")
    dark_fill   = PatternFill("solid", fgColor="060D1A")

    ws_info.column_dimensions["A"].width = 30
    ws_info.column_dimensions["B"].width = 45

    meta_rows = [
        ("ClassGuardian AI — Session Report", ""),
        ("Generated at",  datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Sessions",      ", ".join(sessions.keys()) or "—"),
        ("Total Students Tracked", len(student_summary) + len(students)),
        ("Total Events Logged",    len(activity_log)),
        ("Total Violations",
         sum(1 for e in activity_log if e["severity"] in ("warning", "danger"))),
        ("App Switches",      len(app_switch_log)),
        ("Tab Switches",      len(tab_switch_log)),
        ("Gaze Violations",   len(gaze_violation_log)),
    ]

    for r, (label, value) in enumerate(meta_rows, 1):
        ca = ws_info.cell(row=r, column=1, value=label)
        cb = ws_info.cell(row=r, column=2, value=value)
        ca.fill = dark_fill
        cb.fill = dark_fill
        if r == 1:
            ca.font = title_font
            ws_info.merge_cells(start_row=1, start_column=1, end_row=1, end_column=2)
            ca.alignment = Alignment(horizontal="center")
        else:
            ca.font = label_font
            cb.font = value_font
        ws_info.row_dimensions[r].height = 22

    # ── 2. Full Activity Log ─────────────────────────────────
    ws_log = wb.create_sheet("Activity Log")
    ws_log.sheet_view.showGridLines = False

    log_headers = ["Timestamp", "Session ID", "Student ID", "Student Name",
                   "Event Type", "Detail", "Severity"]
    _apply_header(ws_log, log_headers)
    ws_log.freeze_panes = "A2"

    for r, ev in enumerate(activity_log, 2):
        sev = ev.get("severity", "info")
        row_fill = SEVERITY_FILLS.get(sev, SEVERITY_FILLS["info"])
        row_font = SEVERITY_FONTS.get(sev, SEVERITY_FONTS["info"])
        vals = [
            ev.get("timestamp"),
            ev.get("session_id"),
            ev.get("student_id"),
            ev.get("student_name"),
            ev.get("event_type"),
            ev.get("detail"),
            sev.upper(),
        ]
        for c, val in enumerate(vals, 1):
            cell = ws_log.cell(row=r, column=c, value=val)
            cell.fill = row_fill
            cell.font = row_font
            cell.alignment = Alignment(vertical="center", wrap_text=False)
        ws_log.row_dimensions[r].height = 18

    _auto_width(ws_log)

    # ── 3. Violations only (App + Tab + Gaze) ───────────────
    ws_viol = wb.create_sheet("Violations")
    ws_viol.sheet_view.showGridLines = False

    viol_headers = ["Timestamp", "Session ID", "Student ID", "Student Name",
                    "Violation Type", "App / Detail / Direction", "Window / Snapshot"]
    _apply_header(ws_viol, viol_headers, fill_hex="7F1D1D")
    ws_viol.freeze_panes = "A2"

    # Merge all violation sources and sort chronologically
    all_violations = app_switch_log + tab_switch_log + gaze_violation_log
    all_violations.sort(key=lambda x: x.get("timestamp", ""))

    for r, ev in enumerate(all_violations, 2):
        etype  = ev.get("event_type", "")
        is_tab  = etype == "TAB_SWITCH"
        is_gaze = etype == "GAZE_VIOLATION"
        if is_gaze:
            row_fill = PatternFill("solid", fgColor="2A1A4A")
            row_font = Font(color="CF9FFF", size=10)
        elif is_tab:
            row_fill = PatternFill("solid", fgColor="3D2E00")
            row_font = Font(color="FFD966", size=10)
        else:
            row_fill = PatternFill("solid", fgColor="3D0A0A")
            row_font = Font(color="FF8080", size=10)

        if is_gaze:
            detail   = ev.get("direction", "—")
            window   = ev.get("snapshot_path", "—")
        else:
            detail   = ev.get("app_name", ev.get("detail", "—"))
            window   = ev.get("window_title", "—")

        vals = [
            ev.get("timestamp", ""),
            ev.get("session_id", ""),
            ev.get("student_id", ""),
            ev.get("student_name", ""),
            etype,
            detail,
            window,
        ]
        for c, val in enumerate(vals, 1):
            cell = ws_viol.cell(row=r, column=c, value=val)
            cell.fill = row_fill
            cell.font = row_font
            cell.alignment = Alignment(vertical="center")
        ws_viol.row_dimensions[r].height = 18

    _auto_width(ws_viol)

    # ── 4a. Gaze Violations dedicated sheet ──────────────────
    ws_gaze = wb.create_sheet("Gaze Violations")
    ws_gaze.sheet_view.showGridLines = False

    gaze_headers = [
        "Timestamp", "Student Name", "Student ID",
        "Session ID", "Direction", "Snapshot Path",
    ]
    _apply_header(ws_gaze, gaze_headers, fill_hex="2A1A4A")
    ws_gaze.freeze_panes = "A2"

    gaze_fill = PatternFill("solid", fgColor="180D2E")

    for r, ev in enumerate(gaze_violation_log, 2):
        direction = ev.get("direction", "—")
        dir_color = (
            "FF6B6B" if "RIGHT" in direction or "LEFT" in direction
            else "FFD966" if "DOWN" in direction
            else "CF9FFF" if "CLOSED" in direction
            else "C0D0E8"
        )
        vals = [
            ev.get("timestamp", ""),
            ev.get("student_name", ""),
            ev.get("student_id", ""),
            ev.get("session_id", ""),
            direction,
            ev.get("snapshot_path", "—"),
        ]
        for c, val in enumerate(vals, 1):
            cell = ws_gaze.cell(row=r, column=c, value=val)
            cell.fill = gaze_fill
            cell.font = Font(
                color=dir_color if c == 5 else "C0D0E8",
                bold=(c == 5),
                size=10,
            )
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in (1, 5) else "left",
            )
        ws_gaze.row_dimensions[r].height = 18

    _auto_width(ws_gaze)

    # ── 5. Student Summary ───────────────────────────────────
    ws_sum = wb.create_sheet("Student Summary")
    ws_sum.sheet_view.showGridLines = False

    sum_headers = [
        "Student ID", "Student Name", "Session ID",
        "Total Alerts", "App Switches", "Tab Switches", "Gaze Violations",
        "Last Alert", "Disconnected At", "Risk Level",
    ]
    _apply_header(ws_sum, sum_headers, fill_hex="0F2040")
    ws_sum.freeze_panes = "A2"

    # Merge currently-connected students + already-disconnected ones
    all_students: list[dict] = list(student_summary.values())
    seen_ids = {s["student_id"] for s in all_students}
    for sid, data in students.items():
        if sid not in seen_ids:
            all_students.append({
                "session_id"          : data["session_id"],
                "student_id"          : sid,
                "student_name"        : data.get("name", sid),
                "alert_count"         : data["alert_count"],
                "app_switch_count"    : data["app_switch_count"],
                "tab_switch_count"    : data["tab_switch_count"],
                "gaze_violation_count": data.get("gaze_violation_count", 0),
                "last_alert"          : data.get("last_alert") or "None",
                "disconnected_at"     : "Still connected",
            })

    for r, s in enumerate(all_students, 2):
        total = s.get("alert_count", 0)
        risk  = "🔴 HIGH" if total >= 5 else ("🟡 MEDIUM" if total >= 2 else "🟢 LOW")
        risk_color = "FF6B6B" if total >= 5 else ("FFD966" if total >= 2 else "6BCB77")
        row_fill = PatternFill("solid", fgColor="0D1B2E")

        vals = [
            s.get("student_id"),
            s.get("student_name"),
            s.get("session_id"),
            s.get("alert_count", 0),
            s.get("app_switch_count", 0),
            s.get("tab_switch_count", 0),
            s.get("gaze_violation_count", 0),
            s.get("last_alert", "None"),
            s.get("disconnected_at", "—"),
            risk,
        ]
        center_cols = (4, 5, 6, 7, 10)
        for c, val in enumerate(vals, 1):
            cell = ws_sum.cell(row=r, column=c, value=val)
            cell.fill = row_fill
            cell.font = Font(
                color="E2E8F0" if c != 10 else risk_color,
                size=10,
            )
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in center_cols else "left",
            )
        ws_sum.row_dimensions[r].height = 20

    _auto_width(ws_sum)

    # ── Stream the workbook ──────────────────────────────────
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"ClassGuardian_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )