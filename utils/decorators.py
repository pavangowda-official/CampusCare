from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user


def role_required(*roles):
    """Ensure the authenticated user has one of the permitted roles."""
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("auth.login"))
            if current_user.role not in roles:
                abort(403)
            return f(*args, **kwargs)
        return wrapped
    return decorator


def dashboard_route_for_role(role: str) -> str:
    if role == "admin":
        return "admin.dashboard"
    if role == "faculty":
        return "complaints.faculty_dashboard"
    return "complaints.student_dashboard"
