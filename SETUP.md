# System Monitoring - Frontend & Backend Setup

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      FRONTEND (React/Vite)                  │
│                    http://127.0.0.1:5173                    │
│  - Faculty Dashboard (session creation, monitoring)         │
│  - Student Interface (join session)                         │
└────────────────────────────────────────────────────────────┘
                            ↕
                   HTTP + WebSocket
                            ↕
┌─────────────────────────────────────────────────────────────┐
│            BACKEND (Django + Channels + FastAPI)            │
│                   http://127.0.0.1:8000                     │
│                ws://127.0.0.1:8000/ws/class/{id}/           │
│                                                             │
│  - Session Management (HTTP)                                │
│  - Real-time Communication (WebSocket)                      │
│  - Report Generation (HTTP)                                 │
│  - Event Storage & Analytics                                │
└─────────────────────────────────────────────────────────────┘
```

## Running Both Servers

### Option 1: Quick Start (Recommended)

```powershell
cd d:\system-monitoring-main
.\run-dev.ps1
```

This starts both backend and frontend automatically:
- **Backend**: http://127.0.0.1:8000 (with hot reload)
- **Frontend**: http://127.0.0.1:5173

### Option 2: Manual Start (Separate Terminals)

**Terminal 1 - Backend:**
```powershell
cd d:\system-monitoring-main\backend
$env:PYTHONPATH = (Get-Item .).FullName
python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 - Frontend:**
```powershell
cd d:\system-monitoring-main\frontend
npm install  # First time only
npm run dev
```

## API Endpoints

### Session Management (HTTP)
- `GET /create-session/` - Create new exam session
- `GET /session-students/{session_id}` - Get students in session
- `GET /session-events/{session_id}` - Get events/violations
- `GET /download-report/{session_id}/` - Download student report

### Real-time Communication (WebSocket)
- `WS /ws/class/{session_id}/` - Connect to session
  - Message types:
    - `teacher_joined` - Teacher/faculty joins
    - `agent_connected` - Student agent joins
    - `student_connected` - Browser student joins
    - `violation_detected` - Rule violation event
    - `broadcast_message` - Teacher broadcast

### Event Recording (HTTP)
- `POST /record-event` - Log single event
- `POST /record-events-bulk` - Log multiple events

## Frontend Features

### Faculty Dashboard
- **Create Session** - Start new monitoring session
- **Live Monitoring** - View connected students/agents
- **Events Log** - Real-time violation alerts
- **Generate Reports** - Download session violations
- **Broadcast Messages** - Send instructions to students

### Student Interface  
- **Join Session** - Connect to exam session
- **Pre-checks** - System validation (camera, connection)
- **Live Status** - Show connection status
- **Run Agent** - Command to start monitoring agent

## Environment Configuration

### Frontend (.env.local)
```
VITE_API_BASE_URL=http://localhost:8000
VITE_WS_BASE_URL=ws://localhost:8000
```

These are used by the API client in `src/api/client.js`.

### Backend (Django Settings)
- `CORS_ALLOW_ALL_ORIGINS = True` - Allow all frontend origins
- `ALLOWED_HOSTS = ["*"]` - Accept all hostnames
- `DEBUG = True` - Development mode
- `CHANNEL_LAYERS` - In-memory for local development

## Component Communication Flow

1. **Faculty creates session** → GET `/create-session/` → Backend generates session_id
2. **Teacher connects** → WS `/ws/class/{session_id}/` → Joins Channels group
3. **Student joins** → Browser navigates to `/join/{session_id}`
4. **Student connects** → WS `/ws/class/{session_id}/` → Sends `agent_connected` message
5. **Faculty monitors** → Receives messages in real-time
6. **Events recorded** → POST `/record-event` → Stored in JSON/Excel

## Troubleshooting

### Backend won't start - Import error
```
ERROR: Error loading ASGI app. Could not import module "fastapi_app"
```
**Solution:** Make sure working directory is the backend folder and PYTHONPATH is set:
```powershell
cd backend
$env:PYTHONPATH = (Get-Item .).FullName
python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000
```

### Backend crashes - Windows resource exhaustion
```
OSError: [WinError 1450] Insufficient system resources...
```
**Solution:** Run uvicorn without `--reload`:
```powershell
python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000
```
(You'll need to manually restart after code changes)

### Frontend can't connect to backend
- Check backend is running on http://127.0.0.1:8000
- Check CORS is enabled (it is by default)
- Check browser console for error messages
- Try accessing http://127.0.0.1:8000/create-session/ directly in browser

### WebSocket connection fails
- Make sure you're using `ws://` not `http://`
- Port must be 8000 (same as HTTP)
- Session ID must be valid (created via `/create-session/`)

## Development Tips

- **Hot Reload Frontend:** Vite automatically reloads on file changes
- **Hot Reload Backend:** Django auto-reloads (--reload flag), but may have Windows issues
- **Network Tab:** Use browser DevTools → Network → WS to monitor WebSocket messages
- **Django Admin:** http://127.0.0.1:8000/admin (no login needed in development)

## Production Deployment

For production, you'll want to:
1. Set `DEBUG = False` in Django settings
2. Set `ALLOWED_HOSTS` to specific domains
3. Use HTTPS/WSS instead of HTTP/WS
4. Use a production WSGI server (Gunicorn)
5. Set up proper database (PostgreSQL)
6. Enable proper CORS configuration
7. Use environment variables for secrets

## Project Structure

```
frontend/                    # React/Vite frontend
├── src/
│   ├── pages/
│   │   ├── FacultyDashboard.jsx   # Main teacher UI
│   │   └── StudentInterface.jsx   # Student join UI
│   ├── api/
│   │   └── client.js              # API utility functions
│   └── App.jsx
└── vite.config.js

backend/                     # Django/Channels backend
├── monitoring_project/      # Django project
│   ├── asgi.py             # ASGI configuration
│   ├── settings.py         # Django settings
│   ├── urls.py             # URL routing
│   └── wsgi.py
├── sessions/               # Django app
│   ├── routing.py          # WebSocket routing
│   ├── consumers.py        # WebSocket consumers
│   └── views.py            # HTTP views
├── fastapi_app.py          # FastAPI endpoints (alternative)
└── monitoring_project.asgi.py
```
