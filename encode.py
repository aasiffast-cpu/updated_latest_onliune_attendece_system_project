"""
encode.py v2 — Face Encoding Generator (Reg No based)
=======================================================
Reads dataset/ folders where folder name = Registration Number (e.g. FA24-BSC-121)
Saves encodings.pkl with reg_no as identifier.

Usage:
    python encode.py
"""

import os, pickle, json
import face_recognition
from pathlib import Path

DATASET_DIR    = "dataset"
ENCODINGS_FILE = "encodings.pkl"
STUDENTS_FILE  = "students.json"


def load_students():
    if Path(STUDENTS_FILE).exists():
        with open(STUDENTS_FILE) as f:
            return json.load(f)
    return {}


def generate_encodings():
    print("=" * 58)
    print("  Smart Attendance System v2 — Face Encoding Generator")
    print("=" * 58)

    students    = load_students()
    dataset     = Path(DATASET_DIR)
    known_enc   = []
    known_ids   = []   # reg_no

    if not dataset.exists():
        print(f"[ERROR] '{DATASET_DIR}/' not found.")
        return

    folders = [f for f in dataset.iterdir() if f.is_dir()]
    if not folders:
        print("[ERROR] No student folders found in dataset/")
        print("  Expected: dataset/FA24-BSC-121/photo1.jpg ...")
        return

    print(f"\n[INFO] Found {len(folders)} student folder(s).\n")

    for folder in sorted(folders):
        reg_no = folder.name
        name   = students.get(reg_no, {}).get("name", "") or "Unknown"

        images = (list(folder.glob("*.jpg")) +
                  list(folder.glob("*.jpeg")) +
                  list(folder.glob("*.png")) +
                  list(folder.glob("*.webp")))

        if not images:
            print(f"  [SKIP] {reg_no} ({name}) — no images.")
            continue

        print(f"  Processing: {reg_no} | {name} ({len(images)} photo(s))")
        ok = 0

        for img_path in images:
            try:
                image = face_recognition.load_image_file(str(img_path))
                encs  = face_recognition.face_encodings(image)
                if not encs:
                    print(f"    [WARN] No face in {img_path.name}")
                    continue
                if len(encs) > 1:
                    print(f"    [WARN] Multiple faces in {img_path.name} — using first")
                known_enc.append(encs[0])
                known_ids.append(reg_no)
                ok += 1
            except Exception as e:
                print(f"    [ERROR] {img_path.name}: {e}")

        print(f"    -> Encoded {ok}/{len(images)}\n")

    if not known_enc:
        print("[ERROR] No valid encodings. Check dataset/ photos.")
        return

    with open(ENCODINGS_FILE, "wb") as f:
        pickle.dump({"encodings": known_enc, "names": known_ids}, f)

    print("=" * 58)
    print(f"[SUCCESS] Saved {len(known_enc)} encoding(s) to '{ENCODINGS_FILE}'")
    unique = sorted(set(known_ids))
    print(f"          Students: {unique}")
    print("=" * 58)


if __name__ == "__main__":
    generate_encodings()
