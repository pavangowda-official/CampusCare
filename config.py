import os
from datetime import timedelta


def _load_dotenv(env_path: str) -> None:
    """Lightweight .env loader using Python stdlib only."""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
_load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.environ.get(
        "CAMPUSCARE_SECRET_KEY",
        "campuscare-dev-secret-change-in-production-9f8a7b6c5d4e",
    )
    DATA_DIR = os.environ.get("CAMPUSCARE_DATA_DIR", "").strip()
    INSTANCE_DIR = os.path.join(DATA_DIR, "instance") if DATA_DIR else os.path.join(BASE_DIR, "instance")
    DATABASE_PATH = os.environ.get(
        "CAMPUSCARE_DB_PATH",
        os.path.join(INSTANCE_DIR, "campuscare.db"),
    )

    # Security & AI integration (environment-driven; never exposed to client)
    AI_API_KEY = os.environ.get("CAMPUSCARE_AI_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    AI_API_BASE_URL = os.environ.get("CAMPUSCARE_AI_BASE_URL", "https://api.openai.com/v1")
    AI_MODEL = os.environ.get("CAMPUSCARE_AI_MODEL", "gpt-4o-mini")

    # Optional Google OAuth 2.0 credentials (never exposed to client)
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
    ALLOW_GOOGLE_DEMO_LOGIN = os.environ.get("ALLOW_GOOGLE_DEMO_LOGIN", "false").lower() == "true"
    # Server-side Admin invitation secret (empty = public admin registration disabled)
    ADMIN_INVITATION_CODE = os.environ.get("CAMPUSCARE_ADMIN_INVITE_CODE", "").strip()

    # Upload security settings (images + PDF attachments)
    UPLOAD_FOLDER = os.environ.get(
        "CAMPUSCARE_UPLOAD_DIR",
        os.path.join(DATA_DIR, "uploads") if DATA_DIR else os.path.join(BASE_DIR, "uploads"),
    )
    BACKUP_FOLDER = os.environ.get(
        "CAMPUSCARE_BACKUP_DIR",
        os.path.join(DATA_DIR, "backups") if DATA_DIR else os.path.join(BASE_DIR, "backups"),
    )
    LOG_FILE = os.path.join(INSTANCE_DIR, "campuscare.log")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max upload
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "pdf"}

    # Session & CSRF security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_DURATION = timedelta(days=7)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600
    TEMPLATES_AUTO_RELOAD = True

    # Domain constants
    COMPLAINT_CATEGORIES = [
        "Electricity",
        "Water supply",
        "Sanitation",
        "Infrastructure",
        "Classroom",
        "Laboratory",
        "Internet/Wi-Fi",
        "Furniture",
        "Security",
        "Other",
    ]
    COMPLAINT_PRIORITIES = ["Low", "Medium", "High", "Critical"]
    COMPLAINT_STATUSES = [
        "Pending",
        "Acknowledged",
        "Assigned",
        "In Progress",
        "Resolved",
        "Rejected",
    ]
    # Smart auto-routing rules: Complaint Category -> Department Code
    CATEGORY_DEPARTMENT_RULES = {
        "Electricity": "ELEC",
        "Water supply": "WATR",
        "Sanitation": "SANI",
        "Infrastructure": "INFRA",
        "Classroom": "INFRA",
        "Furniture": "INFRA",
        "Laboratory": "ITNS",
        "Internet/Wi-Fi": "ITNS",
        "Security": "SECU",
        "Other": "INFRA",
    }
    CAMPUS_BUILDINGS = [
        "Main Academic Block (Block A)",
        "Engineering & CS Wing (Block B)",
        "Science & Research Laboratories (Block C)",
        "Central Library & Media Center",
        "Student Activity & Auditorium Complex",
        "Boys Hostel - North Campus",
        "Girls Hostel - South Campus",
        "Cafeteria & Dining Hall",
        "Sports Complex & Gymnasium",
        "Administrative & Admissions Block",
        "Campus Grounds & Parking",
    ]


class ProductionConfig(Config):
    DEBUG = False
    TEMPLATES_AUTO_RELOAD = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
    PREFERRED_URL_SCHEME = "https"


class DevelopmentConfig(Config):
    DEBUG = True
