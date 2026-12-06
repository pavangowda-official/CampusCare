from typing import List, Optional

from database import dt_to_str, get_db, str_to_dt, utcnow


class ChatMessage:
    def __init__(
        self,
        id: Optional[int] = None,
        user_id: int = 0,
        sender: str = "user",  # "user" or "assistant"
        message: str = "",
        mode: str = "fallback",  # "ai" or "fallback"
        suggested_category: Optional[str] = None,
        suggested_priority: Optional[str] = None,
        created_at=None,
    ):
        self.id = id
        self.user_id = user_id
        self.sender = sender
        self.message = message
        self.mode = mode
        self.suggested_category = suggested_category
        self.suggested_priority = suggested_priority
        self.created_at = str_to_dt(created_at) or utcnow()

    @classmethod
    def from_row(cls, row) -> Optional["ChatMessage"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            sender=row["sender"],
            message=row["message"],
            mode=row["mode"],
            suggested_category=row["suggested_category"],
            suggested_priority=row["suggested_priority"],
            created_at=row["created_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sender": self.sender,
            "message": self.message,
            "mode": self.mode,
            "suggested_category": self.suggested_category,
            "suggested_priority": self.suggested_priority,
            "timestamp": self.created_at.strftime("%I:%M %p"),
        }

    @classmethod
    def for_user(cls, user_id: int, limit: int = 40) -> List["ChatMessage"]:
        rows = get_db().execute(
            "SELECT * FROM chat_messages WHERE user_id = ? ORDER BY id ASC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def clear_for_user(cls, user_id: int) -> None:
        conn = get_db()
        conn.execute("DELETE FROM chat_messages WHERE user_id = ?", (user_id,))
        conn.commit()

    def save(self) -> "ChatMessage":
        conn = get_db()
        cur = conn.execute(
            """
            INSERT INTO chat_messages (user_id, sender, message, mode, suggested_category, suggested_priority, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                self.user_id,
                self.sender,
                self.message,
                self.mode,
                self.suggested_category,
                self.suggested_priority,
                dt_to_str(self.created_at),
            ),
        )
        self.id = cur.lastrowid
        conn.commit()
        return self
