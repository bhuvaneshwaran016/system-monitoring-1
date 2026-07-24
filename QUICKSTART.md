# Frontend-Backend Integration Complete ✓

Your system monitoring project now has a fully integrated frontend and backend. Here's how to get started:

## Quick Start (5 minutes)

### Option 1: Automatic (Recommended)
```powershell
cd d:\system-monitoring-main
.\run-dev.ps1
```
This starts both backend and frontend automatically.

### Option 2: Manual
**Terminal 1 - Backend:**
```powershell
cd d:\system-monitoring-main\backend
$env:PYTHONPATH = (Get-Item .).FullName
python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000
```

**Terminal 2 - Frontend:**
```powershell
cd d:\system-monitoring-main\frontend
npm install  # First time only
npm run dev
```

## Test Connection
Before running the full application:
```powershell
python d:\system-monitoring-main\test_connection.py
```

## Access Points

| Component | URL | Purpose |
|-----------|-----|---------|
| Frontend | http://127.0.0.1:5173 | Student/Faculty UI |
| Backend API | http://127.0.0.1:8000 | REST endpoints |
| WebSocket | ws://127.0.0.1:8000/ws/class/{sessionId}/ | Real-time communication |
| Admin (Django) | http://127.0.0.1:8000/admin | Django admin (no auth) |

## What's Connected

✓ **API Integration**
- Frontend → Backend HTTP requests for session creation
- Environment variables configured (.env.local)
- API client utility (src/api/client.js)
- Proper CORS headers in backend

✓ **WebSocket Integration**
- Real-time bidirectional communication
- Faculty dashboard receives student events
- Message handling on both sides
- Automatic reconnection support

✓ **Development Setup**
- Hot reload enabled on both frontend and backend
- Vite proxy configuration for smooth development
- Environment-based configuration

## File Changes Made

**New Files:**
- `frontend/.env.local` - Frontend environment config
- `frontend/src/api/client.js` - Reusable API client
- `exam-frontend/.env.local` - Exam frontend env config
- `exam-frontend/src/api/client.js` - Exam frontend API client
- `run-dev.ps1` - Development startup script
- `test_connection.py` - Connection verification
- `SETUP.md` - Complete documentation

**Updated Files:**
- `frontend/vite.config.js` - Added proxy configuration
- `exam-frontend/vite.config.js` - Added proxy configuration
- `frontend/src/pages/FacultyDashboard.jsx` - Uses new API client
- `frontend/src/pages/StudentInterface.jsx` - Uses new API client

## API Usage Example

```javascript
import { apiGet, connectWebSocket } from '../api/client';

// Create a session
const data = await apiGet('/create-session/');
console.log(data.session_id);

// Connect to WebSocket
const ws = connectWebSocket(`/ws/class/${sessionId}/`, {
  onOpen: () => console.log('Connected'),
  onMessage: (payload) => console.log('Received:', payload),
  onClose: () => console.log('Disconnected'),
});

// Send message
ws.send(JSON.stringify({
  type: 'agent_connected',
  student: 'John Doe',
  session_id: sessionId
}));
```

## Troubleshooting

### Backend won't start
```
ERROR: Error loading ASGI app. Could not import module "fastapi_app".
```
**Fix:** Set PYTHONPATH and use correct directory:
```powershell
cd backend
$env:PYTHONPATH = (Get-Item .).FullName
python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000
```

### Windows Resource Error
```
OSError: [WinError 1450] Insufficient system resources...
```
**Fix:** Remove `--reload` flag from uvicorn command. You'll need to manually restart after code changes.

### Frontend can't connect to backend
1. Check backend is running: `http://127.0.0.1:8000/create-session/`
2. Check browser console for errors
3. Verify CORS is enabled in backend (it is by default)
4. Try hard refresh (Ctrl+Shift+R)

### WebSocket connection fails
- Use `ws://` not `http://`
- Ensure session was created via `/create-session/`
- Check DevTools → Network → WS tab
- Verify backend is still running

## Next Steps

1. **Run the servers** using one of the quick start methods above
2. **Test connection** with `python test_connection.py`
3. **Open frontend** at http://127.0.0.1:5173
4. **Create a session** by clicking "Create Session" in Faculty Dashboard
5. **Share the link** with students (they'll see the join URL automatically)
6. **Monitor events** in real-time on the dashboard

## Production Notes

For production deployment:
- Use HTTPS/WSS (not HTTP/WS)
- Set `DEBUG = False` in Django
- Configure proper `ALLOWED_HOSTS`
- Use environment variables for secrets
- Deploy with Gunicorn + Nginx or similar
- Set up proper database (PostgreSQL)
- Enable proper authentication/authorization

See `SETUP.md` for complete documentation.
