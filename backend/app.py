from fastapi import FastAPI, WebSocket, UploadFile, File, Request, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from ultralytics import YOLO

import cv2
import numpy as np
import json
from datetime import datetime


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
        "last_alert"            : None,
        # YOLO flags
        "phone_alert_active"    : False,
        "multiple_person_active": False,
        "no_person_active"      : False,
        # App-switch flag
        "app_switch_active"     : False,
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
            "id"              : sid,
            "session_id"      : data["session_id"],
            "name"            : data["name"],
            "status"          : data["status"],
            "ai_status"       : data["ai_status"],
            "alert_count"     : data["alert_count"],
            "app_switch_count": data["app_switch_count"],
            "last_alert"      : data["last_alert"],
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

    print(f"[WS] {student_id} connected | session: {session_id}")

    # Notify faculty of connection — DEBUG requirement §9
    await broadcast_to_faculty({
        "type"       : "student_connected",
        "session_id" : session_id,
        "student_id" : student_id,
        "name"       : students[student_id]["name"],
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
                    student["ai_status"]        = "🔴 App Switch"
                    student["alert_count"]      += 1
                    student["app_switch_count"] += 1
                    student["last_alert"]        = payload.get("event_type", "APP_SWITCH")
                    student["app_switch_active"] = True

                    # Keep global log (max 100)
                    app_switch_log.append(payload)
                    if len(app_switch_log) > 100:
                        app_switch_log.pop(0)

                    # Push to ALL faculty dashboards — routed by student_id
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
        students.pop(student_id, None)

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