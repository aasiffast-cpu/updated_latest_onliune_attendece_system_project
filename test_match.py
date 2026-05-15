import sys, shutil, pickle
import numpy as np
import face_recognition
import json
from pathlib import Path

ENCODINGS_FILE = "encodings.pkl"
STUDENTS_FILE  = "students.json"
DATASET_DIR    = Path("dataset")
THRESHOLD      = 0.35  # 65% confidence

def load_students():
    with open(STUDENTS_FILE) as f:
        return json.load(f)

def encode_all():
    print("\n[ENCODE] Generating face encodings...")
    enc_list, id_list = [], []
    for folder in sorted(DATASET_DIR.iterdir()):
        if not folder.is_dir():
            continue
        reg = folder.name
        images = (list(folder.glob("*.jpg")) + list(folder.glob("*.jpeg")) +
                  list(folder.glob("*.png")) + list(folder.glob("*.webp")))
        for img_path in images:
            try:
                img  = face_recognition.load_image_file(str(img_path))
                encs = face_recognition.face_encodings(img)
                if encs:
                    enc_list.append(encs[0])
                    id_list.append(reg)
                    print(f"  + {reg} -> {img_path.name}")
                else:
                    print(f"  ! No face in {img_path.name}")
            except Exception as e:
                print(f"  ! Error {img_path.name}: {e}")
    with open(ENCODINGS_FILE, "wb") as f:
        pickle.dump({"encodings": enc_list, "names": id_list}, f)
    print(f"[ENCODE] Done! {len(enc_list)} encoding(s) saved.\n")
    return enc_list, id_list

def match_photo(photo_path, enc_list, id_list):
    students = load_students()
    print(f"[MATCH] Testing photo: {photo_path}")
    img  = face_recognition.load_image_file(str(photo_path))
    locs = face_recognition.face_locations(img)
    print(f"[MATCH] Faces detected in photo: {len(locs)}")
    encs = face_recognition.face_encodings(img)
    if not encs:
        print("[MATCH] ERROR: No face detected!")
        return
    if not enc_list:
        print("[MATCH] No encodings in database — add photos first!")
        return
    dists    = face_recognition.face_distance(enc_list, encs[0])
    best_idx = int(np.argmin(dists))
    best_dist = float(dists[best_idx])
    confidence = round((1 - best_dist) * 100, 1)
    reg_no = id_list[best_idx]
    name   = students.get(reg_no, {}).get("name", "Unknown")
    print("\n" + "=" * 52)
    if best_dist < THRESHOLD:
        print("  RESULT  : MATCH FOUND!")
        print(f"  Reg No  : {reg_no}")
        print(f"  Name    : {name}")
        print(f"  Confidence : {confidence}%  (pass: >=65%)")
        print("  ACTION  : Attendance MARKED!")
    else:
        print("  RESULT  : NO MATCH")
        print(f"  Closest : {reg_no} ({name})")
        print(f"  Confidence : {confidence}%  (need >=65%)")
        print("  ACTION  : Attendance NOT marked")
    print("=" * 52 + "\n")

def main():
    if len(sys.argv) < 2:
        print("Usage: python test_match.py <photo_path> [reg_no]")
        sys.exit(1)
    photo_path = Path(sys.argv[1])
    if not photo_path.exists():
        print(f"[ERROR] File not found: {photo_path}")
        sys.exit(1)
    if len(sys.argv) >= 3:
        reg_no   = sys.argv[2]
        dest_dir = DATASET_DIR / reg_no
        dest_dir.mkdir(exist_ok=True)
        count = len(list(dest_dir.glob("*.jpg"))) + len(list(dest_dir.glob("*.jpeg")))
        dest  = dest_dir / f"photo_{count + 1}{photo_path.suffix}"
        shutil.copy(str(photo_path), str(dest))
        print(f"[STORE] Saved to: {dest}")
    enc_list, id_list = encode_all()
    match_photo(photo_path, enc_list, id_list)

if __name__ == "__main__":
    main()
