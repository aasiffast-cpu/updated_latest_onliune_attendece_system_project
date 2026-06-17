# 🎓 Smart Attendance System — CUI Sahuwal Campus

> **AI-Powered Face Recognition Attendance & Student Portal**
> COMSATS University Islamabad — Sahiwal Campus

---

## 🚀 Features

| Module | Description |
|--------|-------------|
| 👁 **Live Face Detection** | Real-time attendance via webcam |
| 📸 **Photo Match** | Upload a photo to mark attendance |
| 🎓 **Student Portal** | Per-class marks management (4 Quizzes, 4 Assignments, Mid, Final) |
| 📊 **Charts & Graphs** | Per-student performance charts inside each student detail |
| 🔒 **Firewall / Security** | Rate limiting, bot blocking, path scan detection |
| 🛡 **Admin Dashboard** | Secure admin panel with attack notifications |
| 📥 **Excel Export** | Download attendance & marks as Excel files |

---

## ⚙️ Setup Instructions

### 1. Clone the Repository
```bash
git clone https://github.com/YOUR_USERNAME/online_attendece_system.git
cd online_attendece_system
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

> ⚠️ **Note:** `face-recognition` requires `dlib` which needs CMake.
> On Windows, install [CMake](https://cmake.org/download/) and [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) first.

### 3. Add Student Photos
Place student photos in:
```
dataset/
  FA24-BCS-121/
    photo1.jpg
  FA24-BCS-122/
    photo1.jpg
  ...
```

### 4. Run the Application
```bash
python app.py
```

Open: **http://127.0.0.1:5000**

---

## 🔐 Admin Access

| Field | Value |
|-------|-------|
| URL | http://127.0.0.1:5000/admin/login |
| Email | `asifhavelilakha@gmail.com` |
| Password | `asif1632` |

---

## 📁 Project Structure

```
online_attendece_system/
├── app.py                  # Main Flask application
├── requirements.txt        # Python dependencies
├── courses_db.json         # Available courses
├── students.json           # Student registry
├── templates/              # HTML templates
│   ├── index.html          # Dashboard
│   ├── live.html           # Live detection
│   ├── portal.html         # Student portal
│   ├── admin.html          # Admin dashboard
│   ├── admin_login.html    # Admin login
│   ├── security.html       # Security dashboard
│   └── firewall.html       # Firewall block page
├── static/
│   └── css/style.css       # Main stylesheet
├── dataset/                # Student photos (not committed)
├── attendance/             # Attendance Excel files (not committed)
├── marks/                  # Marks JSON files (not committed)
└── student_files/          # Uploaded student documents (not committed)
```

---

## 🛡 Security Features

- **Rate Limiting** — 120 req/min per IP
- **Bot Detection** — Blocks sqlmap, nikto, nmap, Hydra, BurpSuite, etc.
- **Path Scan Detection** — Blocks access to `/wp-admin`, `/.env`, `/etc/passwd`, etc.
- **IP Auto-Blocking** — Attackers are automatically blocked
- **Security Headers** — X-Frame-Options, CSP, X-XSS-Protection, etc.
- **PECA 2016 Firewall Page** — Legal warning shown to attackers

---

## 📊 Marks Structure (per student, per class)

| Component | Max Marks | Count |
|-----------|-----------|-------|
| Assignments (A1, A2) | 10 each | Before Mid |
| Quizzes (Q1, Q2) | 10 each | Before Mid |
| **Mid Exam** | **30** | Once |
| Assignments (A3, A4) | 10 each | After Mid |
| Quizzes (Q3, Q4) | 10 each | After Mid |
| **Final Exam** | **50** | Once |
| **Total** | **160** | — |

---

## 👨‍💻 Developer

**Muhammad Asif** — CUI Sahuwal Campus  
📧 asifhavelilakha@gmail.com

---

*Built with ❤️ using Flask, OpenCV, face_recognition, Chart.js*