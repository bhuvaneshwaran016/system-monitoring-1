#!/usr/bin/env python3
"""
Test & Validation Script for AI Proctoring Agent
=================================================

This script validates that all required components are installed and working
before running the full proctoring agent.

Usage:
    python test_proctoring_setup.py
"""

import sys
import subprocess
import importlib.util
from pathlib import Path


def print_header(text):
    """Print a formatted header."""
    print("\n" + "=" * 70)
    print(f"  {text}")
    print("=" * 70)


def print_test(name, status, message=""):
    """Print a test result."""
    icon = "✅ PASS" if status else "❌ FAIL"
    msg = f" - {message}" if message else ""
    print(f"  {icon} {name}{msg}")
    return status


def check_python_version():
    """Check if Python version is 3.8+."""
    print_header("1. Python Version Check")
    version = sys.version_info
    if version.major == 3 and version.minor >= 8:
        print_test("Python 3.8+", True, f"Python {version.major}.{version.minor}.{version.micro}")
        return True
    else:
        print_test("Python 3.8+", False, f"Found Python {version.major}.{version.minor}.{version.micro}")
        return False


def check_package(package_name, import_name=None):
    """Check if a package is installed."""
    if import_name is None:
        import_name = package_name
    
    spec = importlib.util.find_spec(import_name)
    if spec is not None:
        try:
            module = __import__(import_name)
            version = getattr(module, '__version__', 'unknown')
            print_test(f"Package: {package_name}", True, f"v{version}")
            return True
        except Exception as e:
            print_test(f"Package: {package_name}", False, str(e))
            return False
    else:
        print_test(f"Package: {package_name}", False, "Not installed")
        return False


def check_packages():
    """Check all required Python packages."""
    print_header("2. Python Packages Check")
    
    packages = [
        ("opencv-python", "cv2"),
        ("numpy", "numpy"),
        ("mediapipe", "mediapipe"),
        ("ultralytics", "ultralytics"),
        ("websockets", "websockets"),
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn"),
        ("asyncio", "asyncio"),
    ]
    
    all_passed = True
    for package_name, import_name in packages:
        if not check_package(package_name, import_name):
            all_passed = False
    
    return all_passed


def check_webcam():
    """Check if webcam is available."""
    print_header("3. Webcam Availability Check")
    
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        if cap.isOpened():
            ret, _ = cap.read()
            cap.release()
            if ret:
                width = int(cap.get(3))
                height = int(cap.get(4))
                print_test("Webcam Detection", True, f"Resolution: {width}x{height}")
                return True
        print_test("Webcam Detection", False, "Camera not accessible")
        return False
    except Exception as e:
        print_test("Webcam Detection", False, str(e))
        return False


def check_files():
    """Check if required files exist."""
    print_header("4. File Structure Check")
    
    base_path = Path(__file__).parent
    files_to_check = [
        ("Backend FastAPI", base_path / "backend" / "fastapi_app.py"),
        ("Proctoring Agent", base_path / "agent" / "proctoring_agent.py"),
        ("Requirements", base_path / "backend" / "requirements.txt"),
        ("Setup Guide", base_path / "AI_PROCTORING_SETUP.md"),
    ]
    
    all_passed = True
    for name, file_path in files_to_check:
        exists = file_path.exists()
        print_test(name, exists, str(file_path.relative_to(base_path) if exists else file_path))
        if not exists:
            all_passed = False
    
    return all_passed


def check_backend_running():
    """Check if backend server is running."""
    print_header("5. Backend Server Check")
    
    try:
        import requests
        response = requests.get("http://127.0.0.1:8000/docs", timeout=2)
        print_test("Backend Server", True, "http://127.0.0.1:8000")
        return True
    except requests.exceptions.ConnectionError:
        print_test("Backend Server", False, "Not running on http://127.0.0.1:8000")
        print("  ℹ️  Run: python backend/fastapi_app.py")
        return False
    except Exception as e:
        print_test("Backend Server", False, str(e))
        return False


def check_mediapipe_models():
    """Check if MediaPipe models can be loaded."""
    print_header("6. AI Models Check")
    
    all_passed = True
    
    try:
        import mediapipe as mp
        mp.solutions.face_detection.FaceDetection()
        print_test("MediaPipe Face Detection", True)
    except Exception as e:
        print_test("MediaPipe Face Detection", False, str(e))
        all_passed = False
    
    try:
        import mediapipe as mp
        mp.solutions.face_mesh.FaceMesh()
        print_test("MediaPipe Face Mesh", True)
    except Exception as e:
        print_test("MediaPipe Face Mesh", False, str(e))
        all_passed = False
    
    try:
        from ultralytics import YOLO
        # Don't actually download, just check if import works
        print_test("YOLOv8", True, "Will download on first run (~6MB)")
    except Exception as e:
        print_test("YOLOv8", False, str(e))
        all_passed = False
    
    return all_passed


def print_summary(results):
    """Print test summary."""
    print_header("Test Summary")
    
    total = len(results)
    passed = sum(results.values())
    failed = total - passed
    
    status_icon = "✅ READY" if failed == 0 else "⚠️  ISSUES"
    
    print(f"\n  {status_icon}")
    print(f"  Passed: {passed}/{total}")
    print(f"  Failed: {failed}/{total}")
    
    if failed == 0:
        print("\n  ✅ All checks passed! Ready to run proctoring agent.\n")
        print("  Next steps:")
        print("  1. Start backend: python backend/fastapi_app.py")
        print("  2. Create exam session in dashboard")
        print("  3. Run agent: python agent/proctoring_agent.py --session-id <ID> --student-id <ID> --student-name <NAME>")
    else:
        print("\n  ⚠️  Please fix the above issues before running the agent.\n")
    
    return failed == 0


def main():
    """Run all tests."""
    print("\n")
    print("╔" + "=" * 68 + "╗")
    print("║" + " " * 15 + "AI PROCTORING AGENT - TEST SUITE" + " " * 21 + "║")
    print("╚" + "=" * 68 + "╝")
    
    results = {}
    
    # Run all tests
    results["Python Version"] = check_python_version()
    results["Python Packages"] = check_packages()
    results["Webcam"] = check_webcam()
    results["File Structure"] = check_files()
    results["AI Models"] = check_mediapipe_models()
    results["Backend Server"] = check_backend_running()
    
    # Print summary
    ready = print_summary(results)
    
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
