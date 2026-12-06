from typing import List, Optional

from database import dt_to_str, get_db, str_to_dt, utcnow


class AuditLog:
    def __init__(
        self,
        id: Optional[int] = None,
        actor_id: Optional[int] = None,
        action: str = "",
        target_type: Optional[str] = None,
        target_id: Optional[int] = None,
        details: Optional[str] = None,
        ip_address: Optional[str] = None,
        created_at=None,
    ):
        self.id = id
        self.actor_id = actor_id
        self.action = action
        self.target_type = target_type
        self.target_id = target_id
        self.details = details
        self.ip_address = ip_address
        self.created_at = str_to_dt(created_at) or utcnow()

    @classmethod
    def from_row(cls, row) -> Optional["AuditLog"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            actor_id=row["actor_id"],
            action=row["action"],
            target_type=row["target_type"],
            target_id=row["target_id"],
            details=row["details"],
            ip_address=row["ip_address"],
            created_at=row["created_at"],
        )

    @property
    def actor(self):
        if not self.actor_id:
            return None
        from models.user import User
        return User.get_by_id(self.actor_id)

    @classmethod
    def recent(cls, limit: int = 80, action_filter: str = "") -> List["AuditLog"]:
        sql = "SELECT * FROM audit_logs WHERE 1=1"
        params = []
        if action_filter:
            sql += " AND action LIKE ?"
            params.append(f"%{action_filter}%")
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(int(limit))
        rows = get_db().execute(sql, params).fetchall()
        return [cls.from_row(r) for r in rows]

    def save(self) -> "AuditLog":
        conn = get_db()
        cur = conn.execute(
            """
            INSERT INTO audit_logs (actor_id, action, target_type, target_id, details, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                self.actor_id,
                self.action,
                self.target_type,
                self.target_id,
                self.details,
                self.ip_address,
                dt_to_str(self.created_at),
            ),
        )
        self.id = cur.lastrowid
        conn.commit()
        return self


def record_audit(
    actor_id: Optional[int],
    action: str,
    target_type: Optional[str] = None,
    target_id: Optional[int] = None,
    details: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    return AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=ip_address,
    ).save()
