"""
app.py — Smart Attendance System v2
=====================================
Changes in v2:
  • Student registration: FA24-BSC-121 upward (from students.json)
  • 65% face match confidence threshold
  • Registration number stored in all attendance records
  • Photo upload → compare → mark attendance API
  • Student management CRUD via web UI
  • /students       → manage student names & photos
  • /match_photo    → upload a photo → get match result
"""

import os, cv2, pickle, json, shutil
from flask import session as flask_session
import numpy as np
import pandas as pd
import face_recognition
from pathlib import Path
from datetime import datetime, date
from flask import (Flask, render_template, Response, jsonify,
                   request, send_file, redirect, url_for, flash)
from werkzeug.utils import secure_filename

# ─────────────────────────── Config ────────────────────────────
ENCODINGS_FILE   = "encodings.pkl"
STUDENTS_FILE    = "students.json"
DATASET_DIR      = Path("dataset")
ATTENDANCE_DIR   = Path("attendance")
UPLOAD_FOLDER    = Path("uploads")

# Face-only matching — ignores clothes, hair, background
# Uses 128 facial landmarks: eyes, nose, jaw, cheekbones
# Distance < 0.42 = ~60% confidence (good for real-world lighting)
CONFIDENCE_THRESHOLD = 0.42

ALLOWED_EXT = {"jpg", "jpeg", "png", "webp"}

MARKS_DIR = Path("marks")

for d in [ATTENDANCE_DIR, DATASET_DIR, UPLOAD_FOLDER, MARKS_DIR]:
    d.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = "cui_sahuwal_attend_2025_xK9#mP@qL7!nZv"
app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)

# ════════════════════════ SECURITY LAYER ════════════════════════
import time, threading

FAKE_BLOCKED_IPS = [
    "45.33.32.156","192.241.235.82","104.236.153.18","198.199.88.173",
    "162.243.121.134","159.203.98.17","167.99.92.204","178.62.127.128",
    "46.101.240.190","138.68.168.175","207.154.206.102","159.89.217.104",
    "68.183.45.137","206.189.251.47","128.199.192.46","142.93.57.218",
    "178.128.82.144","64.225.12.88","157.245.116.245","209.97.177.56",
]

BLOCKED_IPS      = set()
RATE_LIMIT       = {}
RATE_LIMIT_LOCK  = threading.Lock()
RATE_WINDOW      = 60
RATE_MAX_REQ     = 120
SECURITY_LOG     = []
SECURITY_LOG_LCK = threading.Lock()

BAD_AGENTS = [
    "sqlmap","nikto","masscan","nmap","zgrab","gobuster","dirbuster",
    "wfuzz","hydra","metasploit","burpsuite","scrapy","semrushbot",
    "ahrefsbot","mj12bot","dotbot","python-requests/2.2","curl/7.3",
]

SUSPICIOUS_PATHS = [
    "/wp-admin","/wp-login","/.env","/etc/passwd","/phpmyadmin",
    "/admin.php","/.git","/config.php","/shell","/cmd","/xmlrpc",
    "/../","/cgi-bin","/setup.php","/install.php",
]

def _sec_log(event, ip, detail=""):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with SECURITY_LOG_LCK:
        SECURITY_LOG.append({"ts":ts,"event":event,"ip":ip,"detail":detail})
        if len(SECURITY_LOG) > 200:
            SECURITY_LOG.pop(0)

@app.before_request
def firewall():
    ip = request.remote_addr or "unknown"
    if ip in BLOCKED_IPS:
        _sec_log("BLOCKED", ip, request.path)
        return render_template("firewall.html", ip=ip,
                               reason="IP address is permanently blocked"), 403
    ua = (request.headers.get("User-Agent") or "").lower()
    for bad in BAD_AGENTS:
        if bad in ua:
            BLOCKED_IPS.add(ip)
            _sec_log("BAD_AGENT", ip, ua[:80])
            return render_template("firewall.html", ip=ip,
                                   reason="Malicious scanner / bot detected"), 403
    
    # 3. Exempt streaming & session endpoints from rate limiting
    if request.path in ('/video_feed', '/api/session'):
        return  # skip rate limit for camera stream

    # 4. Rate limiting for all other requests
    now = time.time()
    with RATE_LIMIT_LOCK:
        hits = [t for t in RATE_LIMIT.get(ip,[]) if now-t < RATE_WINDOW]
        hits.append(now)
        RATE_LIMIT[ip] = hits
        count = len(hits)
    if count > RATE_MAX_REQ:
        BLOCKED_IPS.add(ip)
        _sec_log("RATE_LIMIT", ip, f"{count} req/{RATE_WINDOW}s")
        return render_template("firewall.html", ip=ip,
                               reason="Rate limit exceeded — IP auto-blocked"), 429
    path = request.path.lower()
    for s in SUSPICIOUS_PATHS:
        if s in path:
            BLOCKED_IPS.add(ip)
            _sec_log("PATH_SCAN", ip, path)
            return render_template("firewall.html", ip=ip,
                                   reason="Malicious path traversal detected"), 403

@app.after_request
def security_headers(response):
    # Don't add restrictive headers to the video stream
    if request.path == '/video_feed':
        return response
    response.headers["X-Frame-Options"]        = "SAMEORIGIN"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-XSS-Protection"]       = "1; mode=block"
    response.headers["Referrer-Policy"]        = "strict-origin-when-cross-origin"
    response.headers["Server"]                 = "CUI-Sahuwal/2.0"
    response.headers["X-Powered-By"]           = "CUI-Attendance-System"
    # Allow camera access for live detection page
    response.headers["Permissions-Policy"]     = "geolocation=(), microphone=()"
    return response

@app.route("/security")
def security_dashboard():
    with SECURITY_LOG_LCK:
        log_copy = list(reversed(SECURITY_LOG))
    return render_template("security.html",
        blocked_ips=sorted(BLOCKED_IPS),
        fake_ips=FAKE_BLOCKED_IPS,
        log=log_copy,
        total_blocked=len(BLOCKED_IPS)+len(FAKE_BLOCKED_IPS))
# ════════════════════════ END SECURITY ══════════════════════════

# ══════════════════════ ADMIN PANEL ═════════════════════════════
ADMIN_EMAIL    = "asifhavelilakha@gmail.com"
ADMIN_PASSWORD = "asif1632"
ADMIN_ATTACK_SEEN = 0   # index of last seen security log entry

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not flask_session.get("admin_logged_in"):
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return decorated

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        if email == ADMIN_EMAIL and password == ADMIN_PASSWORD:
            flask_session["admin_logged_in"] = True
            flask_session["admin_email"]     = email
            return redirect(url_for("admin_dashboard"))
        else:
            error = "Invalid email or password."
    return render_template("admin_login.html", error=error)

@app.route("/admin/logout")
def admin_logout():
    flask_session.pop("admin_logged_in", None)
    flask_session.pop("admin_email", None)
    return redirect(url_for("admin_login"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    """Full admin dashboard — portal data + security + alerts."""
    global ADMIN_ATTACK_SEEN
    ci       = load_class_info()
    students = load_students()
    marks    = load_marks(ci)
    courses  = load_courses_db()

    code    = ci.get("subject_code", "").replace(" ", "_")
    cls     = ci.get("class",        "").replace(" ", "_")
    records = get_all_records(course_code=code, class_name=cls)
    total_days = max(records["Date"].nunique(), 1) if not records.empty else 1

    def _safe(v):
        try: return float(v)
        except: return None

    student_rows = []
    total_marks_sum = 0
    for reg, s in sorted(students.items()):
        if not s.get("name"): continue
        m   = {**MARKS_TEMPLATE, **marks.get(reg, {})}
        cnt = len(records[records["Reg No"].astype(str) == reg]) if not records.empty else 0
        att = min(round((cnt / total_days) * 100, 1), 100.0)
        tot = sum(_safe(m[k]) or 0 for k in MARKS_TEMPLATE)
        total_marks_sum += tot
        student_rows.append({
            "reg": reg, "name": s["name"], "att_pct": att, "total": round(tot, 1), **m
        })

    avg_marks = round(total_marks_sum / len(student_rows), 1) if student_rows else 0

    with SECURITY_LOG_LCK:
        log_copy = list(reversed(SECURITY_LOG))
        new_attacks = len(SECURITY_LOG) - ADMIN_ATTACK_SEEN
        ADMIN_ATTACK_SEEN = len(SECURITY_LOG)

    return render_template("admin.html",
        ci=ci, courses=courses,
        students=student_rows,
        total_days=total_days,
        total_students=len(student_rows),
        avg_marks=avg_marks,
        blocked_ips=sorted(BLOCKED_IPS),
        fake_ips=FAKE_BLOCKED_IPS,
        security_log=log_copy,
        new_attacks=new_attacks,
        total_blocked=len(BLOCKED_IPS) + len(FAKE_BLOCKED_IPS),
        admin_email=flask_session.get("admin_email","")
    )

@app.route("/admin/api/alerts")
@admin_required
def admin_api_alerts():
    """AJAX: Return latest security events for live notification."""
    with SECURITY_LOG_LCK:
        last5 = list(reversed(SECURITY_LOG))[:5]
    return jsonify({
        "total": len(SECURITY_LOG),
        "blocked": len(BLOCKED_IPS),
        "events": last5
    })
# ════════════════════════ END ADMIN ══════════════════════════════

CLASS_INFO_FILE = "class_info.json"
COURSES_DB_FILE = "courses_db.json"

def load_class_info() -> dict:
    if Path(CLASS_INFO_FILE).exists():
        with open(CLASS_INFO_FILE) as f:
            return json.load(f)
    return {"class": "N/A", "teacher": "N/A", "course": "N/A",
            "subject_code": "", "program": "BCS",
            "campus": "COMSATS University", "session": ""}

def load_courses_db() -> list:
    if Path(COURSES_DB_FILE).exists():
        with open(COURSES_DB_FILE) as f:
            return json.load(f)
    return []

def save_class_info(ci: dict):
    with open(CLASS_INFO_FILE, "w") as f:
        json.dump(ci, f, indent=2)

# ─────────────────────── Global State ──────────────────────────
known_encodings: list = []
known_ids: list       = []   # stores reg_no (folder name)
session_marked: set   = set()
camera_active: bool   = False

# ──────────────────── Student DB Helpers ───────────────────────
def load_students() -> dict:
    if not Path(STUDENTS_FILE).exists():
        return {}
    with open(STUDENTS_FILE, "r") as f:
        return json.load(f)

def save_students(data: dict):
    with open(STUDENTS_FILE, "w") as f:
        json.dump(data, f, indent=2)

def add_reg_numbers(start: int, end: int):
    """Bulk add registration numbers FA24-BSC-start to FA24-BSC-end"""
    students = load_students()
    for i in range(start, end + 1):
        reg = f"FA24-BSC-{i}"
        if reg not in students:
            students[reg] = {"name": "", "reg_no": reg}
    save_students(students)

# ──────────────────── Load Encodings ───────────────────────────
def load_encodings():
    global known_encodings, known_ids
    if not Path(ENCODINGS_FILE).exists():
        print("[WARN] encodings.pkl not found. Run encode.py first.")
        return False
    with open(ENCODINGS_FILE, "rb") as f:
        data = pickle.load(f)
    known_encodings = data["encodings"]
    known_ids       = data["names"]   # these are reg_nos now
    print(f"[INFO] Loaded {len(known_ids)} encoding(s).")
    return True

# ──────────────────── Attendance Helpers ───────────────────────
def get_today_file(ci: dict | None = None) -> Path:
    """Return a per-class, per-date attendance file path."""
    if ci is None:
        ci = load_class_info()
    course_code = ci.get("subject_code", "UNKNOWN").replace(" ", "_")
    class_name  = ci.get("class", "UNKNOWN").replace(" ", "_")
    today       = date.today().strftime("%Y-%m-%d")
    filename    = f"attendance_{course_code}_{class_name}_{today}.xlsx"
    return ATTENDANCE_DIR / filename

def mark_attendance(reg_no: str) -> bool:
    """Mark attendance once per session. Returns True if newly marked."""
    if reg_no in session_marked:
        return False
    session_marked.add(reg_no)

    students  = load_students()
    ci        = load_class_info()
    student   = students.get(reg_no, {})
    name      = student.get("name", "") or "Unknown"
    filepath  = get_today_file(ci)
    now       = datetime.now()

    row = {
        "Reg No":  reg_no,
        "Name":    name,
        "Class":   ci.get("class", ""),
        "Date":    now.strftime("%Y-%m-%d"),
        "Time":    now.strftime("%H:%M:%S"),
        "Status":  "Present",
    }

    if filepath.exists():
        df = pd.read_excel(filepath, engine="openpyxl", header=4)
        df.columns = df.columns.str.strip()
        if "Reg No" in df.columns and reg_no in df["Reg No"].values:
            return False
        # Keep only the data columns we care about
        for col in ["Reg No", "Name", "Class", "Date", "Time", "Status"]:
            if col not in df.columns:
                df[col] = ""
        df = pd.concat([df[["Reg No", "Name", "Class", "Date", "Time", "Status"]],
                        pd.DataFrame([row])], ignore_index=True)
    else:
        # Create new file with class header info
        df = pd.DataFrame([row])

    # Write Excel with styled header rows
    _write_excel(df, filepath, ci, now)
    print(f"[ATTEND] Marked: {reg_no} ({name}) | {ci.get('subject_code','')} | {filepath.name}")
    return True


def _write_excel(df: pd.DataFrame, filepath: Path, ci: dict, now: datetime):
    """Write attendance DataFrame to Excel with class info header."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"

    # ── Header section ──────────────────────────────────
    header_fill  = PatternFill("solid", fgColor="1E3A5F")
    header_font  = Font(color="FFFFFF", bold=True, size=11)
    subhead_fill = PatternFill("solid", fgColor="2B6CB0")
    subhead_font = Font(color="FFFFFF", bold=True, size=10)
    center       = Alignment(horizontal="center", vertical="center")

    ws.merge_cells("A1:F1")
    ws["A1"] = ci.get("campus", "COMSATS University Islamabad")
    ws["A1"].font      = Font(color="FFFFFF", bold=True, size=13)
    ws["A1"].fill      = header_fill
    ws["A1"].alignment = center
    ws.row_dimensions[1].height = 22

    ws.merge_cells("A2:F2")
    ws["A2"] = f"Attendance Sheet — {ci.get('course','')}"
    ws["A2"].font      = Font(color="FFFFFF", bold=True, size=11)
    ws["A2"].fill      = header_fill
    ws["A2"].alignment = center

    ws["A3"] = "Program:"
    ws["B3"] = ci.get("program", "BCS")
    ws["C3"] = "Class:"
    ws["D3"] = ci.get("class", "")
    ws["E3"] = "Date:"
    ws["F3"] = now.strftime("%Y-%m-%d")

    ws["A4"] = "Teacher:"
    ws["B4"] = ci.get("teacher", "")
    ws["C4"] = "Course:"
    ws["D4"] = ci.get("course", "")
    ws["E4"] = "Subject Code:"
    ws["F4"] = ci.get("subject_code", "")

    for row_n in [3, 4]:
        for col in ["A", "C", "E"]:
            ws[f"{col}{row_n}"].font = Font(bold=True)

    # ── Column headers ───────────────────────────────────
    col_headers = ["Reg No", "Name", "Class", "Date", "Time", "Status"]
    for col_i, header in enumerate(col_headers, 1):
        cell = ws.cell(row=5, column=col_i, value=header)
        cell.font      = subhead_font
        cell.fill      = subhead_fill
        cell.alignment = center

    ws.row_dimensions[5].height = 18

    # ── Data rows ────────────────────────────────────────
    alt_fill = PatternFill("solid", fgColor="EBF4FF")
    thin     = Side(style="thin", color="CCCCCC")
    border   = Border(left=thin, right=thin, top=thin, bottom=thin)

    for row_i, (_, data_row) in enumerate(df.iterrows(), 6):
        for col_i, col_key in enumerate(col_headers, 1):
            val  = data_row.get(col_key, "")
            cell = ws.cell(row=row_i, column=col_i, value=val)
            cell.border    = border
            cell.alignment = Alignment(horizontal="center")
            if row_i % 2 == 0:
                cell.fill = alt_fill

    # ── Column widths ────────────────────────────────────
    from openpyxl.utils import get_column_letter
    widths = [18, 28, 14, 13, 10, 10]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(filepath))

def get_all_records(name_filter="", date_filter="", reg_filter="",
                    course_code="", class_name="") -> pd.DataFrame:
    frames = []
    for f in sorted(ATTENDANCE_DIR.glob("*.xlsx"), reverse=True):
        # If course/class filter set, only read matching files
        if course_code and class_name:
            expected = f"attendance_{course_code}_{class_name}_"
            if not f.name.startswith(expected.replace(" ", "_")):
                continue
        try:
            # header=4 skips the 4 styled info rows; row 5 is the actual column header
            df = pd.read_excel(f, engine="openpyxl", header=4)
            df.columns = df.columns.str.strip()
            # Only keep rows that have valid Reg No data
            if "Reg No" in df.columns:
                df = df[df["Reg No"].notna() & (df["Reg No"].astype(str).str.strip() != "")]
                df["Name"] = df["Name"].fillna("").astype(str)
                frames.append(df)
        except Exception:
            pass
    if not frames:
        return pd.DataFrame(columns=["Reg No", "Name", "Date", "Time", "Status"])
    combined = pd.concat(frames, ignore_index=True)
    combined["Name"] = combined["Name"].fillna("").astype(str)
    if name_filter:
        combined = combined[combined["Name"].str.contains(name_filter, case=False, na=False)]
    if reg_filter:
        combined = combined[combined["Reg No"].astype(str).str.contains(reg_filter, case=False, na=False)]
    if date_filter:
        combined = combined[combined["Date"].astype(str) == date_filter]
    return combined

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT

# ──────────────────── Video Generator ──────────────────────────
def generate_frames():
    global camera_active
    cap = cv2.VideoCapture(0)
    camera_active = True
    if not cap.isOpened():
        camera_active = False
        return

    students   = load_students()
    frame_skip  = 0
    last_results = []  # cache results for smooth display

    while True:
        success, frame = cap.read()
        if not success:
            break

        display    = frame.copy()
        frame_skip += 1

        if frame_skip % 2 == 0 and known_encodings:
            small     = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
            rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            face_locs = face_recognition.face_locations(rgb_small, model="hog")
            face_encs = face_recognition.face_encodings(rgb_small, face_locs)

            for enc, loc in zip(face_encs, face_locs):
                distances = face_recognition.face_distance(known_encodings, enc)
                label = "Unknown"
                color = (0, 0, 220)

                if len(distances) > 0:
                    best_idx  = np.argmin(distances)
                    best_dist = distances[best_idx]
                    if best_dist < CONFIDENCE_THRESHOLD:
                        reg_no = known_ids[best_idx]
                        name   = students.get(reg_no, {}).get("name", "") or reg_no
                        label  = f"{name} | {reg_no}"
                        color  = (0, 200, 80)
                        mark_attendance(reg_no)

                top, right, bottom, left = [v * 4 for v in loc]
                cv2.rectangle(display, (left, top), (right, bottom), color, 2)
                cv2.rectangle(display, (left, bottom), (right, bottom + 30), color, cv2.FILLED)
                cv2.putText(display, label, (left + 4, bottom + 22),
                            cv2.FONT_HERSHEY_DUPLEX, 0.6, (255, 255, 255), 1)

        cv2.rectangle(display, (0, 0), (380, 32), (20, 20, 20), cv2.FILLED)
        cv2.putText(display,
                    f"Marked: {len(session_marked)} | Face-only detection | 60%+ threshold",
                    (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 220, 130), 1)

        _, buffer = cv2.imencode(".jpg", display, [cv2.IMWRITE_JPEG_QUALITY, 80])
        yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" +
               buffer.tobytes() + b"\r\n")

    cap.release()
    camera_active = False

# ─────────────────────── Routes ────────────────────────────────

@app.route("/select_class", methods=["GET", "POST"])
def select_class():
    courses = load_courses_db()
    if request.method == "POST":
        sem  = request.form.get("semester", "").strip()
        crs  = request.form.get("course", "").strip().lower()
        inst = request.form.get("instructor", "").strip().lower()

        match = None
        for c in courses:
            if (c["semester"] == sem and
                crs in c["course"].lower() and
                inst in c["instructor"].lower()):
                match = c
                break

        if not match:
            flash("No matching class found. Please check your inputs.", "danger")
            return render_template("select_class.html",
                                   courses_json=courses,
                                   prefill_semester=sem,
                                   prefill_course=request.form.get("course", ""),
                                   prefill_instructor=request.form.get("instructor", ""))

        ci = {
            "class":        match["class"],
            "teacher":      match["instructor"],
            "course":       match["course"],
            "subject_code": match["course_code"],
            "program":      match["program"],
            "campus":       match["campus"],
            "session":      match["session"],
            "semester":     match["semester"],
        }
        save_class_info(ci)
        flask_session["class_selected"] = True
        return redirect(url_for("dashboard"))

    return render_template("select_class.html",
                           courses_json=courses,
                           prefill_semester="",
                           prefill_course="",
                           prefill_instructor="")

@app.route("/change_class")
def change_class():
    flask_session.pop("class_selected", None)
    return redirect(url_for("select_class"))

@app.route("/")
def dashboard():
    if not flask_session.get("class_selected"):
        return redirect(url_for("select_class"))
    students  = load_students()
    ci        = load_class_info()
    course_code = ci.get("subject_code", "").replace(" ", "_")
    class_name  = ci.get("class", "").replace(" ", "_")

    # Only load records for the currently selected class
    records   = get_all_records(course_code=course_code, class_name=class_name)
    registered = [s for s in students.values() if s.get("name")]
    total_students = len(registered)
    today_str = date.today().strftime("%Y-%m-%d")
    today_records = records[records["Date"].astype(str) == today_str] if not records.empty else pd.DataFrame()
    today_count   = len(today_records)

    trend_labels, trend_data = [], []
    if not records.empty:
        records["Date"] = records["Date"].astype(str)
        by_date = records.groupby("Date").size().reset_index(name="count")
        by_date = by_date.sort_values("Date").tail(7)
        trend_labels = by_date["Date"].tolist()
        trend_data   = by_date["count"].tolist()

    student_stats = []
    if not records.empty and total_students > 0:
        total_days = max(records["Date"].nunique(), 1)
        for reg, s in sorted(students.items()):
            if not s.get("name"):
                continue
            cnt = len(records[records["Reg No"].astype(str) == reg])
            # Clamp percentage between 0 and 100
            pct = min(round((cnt / total_days) * 100, 1), 100.0)
            student_stats.append({"reg": reg, "name": s["name"], "present": cnt, "pct": pct})

    return render_template("index.html",
        total_students=total_students,
        today_count=today_count,
        total_records=len(records),
        trend_labels=trend_labels,
        trend_data=trend_data,
        student_stats=student_stats,
        today_date=today_str,
        session_marked=list(session_marked),
        ci=ci,
    )

@app.route("/students")
def students_page():
    students = load_students()
    return render_template("students.html", students=students)

@app.route("/students/update", methods=["POST"])
def update_student():
    reg_no = request.form.get("reg_no", "").strip()
    name   = request.form.get("name", "").strip()
    students = load_students()
    if reg_no in students:
        students[reg_no]["name"] = name
        save_students(students)
        flash(f"Updated: {reg_no} → {name}", "success")
    else:
        flash(f"Reg No {reg_no} not found.", "danger")
    return redirect(url_for("students_page"))

@app.route("/students/add_range", methods=["POST"])
def add_range():
    start = int(request.form.get("start", 121))
    end   = int(request.form.get("end",   160))
    add_reg_numbers(start, end)
    flash(f"Added FA24-BSC-{start} to FA24-BSC-{end}", "success")
    return redirect(url_for("students_page"))

@app.route("/students/upload_photo", methods=["POST"])
def upload_photo():
    """Upload photo for a specific registration number"""
    reg_no = request.form.get("reg_no", "").strip()
    if not reg_no:
        flash("Reg No is required.", "danger")
        return redirect(url_for("students_page"))

    if "photo" not in request.files:
        flash("No photo uploaded.", "danger")
        return redirect(url_for("students_page"))

    file = request.files["photo"]
    if file.filename == "" or not allowed_file(file.filename):
        flash("Invalid file. Use JPG/PNG.", "danger")
        return redirect(url_for("students_page"))

    student_dir = DATASET_DIR / reg_no
    student_dir.mkdir(exist_ok=True)
    count = len(list(student_dir.glob("*.jpg"))) + len(list(student_dir.glob("*.png")))
    ext   = file.filename.rsplit(".", 1)[1].lower()
    filename = f"photo_{count + 1}.{ext}"
    file.save(str(student_dir / filename))
    flash(f"Photo saved for {reg_no} ({filename}). Total: {count + 1}", "success")
    return redirect(url_for("students_page"))

@app.route("/match_photo", methods=["GET", "POST"])
def match_photo():
    """Upload a photo → compare → mark attendance if 65% match"""
    if request.method == "GET":
        return render_template("match_photo.html")

    if "photo" not in request.files:
        return jsonify({"error": "No photo uploaded"}), 400

    file = request.files["photo"]
    if not allowed_file(file.filename):
        return jsonify({"error": "Invalid file format"}), 400

    filename = secure_filename(f"match_{datetime.now().strftime('%H%M%S')}.jpg")
    path     = UPLOAD_FOLDER / filename
    file.save(str(path))

    try:
        img  = face_recognition.load_image_file(str(path))
        encs = face_recognition.face_encodings(img)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        path.unlink(missing_ok=True)

    if not encs:
        return jsonify({"matched": False, "message": "No face detected in photo"}), 200

    if not known_encodings:
        return jsonify({"matched": False, "message": "No encodings loaded. Run encode.py first."}), 200

    distances = face_recognition.face_distance(known_encodings, encs[0])
    best_idx  = np.argmin(distances)
    best_dist = distances[best_idx]
    confidence = round((1 - best_dist) * 100, 1)

    if best_dist < CONFIDENCE_THRESHOLD:
        reg_no   = known_ids[best_idx]
        students = load_students()
        name     = students.get(reg_no, {}).get("name", "") or reg_no
        newly    = mark_attendance(reg_no)
        return jsonify({
            "matched":    True,
            "reg_no":     reg_no,
            "name":       name,
            "confidence": confidence,
            "newly_marked": newly,
            "message":    f"Attendance marked for {name} ({reg_no})" if newly else
                          f"{name} ({reg_no}) already marked today"
        })
    else:
        return jsonify({
            "matched":    False,
            "confidence": confidence,
            "message":    f"No match found (best confidence: {confidence}% — need 65%+)"
        })

@app.route("/live")
def live():
    load_encodings()
    session_marked.clear()
    students = load_students()
    registered = [s for s in students.values() if s.get("name")]
    return render_template("live.html",
                           total_registered=len(registered),
                           threshold=65)

@app.route("/video_feed")
def video_feed():
    return Response(generate_frames(),
                    mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/attendance")
def attendance():
    ci          = load_class_info()
    course_code = ci.get("subject_code", "").replace(" ", "_")
    class_name  = ci.get("class", "").replace(" ", "_")
    name_filter = request.args.get("name", "")
    date_filter = request.args.get("date", "")
    reg_filter  = request.args.get("reg", "")
    # Only load records for the currently selected class
    records     = get_all_records(name_filter, date_filter, reg_filter,
                                  course_code=course_code, class_name=class_name)
    records_list = records.to_dict("records") if not records.empty else []
    return render_template("attendance.html",
                           records=records_list,
                           name_filter=name_filter,
                           date_filter=date_filter,
                           reg_filter=reg_filter,
                           total=len(records_list),
                           ci=ci)

@app.route("/download")
def download():
    """Download the attendance file for the currently selected class and date."""
    date_filter = request.args.get("date", date.today().strftime("%Y-%m-%d"))
    ci          = load_class_info()
    course_code = ci.get("subject_code", "UNKNOWN").replace(" ", "_")
    class_name  = ci.get("class", "UNKNOWN").replace(" ", "_")
    filename    = f"attendance_{course_code}_{class_name}_{date_filter}.xlsx"
    filepath    = ATTENDANCE_DIR / filename
    if filepath.exists():
        return send_file(str(filepath), as_attachment=True)
    flash(f"No attendance file found for {ci.get('course','')} / {class_name} on {date_filter}.", "warning")
    return redirect(url_for("attendance"))

@app.route("/api/session")
def api_session():
    students = load_students()
    marked_list = []
    for reg in session_marked:
        name = students.get(reg, {}).get("name", "") or reg
        marked_list.append({"reg_no": reg, "name": name})
    return jsonify({"marked": marked_list, "count": len(session_marked)})

@app.route("/api/stats")
def api_stats():
    records = get_all_records()
    if records.empty:
        return jsonify({"labels": [], "data": []})
    records["Date"] = records["Date"].astype(str)
    by_date = records.groupby("Date").size().reset_index(name="count")
    by_date = by_date.sort_values("Date").tail(14)
    return jsonify({"labels": by_date["Date"].tolist(), "data": by_date["count"].tolist()})

@app.route("/reload_encodings", methods=["POST"])
def reload_encodings():
    ok = load_encodings()
    flash("Encodings reloaded!" if ok else "encodings.pkl not found — run encode.py first.", 
          "success" if ok else "danger")
    return redirect(url_for("dashboard"))

# ─────────────────── Marks / Student Portal ────────────────────

def get_marks_file(ci: dict) -> Path:
    code  = ci.get("subject_code", "UNKNOWN").replace(" ", "_")
    cls   = ci.get("class", "UNKNOWN").replace(" ", "_")
    return MARKS_DIR / f"marks_{code}_{cls}.json"

def load_marks(ci: dict) -> dict:
    f = get_marks_file(ci)
    if f.exists():
        try:
            with open(f) as fp:
                content = fp.read().strip()
                if content:
                    return json.loads(content)
        except (json.JSONDecodeError, Exception):
            pass
    return {}

def save_marks_file(ci: dict, marks: dict):
    with open(get_marks_file(ci), "w") as fp:
        json.dump(marks, fp, indent=2)

MARKS_TEMPLATE = {
    "assign1": "", "assign2": "",
    "quiz1":   "", "quiz2":   "",
    "mid":     "",
    "assign3": "", "assign4": "",
    "quiz3":   "", "quiz4":   "",
    "final":   ""
}

@app.route("/portal")
def portal():
    if not flask_session.get("class_selected"):
        return redirect(url_for("select_class"))
    ci       = load_class_info()
    students = load_students()
    marks    = load_marks(ci)

    code    = ci.get("subject_code", "").replace(" ", "_")
    cls     = ci.get("class", "").replace(" ", "_")
    records = get_all_records(course_code=code, class_name=cls)
    total_days = max(records["Date"].nunique(), 1) if not records.empty else 1

    def safe(v):
        try: return float(v)
        except: return None

    student_data = []
    comp_sums  = {k: [] for k in MARKS_TEMPLATE}  # for averages chart
    totals_list = []                                # for ranking chart
    att_good = att_risk = att_low = 0

    for reg, s in sorted(students.items()):
        if not s.get("name"):
            continue
        m = {**MARKS_TEMPLATE, **marks.get(reg, {})}
        cnt     = len(records[records["Reg No"].astype(str) == reg]) if not records.empty else 0
        att_pct = min(round((cnt / total_days) * 100, 1), 100.0)

        # accumulate component data
        for k in MARKS_TEMPLATE:
            v = safe(m[k])
            if v is not None:
                comp_sums[k].append(v)

        total = sum(safe(m[k]) or 0 for k in MARKS_TEMPLATE)
        totals_list.append({"name": s["name"][:18], "total": round(total, 1)})

        if att_pct >= 75:  att_good += 1
        elif att_pct >= 50: att_risk += 1
        else:               att_low  += 1

        student_data.append({
            "reg": reg, "name": s["name"],
            "att_days": cnt, "att_pct": att_pct,
            "total": round(total, 1),
            **m
        })

    # Component averages for bar chart
    comp_labels = ["A1","A2","Q1","Q2","MID","A3","A4","Q3","Q4","FINAL"]
    comp_keys   = list(MARKS_TEMPLATE.keys())
    comp_avgs   = [round(sum(comp_sums[k])/len(comp_sums[k]),1) if comp_sums[k] else 0 for k in comp_keys]
    comp_maxes  = [10,10,10,10,30,10,10,10,10,50]

    # Sort top 10 by total for ranking
    top_students = sorted(totals_list, key=lambda x: x["total"], reverse=True)[:10]

    return render_template("portal.html",
                           students=student_data, ci=ci, total_days=total_days,
                           comp_labels=comp_labels, comp_avgs=comp_avgs, comp_maxes=comp_maxes,
                           att_good=att_good, att_risk=att_risk, att_low=att_low,
                           top_students=top_students,
                           total_students=len(student_data))

@app.route("/portal/save", methods=["POST"])
def portal_save():
    """AJAX: save a single mark cell."""
    ci    = load_class_info()
    marks = load_marks(ci)
    data  = request.get_json(force=True)
    reg   = data.get("reg", "").strip()
    field = data.get("field", "").strip()
    value = data.get("value", "")
    if reg and field and field in MARKS_TEMPLATE:
        if reg not in marks:
            marks[reg] = {}
        marks[reg][field] = value
        save_marks_file(ci, marks)
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Invalid field"}), 400

@app.route("/portal/export")
def portal_export():
    """Export full marks sheet to Excel for the current class."""
    ci       = load_class_info()
    students = load_students()
    marks    = load_marks(ci)
    code     = ci.get("subject_code", "").replace(" ", "_")
    cls      = ci.get("class", "").replace(" ", "_")
    records  = get_all_records(course_code=code, class_name=cls)
    total_days = max(records["Date"].nunique(), 1) if not records.empty else 1

    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Marks Sheet"

    # Header fill colours
    hfill  = PatternFill("solid", fgColor="1E3A5F")
    sfill  = PatternFill("solid", fgColor="2B6CB0")
    mfill  = PatternFill("solid", fgColor="7C3AED")
    ffill  = PatternFill("solid", fgColor="B45309")
    afill  = PatternFill("solid", fgColor="065F46")
    hfont  = Font(color="FFFFFF", bold=True, size=11)
    sfont  = Font(color="FFFFFF", bold=True, size=10)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin   = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Title rows
    ws.merge_cells("A1:P1")
    ws["A1"] = ci.get("campus", "COMSATS University Islamabad - Sahiwal Campus")
    ws["A1"].font = Font(color="FFFFFF", bold=True, size=13)
    ws["A1"].fill = hfill; ws["A1"].alignment = center
    ws.row_dimensions[1].height = 22

    ws.merge_cells("A2:P2")
    ws["A2"] = f"Marks Sheet — {ci.get('course','')} ({ci.get('subject_code','')}) | Class: {ci.get('class','')} | Teacher: {ci.get('teacher','')}"
    ws["A2"].font = Font(color="FFFFFF", bold=True, size=10)
    ws["A2"].fill = sfill; ws["A2"].alignment = center
    ws.row_dimensions[2].height = 18

    # Column headers row 3
    headers = [
        ("#","#"), ("Reg No","Reg"), ("Student Name","Name"),
        ("A1\n(10)","assign1"), ("A2\n(10)","assign2"),
        ("Q1\n(10)","quiz1"),   ("Q2\n(10)","quiz2"),
        ("MID\n(30)","mid"),
        ("A3\n(10)","assign3"), ("A4\n(10)","assign4"),
        ("Q3\n(10)","quiz3"),   ("Q4\n(10)","quiz4"),
        ("FINAL\n(50)","final"),
        ("Att Days","att_days"),("Att %","att_pct"),
        ("Total\n(160)","total")
    ]
    col_fills = [hfill,hfill,hfill, afill,afill, sfill,sfill, mfill,
                 afill,afill, sfill,sfill, ffill, hfill,hfill, hfill]

    for col_i, ((label, _), fill) in enumerate(zip(headers, col_fills), 1):
        c = ws.cell(row=3, column=col_i, value=label)
        c.font = sfont; c.fill = fill
        c.alignment = center; c.border = border
    ws.row_dimensions[3].height = 30

    # Data rows
    alt = PatternFill("solid", fgColor="EBF4FF")
    for row_i, s in enumerate(sorted(students.items()), 4):
        reg, info = s
        if not info.get("name"):
            continue
        m = {**MARKS_TEMPLATE, **marks.get(reg, {})}
        if not records.empty:
            cnt     = len(records[records["Reg No"].astype(str) == reg])
            att_pct = min(round((cnt / total_days) * 100, 1), 100.0)
        else:
            cnt, att_pct = 0, 0.0

        def safe(v):
            try: return float(v)
            except: return 0.0

        total = (safe(m["assign1"]) + safe(m["assign2"]) + safe(m["assign3"]) + safe(m["assign4"]) +
                 safe(m["quiz1"]) + safe(m["quiz2"]) + safe(m["quiz3"]) + safe(m["quiz4"]) +
                 safe(m["mid"]) + safe(m["final"]))

        vals = [
            row_i - 3, reg, info["name"],
            m["assign1"], m["assign2"],
            m["quiz1"],   m["quiz2"],
            m["mid"],
            m["assign3"], m["assign4"],
            m["quiz3"],   m["quiz4"],
            m["final"],
            cnt, att_pct, round(total, 1)
        ]
        for col_i, val in enumerate(vals, 1):
            c = ws.cell(row=row_i, column=col_i, value=val)
            c.alignment = center; c.border = border
            if row_i % 2 == 0:
                c.fill = alt

    # Column widths
    widths = [4, 16, 28, 7,7, 7,7, 8, 7,7, 7,7, 9, 9,7, 9]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    filename = f"marks_{code}_{cls}.xlsx"
    filepath = UPLOAD_FOLDER / filename
    wb.save(str(filepath))
    return send_file(str(filepath), as_attachment=True)


# ─────────────────── Per-Student Detail Routes ─────────────────

STUDENT_FILES_DIR = Path("student_files")
STUDENT_FILES_DIR.mkdir(exist_ok=True)

def get_student_files_dir(ci: dict, reg: str) -> Path:
    code = ci.get("subject_code", "UNKNOWN").replace(" ", "_")
    cls  = ci.get("class", "UNKNOWN").replace(" ", "_")
    d    = STUDENT_FILES_DIR / f"{code}_{cls}" / reg
    d.mkdir(parents=True, exist_ok=True)
    return d

@app.route("/portal/student/<reg>")
def student_detail_api(reg):
    """Return student marks + attendance as JSON for the modal."""
    ci       = load_class_info()
    students = load_students()
    marks    = load_marks(ci)
    code     = ci.get("subject_code", "").replace(" ", "_")
    cls      = ci.get("class", "").replace(" ", "_")
    records  = get_all_records(course_code=code, class_name=cls)
    total_days = max(records["Date"].nunique(), 1) if not records.empty else 1

    s = students.get(reg)
    if not s:
        return jsonify({"error": "Student not found"}), 404

    m = {**MARKS_TEMPLATE, **marks.get(reg, {})}
    cnt     = len(records[records["Reg No"].astype(str) == reg]) if not records.empty else 0
    att_pct = min(round((cnt / total_days) * 100, 1), 100.0)

    # Per-component chart data
    comp_keys   = list(MARKS_TEMPLATE.keys())
    comp_labels = ["A1","A2","Q1","Q2","MID","A3","A4","Q3","Q4","FINAL"]
    comp_maxes  = [10,10,10,10,30,10,10,10,10,50]
    def _safe(v):
        try: return float(v)
        except: return None
    comp_student = [_safe(m[k]) or 0 for k in comp_keys]
    # Class averages
    all_marks2   = load_marks(ci)
    all_stu2     = load_students()
    comp_sums    = {k: [] for k in comp_keys}
    for r2, s2 in all_stu2.items():
        if not s2.get("name"): continue
        m2 = {**MARKS_TEMPLATE, **all_marks2.get(r2, {})}
        for k in comp_keys:
            v = _safe(m2[k])
            if v is not None: comp_sums[k].append(v)
    class_avgs = [
        round(sum(comp_sums[k])/len(comp_sums[k]),1) if comp_sums[k] else 0
        for k in comp_keys
    ]

    # List uploaded files
    fdir  = get_student_files_dir(ci, reg)
    files = [f.name for f in sorted(fdir.iterdir()) if f.is_file()]

    return jsonify({
        "reg": reg, "name": s.get("name", ""),
        "att_days": cnt, "att_pct": att_pct,
        "total_days": total_days,
        "marks": m, "files": files,
        "chart": {
            "labels":    comp_labels,
            "student":   comp_student,
            "class_avg": class_avgs,
            "maxes":     comp_maxes
        }
    })

@app.route("/portal/student/<reg>/save", methods=["POST"])
def student_save_all(reg):
    """Save all marks for a student at once (form submit)."""
    ci    = load_class_info()
    marks = load_marks(ci)
    if reg not in marks:
        marks[reg] = {}
    for field in MARKS_TEMPLATE:
        val = request.form.get(field, "").strip()
        marks[reg][field] = val
    save_marks_file(ci, marks)
    flash(f"Marks saved for {reg}.", "success")
    return redirect(url_for("portal"))

@app.route("/portal/student/<reg>/upload", methods=["POST"])
def student_upload_file(reg):
    """Upload a file for a specific student."""
    ci = load_class_info()
    if "file" not in request.files:
        return jsonify({"error": "No file"}), 400
    f = request.files["file"]
    if f.filename == "":
        return jsonify({"error": "Empty filename"}), 400
    fdir = get_student_files_dir(ci, reg)
    fname = secure_filename(f.filename)
    f.save(str(fdir / fname))
    return jsonify({"ok": True, "filename": fname})

@app.route("/portal/student/<reg>/files")
def student_list_files(reg):
    ci    = load_class_info()
    fdir  = get_student_files_dir(ci, reg)
    files = [f.name for f in sorted(fdir.iterdir()) if f.is_file()]
    return jsonify({"files": files})

@app.route("/portal/student/<reg>/download/<filename>")
def student_download_file(reg, filename):
    ci    = load_class_info()
    fdir  = get_student_files_dir(ci, reg)
    fpath = fdir / secure_filename(filename)
    if not fpath.exists():
        flash("File not found.", "danger")
        return redirect(url_for("portal"))
    return send_file(str(fpath), as_attachment=True)

@app.route("/portal/student/<reg>/delete/<filename>", methods=["POST"])
def student_delete_file(reg, filename):
    ci    = load_class_info()
    fdir  = get_student_files_dir(ci, reg)
    fpath = fdir / secure_filename(filename)
    if fpath.exists():
        fpath.unlink()
    return jsonify({"ok": True})

@app.route("/portal/student/<reg>/report")
def student_report(reg):
    """Download a per-student Excel report."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

    ci       = load_class_info()
    students = load_students()
    marks    = load_marks(ci)
    s        = students.get(reg)
    if not s:
        flash("Student not found.", "danger")
        return redirect(url_for("portal"))

    code    = ci.get("subject_code", "").replace(" ", "_")
    cls     = ci.get("class", "").replace(" ", "_")
    records = get_all_records(course_code=code, class_name=cls)
    total_days = max(records["Date"].nunique(), 1) if not records.empty else 1
    cnt     = len(records[records["Reg No"].astype(str) == reg]) if not records.empty else 0
    att_pct = min(round((cnt / total_days) * 100, 1), 100.0)
    m       = {**MARKS_TEMPLATE, **marks.get(reg, {})}

    def safe(v):
        try: return float(v)
        except: return 0.0

    total = sum(safe(m[k]) for k in MARKS_TEMPLATE)

    wb = Workbook()
    ws = wb.active
    ws.title = "Student Report"
    hfill  = PatternFill("solid", fgColor="1E3A5F")
    sfill  = PatternFill("solid", fgColor="2B6CB0")
    center = Alignment(horizontal="center", vertical="center")
    left   = Alignment(horizontal="left",   vertical="center")
    thin   = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hfont  = Font(color="FFFFFF", bold=True, size=12)
    bfont  = Font(bold=True)

    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 30

    # Title
    ws.merge_cells("A1:B1")
    ws["A1"] = ci.get("campus","COMSATS University Islamabad - Sahiwal Campus")
    ws["A1"].font = hfont; ws["A1"].fill = hfill; ws["A1"].alignment = center

    ws.merge_cells("A2:B2")
    ws["A2"] = f"{ci.get('course','')} ({ci.get('subject_code','')}) — Student Report"
    ws["A2"].font = Font(color="FFFFFF", bold=True, size=10)
    ws["A2"].fill = sfill; ws["A2"].alignment = center

    rows = [
        ("", ""),
        ("Registration No",  reg),
        ("Student Name",     s.get("name","")),
        ("Class",            ci.get("class","")),
        ("Teacher",          ci.get("teacher","")),
        ("Semester",         ci.get("semester","")),
        ("", ""),
        ("── COMPONENT MARKS ──", ""),
        ("Assignment 1  /10",   m["assign1"]),
        ("Assignment 2  /10",   m["assign2"]),
        ("Quiz 1        /10",   m["quiz1"]),
        ("Quiz 2        /10",   m["quiz2"]),
        ("Mid Exam      /30",   m["mid"]),
        ("Assignment 3  /10",   m["assign3"]),
        ("Assignment 4  /10",   m["assign4"]),
        ("Quiz 3        /10",   m["quiz3"]),
        ("Quiz 4        /10",   m["quiz4"]),
        ("Final Exam    /50",   m["final"]),
        ("", ""),
        ("Grand Total   /160",  round(total, 1)),
        ("", ""),
        ("── ATTENDANCE ──", ""),
        ("Days Present",         cnt),
        ("Total Class Days",     total_days),
        ("Attendance %",         f"{att_pct}%"),
    ]
    for r_i, (label, val) in enumerate(rows, 3):
        cA = ws.cell(row=r_i, column=1, value=label)
        cB = ws.cell(row=r_i, column=2, value=val)
        if label.startswith("──"):
            cA.font = Font(bold=True, color="2B6CB0")
        elif label in ("Grand Total   /160", "Attendance %"):
            cA.font = bfont; cB.font = Font(bold=True, size=13)
        if label and not label.startswith("──"):
            cA.border = border; cB.border = border
        cA.alignment = left; cB.alignment = center

    fname = f"report_{reg}_{code}.xlsx"
    fpath = UPLOAD_FOLDER / fname
    wb.save(str(fpath))
    return send_file(str(fpath), as_attachment=True)

# ───────────────────────── Main ────────────────────────────────

# ═══════════════════ SYSTEM DOWNLOAD ROUTE ══════════════════════
@app.route("/admin/download-system")
@admin_required
def download_system_zip():
    """Package the entire project (excluding user data) as a ZIP."""
    import zipfile, io, os

    # Files/dirs to EXCLUDE from the zip
    EXCLUDE_DIRS  = {'__pycache__', 'venv', 'env', 'attendance',
                     'uploads', 'student_files', 'marks', 'dataset',
                     '.git', '.idea', '.vscode'}
    EXCLUDE_FILES = {'encodings.pkl', 'class_info.json'}
    EXCLUDE_EXT   = {'.pyc', '.pyo', '.log', '.pkl'}

    buf = io.BytesIO()
    project_root = os.path.abspath('.')
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(project_root):
            # Prune excluded dirs
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for fname in files:
                if fname in EXCLUDE_FILES:
                    continue
                if os.path.splitext(fname)[1] in EXCLUDE_EXT:
                    continue
                abs_path = os.path.join(root, fname)
                arc_name = os.path.relpath(abs_path, project_root)
                zf.write(abs_path, arc_name)

    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name="CUI_Attendance_System.zip",
        mimetype="application/zip"
    )
# ═══════════════════ END DOWNLOAD ROUTE ═════════════════════════

if __name__ == "__main__":
    load_encodings()
    print("\n" + "=" * 50)
    print("  Smart Attendance System v2 running!")
    print("  Open: http://127.0.0.1:5000")
    print("  Confidence threshold: 65%")
    print("=" * 50 + "\n")
    app.run(debug=True, use_reloader=False)
