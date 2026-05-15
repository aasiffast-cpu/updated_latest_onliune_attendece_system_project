# 🎓 Smart Attendance System
### AI-Powered Face Recognition | ML + Computer Vision Project

---

## 📌 Overview

A real-time automatic attendance system that uses **face recognition** to mark student attendance via webcam. No manual roll-call needed — just look at the camera!

**Tech Stack:** Python · OpenCV · face_recognition · Flask · Pandas · Chart.js

---

## ⚡ Quick Start

### Step 1 — Install Dependencies

> **Windows users:** `dlib` (required by face_recognition) needs CMake + Visual Studio Build Tools.
> Install from: https://cmake.org/download/ and https://visualstudio.microsoft.com/visual-cpp-build-tools/

```bash
pip install -r requirements.txt
```

### Step 2 — Add Student Photos

Create folders inside `dataset/` — one folder per student:

```
dataset/
├── AliKhan/
│   ├── photo1.jpg
│   ├── photo2.jpg
│   └── photo3.jpg
├── SaraAhmed/
│   ├── photo1.jpg
│   └── photo2.jpg
```

**Tips for best accuracy:**
- 5–10 photos per student
- Different angles (front, slight left/right)
- Good lighting, no blur
- Only ONE face per photo

### Step 3 — Generate Face Encodings

```bash
python encode.py
```

This creates `encodings.pkl` — run it again whenever you add new students.

### Step 4 — Run the App

```bash
python app.py
```

Open browser at: **http://127.0.0.1:5000**

---

## 📁 Project Structure

```
online_attendece_system/
├── dataset/              ← Student photo folders
├── attendance/           ← Auto-generated Excel files (date-wise)
├── static/
│   └── css/style.css     ← Dashboard styling
├── templates/
│   ├── index.html        ← Main dashboard
│   ├── live.html         ← Live camera detection page
│   └── attendance.html   ← Records viewer & filter
├── app.py                ← Flask app (main entry point)
├── encode.py             ← Face encoding generator
├── encodings.pkl         ← Generated after running encode.py
└── requirements.txt      ← Python dependencies
```

---

## 🌐 Web Dashboard Pages

| Page | URL | Description |
|------|-----|-------------|
| Dashboard | `/` | Stats, trend chart, student summary |
| Live Detection | `/live` | Real-time webcam face recognition |
| Records | `/attendance` | View, filter, search attendance |
| Download | `/download` | Download today's Excel file |
| Reload | POST `/reload_encodings` | Reload after adding new students |

---

## 🔧 Configuration (in app.py)

```python
CONFIDENCE_THRESHOLD = 0.55   # Lower = stricter matching
                               # 0.4 (strict) to 0.6 (lenient)
```

---

## 📊 Attendance Excel Format

Each file: `attendance/attendance_YYYY-MM-DD.xlsx`

| Name | Date | Time | Status |
|------|------|------|--------|
| Ali Khan | 2025-01-20 | 09:14:33 | Present |

---

## 🛠️ Troubleshooting

| Problem | Fix |
|---------|-----|
| `No module named face_recognition` | Install dlib first (see Step 1) |
| Camera not opening | Check if another app is using webcam |
| Face not recognized | Retake photos in better lighting |
| `encodings.pkl not found` | Run `python encode.py` first |
| Low FPS | Reduce camera resolution or use smaller frame |

---

## 🚀 Future Improvements

- [ ] SMS alerts for absent students
- [ ] Anti-spoofing (liveness detection)
- [ ] Mobile app (Flutter/React Native)
- [ ] Multi-camera support
- [ ] Cloud deployment (AWS/GCP)
- [ ] Email reports to teachers

---

## 📝 Requirements PDF

Open `requirements.pdf` for the full project specification document.

---

*Built with ❤️ | Smart Attendance System — AI/ML Final Project*