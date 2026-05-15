"""
detect.py — Standalone Real-Time Face Detection
================================================
Run this WITHOUT Flask to test face recognition directly in a CV2 window.
Press 'q' to quit.

Usage:
    python detect.py
"""

import cv2
import pickle
import numpy as np
import face_recognition
import pandas as pd
from pathlib import Path
from datetime import datetime, date

ENCODINGS_FILE       = "encodings.pkl"
ATTENDANCE_DIR       = Path("attendance")
CONFIDENCE_THRESHOLD = 0.55   # adjust 0.4 (strict) → 0.6 (lenient)
ATTENDANCE_DIR.mkdir(exist_ok=True)

# ── Load encodings ──────────────────────────────────────────────
print("[INFO] Loading face encodings...")
if not Path(ENCODINGS_FILE).exists():
    print("[ERROR] encodings.pkl not found. Run: python encode.py")
    exit(1)

with open(ENCODINGS_FILE, "rb") as f:
    data = pickle.load(f)

known_encodings = data["encodings"]
known_names     = data["names"]
print(f"[INFO] {len(known_names)} encoding(s) loaded for: {sorted(set(known_names))}")

# ── Attendance helpers ──────────────────────────────────────────
session_marked: set = set()

def mark_attendance(name: str):
    if name in session_marked:
        return
    session_marked.add(name)
    filepath = ATTENDANCE_DIR / f"attendance_{date.today().strftime('%Y-%m-%d')}.xlsx"
    now  = datetime.now()
    row  = {"Name": name, "Date": now.strftime("%Y-%m-%d"),
            "Time": now.strftime("%H:%M:%S"), "Status": "Present"}
    if filepath.exists():
        df = pd.read_excel(filepath, engine="openpyxl")
        if name in df["Name"].values:
            return
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    else:
        df = pd.DataFrame([row])
    df.to_excel(filepath, index=False, engine="openpyxl")
    print(f"[ATTEND] ✓ Marked: {name} at {row['Time']}")

# ── Open webcam ─────────────────────────────────────────────────
cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("[ERROR] Cannot open webcam.")
    exit(1)

print("\n[LIVE] Detection started. Press 'q' to quit.\n")
frame_skip = 0

while True:
    ret, frame = cap.read()
    if not ret:
        break

    display    = frame.copy()
    frame_skip += 1

    if frame_skip % 2 == 0:
        small     = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
        rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        face_locs = face_recognition.face_locations(rgb_small, model="hog")
        face_encs = face_recognition.face_encodings(rgb_small, face_locs)

        for enc, loc in zip(face_encs, face_locs):
            distances = face_recognition.face_distance(known_encodings, enc)
            name  = "Unknown"
            color = (0, 0, 220)

            if len(distances) > 0:
                best = np.argmin(distances)
                if distances[best] < CONFIDENCE_THRESHOLD:
                    name  = known_names[best]
                    color = (0, 200, 80)
                    mark_attendance(name)

            top, right, bottom, left = [v * 4 for v in loc]
            cv2.rectangle(display, (left, top), (right, bottom), color, 2)
            cv2.rectangle(display, (left, bottom), (right, bottom + 30), color, cv2.FILLED)
            cv2.putText(display, name, (left + 6, bottom + 22),
                        cv2.FONT_HERSHEY_DUPLEX, 0.75, (255, 255, 255), 1)

    # HUD
    cv2.rectangle(display, (0, 0), (310, 32), (20, 20, 20), cv2.FILLED)
    cv2.putText(display,
                f"Marked: {len(session_marked)} | Registered: {len(set(known_names))} | Q=Quit",
                (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 220, 130), 1)

    cv2.imshow("Smart Attendance System — Press Q to quit", display)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
print(f"\n[DONE] Session ended. Marked: {sorted(session_marked)}")
