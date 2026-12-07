import os

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required

from config import Config
from database import utcnow
from forms import ComplaintForm, FeedbackForm, ReopenComplaintForm
from models import Complaint, ComplaintStatusHistory, Department, Notification, User, record_audit
from utils.decorators import role_required
from utils.intelligence import (
    analyze_complaint_text,
    create_notification,
    find_potential_duplicates,
    generate_ticket_code,
    validate_and_save_image,
)

complaints_bp = Blueprint("complaints", __name__)


def _build_reporter_dashboard_data(user_id: int, role: str = "student"):
    all_user_complaints = Complaint.for_user(
        user_id,
        include_assigned=(role == "faculty"),
    )
    total = len(all_user_complaints)
    pending = sum(1 for c in all_user_complaints if c.status == "Pending")
    in_progress = sum(1 for c in all_user_complaints if c.status in ("Acknowledged", "Assigned", "In Progress"))
    resolved = sum(1 for c in all_user_complaints if c.status == "Resolved")
    rejected = sum(1 for c in all_user_complaints if c.status == "Rejected")

    recent_complaints = all_user_complaints[:6]
    recent_notifications = Notification.for_user(user_id, limit=5)
    return {
        "stats": {
            "total": total,
            "pending": pending,
            "in_progress": in_progress,
            "resolved": resolved,
            "rejected": rejected,
        },
        "recent_complaints": recent_complaints,
        "recent_notifications": recent_notifications,
    }


@complaints_bp.route("/student/dashboard")
@login_required
@role_required("student")
def student_dashboard():
    data = _build_reporter_dashboard_data(current_user.id, role="student")
    return render_template("student/dashboard.html", **data)


@complaints_bp.route("/faculty/dashboard")
@login_required
@role_required("faculty")
def faculty_dashboard():
    data = _build_reporter_dashboard_data(current_user.id, role="faculty")
    return render_template("faculty/dashboard.html", **data)


@complaints_bp.route("/complaints")
@login_required
@role_required("student", "faculty")
def list_complaints():
    status_filter = request.args.get("status", "").strip()
    category_filter = request.args.get("category", "").strip()
    search_q = request.args.get("q", "").strip()

    complaints = Complaint.for_user(
        current_user.id,
        status=status_filter,
        category=category_filter,
        search_q=search_q,
        include_assigned=(current_user.role == "faculty"),
    )
    return render_template(
        "complaints/list.html",
        complaints=complaints,
        status_filter=status_filter,
        category_filter=category_filter,
        search_q=search_q,
        statuses=Config.COMPLAINT_STATUSES,
        categories=Config.COMPLAINT_CATEGORIES,
    )


@complaints_bp.route("/complaints/new", methods=["GET", "POST"])
@login_required
@role_required("student", "faculty")
def new_complaint():
    form = ComplaintForm()
    preselect_loc = request.args.get("location", "").strip()
    preselect_cat = request.args.get("category", "").strip()
    preselect_prio = request.args.get("priority", "").strip()
    preselect_title = request.args.get("title", "").strip()
    if request.method == "GET":
        if preselect_loc in Config.CAMPUS_BUILDINGS:
            form.location.data = preselect_loc
        if preselect_cat in Config.COMPLAINT_CATEGORIES:
            form.category.data = preselect_cat
        if preselect_prio in Config.COMPLAINT_PRIORITIES:
            form.priority.data = preselect_prio
        if preselect_title:
            form.title.data = preselect_title[:160]
    if form.validate_on_submit():
        saved_filename, err = validate_and_save_image(form.image.data)
        if err:
            form.image.errors.append(err)
            return render_template("complaints/new.html", form=form), 400

        title = form.title.data.strip()
        description = form.description.data.strip()
        category = form.category.data
        location = form.location.data
        priority = form.priority.data

        analysis = analyze_complaint_text(title, description)
        duplicates = find_potential_duplicates(title, description, category=category, location=location, limit=1)
        duplicate_id = duplicates[0]["id"] if duplicates and duplicates[0]["similarity"] >= 65 else None

        # Smart automation: auto-assign department based on category rules
        dept_code = Config.CATEGORY_DEPARTMENT_RULES.get(category, "INFRA")
        auto_dept = Department.get_by_code_or_name(dept_code, "")
        initial_status = "Assigned" if auto_dept else "Pending"

        ticket_code = generate_ticket_code()
        complaint = Complaint(
            ticket_code=ticket_code,
            user_id=current_user.id,
            department_id=auto_dept.id if auto_dept else None,
            title=title,
            description=description,
            category=category,
            location=location,
            priority=priority,
            status=initial_status,
            image_filename=saved_filename,
            ai_suggested_category=analysis["suggested_category"],
            ai_suggested_priority=analysis["suggested_priority"],
            duplicate_of_id=duplicate_id,
        ).save()

        ComplaintStatusHistory(
            complaint_id=complaint.id,
            old_status=None,
            new_status="Pending",
            changed_by_id=current_user.id,
            remarks="Complaint submitted via CampusCare portal.",
        ).save()

        if auto_dept:
            ComplaintStatusHistory(
                complaint_id=complaint.id,
                old_status="Pending",
                new_status="Assigned",
                changed_by_id=None,
                remarks=f"Auto-routed to {auto_dept.name} ({auto_dept.code}) via smart category rule.",
            ).save()

        create_notification(
            user_id=current_user.id,
            complaint_id=complaint.id,
            title=f"Complaint Submitted ({ticket_code})",
            message=(
                f"Your complaint '{title}' has been submitted and auto-assigned to {auto_dept.name}."
                if auto_dept
                else f"Your complaint '{title}' has been submitted successfully and queued for review."
            ),
            notif_type="assigned" if auto_dept else "info",
            event_key=f"submitted_user_{complaint.id}",
        )

        # Notify all active administrators of the newly submitted complaint
        active_admins = [u for u in User.filter_users(role="admin") if u.is_active_account]
        for adm in active_admins:
            create_notification(
                user_id=adm.id,
                complaint_id=complaint.id,
                title=f"New Complaint ({ticket_code})",
                message=f"{current_user.full_name} ({current_user.role_label}) reported '{title}' · {priority} priority.",
                notif_type="warning" if priority in ("High", "Critical") else "info",
                event_key=f"submitted_admin_{complaint.id}_{adm.id}",
            )

        flash(f"Complaint {ticket_code} submitted successfully!", "success")
        return redirect(url_for("complaints.detail", complaint_id=complaint.id))

    return render_template("complaints/new.html", form=form)


@complaints_bp.route("/complaints/<int:complaint_id>")
@login_required
def detail(complaint_id: int):
    complaint = Complaint.get_by_id(complaint_id)
    if complaint is None:
        abort(404)
    # Enforce strict ownership unless admin or assigned faculty
    is_owner = complaint.user_id == current_user.id
    is_assigned_faculty = (
        current_user.role == "faculty" and complaint.assigned_faculty_id == current_user.id
    )
    if current_user.role != "admin" and not is_owner and not is_assigned_faculty:
        abort(403)

    if current_user.role == "admin":
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))

    feedback_form = FeedbackForm()
    reopen_form = ReopenComplaintForm()
    return render_template(
        "complaints/detail.html",
        complaint=complaint,
        feedback_form=feedback_form,
        reopen_form=reopen_form,
    )


@complaints_bp.route("/complaints/<int:complaint_id>/feedback", methods=["POST"])
@login_required
@role_required("student", "faculty")
def submit_feedback(complaint_id: int):
    complaint = Complaint.get_by_id(complaint_id)
    if complaint is None:
        abort(404)
    if complaint.user_id != current_user.id:
        abort(403)
    if complaint.status != "Resolved":
        flash("Feedback can only be submitted after a complaint is resolved.", "warning")
        return redirect(url_for("complaints.detail", complaint_id=complaint.id))

    form = FeedbackForm()
    if form.validate_on_submit():
        complaint.feedback_rating = form.rating.data
        complaint.feedback_comment = (form.comment.data or "").strip() or None
        complaint.feedback_at = utcnow()
        complaint.save()

        record_audit(
            current_user.id,
            "COMPLAINT_FEEDBACK_SUBMITTED",
            "complaint",
            complaint.id,
            f"{complaint.ticket_code} rated {complaint.feedback_rating}/5",
            request.remote_addr,
        )
        flash("Thank you! Your resolution feedback has been recorded.", "success")
    else:
        flash("Please choose a valid rating.", "danger")
    return redirect(url_for("complaints.detail", complaint_id=complaint.id))


@complaints_bp.route("/complaints/<int:complaint_id>/reopen", methods=["POST"])
@login_required
@role_required("student", "faculty")
def reopen_complaint(complaint_id: int):
    complaint = Complaint.get_by_id(complaint_id)
    if complaint is None:
        abort(404)
    if complaint.user_id != current_user.id:
        abort(403)
    if complaint.status not in ("Resolved", "Rejected"):
        flash("Only resolved or rejected complaints can be reopened.", "warning")
        return redirect(url_for("complaints.detail", complaint_id=complaint.id))

    form = ReopenComplaintForm()
    if form.validate_on_submit():
        reason = form.reason.data.strip()
        old_status = complaint.status
        now = utcnow()
        complaint.status = "Pending"
        complaint.resolved_at = None
        complaint.reopen_count += 1
        complaint.updated_at = now
        complaint.save()

        ComplaintStatusHistory(
            complaint_id=complaint.id,
            old_status=old_status,
            new_status="Pending",
            changed_by_id=current_user.id,
            remarks=f"Reopened by reporter: {reason}",
            created_at=now,
        ).save()

        # Notify admins and assigned faculty
        for adm in User.filter_users(role="admin"):
            if adm.is_active_account:
                create_notification(
                    user_id=adm.id,
                    complaint_id=complaint.id,
                    title=f"Complaint Reopened ({complaint.ticket_code})",
                    message=f"{current_user.full_name} reopened '{complaint.title}'. Reason: {reason}",
                    notif_type="warning",
                    event_key=f"reopen_admin_{complaint.id}_{complaint.reopen_count}_{adm.id}",
                )
        if complaint.assigned_faculty_id:
            create_notification(
                user_id=complaint.assigned_faculty_id,
                complaint_id=complaint.id,
                title=f"Assigned Complaint Reopened ({complaint.ticket_code})",
                message=f"'{complaint.title}' was reopened. Reason: {reason}",
                notif_type="warning",
                event_key=f"reopen_fac_{complaint.id}_{complaint.reopen_count}",
            )

        record_audit(
            current_user.id,
            "COMPLAINT_REOPENED",
            "complaint",
            complaint.id,
            f"Reopened {complaint.ticket_code}: {reason}",
            request.remote_addr,
        )
        flash(f"Complaint {complaint.ticket_code} has been reopened and escalated for review.", "info")
    else:
        flash("Please provide a valid reason (at least 8 characters) to reopen.", "danger")
    return redirect(url_for("complaints.detail", complaint_id=complaint.id))


@complaints_bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename: str):
    """Serve uploaded complaint photos strictly to the owner, assigned faculty, or an admin."""
    safe_name = os.path.basename(filename)
    if not filename or "/" in filename or "\\" in filename or safe_name != filename:
        abort(404)
    complaint = Complaint.get_by_image_filename(safe_name)
    if complaint is None:
        abort(404)
    is_owner = complaint.user_id == current_user.id
    is_assigned_faculty = (
        current_user.role == "faculty" and complaint.assigned_faculty_id == current_user.id
    )
    if current_user.role != "admin" and not is_owner and not is_assigned_faculty:
        abort(403)

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    full_path = os.path.join(upload_dir, safe_name)
    if not os.path.isfile(full_path):
        abort(404)
    resp = send_from_directory(upload_dir, safe_name)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@complaints_bp.route("/notifications")
@login_required
def notifications():
    filter_mode = request.args.get("filter", "").strip().lower()
    items = Notification.for_user(current_user.id, filter_mode=filter_mode)
    all_count = len(Notification.for_user(current_user.id))
    return render_template(
        "complaints/notifications.html",
        notifications=items,
        filter_mode=filter_mode,
        total_notif_count=all_count,
    )


@complaints_bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notif_id: int):
    notif = Notification.get_by_id(notif_id)
    if notif is None:
        abort(404)
    if notif.user_id != current_user.id:
        abort(403)
    notif.is_read = True
    notif.save()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
        return jsonify({"ok": True, "unread_count": Notification.unread_count_for_user(current_user.id)})
    if request.form.get("stay") == "1":
        return redirect(url_for("complaints.notifications", filter=request.args.get("filter", "")))
    if notif.complaint_id:
        if current_user.role == "admin":
            return redirect(url_for("admin.complaint_detail", complaint_id=notif.complaint_id))
        return redirect(url_for("complaints.detail", complaint_id=notif.complaint_id))
    return redirect(url_for("complaints.notifications"))


@complaints_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    Notification.mark_all_read(current_user.id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
        return jsonify({"ok": True, "unread_count": 0})
    flash("All notifications marked as read.", "info")
    return redirect(request.referrer or url_for("complaints.notifications"))


@complaints_bp.route("/notifications/<int:notif_id>/delete", methods=["POST"])
@login_required
def delete_notification(notif_id: int):
    notif = Notification.get_by_id(notif_id)
    if notif is None:
        abort(404)
    if notif.user_id != current_user.id:
        abort(403)
    Notification.delete_by_id(notif_id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
        return jsonify({"ok": True, "unread_count": Notification.unread_count_for_user(current_user.id)})
    flash("Notification deleted.", "info")
    return redirect(request.referrer or url_for("complaints.notifications"))


@complaints_bp.route("/api/notifications", methods=["GET"])
@login_required
def api_get_notifications():
    limit = request.args.get("limit", default=15, type=int)
    limit = max(1, min(limit, 50))
    items = Notification.for_user(current_user.id, limit=limit)
    return jsonify({
        "unread_count": Notification.unread_count_for_user(current_user.id),
        "notifications": [n.to_dict() for n in items],
    })


@complaints_bp.route("/api/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def api_mark_notification_read(notif_id: int):
    notif = Notification.get_by_id(notif_id)
    if notif is None:
        return jsonify({"error": "Notification not found"}), 404
    if notif.user_id != current_user.id:
        return jsonify({"error": "Forbidden"}), 403
    notif.is_read = True
    notif.save()
    return jsonify({"ok": True, "unread_count": Notification.unread_count_for_user(current_user.id)})


@complaints_bp.route("/api/notifications/read-all", methods=["POST"])
@login_required
def api_mark_all_notifications_read():
    Notification.mark_all_read(current_user.id)
    return jsonify({"ok": True, "unread_count": 0})


@complaints_bp.route("/api/notifications/<int:notif_id>/delete", methods=["POST", "DELETE"])
@login_required
def api_delete_notification(notif_id: int):
    notif = Notification.get_by_id(notif_id)
    if notif is None:
        return jsonify({"error": "Notification not found"}), 404
    if notif.user_id != current_user.id:
        return jsonify({"error": "Forbidden"}), 403
    Notification.delete_by_id(notif_id)
    return jsonify({"ok": True, "unread_count": Notification.unread_count_for_user(current_user.id)})


@complaints_bp.route("/api/analyze-complaint", methods=["POST"])
@login_required
def api_analyze_complaint():
    """Live AI-assisted category/priority suggestion and duplicate detection."""
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()
    description = (payload.get("description") or "").strip()
    category = (payload.get("category") or "").strip()
    location = (payload.get("location") or "").strip()

    analysis = analyze_complaint_text(title, description)
    scoped_uid = None if current_user.role == "admin" else current_user.id
    duplicates = find_potential_duplicates(
        title,
        description,
        category=category,
        location=location,
        user_id=scoped_uid,
    )
    return jsonify({"analysis": analysis, "duplicates": duplicates})
