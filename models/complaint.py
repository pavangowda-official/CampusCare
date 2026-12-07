from typing import List, Optional

from database import dt_to_str, get_db, str_to_dt, utcnow


class Complaint:
    def __init__(
        self,
        id: Optional[int] = None,
        ticket_code: str = "",
        user_id: int = 0,
        department_id: Optional[int] = None,
        assigned_faculty_id: Optional[int] = None,
        title: str = "",
        description: str = "",
        category: str = "",
        location: str = "",
        priority: str = "Medium",
        status: str = "Pending",
        image_filename: Optional[str] = None,
        resolution_remarks: Optional[str] = None,
        ai_suggested_category: Optional[str] = None,
        ai_suggested_priority: Optional[str] = None,
        duplicate_of_id: Optional[int] = None,
        feedback_rating: Optional[int] = None,
        feedback_comment: Optional[str] = None,
        feedback_at=None,
        reopen_count: int = 0,
        escalated_at=None,
        created_at=None,
        updated_at=None,
        resolved_at=None,
    ):
        self.id = id
        self.ticket_code = ticket_code
        self.user_id = user_id
        self.department_id = department_id
        self.assigned_faculty_id = assigned_faculty_id
        self.title = title
        self.description = description
        self.category = category
        self.location = location
        self.priority = priority
        self.status = status
        self.image_filename = image_filename
        self.resolution_remarks = resolution_remarks
        self.ai_suggested_category = ai_suggested_category
        self.ai_suggested_priority = ai_suggested_priority
        self.duplicate_of_id = duplicate_of_id
        self.feedback_rating = feedback_rating
        self.feedback_comment = feedback_comment
        self.feedback_at = str_to_dt(feedback_at)
        self.reopen_count = int(reopen_count or 0)
        self.escalated_at = str_to_dt(escalated_at)
        self.created_at = str_to_dt(created_at) or utcnow()
        self.updated_at = str_to_dt(updated_at) or utcnow()
        self.resolved_at = str_to_dt(resolved_at)

    @classmethod
    def from_row(cls, row) -> Optional["Complaint"]:
        if row is None:
            return None
        return cls(
            id=row["id"],
            ticket_code=row["ticket_code"],
            user_id=row["user_id"],
            department_id=row["department_id"],
            assigned_faculty_id=row["assigned_faculty_id"] if "assigned_faculty_id" in row.keys() else None,
            title=row["title"],
            description=row["description"],
            category=row["category"],
            location=row["location"],
            priority=row["priority"],
            status=row["status"],
            image_filename=row["image_filename"],
            resolution_remarks=row["resolution_remarks"],
            ai_suggested_category=row["ai_suggested_category"],
            ai_suggested_priority=row["ai_suggested_priority"],
            duplicate_of_id=row["duplicate_of_id"],
            feedback_rating=row["feedback_rating"] if "feedback_rating" in row.keys() else None,
            feedback_comment=row["feedback_comment"] if "feedback_comment" in row.keys() else None,
            feedback_at=row["feedback_at"] if "feedback_at" in row.keys() else None,
            reopen_count=row["reopen_count"] if "reopen_count" in row.keys() else 0,
            escalated_at=row["escalated_at"] if "escalated_at" in row.keys() else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            resolved_at=row["resolved_at"],
        )

    @property
    def reporter(self):
        from models.user import User
        return User.get_by_id(self.user_id)

    @property
    def department(self):
        from models.department import Department
        return Department.get_by_id(self.department_id)

    @property
    def assigned_faculty(self):
        if not self.assigned_faculty_id:
            return None
        from models.user import User
        return User.get_by_id(self.assigned_faculty_id)

    @property
    def duplicate_of(self):
        if not self.duplicate_of_id:
            return None
        return Complaint.get_by_id(self.duplicate_of_id)

    @property
    def history(self):
        from models.history import ComplaintStatusHistory
        return ComplaintStatusHistory.for_complaint(self.id)

    @property
    def resolution_hours(self):
        if not self.resolved_at or not self.created_at:
            return None
        delta = self.resolved_at - self.created_at
        return round(delta.total_seconds() / 3600.0, 1)

    @property
    def progress_step(self) -> int:
        return {
            "Pending": 1,
            "Acknowledged": 2,
            "Assigned": 2,
            "In Progress": 3,
            "Resolved": 4,
            "Rejected": 4,
        }.get(self.status, 1)

    @property
    def is_open(self) -> bool:
        return self.status in ("Pending", "Acknowledged", "Assigned", "In Progress")

    @property
    def sla_target_hours(self) -> int:
        dept = self.department
        return dept.sla_hours if dept else 24

    @property
    def elapsed_hours(self) -> float:
        end = self.resolved_at or utcnow()
        return round(max(0.0, (end - self.created_at).total_seconds() / 3600.0), 1)

    @property
    def is_overdue(self) -> bool:
        if not self.is_open:
            return False
        return self.elapsed_hours > self.sla_target_hours

    @property
    def is_pdf_attachment(self) -> bool:
        return bool(self.image_filename and self.image_filename.lower().endswith(".pdf"))

    @classmethod
    def get_by_id(cls, complaint_id: int) -> Optional["Complaint"]:
        row = get_db().execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        return cls.from_row(row)

    @classmethod
    def get_by_image_filename(cls, filename: str) -> Optional["Complaint"]:
        row = get_db().execute("SELECT * FROM complaints WHERE image_filename = ?", (filename,)).fetchone()
        return cls.from_row(row)

    @classmethod
    def all_ordered(cls, asc: bool = False) -> List["Complaint"]:
        order = "ASC" if asc else "DESC"
        rows = get_db().execute(f"SELECT * FROM complaints ORDER BY created_at {order}, id {order}").fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def for_user(
        cls,
        user_id: int,
        status: str = "",
        category: str = "",
        search_q: str = "",
        limit: Optional[int] = None,
        include_assigned: bool = True,
    ) -> List["Complaint"]:
        if include_assigned:
            sql = "SELECT * FROM complaints WHERE (user_id = ? OR assigned_faculty_id = ?)"
            params = [user_id, user_id]
        else:
            sql = "SELECT * FROM complaints WHERE user_id = ?"
            params = [user_id]
        if status:
            sql += " AND status = ?"
            params.append(status)
        if category:
            sql += " AND category = ?"
            params.append(category)
        if search_q:
            like = f"%{search_q}%"
            sql += " AND (ticket_code LIKE ? OR title LIKE ? OR location LIKE ? OR description LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY created_at DESC, id DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        rows = get_db().execute(sql, params).fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def for_department(cls, dept_id: int) -> List["Complaint"]:
        rows = get_db().execute(
            "SELECT * FROM complaints WHERE department_id = ? ORDER BY created_at DESC", (dept_id,)
        ).fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def filter_admin(
        cls,
        status: str = "",
        category: str = "",
        priority: str = "",
        department_id: str = "",
        search_q: str = "",
    ) -> List["Complaint"]:
        sql = """
            SELECT c.* FROM complaints c
            LEFT JOIN users u ON c.user_id = u.id
            WHERE 1=1
        """
        params = []
        if status:
            sql += " AND c.status = ?"
            params.append(status)
        if category:
            sql += " AND c.category = ?"
            params.append(category)
        if priority:
            sql += " AND c.priority = ?"
            params.append(priority)
        if department_id:
            if department_id == "unassigned":
                sql += " AND c.department_id IS NULL"
            elif department_id.isdigit():
                sql += " AND c.department_id = ?"
                params.append(int(department_id))
        if search_q:
            like = f"%{search_q}%"
            sql += " AND (c.ticket_code LIKE ? OR c.title LIKE ? OR c.location LIKE ? OR u.full_name LIKE ? OR u.email LIKE ?)"
            params.extend([like, like, like, like, like])
        sql += " ORDER BY c.created_at DESC, c.id DESC"
        rows = get_db().execute(sql, params).fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def priority_queue(cls, limit: int = 7) -> List["Complaint"]:
        rows = get_db().execute(
            """
            SELECT * FROM complaints
            WHERE status IN ('Pending', 'Acknowledged', 'Assigned', 'In Progress')
            ORDER BY
                CASE priority
                    WHEN 'Critical' THEN 1
                    WHEN 'High' THEN 2
                    WHEN 'Medium' THEN 3
                    ELSE 4
                END ASC,
                created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [cls.from_row(r) for r in rows]

    @classmethod
    def count_all(cls) -> int:
        row = get_db().execute("SELECT COUNT(*) AS cnt FROM complaints").fetchone()
        return row["cnt"] if row else 0

    @classmethod
    def count_resolved(cls) -> int:
        row = get_db().execute("SELECT COUNT(*) AS cnt FROM complaints WHERE status = 'Resolved'").fetchone()
        return row["cnt"] if row else 0

    def save(self) -> "Complaint":
        conn = get_db()
        if self.id is None:
            cur = conn.execute(
                """
                INSERT INTO complaints (
                    ticket_code, user_id, department_id, assigned_faculty_id, title, description, category,
                    location, priority, status, image_filename, resolution_remarks,
                    ai_suggested_category, ai_suggested_priority, duplicate_of_id,
                    feedback_rating, feedback_comment, feedback_at, reopen_count, escalated_at,
                    created_at, updated_at, resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.ticket_code,
                    self.user_id,
                    self.department_id,
                    self.assigned_faculty_id,
                    self.title,
                    self.description,
                    self.category,
                    self.location,
                    self.priority,
                    self.status,
                    self.image_filename,
                    self.resolution_remarks,
                    self.ai_suggested_category,
                    self.ai_suggested_priority,
                    self.duplicate_of_id,
                    self.feedback_rating,
                    self.feedback_comment,
                    dt_to_str(self.feedback_at),
                    self.reopen_count,
                    dt_to_str(self.escalated_at),
                    dt_to_str(self.created_at),
                    dt_to_str(self.updated_at),
                    dt_to_str(self.resolved_at),
                ),
            )
            self.id = cur.lastrowid
        else:
            conn.execute(
                """
                UPDATE complaints SET
                    department_id = ?, assigned_faculty_id = ?, title = ?, description = ?, category = ?,
                    location = ?, priority = ?, status = ?, image_filename = ?,
                    resolution_remarks = ?, ai_suggested_category = ?,
                    ai_suggested_priority = ?, duplicate_of_id = ?,
                    feedback_rating = ?, feedback_comment = ?, feedback_at = ?,
                    reopen_count = ?, escalated_at = ?,
                    created_at = ?, updated_at = ?, resolved_at = ?
                WHERE id = ?
                """,
                (
                    self.department_id,
                    self.assigned_faculty_id,
                    self.title,
                    self.description,
                    self.category,
                    self.location,
                    self.priority,
                    self.status,
                    self.image_filename,
                    self.resolution_remarks,
                    self.ai_suggested_category,
                    self.ai_suggested_priority,
                    self.duplicate_of_id,
                    self.feedback_rating,
                    self.feedback_comment,
                    dt_to_str(self.feedback_at),
                    self.reopen_count,
                    dt_to_str(self.escalated_at),
                    dt_to_str(self.created_at),
                    dt_to_str(self.updated_at),
                    dt_to_str(self.resolved_at),
                    self.id,
                ),
            )
        conn.commit()
        return self
