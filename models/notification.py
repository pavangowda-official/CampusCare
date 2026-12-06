from datetime import datetime, timezone
from typing import List, Optional

from database import dt_to_str, get_db, str_to_dt, utcnow


def humanize_timeago(dt: Optional[datetime]) -> str:
    if not dt:
        return ""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    seconds = max(0, int((now - dt).total_seconds()))
    if seconds < 45:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return "1 minute ago" if minutes == 1 else f"{minutes} minutes ago"
    hours = seconds // 3600
    if hours < 24:
        return "1 hour ago" if hours == 1 else f"{hours} hours ago"
    days = seconds // 86400
    if days < 30:
        return "1 day ago" if days == 1 else f"{days} days ago"
    return dt.strftime("%b %d, %Y")


class Notification:
    def __init__(
        self,
        id: Optional[int] = None,
        user_id: int = 0,
        complaint_id: Optional[int] = None,
        title: str = "",
        message: str = "",
        notif_type: str = "info",
        is_read: bool = False,
        event_key: Optional[str] = None,
        created_at=None,
    ):
        self.id = id
        self.user_id = user_id
        self.complaint_id = complaint_id
        self.title = title
        self.message = message
        self.notif_type = notif_type
        self.is_read = bool(is_read)
        self.event_key = event_key
        self.created_at = str_to_dt(created_at) or utcnow()

    @classmethod
    def from_row(cls, row) -> Optional["Notification"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            complaint_id=row["complaint_id"],
            title=row["title"],
            message=row["message"],
            notif_type=row["notif_type"],
            is_read=bool(row["is_read"]),
            event_key=row["event_key"] if "event_key" in row.keys() else None,
            created_at=row["created_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "complaint_id": self.complaint_id,
            "title": self.title,
            "message": self.message,
            "notif_type": self.notif_type,
            "is_read": self.is_read,
            "timeago": humanize_timeago(self.created_at),
            "formatted_time": self.created_at.strftime("%b %d, %Y · %I:%M %p"),
        }

    @classmethod
    def get_by_id(cls, notif_id: int) -> Optional["Notification"]:
        row = get_db().execute("SELECT * FROM notifications WHERE id = ?", (notif_id,)).fetchone()
        return cls.from_row(row)

    @classmethod
    def exists_by_event_key(cls, user_id: int, event_key: str) -> bool:
        if not event_key:
            return False
        row = get_db().execute(
            "SELECT 1 FROM notifications WHERE user_id = ? AND event_key = ? LIMIT 1",
            (user_id, event_key),
        ).fetchone()
        return row is not None

    @classmethod
    def for_user(cls, user_id: int, filter_mode: str = "", limit: Optional[int] = None) -> List["Notification"]:
        sql = "SELECT * FROM notifications WHERE user_id = ?"
        params = [user_id]
        if filter_mode == "unread":
            sql += " AND is_read = 0"
        elif filter_mode in ("info", "success", "warning", "danger", "assigned"):
            sql += " AND notif_type = ?"
            params.append(filter_mode)
        sql += " ORDER BY created_at DESC, id DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        rows = get_db().execute(sql, params).fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def unread_count_for_user(cls, user_id: int) -> int:
        row = get_db().execute(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
            (user_id,),
        ).fetchone()
        return row["cnt"] if row else 0

    @classmethod
    def mark_all_read(cls, user_id: int) -> None:
        conn = get_db()
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0", (user_id,))
        conn.commit()

    @classmethod
    def delete_by_id(cls, notif_id: int) -> None:
        conn = get_db()
        conn.execute("DELETE FROM notifications WHERE id = ?", (notif_id,))
        conn.commit()

    def save(self) -> "Notification":
        conn = get_db()
        if self.id is None:
            cur = conn.execute(
                """
                INSERT INTO notifications (user_id, complaint_id, title, message, notif_type, is_read, event_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.user_id,
                    self.complaint_id,
                    self.title,
                    self.message,
                    self.notif_type,
                    1 if self.is_read else 0,
                    self.event_key,
                    dt_to_str(self.created_at),
                ),
            )
            self.id = cur.lastrowid
        else:
            conn.execute(
                "UPDATE notifications SET is_read = ? WHERE id = ?",
                (1 if self.is_read else 0, self.id),
            )
        conn.commit()
        return self
