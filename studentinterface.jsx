import React, { useState, useEffect, useRef, useCallback } from "react";

/**
 * Student Exam Interface
 * A single-file React implementation of a secure exam entry + monitoring UI.
 *
 * Flow: connecting -> join-form -> pre-checks -> exam -> submitted
 */

// ---------- Dummy "backend" helpers (simulate real API calls) ----------

function validateSessionApi(sessionId) {
  return new Promise((resolve, reject) => {
    setTimeout(() => {
      if (sessionId && sessionId.length > 3) {
        resolve({
          valid: true,
          examTitle: "Data Structures — Mid Term",
          durationMinutes: 30,
        });
      } else {
        reject(new Error("This session link is invalid or has expired."));
      }
    }, 1400);
  });
}

function joinExamApi(sessionId, student) {
  return new Promise((resolve) => {
    setTimeout(() => resolve({ ok: true, student }), 900);
  });
}

// ---------- Small presentational pieces ----------

function CheckRow({ label, status, detail }) {
  // status: 'pending' | 'pass' | 'fail'
  const icon = status === "pass" ? "✔" : status === "fail" ? "✕" : "…";
  const cls =
    status === "pass" ? "check-pass" : status === "fail" ? "check-fail" : "check-pending";
  return (
    <div className={`check-row ${cls}`}>
      <span className="check-icon">{icon}</span>
      <div className="check-text">
        <span className="check-label">{label}</span>
        {detail && <span className="check-detail">{detail}</span>}
      </div>
    </div>
  );
}

function Spinner() {
  return <div className="spinner" aria-hidden="true" />;
}

// ---------- Main component ----------

export default function StudentExamInterface() {
  // Extract sessionId from the URL, e.g. /join/:sessionId
  const sessionId = (() => {
    const path = window.location.pathname;
    const match = path.match(/\/join\/([^/]+)/);
    return match ? match[1] : "DEMO-SESSION-2481";
  })();

  const [stage, setStage] = useState("connecting"); // connecting | invalid | join-form | pre-checks | exam | submitted
  const [sessionInfo, setSessionInfo] = useState(null);
  const [connectError, setConnectError] = useState("");

  const [studentName, setStudentName] = useState("");
  const [studentId, setStudentId] = useState("");
  const [formError, setFormError] = useState("");

  const [checks, setChecks] = useState({
    screenShare: "pending",
    webcam: "pending",
    internet: "pending",
  });

  const [secondsLeft, setSecondsLeft] = useState(0);
  const [connectionQuality, setConnectionQuality] = useState("Connected");
  const [warning, setWarning] = useState(null);
  const [warningLog, setWarningLog] = useState([]);
  const [showExitConfirm, setShowExitConfirm] = useState(false);
  const [exitConfirmed, setExitConfirmed] = useState(false);
  const [wsStatus, setWsStatus] = useState("Disconnected");
  const [wsMessages, setWsMessages] = useState([]);
  const [tabSwitchCount, setTabSwitchCount] = useState(0);

  const wsRef = useRef(null);
  const examRootRef = useRef(null);
  const warningTimerRef = useRef(null);
  const tabSwitchCountRef = useRef(0);  // keep a ref so the visibilitychange closure reads latest value

  // 1. Validate session on mount
  useEffect(() => {
    validateSessionApi(sessionId)
      .then((res) => {
        setSessionInfo(res);
        setStage("join-form");
      })
      .catch((err) => {
        setConnectError(err.message);
        setStage("invalid");
      });
  }, [sessionId]);

  // Join form submit
  function handleJoin(e) {
    e.preventDefault();
    if (!studentName.trim() || !studentId.trim()) {
      setFormError("Enter your name and student ID to continue.");
      return;
    }
    setFormError("");
    joinExamApi(sessionId, { studentName, studentId }).then(() => {
      setStage("pre-checks");
    });
  }

  useEffect(() => {
    if (stage !== "pre-checks") return;

    // WebSocket URL matches the backend route: /ws/{session_id}/{student_id}
    const socketUrl = `ws://localhost:8000/ws/${sessionId}/${studentId || "unknown"}`;
    const ws = new WebSocket(socketUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      setWsStatus("Connected");
      setWsMessages((prev) => ["Connected to session.", ...prev]);
    };

    ws.onmessage = (event) => {
      setWsMessages((prev) => [event.data, ...prev].slice(0, 10));
    };

    ws.onclose = () => {
      setWsStatus("Disconnected");
      setWsMessages((prev) => ["WebSocket disconnected.", ...prev].slice(0, 10));
    };

    ws.onerror = () => {
      setWsStatus("Error");
      setWsMessages((prev) => ["WebSocket error occurred.", ...prev].slice(0, 10));
    };

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [sessionId, stage, studentId]);

  // Pre-exam checks: simulate screen share + internet, request real webcam permission
  useEffect(() => {
    if (stage !== "pre-checks") return;

    const t1 = setTimeout(() => {
      setChecks((c) => ({ ...c, screenShare: "pass" }));
    }, 900);

    const t2 = setTimeout(() => {
      setChecks((c) => ({ ...c, internet: navigator.onLine ? "pass" : "fail" }));
    }, 1300);

    navigator.mediaDevices
      ?.getUserMedia({ video: true })
      .then((stream) => {
        stream.getTracks().forEach((track) => track.stop());
        setChecks((c) => ({ ...c, webcam: "pass" }));
      })
      .catch(() => {
        setChecks((c) => ({ ...c, webcam: "fail" }));
      });

    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, [stage]);

  const allChecksPassed = Object.values(checks).every((v) => v === "pass");

  function retryWebcam() {
    setChecks((c) => ({ ...c, webcam: "pending" }));
    navigator.mediaDevices
      ?.getUserMedia({ video: true })
      .then((stream) => {
        stream.getTracks().forEach((track) => track.stop());
        setChecks((c) => ({ ...c, webcam: "pass" }));
      })
      .catch(() => setChecks((c) => ({ ...c, webcam: "fail" })));
  }

  // Start exam: enter fullscreen, start timer, wire monitoring simulation
  function startExam() {
    setStage("exam");
    setSecondsLeft((sessionInfo?.durationMinutes || 30) * 60);
    const el = examRootRef.current;
    if (el?.requestFullscreen) {
      el.requestFullscreen().catch(() => {});
    }
  }

  // Timer countdown
  useEffect(() => {
    if (stage !== "exam") return;
    if (secondsLeft <= 0) return;
    const t = setInterval(() => setSecondsLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [stage, secondsLeft]);

  const pushWarning = useCallback((text) => {
    setWarning(text);
    setWarningLog((log) => [{ text, time: new Date().toLocaleTimeString() }, ...log].slice(0, 6));
    clearTimeout(warningTimerRef.current);
    warningTimerRef.current = setTimeout(() => setWarning(null), 4000);
  }, []);

  // Disable right-click during exam
  useEffect(() => {
    if (stage !== "exam") return;
    const blockContext = (e) => e.preventDefault();
    document.addEventListener("contextmenu", blockContext);
    return () => document.removeEventListener("contextmenu", blockContext);
  }, [stage]);

  // Detect real tab switching, simulate face-detection loss + connection blips
  useEffect(() => {
    if (stage !== "exam") return;

    const onVisibility = () => {
      if (document.hidden) {
        // Increment counter
        tabSwitchCountRef.current += 1;
        const newCount = tabSwitchCountRef.current;
        setTabSwitchCount(newCount);

        pushWarning("⚠ Warning: Tab switch detected — reported to proctor");

        // Send ai_alert via WebSocket to the backend
        const ws = wsRef.current;
        if (ws && ws.readyState === WebSocket.OPEN) {
          const alertPayload = {
            type: "ai_alert",
            session_id: sessionId,
            student_id: studentId,
            student_name: studentName,
            event_type: "TAB_SWITCH",
            app_name: "Browser",
            window_title: document.title || "Exam Tab",
            timestamp: new Date().toISOString(),
            status: "violation",
            message: `Browser Tab Switch Detected (count: ${newCount})`,
          };
          ws.send(JSON.stringify(alertPayload));
        }
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    const faceTimer = setInterval(() => {
      if (Math.random() < 0.12) pushWarning("Warning: Stay visible in camera");
    }, 9000);

    const connTimer = setInterval(() => {
      const weak = Math.random() < 0.1;
      setConnectionQuality(weak ? "Weak" : "Connected");
    }, 7000);

    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      clearInterval(faceTimer);
      clearInterval(connTimer);
    };
  }, [stage, pushWarning, sessionId, studentId, studentName]);

  function formatTime(totalSeconds) {
    const m = Math.floor(totalSeconds / 60)
      .toString()
      .padStart(2, "0");
    const s = Math.floor(totalSeconds % 60)
      .toString()
      .padStart(2, "0");
    return `${m}:${s}`;
  }

  function requestLeave() {
    setShowExitConfirm(true);
  }

  function confirmLeave() {
    setShowExitConfirm(false);
    setExitConfirmed(true);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    setStage("submitted");
  }

  // ---------- Render per stage ----------

  if (stage === "connecting") {
    return (
      <Shell>
        <div className="card center-card">
          <Spinner />
          <h2 className="stage-title">Connecting to exam session…</h2>
          <p className="muted">Session ID: {sessionId}</p>
        </div>
      </Shell>
    );
  }

  if (stage === "invalid") {
    return (
      <Shell>
        <div className="card center-card">
          <div className="badge badge-danger">Invalid link</div>
          <h2 className="stage-title">Can't connect</h2>
          <p className="muted">{connectError}</p>
          <p className="muted small">Ask your teacher for a new exam link.</p>
        </div>
      </Shell>
    );
  }

  if (stage === "join-form") {
    return (
      <Shell>
        <div className="card">
          <div className="badge">{sessionInfo.examTitle}</div>
          <h2 className="stage-title">Join exam</h2>
          <p className="muted small">Session ID: {sessionId}</p>
          <p className="muted small">WebSocket status: {wsStatus}</p>
          <form onSubmit={handleJoin} className="form">
            <label className="field">
              <span>Student name</span>
              <input
                type="text"
                value={studentName}
                onChange={(e) => setStudentName(e.target.value)}
                placeholder="e.g. Priya Raman"
                autoComplete="name"
              />
            </label>
            <label className="field">
              <span>Student ID</span>
              <input
                type="text"
                value={studentId}
                onChange={(e) => setStudentId(e.target.value)}
                placeholder="e.g. 21CS045"
                autoComplete="off"
              />
            </label>
            {formError && <p className="error-text">{formError}</p>}
            <button type="submit" className="btn btn-primary btn-block">
              Join exam
            </button>
          </form>
          <div className="message-log">
            <h3>Session messages</h3>
            {wsMessages.length === 0 ? (
              <p className="muted">No messages yet.</p>
            ) : (
              <ul>
                {wsMessages.map((msg, index) => (
                  <li key={index}>{msg}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </Shell>
    );
  }

  if (stage === "pre-checks") {
    return (
      <Shell>
        <div className="card">
          <div className="badge">{studentName || "Student"}</div>
          <h2 className="stage-title">System readiness check</h2>
          <p className="muted small">
            We'll confirm these before your exam begins.
          </p>

          <div className="checks">
            <CheckRow label="Screen sharing" status={checks.screenShare} />
            <CheckRow
              label="Webcam access"
              status={checks.webcam}
              detail={checks.webcam === "fail" ? "Permission denied — check browser settings" : null}
            />
            <CheckRow label="Internet connection" status={checks.internet} />
          </div>

          {checks.webcam === "fail" && (
            <button className="btn btn-secondary btn-block" onClick={retryWebcam}>
              Retry webcam access
            </button>
          )}

          <button
            className="btn btn-primary btn-block"
            disabled={!allChecksPassed}
            onClick={startExam}
          >
            Start exam
          </button>
          {!allChecksPassed && (
            <p className="muted small center">All checks must pass before you can start.</p>
          )}
        </div>
      </Shell>
    );
  }

  if (stage === "submitted") {
    return (
      <Shell>
        <div className="card center-card">
          <div className="badge badge-success">Submitted</div>
          <h2 className="stage-title">Exam ended</h2>
          <p className="muted">Thanks, {studentName}. Your responses have been recorded.</p>
        </div>
      </Shell>
    );
  }

  // stage === 'exam'
  return (
    <div className="exam-root" ref={examRootRef}>
      <div className="exam-topbar">
        <div className="topbar-left">
          <span className="dot dot-live" />
          <span className="topbar-label">Monitoring active</span>
        </div>
        <div className="topbar-center">{sessionInfo.examTitle}</div>
        <div className="topbar-right">
          <span className="muted small">{studentName}</span>
        </div>
      </div>

      {warning && <div className="warning-banner">{warning}</div>}

      <div className="exam-body">
        <div className="exam-main card">
          <p className="tab-warning">Do not switch tabs or open other apps.</p>
          <div className="dummy-question">
            <h3>Your exam is being conducted in the college portal</h3>
            <p className="muted">
              This window only handles monitoring, identity, and session status. Please
              continue your exam in the official college portal tab.
            </p>
          </div>
        </div>

        <aside className="exam-side">
          <div className="card status-card">
            <h4 className="side-title">Live status</h4>
            <div className="status-row">
              <span>Connection</span>
              <span className={connectionQuality === "Connected" ? "status-ok" : "status-warn"}>
                {connectionQuality}
              </span>
            </div>
            <div className="status-row">
              <span>Monitoring</span>
              <span className="status-ok">Active</span>
            </div>
            <div className="status-row">
              <span>Time left</span>
              <span className="timer">{formatTime(secondsLeft)}</span>
            </div>
            <div className="status-row">
              <span>Tab switches</span>
              <span className={tabSwitchCount > 0 ? "status-warn" : "status-ok"}>
                {tabSwitchCount === 0 ? "None" : tabSwitchCount}
              </span>
            </div>
          </div>

          <div className="card status-card">
            <h4 className="side-title">Session</h4>
            <div className="status-row">
              <span>Session ID</span>
              <span className="muted small">{sessionId}</span>
            </div>
            <div className="status-row">
              <span>Student ID</span>
              <span className="muted small">{studentId}</span>
            </div>
          </div>

          {warningLog.length > 0 && (
            <div className="card status-card">
              <h4 className="side-title">Recent alerts</h4>
              {warningLog.map((w, i) => (
                <div className="log-row" key={i}>
                  <span className="log-time">{w.time}</span>
                  <span className="log-text">{w.text}</span>
                </div>
              ))}
            </div>
          )}

          <button className="btn btn-danger btn-block" onClick={requestLeave}>
            Leave exam
          </button>
        </aside>
      </div>

      {showExitConfirm && (
        <div className="modal-overlay">
          <div className="card modal-card">
            <h3 className="stage-title">Leave the exam?</h3>
            <p className="muted">
              Leaving now will end your session and submit your current answers. This cannot
              be undone.
            </p>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowExitConfirm(false)}>
                Stay in exam
              </button>
              <button className="btn btn-danger" onClick={confirmLeave}>
                Leave and submit
              </button>
            </div>
          </div>
        </div>
      )}

      <Styles />
    </div>
  );
}

function Shell({ children }) {
  return (
    <div className="shell">
      {children}
      <Styles />
    </div>
  );
}

function Styles() {
  return (
    <style>{`
      * { box-sizing: border-box; }
      .shell {
        min-height: 100vh;
        display: flex;
        align-items: center;
        justify-content: center;
        background: #f4f6f8;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        padding: 24px;
      }
      .card {
        background: #ffffff;
        border: 1px solid #e3e7ec;
        border-radius: 12px;
        padding: 32px;
        width: 100%;
        max-width: 420px;
        box-shadow: 0 1px 3px rgba(20, 30, 40, 0.05);
      }
      .center-card { text-align: center; }
      .stage-title {
        font-size: 20px;
        font-weight: 600;
        color: #1a2430;
        margin: 12px 0 4px;
      }
      .muted { color: #64707c; font-size: 14px; margin: 4px 0; }
      .muted.small { font-size: 13px; }
      .center { text-align: center; }
      .error-text { color: #b3261e; font-size: 13px; margin: 4px 0 0; }

      .badge {
        display: inline-block;
        background: #eaf1fb;
        color: #1c5aa8;
        font-size: 12px;
        font-weight: 600;
        padding: 4px 10px;
        border-radius: 999px;
        margin-bottom: 8px;
      }
      .badge-danger { background: #fbe9e7; color: #b3261e; }
      .badge-success { background: #e6f4ea; color: #1e7e34; }

      .spinner {
        width: 32px;
        height: 32px;
        border: 3px solid #dbe4ee;
        border-top-color: #1c5aa8;
        border-radius: 50%;
        margin: 0 auto 8px;
        animation: spin 0.9s linear infinite;
      }
      @keyframes spin { to { transform: rotate(360deg); } }

      .form { display: flex; flex-direction: column; gap: 14px; margin-top: 16px; }
      .field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; color: #3a4552; font-weight: 500; }
      .field input {
        border: 1px solid #d7dde4;
        border-radius: 8px;
        padding: 10px 12px;
        font-size: 14px;
        outline: none;
        font-family: inherit;
      }
      .field input:focus { border-color: #1c5aa8; box-shadow: 0 0 0 3px rgba(28,90,168,0.12); }

      .btn {
        border-radius: 8px;
        padding: 10px 16px;
        font-size: 14px;
        font-weight: 600;
        cursor: pointer;
        border: 1px solid transparent;
        transition: opacity 0.15s ease;
      }
      .btn:disabled { opacity: 0.45; cursor: not-allowed; }
      .btn-block { width: 100%; margin-top: 8px; }
      .btn-primary { background: #1c5aa8; color: #fff; }
      .btn-primary:hover:not(:disabled) { background: #17497f; }
      .btn-secondary { background: #fff; color: #1a2430; border-color: #d7dde4; }
      .btn-secondary:hover { background: #f2f4f7; }
      .btn-danger { background: #fff; color: #b3261e; border-color: #f0c9c5; }
      .btn-danger:hover { background: #fdeceb; }

      .checks { display: flex; flex-direction: column; gap: 10px; margin: 16px 0 20px; }
      .check-row {
        display: flex;
        align-items: center;
        gap: 10px;
        border: 1px solid #e3e7ec;
        border-radius: 8px;
        padding: 10px 12px;
      }
      .check-icon { font-size: 15px; width: 20px; text-align: center; font-weight: 700; }
      .check-pass .check-icon { color: #1e7e34; }
      .check-fail .check-icon { color: #b3261e; }
      .check-pending .check-icon { color: #9aa5b1; }
      .check-text { display: flex; flex-direction: column; }
      .check-label { font-size: 14px; color: #1a2430; font-weight: 500; }
      .check-detail { font-size: 12px; color: #b3261e; }

      /* Exam mode */
      .exam-root {
        min-height: 100vh;
        background: #f4f6f8;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        display: flex;
        flex-direction: column;
      }
      .exam-topbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        background: #ffffff;
        border-bottom: 1px solid #e3e7ec;
        padding: 12px 20px;
      }
      .topbar-left { display: flex; align-items: center; gap: 8px; }
      .dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
      .dot-live { background: #1e7e34; animation: pulse 1.6s ease-in-out infinite; }
      @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.35; } }
      .topbar-label { font-size: 13px; font-weight: 600; color: #1e7e34; }
      .topbar-center { font-size: 14px; font-weight: 600; color: #1a2430; }
      .topbar-right { font-size: 13px; }

      .warning-banner {
        background: #fdecea;
        color: #b3261e;
        text-align: center;
        padding: 10px;
        font-size: 14px;
        font-weight: 600;
        border-bottom: 1px solid #f5c6c1;
      }

      .exam-body {
        flex: 1;
        display: grid;
        grid-template-columns: 1fr 280px;
        gap: 20px;
        padding: 20px;
        max-width: 1000px;
        margin: 0 auto;
        width: 100%;
      }
      .exam-main { min-height: 320px; }
      .tab-warning {
        font-size: 13px;
        color: #8a5a00;
        background: #fff6e6;
        border: 1px solid #f0dca6;
        border-radius: 8px;
        padding: 8px 12px;
        margin: 0 0 16px;
      }
      .dummy-question { text-align: center; padding: 40px 10px; }
      .dummy-question h3 { color: #1a2430; font-size: 17px; margin-bottom: 8px; }

      .exam-side { display: flex; flex-direction: column; gap: 14px; }
      .status-card { padding: 18px; }
      .side-title { font-size: 13px; color: #64707c; text-transform: uppercase; letter-spacing: 0.03em; margin: 0 0 10px; }
      .status-row {
        display: flex;
        justify-content: space-between;
        font-size: 13px;
        padding: 6px 0;
        color: #3a4552;
      }
      .status-ok { color: #1e7e34; font-weight: 600; }
      .status-warn { color: #b3261e; font-weight: 600; }
      .timer { font-weight: 700; font-variant-numeric: tabular-nums; color: #1a2430; }

      .log-row { display: flex; flex-direction: column; padding: 6px 0; border-top: 1px solid #eef1f4; }
      .log-time { font-size: 11px; color: #9aa5b1; }
      .log-text { font-size: 12px; color: #b3261e; }

      .modal-overlay {
        position: fixed;
        inset: 0;
        background: rgba(20, 30, 40, 0.5);
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 20px;
        z-index: 50;
      }
      .modal-card { max-width: 380px; }
      .modal-actions { display: flex; gap: 10px; margin-top: 20px; }
      .modal-actions .btn { flex: 1; }

      @media (max-width: 720px) {
        .exam-body { grid-template-columns: 1fr; }
      }
    `}</style>
  );
}