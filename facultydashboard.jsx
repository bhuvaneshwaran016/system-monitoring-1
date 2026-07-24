import React, { useState, useEffect, useRef } from "react";
import {
  LayoutDashboard, Video, FileBarChart, Settings, LogOut, Play, Square,
  Copy, Check, AlertTriangle, X, Users, Clock, Moon, Sun, Wifi, WifiOff,
  Camera, Monitor, ChevronRight
} from "lucide-react";

const STUDENT_NAMES = [
  "Rohit Sen", "Meera Iyer", "Karthik Raj", "Divya Nair", "Priya Das",
  "Arjun Menon", "Sanya Kapoor", "Vikram Rao", "Neha Bhatt", "Aditya Kulkarni",
  "Ishita Roy", "Farhan Ali"
];

const BACKEND_API_BASE = "http://localhost:8000";

const STATUS = { ACTIVE: "active", WARNING: "warning", DISCONNECTED: "disconnected" };

const ALERT_TYPES = [
  { key: "tab_switch", label: "Tab switching detected", severity: "warning" },
  { key: "multi_person", label: "Multiple persons detected", severity: "danger" },
  { key: "phone", label: "Phone detected", severity: "danger" },
];

function makeStudents() {
  return STUDENT_NAMES.map((name, i) => ({
    id: `21BCE${1040 + i}`,
    name,
    status: STATUS.ACTIVE,
    hue: (i * 47) % 360,
    violations: 0,
  }));
}

function genSessionUrl() {
  const uuid = "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
  return `https://examwatch.app/join/${uuid}`;
}

function formatTime(totalSeconds) {
  const h = String(Math.floor(totalSeconds / 3600)).padStart(2, "0");
  const m = String(Math.floor((totalSeconds % 3600) / 60)).padStart(2, "0");
  const s = String(totalSeconds % 60).padStart(2, "0");
  return `${h}:${m}:${s}`;
}

function timeAgoLabel() {
  const now = new Date();
  return now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function StatusDot({ status }) {
  const map = {
    [STATUS.ACTIVE]: "bg-emerald-500",
    [STATUS.WARNING]: "bg-amber-500",
    [STATUS.DISCONNECTED]: "bg-gray-400",
  };
  return <span className={`inline-block w-2 h-2 rounded-full ${map[status]}`} />;
}

function StatusBadge({ status, dark }) {
  const cfg = {
    [STATUS.ACTIVE]: { text: "Active", cls: dark ? "bg-emerald-900/40 text-emerald-400" : "bg-emerald-50 text-emerald-700" },
    [STATUS.WARNING]: { text: "Warning", cls: dark ? "bg-amber-900/40 text-amber-400" : "bg-amber-50 text-amber-700" },
    [STATUS.DISCONNECTED]: { text: "Disconnected", cls: dark ? "bg-gray-800 text-gray-400" : "bg-gray-100 text-gray-600" },
  }[status];
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-medium px-2 py-1 rounded-full ${cfg.cls}`}>
      <StatusDot status={status} />
      {cfg.text}
    </span>
  );
}

function ScreenPlaceholder({ hue, flagged }) {
  return (
    <div
      className="relative w-full aspect-video rounded-lg overflow-hidden flex items-center justify-center"
      style={{
        background: `linear-gradient(135deg, hsl(${hue},55%,88%), hsl(${(hue + 40) % 360},55%,94%))`,
        boxShadow: flagged ? "inset 0 0 0 2px #ef4444" : "inset 0 0 0 1px rgba(0,0,0,0.06)",
      }}
    >
      <Monitor size={26} strokeWidth={1.5} className="opacity-30" style={{ color: `hsl(${hue},40%,30%)` }} />
    </div>
  );
}

function WebcamPreview({ hue }) {
  return (
    <div
      className="absolute bottom-2 right-2 w-14 h-10 rounded-md border-2 border-white/80 shadow overflow-hidden flex items-center justify-center"
      style={{ background: `hsl(${hue},45%,80%)` }}
    >
      <Camera size={13} className="opacity-50" />
    </div>
  );
}

function Skeleton({ dark, className = "" }) {
  return (
    <div
      className={`animate-pulse rounded-lg ${dark ? "bg-gray-800" : "bg-gray-200"} ${className}`}
    />
  );
}

export default function App() {
  const [dark, setDark] = useState(false);
  const [activeNav, setActiveNav] = useState("dashboard");
  const [loading, setLoading] = useState(true);
  const [students, setStudents] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [sessionActive, setSessionActive] = useState(false);
  const [sessionUrl, setSessionUrl] = useState("");
  const [copied, setCopied] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [focusStudent, setFocusStudent] = useState(null);
  const timerRef = useRef(null);
  const simRef = useRef(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setStudents(makeStudents());
      setLoading(false);
    }, 900);
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    if (sessionActive) {
      timerRef.current = setInterval(() => setElapsed((e) => e + 1), 1000);
      simRef.current = setInterval(() => {
        setStudents((prev) => {
          if (prev.length === 0) return prev;
          const idx = Math.floor(Math.random() * prev.length);
          const type = ALERT_TYPES[Math.floor(Math.random() * ALERT_TYPES.length)];
          const roll = Math.random();
          if (roll > 0.55) return prev;

          const next = prev.map((s, i) =>
            i === idx
              ? { ...s, status: STATUS.WARNING, violations: s.violations + 1 }
              : s
          );
          setAlerts((a) => [
            {
              id: `${Date.now()}-${idx}`,
              studentId: next[idx].id,
              studentName: next[idx].name,
              label: type.label,
              severity: type.severity,
              time: timeAgoLabel(),
              hue: next[idx].hue,
            },
            ...a,
          ].slice(0, 30));
          return next;
        });
      }, 4200);
    } else {
      clearInterval(timerRef.current);
      clearInterval(simRef.current);
    }
    return () => {
      clearInterval(timerRef.current);
      clearInterval(simRef.current);
    };
  }, [sessionActive]);

  const startExam = async () => {
    try {
      const response = await fetch(`${BACKEND_API_BASE}/create-session/`);
      const data = await response.json();
      setSessionUrl(data.join_url);
      setSessionActive(true);
      setElapsed(0);
      setAlerts([]);
      setStudents((prev) => prev.map((s) => ({ ...s, status: STATUS.ACTIVE, violations: 0 })));
    } catch (error) {
      console.error("Unable to create session:", error);
    }
  };

  const endExam = () => {
    setSessionActive(false);
  };

  const copyLink = () => {
    if (!sessionUrl) return;
    if (navigator.clipboard) {
      navigator.clipboard.writeText(sessionUrl).catch(() => {});
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const activeCount = students.filter((s) => s.status === STATUS.ACTIVE).length;
  const warningCount = students.filter((s) => s.status === STATUS.WARNING).length;
  const discCount = students.filter((s) => s.status === STATUS.DISCONNECTED).length;

  const bg = dark ? "bg-gray-950 text-gray-100" : "bg-gray-50 text-gray-900";
  const panel = dark ? "bg-gray-900 border-gray-800" : "bg-white border-gray-200";
  const panelSoft = dark ? "bg-gray-900/60 border-gray-800" : "bg-white border-gray-200";
  const subText = dark ? "text-gray-400" : "text-gray-500";
  const hoverRow = dark ? "hover:bg-gray-800/60" : "hover:bg-gray-50";

  const navItems = [
    { key: "dashboard", label: "Dashboard", icon: LayoutDashboard },
    { key: "exams", label: "Active Exams", icon: Video },
    { key: "reports", label: "Reports", icon: FileBarChart },
    { key: "settings", label: "Settings", icon: Settings },
  ];

  return (
    <div className={`min-h-screen w-full ${bg} transition-colors duration-200`} style={{ fontFamily: "Inter, system-ui, sans-serif" }}>
      {/* Top Navbar */}
      <header className={`sticky top-0 z-40 border-b ${panel} flex items-center justify-between px-5 py-3`}>
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center">
            <Wifi size={16} className="text-white" />
          </div>
          <span className="font-semibold text-[15px] tracking-tight">ExamWatch</span>
          <span className={`text-xs px-2 py-0.5 rounded-full ml-1 ${dark ? "bg-gray-800 text-gray-400" : "bg-gray-100 text-gray-500"}`}>
            Faculty Console
          </span>
        </div>
        <div className="flex items-center gap-4">
          <button
            onClick={() => setDark((d) => !d)}
            className={`w-8 h-8 rounded-lg flex items-center justify-center border ${dark ? "border-gray-800 hover:bg-gray-800" : "border-gray-200 hover:bg-gray-100"}`}
            aria-label="Toggle dark mode"
          >
            {dark ? <Sun size={15} /> : <Moon size={15} />}
          </button>
          <div className="flex items-center gap-2 pl-3 border-l" style={{ borderColor: dark ? "#1f2937" : "#e5e7eb" }}>
            <div className="w-8 h-8 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center text-xs font-semibold">
              AV
            </div>
            <div className="leading-tight hidden sm:block">
              <div className="text-sm font-medium">Ananya Varma</div>
              <div className={`text-xs ${subText}`}>Invigilator</div>
            </div>
          </div>
          <button className={`flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg border ${dark ? "border-gray-800 hover:bg-gray-800" : "border-gray-200 hover:bg-gray-100"}`}>
            <LogOut size={14} />
            <span className="hidden sm:inline">Logout</span>
          </button>
        </div>
      </header>

      <div className="flex">
        {/* Sidebar */}
        <aside className={`w-56 shrink-0 border-r ${panel} min-h-[calc(100vh-57px)] p-3 hidden md:block`}>
          <nav className="flex flex-col gap-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeNav === item.key;
              return (
                <button
                  key={item.key}
                  onClick={() => setActiveNav(item.key)}
                  className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-blue-600 text-white"
                      : dark
                      ? "text-gray-400 hover:bg-gray-800"
                      : "text-gray-600 hover:bg-gray-100"
                  }`}
                >
                  <Icon size={16} />
                  {item.label}
                  {isActive && <ChevronRight size={14} className="ml-auto opacity-70" />}
                </button>
              );
            })}
          </nav>

          <div className={`mt-6 rounded-xl border p-3 ${panelSoft}`}>
            <div className={`text-xs font-medium ${subText} mb-2`}>Agent status</div>
            {["Streaming", "Camera", "Tab-switch", "Voice"].map((a) => (
              <div key={a} className="flex items-center justify-between text-xs py-1">
                <span className={subText}>{a}</span>
                <span className="flex items-center gap-1 text-emerald-500 font-medium">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" /> OK
                </span>
              </div>
            ))}
          </div>
        </aside>

        {/* Main content */}
        <main className="flex-1 p-5 space-y-5 min-w-0">
          {/* Session control bar */}
          <div className={`rounded-xl border p-4 ${panel} flex flex-wrap items-center gap-4 justify-between`}>
            <div className="flex items-center gap-3 flex-wrap">
              {!sessionActive ? (
                <button
                  onClick={startExam}
                  className="flex items-center gap-2 bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors"
                >
                  <Play size={15} /> Start Exam
                </button>
              ) : (
                <button
                  onClick={endExam}
                  className="flex items-center gap-2 bg-red-600 hover:bg-red-700 text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors"
                >
                  <Square size={14} /> End Exam
                </button>
              )}

              {sessionUrl && (
                <div className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${dark ? "bg-gray-800 border-gray-700" : "bg-gray-50 border-gray-200"}`}>
                  <span className={`font-mono text-xs ${subText} max-w-[220px] truncate`}>{sessionUrl}</span>
                  <button
                    onClick={copyLink}
                    className={`flex items-center gap-1 text-xs font-medium px-2 py-1 rounded-md ${dark ? "hover:bg-gray-700" : "hover:bg-gray-200"}`}
                  >
                    {copied ? <Check size={13} className="text-emerald-500" /> : <Copy size={13} />}
                    {copied ? "Copied" : "Copy Link"}
                  </button>
                </div>
              )}

              <span
                className={`flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-full ${
                  sessionActive
                    ? dark ? "bg-emerald-900/40 text-emerald-400" : "bg-emerald-50 text-emerald-700"
                    : dark ? "bg-gray-800 text-gray-400" : "bg-gray-100 text-gray-500"
                }`}
              >
                {sessionActive ? <Wifi size={12} /> : <WifiOff size={12} />}
                {sessionActive ? "Session Active" : "Session Ended"}
              </span>
            </div>

            <div className="flex items-center gap-5">
              <div className="flex items-center gap-1.5 text-sm">
                <Clock size={15} className={subText} />
                <span className="font-mono font-medium">{formatTime(elapsed)}</span>
              </div>
              <div className="flex items-center gap-1.5 text-sm">
                <Users size={15} className={subText} />
                <span className="font-medium">{students.length} students</span>
              </div>
            </div>
          </div>

          {/* Stat cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { label: "Active", value: activeCount, color: "text-emerald-500" },
              { label: "Warnings", value: warningCount, color: "text-amber-500" },
              { label: "Disconnected", value: discCount, color: "text-gray-400" },
              { label: "Total alerts", value: alerts.length, color: dark ? "text-gray-200" : "text-gray-800" },
            ].map((s) => (
              <div key={s.label} className={`rounded-xl border p-3.5 ${panel}`}>
                <div className={`text-xs font-medium ${subText}`}>{s.label}</div>
                {loading ? (
                  <Skeleton dark={dark} className="h-6 w-10 mt-2" />
                ) : (
                  <div className={`text-2xl font-semibold mt-1 ${s.color}`}>{s.value}</div>
                )}
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-[1.6fr_1fr] gap-5 items-start">
            {/* Student monitoring grid */}
            <div className={`rounded-xl border ${panel}`}>
              <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: dark ? "#1f2937" : "#e5e7eb" }}>
                <h2 className="text-sm font-semibold">Student monitoring</h2>
                <span className={`text-xs ${subText}`}>{students.length} live feeds</span>
              </div>
              <div className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {loading
                  ? Array.from({ length: 6 }).map((_, i) => (
                      <div key={i} className={`rounded-lg border p-2.5 ${panelSoft}`}>
                        <Skeleton dark={dark} className="w-full aspect-video mb-2.5" />
                        <Skeleton dark={dark} className="h-3 w-2/3" />
                      </div>
                    ))
                  : students.map((s) => (
                      <div
                        key={s.id}
                        className={`rounded-lg border overflow-hidden cursor-pointer transition-shadow hover:shadow-md ${panelSoft}`}
                        onClick={() => setFocusStudent(s)}
                      >
                        <div className="relative p-2 pb-0">
                          <ScreenPlaceholder hue={s.hue} flagged={s.status === STATUS.WARNING} />
                          <WebcamPreview hue={(s.hue + 90) % 360} />
                        </div>
                        <div className="p-2.5 flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <div className="text-sm font-medium truncate">{s.name}</div>
                            <div className={`text-xs font-mono ${subText}`}>{s.id}</div>
                          </div>
                          <StatusBadge status={s.status} dark={dark} />
                        </div>
                      </div>
                    ))}
              </div>
            </div>

            {/* Alerts panel */}
            <div className={`rounded-xl border ${panel}`}>
              <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: dark ? "#1f2937" : "#e5e7eb" }}>
                <h2 className="text-sm font-semibold flex items-center gap-2">
                  <AlertTriangle size={15} className="text-red-500" /> Live alerts
                </h2>
                <span className={`text-xs ${subText}`}>{alerts.length}</span>
              </div>
              <div className="max-h-[520px] overflow-y-auto">
                {alerts.length === 0 ? (
                  <div className={`p-6 text-center text-sm ${subText}`}>
                    {sessionActive ? "No violations detected yet." : "Start an exam to see live alerts here."}
                  </div>
                ) : (
                  alerts.map((a) => {
                    const isDanger = a.severity === "danger";
                    return (
                      <button
                        key={a.id}
                        onClick={() => {
                          const s = students.find((st) => st.id === a.studentId);
                          if (s) setFocusStudent(s);
                        }}
                        className={`w-full text-left flex items-start gap-3 px-4 py-3 border-b transition-colors ${hoverRow}`}
                        style={{ borderColor: dark ? "#1f2937" : "#f3f4f6" }}
                      >
                        <div
                          className={`w-7 h-7 rounded-md flex items-center justify-center shrink-0 mt-0.5 ${
                            isDanger
                              ? dark ? "bg-red-900/40 text-red-400" : "bg-red-50 text-red-600"
                              : dark ? "bg-amber-900/40 text-amber-400" : "bg-amber-50 text-amber-600"
                          }`}
                        >
                          <AlertTriangle size={13} />
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="text-sm font-medium truncate">{a.label}</div>
                          <div className={`text-xs ${subText} mt-0.5`}>
                            {a.studentName} · {a.time}
                          </div>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            </div>
          </div>

          {/* Reports section */}
          <div className={`rounded-xl border ${panel}`}>
            <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: dark ? "#1f2937" : "#e5e7eb" }}>
              <h2 className="text-sm font-semibold flex items-center gap-2">
                <FileBarChart size={15} /> Violation report
              </h2>
              <span className={`text-xs ${subText}`}>Auto-updates during session</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className={`text-left text-xs ${subText} border-b`} style={{ borderColor: dark ? "#1f2937" : "#e5e7eb" }}>
                    <th className="px-4 py-2.5 font-medium">Student name</th>
                    <th className="px-4 py-2.5 font-medium">Student ID</th>
                    <th className="px-4 py-2.5 font-medium">Violations</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Last incident</th>
                  </tr>
                </thead>
                <tbody>
                  {loading ? (
                    Array.from({ length: 4 }).map((_, i) => (
                      <tr key={i} className="border-b" style={{ borderColor: dark ? "#1f2937" : "#f3f4f6" }}>
                        <td className="px-4 py-3" colSpan={5}><Skeleton dark={dark} className="h-4 w-full" /></td>
                      </tr>
                    ))
                  ) : (
                    students
                      .filter((s) => s.violations > 0)
                      .sort((a, b) => b.violations - a.violations)
                      .concat(students.filter((s) => s.violations === 0).slice(0, 3))
                      .map((s) => {
                        const lastAlert = alerts.find((a) => a.studentId === s.id);
                        return (
                          <tr key={s.id} className={`border-b ${hoverRow}`} style={{ borderColor: dark ? "#1f2937" : "#f3f4f6" }}>
                            <td className="px-4 py-2.5 font-medium">{s.name}</td>
                            <td className={`px-4 py-2.5 font-mono text-xs ${subText}`}>{s.id}</td>
                            <td className="px-4 py-2.5">
                              <span className={`font-medium ${s.violations > 0 ? "text-red-500" : subText}`}>
                                {s.violations}
                              </span>
                            </td>
                            <td className="px-4 py-2.5"><StatusBadge status={s.status} dark={dark} /></td>
                            <td className={`px-4 py-2.5 text-xs ${subText}`}>{lastAlert ? lastAlert.time : "—"}</td>
                          </tr>
                        );
                      })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </main>
      </div>

      {/* Focus mode modal */}
      {focusStudent && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-6"
          style={{ background: "rgba(0,0,0,0.6)" }}
          onClick={() => setFocusStudent(null)}
        >
          <div
            className={`w-full max-w-3xl rounded-xl border overflow-hidden ${panel}`}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-5 py-3 border-b" style={{ borderColor: dark ? "#1f2937" : "#e5e7eb" }}>
              <div>
                <div className="text-sm font-semibold">{focusStudent.name}</div>
                <div className={`text-xs font-mono ${subText}`}>{focusStudent.id}</div>
              </div>
              <div className="flex items-center gap-3">
                <StatusBadge status={focusStudent.status} dark={dark} />
                <button
                  onClick={() => setFocusStudent(null)}
                  className={`w-7 h-7 rounded-md flex items-center justify-center ${dark ? "hover:bg-gray-800" : "hover:bg-gray-100"}`}
                  aria-label="Close focus mode"
                >
                  <X size={16} />
                </button>
              </div>
            </div>
            <div className="p-5 space-y-4">
              <div
                className="relative w-full aspect-video rounded-lg flex items-center justify-center"
                style={{
                  background: `linear-gradient(135deg, hsl(${focusStudent.hue},55%,88%), hsl(${(focusStudent.hue + 40) % 360},55%,94%))`,
                }}
              >
                <Monitor size={42} strokeWidth={1.2} className="opacity-30" />
                <div className="absolute bottom-3 right-3 w-24 h-16 rounded-md border-2 border-white/80 shadow flex items-center justify-center" style={{ background: `hsl(${(focusStudent.hue + 90) % 360},45%,80%)` }}>
                  <Camera size={18} className="opacity-50" />
                </div>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className={subText}>Violations this session</span>
                <span className="font-semibold text-red-500">{focusStudent.violations}</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}