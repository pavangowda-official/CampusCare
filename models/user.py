from typing import List, Optional
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from database import dt_to_str, get_db, str_to_dt, utcnow


def mask_email(email: Optional[str]) -> str:
    """Mask an email address so personal local-part characters are not exposed."""
    raw = (email or "").strip()
    if "@" not in raw:
        return "—"
    local, domain = raw.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        masked_local = f"{local[0]}{'*' * min(4, len(local) - 2)}{local[-1]}"
    return f"{masked_local}@{domain}"


def mask_phone(phone: Optional[str]) -> str:
    """Mask a phone number leaving only the last 4 digits visible."""
    raw = (phone or "").strip()
    if not raw:
        return "—"
    digits = [ch for ch in raw if ch.isdigit()]
    if len(digits) <= 4:
        return "*" * max(4, len(digits))
    return f"{'*' * (len(digits) - 4)}{''.join(digits[-4:])}"


class User(UserMixin):
    def __init__(
        self,
        id: Optional[int] = None,
        full_name: str = "",
        email: str = "",
        password_hash: str = "",
        role: str = "student",
        department_or_course: str = "Computer Science",
        campus_id_number: Optional[str] = None,
        phone: Optional[str] = None,
        is_active_account: bool = True,
        auth_provider: str = "local",
        google_sub: Optional[str] = None,
        created_at=None,
        updated_at=None,
    ):
        self.id = id
        self.full_name = full_name
        self.email = email
        self.password_hash = password_hash
        self.role = role
        self.department_or_course = department_or_course
        self.campus_id_number = campus_id_number
        self.phone = phone
        self.is_active_account = bool(is_active_account)
        self.auth_provider = auth_provider or "local"
        self.google_sub = google_sub
        self.created_at = str_to_dt(created_at) or utcnow()
        self.updated_at = str_to_dt(updated_at) or utcnow()

    @classmethod
    def from_row(cls, row) -> Optional["User"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            full_name=row["full_name"],
            email=row["email"],
            password_hash=row["password_hash"],
            role=row["role"],
            department_or_course=row["department_or_course"],
            campus_id_number=row["campus_id_number"],
            phone=row["phone"],
            is_active_account=bool(row["is_active_account"]),
            auth_provider=row["auth_provider"] if "auth_provider" in row.keys() else "local",
            google_sub=row["google_sub"] if "google_sub" in row.keys() else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def is_active(self) -> bool:
        return self.is_active_account

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def initials(self) -> str:
        parts = [p[0].upper() for p in self.full_name.strip().split() if p]
        return "".join(parts[:2]) or "CC"

    @property
    def masked_email(self) -> str:
        return mask_email(self.email)

    @property
    def masked_phone(self) -> str:
        return mask_phone(self.phone)

    @property
    def role_label(self) -> str:
        return {
            "student": "Student",
            "faculty": "Faculty",
            "admin": "Administrator",
        }.get(self.role, self.role.title())

    @property
    def complaints_count(self) -> int:
        if self.id is None:
            return 0
        row = get_db().execute("SELECT COUNT(*) AS cnt FROM complaints WHERE user_id = ?", (self.id,)).fetchone()
        return row["cnt"] if row else 0

    @classmethod
    def get_by_id(cls, user_id: int) -> Optional["User"]:
        row = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return cls.from_row(row)

    @classmethod
    def get_by_email(cls, email: str) -> Optional["User"]:
        row = get_db().execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
        return cls.from_row(row)

    @classmethod
    def count_all(cls) -> int:
        row = get_db().execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        return row["cnt"] if row else 0

    @classmethod
    def filter_users(cls, role: str = "", search_q: str = "") -> List["User"]:
        sql = "SELECT * FROM users WHERE 1=1"
        params = []
        if role in ("student", "faculty", "admin"):
            sql += " AND role = ?"
            params.append(role)
        if search_q:
            like = f"%{search_q}%"
            sql += " AND (full_name LIKE ? OR email LIKE ? OR campus_id_number LIKE ? OR department_or_course LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY created_at DESC, id DESC"
        rows = get_db().execute(sql, params).fetchall()
        return [cls.from_row(r) for r in rows]

    def save(self) -> "User":
        conn = get_db()
        now = utcnow()
        self.updated_at = now
        if self.id is None:
            cur = conn.execute(
                """
                INSERT INTO users (
                    full_name, email, password_hash, role, department_or_course,
                    campus_id_number, phone, is_active_account, auth_provider, google_sub, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.full_name,
                    self.email.strip().lower(),
                    self.password_hash,
                    self.role,
                    self.department_or_course,
                    self.campus_id_number,
                    self.phone,
                    1 if self.is_active_account else 0,
                    self.auth_provider,
                    self.google_sub,
                    dt_to_str(self.created_at),
                    dt_to_str(self.updated_at),
                ),
            )
            self.id = cur.lastrowid
        else:
            conn.execute(
                """
                UPDATE users SET
                    full_name = ?, email = ?, password_hash = ?, role = ?,
                    department_or_course = ?, campus_id_number = ?, phone = ?,
                    is_active_account = ?, auth_provider = ?, google_sub = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    self.full_name,
                    self.email.strip().lower(),
                    self.password_hash,
                    self.role,
                    self.department_or_course,
                    self.campus_id_number,
                    self.phone,
                    1 if self.is_active_account else 0,
                    self.auth_provider,
                    self.google_sub,
                    dt_to_str(self.updated_at),
                    self.id,
                ),
            )
        conn.commit()
        return self
