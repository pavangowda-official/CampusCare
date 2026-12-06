from typing import List, Optional

from database import dt_to_str, get_db, str_to_dt, utcnow


class ComplaintStatusHistory:
    def __init__(
        self,
        id: Optional[int] = None,
        complaint_id: int = 0,
        old_status: Optional[str] = None,
        new_status: str = "",
        changed_by_id: Optional[int] = None,
        remarks: Optional[str] = None,
        created_at=None,
    ):
        self.id = id
        self.complaint_id = complaint_id
        self.old_status = old_status
        self.new_status = new_status
        self.changed_by_id = changed_by_id
        self.remarks = remarks
        self.created_at = str_to_dt(created_at) or utcnow()

    @classmethod
    def from_row(cls, row) -> Optional["ComplaintStatusHistory"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            complaint_id=row["complaint_id"],
            old_status=row["old_status"],
            new_status=row["new_status"],
            changed_by_id=row["changed_by_id"],
            remarks=row["remarks"],
            created_at=row["created_at"],
        )

    @property
    def changed_by(self):
        if not self.changed_by_id:
            return None
        from models.user import User
        return User.get_by_id(self.changed_by_id)

    @classmethod
    def for_complaint(cls, complaint_id: int) -> List["ComplaintStatusHistory"]:
        rows = get_db().execute(
            "SELECT * FROM complaint_status_history WHERE complaint_id = ? ORDER BY created_at ASC, id ASC",
            (complaint_id,),
        ).fetchall()
        return [cls.from_row(r) for r in rows]

    def save(self) -> "ComplaintStatusHistory":
        conn = get_db()
        cur = conn.execute(
            """
            INSERT INTO complaint_status_history (complaint_id, old_status, new_status, changed_by_id, remarks, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                self.complaint_id,
                self.old_status,
                self.new_status,
                self.changed_by_id,
                self.remarks,
                dt_to_str(self.created_at),
            ),
        )
        self.id = cur.lastrowid
        conn.commit()
        return self
