# CampusCare — Smart Campus Problem Detection & Resolution Platform

**Tagline:** *Report. Track. Resolve.*

CampusCare is a production-ready Flask + SQLite web platform enabling students and faculty to report campus issues with photo/PDF attachments, AI-assisted categorization, duplicate detection, and a conversational AI Help assistant—while empowering campus administrators with smart automation, SLA escalation, overdue tracking, Chart.js analytics, branded PDF/CSV reports, audit logs, and atomic SQLite backups.

---

## Demo Credentials

| Role | Email | Password |
| :--- | :--- | :--- |
| **Student** | `student@campuscare.edu` | `Student@123` |
| **Faculty** | `faculty@campuscare.edu` | `Faculty@123` |
| **Administrator** | `admin@campuscare.edu` | `Admin@123` |

*(One-click demo autofill buttons are also available directly on `/login`.)*

---

## Technology Stack

- **Backend:** Python, Flask 3.1, Flask-Login, Flask-WTF (CSRF), `itsdangerous`, native `sqlite3`
- **Frontend:** HTML5, CSS3 (Linear/Stripe-inspired Navy, Electric Blue, Violet & Cyan SaaS UI), Vanilla JavaScript, Jinja2
- **Analytics:** Chart.js 4 (Weekly & Monthly trends, Category breakdown, Top locations, Department SLA performance, Overdue stats, Date-range filtering)
- **Reports & Attachments:** Pure-Python branded PDF 1.4 generator (`utils/pdf_report.py`), CSV exporter, Pillow image & `%PDF-` attachment verification

---

## Core & Smart Features

- **Authentication & Recovery:** Student/Faculty self-registration, Admin portal login, PBKDF2-SHA256 password hashing, profile & password management, and token-based **Forgot / Reset Password** (`/forgot-password`, `/reset-password/<token>`).
- **Smart Complaint Lifecycle:** Statuses (`Pending`, `Acknowledged`, `Assigned`, `In Progress`, `Resolved`, `Rejected`), auto-generated `CMP-YYYY-XXXX` ticket IDs, 4-stage visual stepper, audit timeline, **Post-Resolution Star Rating & Feedback**, **Reopen Complaint** workflow, and duplicate detection.
- **Smart Automation (`/admin/automation`):** Category-to-department auto-routing, SLA overdue detection, automatic priority escalation, faculty SLA reminders, recurring category hotspot detection, delayed department alerts, and actionable recommendations.
- **Smart Notification System (`/notifications`):** Topbar notification bell with unread count, animated dropdown, Notification Center with filters, Mark Read / Mark All Read / Delete, student/faculty/admin event triggers, deduplication, human timestamps (`"2 minutes ago"`), and optional **Browser Push Notifications**.
- **AI Assistant (`AI Help` button):** Floating chat widget on student & faculty dashboards with persisted SQLite chat history, category/priority/solution recommendations, status lookups, and FAQs. Uses an external AI API only when `CAMPUSCARE_AI_API_KEY` is configured via environment variables, and falls back transparently to the clearly labelled **Rule-Based Assistant (Fallback)**.
- **Reports, Audit Logs & Backups (`/admin/reports`, `/admin/audit-logs`):** Branded Executive, Department-wise, and Monthly PDF & CSV reports, immutable administrative audit logs, rotating file logging (`instance/campuscare.log`), and 1-click atomic SQLite `.db` backups (`backups/`).

---

## Local Development Setup (Windows PowerShell)

1. **Activate the virtual environment:**
   ```powershell
   .\venv\Scripts\Activate.ps1
   ```
2. **Install dependencies (for a fresh setup):**
   ```powershell
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. **Environment variables (optional):**
   Copy `.env.example` to `.env` and set:
   - `CAMPUSCARE_SECRET_KEY`: Strong random secret key.
   - `CAMPUSCARE_AI_API_KEY` *(optional)*: External OpenAI-compatible API key. Leave blank to use the built-in Rule-Based Assistant fallback.
4. **Run the application:**
   ```powershell
   .\venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1 --port 5000
   ```
5. Open **http://127.0.0.1:5000** in your browser.

---

## Database Initialization & Backup

- `app.py` automatically runs `init_db()` (`CREATE TABLE IF NOT EXISTS` + safe `PRAGMA table_info` / `ALTER TABLE` column migrations) and seeds initial departments and demo accounts only when `users` is empty—preserving all existing records on restarts.
- Administrators can create and download atomic SQLite backups anytime from **Reports & PDF → Create & Download .db Backup** (`/admin/backup`), which saves a snapshot in `backups/`.

---

## Online Production Deployment Guide

1. **Configure Production Environment Variables:**
   ```bash
   export CAMPUSCARE_ENV=production
   export CAMPUSCARE_SECRET_KEY="generate-a-long-64-char-random-secret"
   export SESSION_COOKIE_SECURE=true
   # Optional external AI integration:
   export CAMPUSCARE_AI_API_KEY="your-secret-api-key"
   export CAMPUSCARE_AI_MODEL="gpt-4o-mini"
   ```
2. **Serve via WSGI Entrypoint (`wsgi.py`):**
   - **Linux (Render, Railway, Ubuntu VPS with Gunicorn):**
     ```bash
     pip install gunicorn
     gunicorn --workers 3 --bind 0.0.0.0:8000 wsgi:app
     ```
   - **Windows Server (Waitress):**
     ```powershell
     pip install waitress
     waitress-serve --host=0.0.0.0 --port=8000 wsgi:app
     ```
3. **Reverse Proxy & HTTPS:** Place Nginx or Cloudflare/Render TLS termination in front of port `8000` so `SESSION_COOKIE_SECURE=true` works over HTTPS, and mount persistent storage for `instance/`, `uploads/`, and `backups/`.
