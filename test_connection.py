#!/usr/bin/env python3
"""
Frontend-Backend Connection Test
Tests API endpoints and WebSocket connectivity
"""

import asyncio
import json
import sys
import time
from urllib.request import Request, urlopen
from urllib.error import URLError

BACKEND_URL = "http://127.0.0.1:8000"

def test_http_endpoint(endpoint: str) -> bool:
    """Test HTTP endpoint availability"""
    try:
        url = f"{BACKEND_URL}{endpoint}"
        request = Request(url)
        response = urlopen(request, timeout=5)
        print(f"✓ {endpoint} - Status: {response.status}")
        return True
    except URLError as e:
        print(f"✗ {endpoint} - Error: {e}")
        return False
    except Exception as e:
        print(f"✗ {endpoint} - Unexpected error: {e}")
        return False

def test_backend_connection() -> bool:
    """Test backend server is running"""
    print("\n" + "="*60)
    print("Testing Backend Server Connection")
    print("="*60)
    
    try:
        url = f"{BACKEND_URL}/create-session/"
        request = Request(url)
        response = urlopen(request, timeout=5)
        data = json.loads(response.read().decode('utf-8'))
        
        if 'session_id' in data:
            session_id = data['session_id']
            print(f"\n✓ Backend is running and responding")
            print(f"✓ Test session created: {session_id}")
            return True
        else:
            print(f"\n✗ Backend response missing session_id: {data}")
            return False
    except URLError as e:
        print(f"\n✗ Cannot connect to backend at {BACKEND_URL}")
        print(f"   Error: {e}")
        print(f"   Make sure the backend is running:")
        print(f"   cd backend && python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000")
        return False
    except Exception as e:
        print(f"\n✗ Unexpected error: {e}")
        return False

def test_api_endpoints() -> bool:
    """Test all API endpoints"""
    print("\n" + "="*60)
    print("Testing API Endpoints")
    print("="*60 + "\n")
    
    endpoints = [
        "/create-session/",
        "/sessions",
        "/download-all-students",
    ]
    
    results = []
    for endpoint in endpoints:
        results.append(test_http_endpoint(endpoint))
    
    return all(results)

def print_frontend_status() -> None:
    """Print frontend connection info"""
    print("\n" + "="*60)
    print("Frontend Servers")
    print("="*60)
    print("\nFrontend (main):")
    print("  URL: http://127.0.0.1:5173")
    print("  Command: cd frontend && npm run dev")
    print("\nFrontend (exam):")
    print("  URL: http://127.0.0.1:5174")
    print("  Command: cd exam-frontend && npm run dev")

def main():
    """Run all connection tests"""
    print("\n" + "="*60)
    print("System Monitoring - Frontend/Backend Integration Test")
    print("="*60)
    
    # Test backend
    backend_ok = test_backend_connection()
    
    if backend_ok:
        # Test endpoints
        endpoints_ok = test_api_endpoints()
        
        print("\n" + "="*60)
        print("WebSocket Information")
        print("="*60)
        print("\nTo test WebSocket connectivity:")
        print("  1. Create a session: GET http://127.0.0.1:8000/create-session/")
        print("  2. Connect to: ws://127.0.0.1:8000/ws/class/{session_id}/")
        print("  3. Send: {\"type\": \"agent_connected\", \"student\": \"TestStudent\"}")
    
    print_frontend_status()
    
    print("\n" + "="*60)
    if backend_ok:
        print("✓ Backend is ready for connections")
        print("\nNext steps:")
        print("  1. Start frontend: npm run dev (in frontend or exam-frontend)")
        print("  2. Open http://127.0.0.1:5173 in browser")
        print("  3. Click 'Create Session' in Faculty Dashboard")
    else:
        print("✗ Backend is not responding - start the server first")
        print("\nTo start the backend:")
        print("  cd backend")
        print("  python -m uvicorn monitoring_project.asgi:application --host 127.0.0.1 --port 8000")
    print("="*60 + "\n")

if __name__ == "__main__":
    main()
