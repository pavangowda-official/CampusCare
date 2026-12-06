from typing import List, Optional

from database import dt_to_str, get_db, str_to_dt, utcnow


class Department:
    def __init__(
        self,
        id: Optional[int] = None,
        name: str = "",
        code: str = "",
        head_name: str = "",
        contact_email: str = "",
        sla_hours: int = 24,
        description: Optional[str] = None,
        created_at=None,
    ):
        self.id = id
        self.name = name
        self.code = code
        self.head_name = head_name
        self.contact_email = contact_email
        self.sla_hours = int(sla_hours)
        self.description = description
        self.created_at = str_to_dt(created_at) or utcnow()

    @classmethod
    def from_row(cls, row) -> Optional["Department"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            name=row["name"],
            code=row["code"],
            head_name=row["head_name"],
            contact_email=row["contact_email"],
            sla_hours=row["sla_hours"],
            description=row["description"],
            created_at=row["created_at"],
        )

    @classmethod
    def get_by_id(cls, dept_id: Optional[int]) -> Optional["Department"]:
        if not dept_id:
            return None
        row = get_db().execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()
        return cls.from_row(row)

    @classmethod
    def get_by_code_or_name(cls, code: str, name: str) -> Optional["Department"]:
        row = get_db().execute(
            "SELECT * FROM departments WHERE code = ? OR name = ?", (code, name)
        ).fetchone()
        return cls.from_row(row)

    @classmethod
    def all(cls) -> List["Department"]:
        rows = get_db().execute("SELECT * FROM departments ORDER BY name ASC").fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def count_all(cls) -> int:
        row = get_db().execute("SELECT COUNT(*) AS cnt FROM departments").fetchone()
        return row["cnt"] if row else 0

    def save(self) -> "Department":
        conn = get_db()
        if self.id is None:
            cur = conn.execute(
                """
                INSERT INTO departments (name, code, head_name, contact_email, sla_hours, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.name,
                    self.code,
                    self.head_name,
                    self.contact_email,
                    self.sla_hours,
                    self.description,
                    dt_to_str(self.created_at),
                ),
            )
            self.id = cur.lastrowid
        else:
            conn.execute(
                """
                UPDATE departments SET name = ?, code = ?, head_name = ?, contact_email = ?, sla_hours = ?, description = ?
                WHERE id = ?
                """,
                (self.name, self.code, self.head_name, self.contact_email, self.sla_hours, self.description, self.id),
            )
        conn.commit()
        return self
