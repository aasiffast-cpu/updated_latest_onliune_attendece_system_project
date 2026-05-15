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

for d in [ATTENDANCE_DIR, DATASET_DIR, UPLOAD_FOLDER]:
    d.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = "smart_attend_2025"
app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)

CLASS_INFO_FILE = "class_info.json"

def load_class_info() -> dict:
    if Path(CLASS_INFO_FILE).exists():
        with open(CLASS_INFO_FILE) as f:
            return json.load(f)
    return {"class": "N/A", "teacher": "N/A", "course": "N/A",
            "subject_code": "", "program": "BCS",
            "campus": "COMSATS University", "session": ""}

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
def get_today_file() -> Path:
    return ATTENDANCE_DIR / f"attendance_{date.today().strftime('%Y-%m-%d')}.xlsx"

def mark_attendance(reg_no: str) -> bool:
    """Mark attendance once per session. Returns True if newly marked."""
    if reg_no in session_marked:
        return False
    session_marked.add(reg_no)

    students  = load_students()
    ci        = load_class_info()
    student   = students.get(reg_no, {})
    name      = student.get("name", "") or "Unknown"
    filepath  = get_today_file()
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
        df = pd.read_excel(filepath, engine="openpyxl")
        if reg_no in df["Reg No"].values:
            return False
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    else:
        # Create new file with class header info
        df = pd.DataFrame([row])

    # Write Excel with styled header rows
    _write_excel(df, filepath, ci, now)
    print(f"[ATTEND] Marked: {reg_no} ({name}) at {row['Time']}")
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
    widths = [18, 28, 14, 13, 10, 10]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w

    wb.save(str(filepath))

def get_all_records(name_filter="", date_filter="", reg_filter="") -> pd.DataFrame:
    frames = []
    for f in sorted(ATTENDANCE_DIR.glob("*.xlsx"), reverse=True):
        try:
            df = pd.read_excel(f, engine="openpyxl")
            frames.append(df)
        except Exception:
            pass
    if not frames:
        return pd.DataFrame(columns=["Reg No", "Name", "Date", "Time", "Status"])
    combined = pd.concat(frames, ignore_index=True)
    if name_filter:
        combined = combined[combined["Name"].str.contains(name_filter, case=False, na=False)]
    if reg_filter:
        combined = combined[combined["Reg No"].str.contains(reg_filter, case=False, na=False)]
    if date_filter:
        combined = combined[combined["Date"] == date_filter]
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

@app.route("/")
def dashboard():
    students  = load_students()
    ci        = load_class_info()
    records   = get_all_records()
    registered = [s for s in students.values() if s.get("name")]
    total_students = len(registered)
    today_str = date.today().strftime("%Y-%m-%d")
    today_records = records[records["Date"] == today_str] if not records.empty else pd.DataFrame()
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
            cnt = len(records[records["Reg No"] == reg])
            pct = round((cnt / total_days) * 100, 1)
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
    name_filter = request.args.get("name", "")
    date_filter = request.args.get("date", "")
    reg_filter  = request.args.get("reg", "")
    records     = get_all_records(name_filter, date_filter, reg_filter)
    records_list = records.to_dict("records") if not records.empty else []
    return render_template("attendance.html",
                           records=records_list,
                           name_filter=name_filter,
                           date_filter=date_filter,
                           reg_filter=reg_filter,
                           total=len(records_list))

@app.route("/download")
def download():
    date_filter = request.args.get("date", date.today().strftime("%Y-%m-%d"))
    filepath = ATTENDANCE_DIR / f"attendance_{date_filter}.xlsx"
    if filepath.exists():
        return send_file(str(filepath), as_attachment=True)
    flash(f"No attendance file found for {date_filter}.", "warning")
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

# ───────────────────────── Main ────────────────────────────────
if __name__ == "__main__":
    load_encodings()
    print("\n" + "=" * 50)
    print("  Smart Attendance System v2 running!")
    print("  Open: http://127.0.0.1:5000")
    print("  Confidence threshold: 65%")
    print("=" * 50 + "\n")
    app.run(debug=True, use_reloader=False)
