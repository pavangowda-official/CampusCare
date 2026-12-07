import csv
import io
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required

from config import Config
from database import backup_database, get_db, utcnow
from forms import AdminComplaintUpdateForm, DepartmentForm
from models import AuditLog, Complaint, ComplaintStatusHistory, Department, User, record_audit
from utils.automation import analyze_campus_automation, run_automation_cycle
from utils.decorators import role_required
from utils.intelligence import create_notification, find_potential_duplicates
from utils.pdf_report import build_campuscare_pdf

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _compute_avg_resolution_hours(complaints_list) -> float:
    durations = [
        (c.resolved_at - c.created_at).total_seconds() / 3600.0
        for c in complaints_list
        if c.resolved_at and c.created_at and c.resolved_at >= c.created_at
    ]
    if not durations:
        return 0.0
    return round(sum(durations) / len(durations), 1)


@admin_bp.route("/dashboard")
@login_required
@role_required("admin")
def dashboard():
    all_complaints = Complaint.all_ordered(asc=False)
    total = len(all_complaints)
    pending = sum(1 for c in all_complaints if c.status == "Pending")
    in_progress = sum(1 for c in all_complaints if c.status in ("Acknowledged", "Assigned", "In Progress"))
    resolved = sum(1 for c in all_complaints if c.status == "Resolved")
    rejected = sum(1 for c in all_complaints if c.status == "Rejected")
    overdue = sum(1 for c in all_complaints if c.is_overdue)
    avg_resolution_hours = _compute_avg_resolution_hours(all_complaints)

    priority_queue = Complaint.priority_queue(limit=7)
    automation_insights = analyze_campus_automation()

    departments = Department.all()
    dept_workload = []
    for dept in departments:
        dept_items = Complaint.for_department(dept.id)
        active_cnt = sum(1 for c in dept_items if c.is_open)
        resolved_cnt = sum(1 for c in dept_items if c.status == "Resolved")
        total_cnt = len(dept_items)
        dept_workload.append(
            {
                "department": dept,
                "active": active_cnt,
                "resolved": resolved_cnt,
                "total": total_cnt,
            }
        )

    return render_template(
        "admin/dashboard.html",
        stats={
            "total": total,
            "pending": pending,
            "in_progress": in_progress,
            "resolved": resolved,
            "rejected": rejected,
            "overdue": overdue,
            "avg_resolution_hours": avg_resolution_hours,
            "resolution_rate": round((resolved / total) * 100, 1) if total else 0.0,
        },
        priority_queue=priority_queue,
        dept_workload=dept_workload,
        recommendations=automation_insights["recommendations"][:3],
    )


@admin_bp.route("/complaints")
@login_required
@role_required("admin")
def complaints():
    status_filter = request.args.get("status", "").strip()
    category_filter = request.args.get("category", "").strip()
    priority_filter = request.args.get("priority", "").strip()
    dept_filter = request.args.get("department_id", "").strip()
    overdue_filter = request.args.get("overdue", "").strip()
    search_q = request.args.get("q", "").strip()

    results = Complaint.filter_admin(
        status=status_filter,
        category=category_filter,
        priority=priority_filter,
        department_id=dept_filter,
        search_q=search_q,
    )
    if overdue_filter == "1":
        results = [c for c in results if c.is_overdue]
    departments = Department.all()

    return render_template(
        "admin/complaints.html",
        complaints=results,
        departments=departments,
        statuses=Config.COMPLAINT_STATUSES,
        categories=Config.COMPLAINT_CATEGORIES,
        priorities=Config.COMPLAINT_PRIORITIES,
        filters={
            "status": status_filter,
            "category": category_filter,
            "priority": priority_filter,
            "department_id": dept_filter,
            "overdue": overdue_filter,
            "q": search_q,
        },
    )


@admin_bp.route("/complaints/export")
@login_required
@role_required("admin")
def export_complaints_csv():
    status_filter = request.args.get("status", "").strip()
    category_filter = request.args.get("category", "").strip()
    rows = Complaint.filter_admin(status=status_filter, category=category_filter)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Ticket ID",
        "Title",
        "Category",
        "Priority",
        "Status",
        "Location",
        "Reporter Name",
        "Reporter Role",
        "Reporter Email",
        "Assigned Department",
        "Created At",
        "Updated At",
        "Resolved At",
        "Resolution Hours",
        "Resolution Remarks",
    ])
    for c in rows:
        writer.writerow([
            c.ticket_code,
            c.title,
            c.category,
            c.priority,
            c.status,
            c.location,
            c.reporter.full_name if c.reporter else "",
            c.reporter.role if c.reporter else "",
            c.reporter.masked_email if c.reporter else "",
            c.department.name if c.department else "Unassigned",
            c.created_at.strftime("%Y-%m-%d %H:%M"),
            c.updated_at.strftime("%Y-%m-%d %H:%M"),
            c.resolved_at.strftime("%Y-%m-%d %H:%M") if c.resolved_at else "",
            c.resolution_hours if c.resolution_hours is not None else "",
            c.resolution_remarks or "",
        ])

    csv_data = output.getvalue()
    output.close()
    filename = f"campuscare_complaints_{utcnow().strftime('%Y%m%d_%H%M')}.csv"
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@admin_bp.route("/complaints/<int:complaint_id>", methods=["GET", "POST"])
@login_required
@role_required("admin")
def complaint_detail(complaint_id: int):
    complaint = Complaint.get_by_id(complaint_id)
    if complaint is None:
        abort(404)

    departments = Department.all()
    faculty_members = [u for u in User.filter_users(role="faculty") if u.is_active_account]
    form = AdminComplaintUpdateForm()
    form.department_id.choices = [(0, "-- Unassigned --")] + [(d.id, f"{d.name} ({d.code})") for d in departments]
    form.assigned_faculty_id.choices = [(0, "-- No Faculty Assigned --")] + [
        (f.id, f"{f.full_name} ({f.department_or_course})") for f in faculty_members
    ]

    if request.method == "GET":
        form.status.data = complaint.status
        form.priority.data = complaint.priority
        form.department_id.data = complaint.department_id or 0
        form.assigned_faculty_id.data = complaint.assigned_faculty_id or 0
        form.resolution_remarks.data = complaint.resolution_remarks or ""

    if form.validate_on_submit():
        old_status = complaint.status
        old_dept_id = complaint.department_id
        old_faculty_id = complaint.assigned_faculty_id
        old_priority = complaint.priority
        old_remarks = (complaint.resolution_remarks or "").strip()

        new_status = form.status.data
        new_priority = form.priority.data
        new_dept_id = form.department_id.data if form.department_id.data and form.department_id.data > 0 else None
        new_faculty_id = (
            form.assigned_faculty_id.data
            if form.assigned_faculty_id.data and form.assigned_faculty_id.data > 0
            else None
        )
        new_remarks = (form.resolution_remarks.data or "").strip()

        now = utcnow()
        complaint.status = new_status
        complaint.priority = new_priority
        complaint.department_id = new_dept_id
        complaint.assigned_faculty_id = new_faculty_id
        complaint.resolution_remarks = new_remarks or None
        complaint.updated_at = now

        if new_status == "Resolved" and complaint.resolved_at is None:
            complaint.resolved_at = now
        elif new_status != "Resolved":
            complaint.resolved_at = None

        complaint.save()

        dept_obj = Department.get_by_id(new_dept_id) if new_dept_id else None
        faculty_obj = User.get_by_id(new_faculty_id) if new_faculty_id else None

        changes_summary = []
        if old_status != new_status:
            changes_summary.append(f"Status changed from {old_status} to {new_status}")
        if old_dept_id != new_dept_id:
            changes_summary.append(f"Assigned to {dept_obj.name if dept_obj else 'Unassigned'}")
        if old_faculty_id != new_faculty_id:
            changes_summary.append(
                f"Faculty assigned: {faculty_obj.full_name if faculty_obj else 'Unassigned'}"
            )
        if old_priority != new_priority:
            changes_summary.append(f"Priority updated to {new_priority}")
        if new_remarks and new_remarks != old_remarks:
            changes_summary.append(f"Remarks: {new_remarks}")

        history_note = "; ".join(changes_summary) if changes_summary else "Administrative review saved."
        ComplaintStatusHistory(
            complaint_id=complaint.id,
            old_status=old_status,
            new_status=new_status,
            changed_by_id=current_user.id,
            remarks=history_note,
            created_at=now,
        ).save()

        # Notify the reporter cleanly (avoiding duplicates via event_key)
        if changes_summary:
            notif_type = {
                "Acknowledged": "info",
                "In Progress": "info",
                "Resolved": "success",
                "Rejected": "danger",
            }.get(new_status, "warning")

            if new_status == "Resolved" and old_status != "Resolved":
                title = f"{complaint.ticket_code} Resolved"
                msg = f"Your complaint '{complaint.title}' has been resolved."
            elif new_status == "Rejected" and old_status != "Rejected":
                title = f"{complaint.ticket_code} Rejected"
                msg = f"Your complaint '{complaint.title}' was marked as Rejected."
            elif new_status == "Acknowledged" and old_status != "Acknowledged":
                title = f"{complaint.ticket_code} Acknowledged"
                msg = f"Your complaint '{complaint.title}' has been acknowledged by administration."
            elif old_status != new_status:
                title = f"{complaint.ticket_code} Status: {new_status}"
                msg = f"Your complaint '{complaint.title}' status changed from {old_status} to {new_status}."
            elif (old_dept_id != new_dept_id and dept_obj) or (old_faculty_id != new_faculty_id and faculty_obj):
                notif_type = "assigned"
                assignees = []
                if dept_obj:
                    assignees.append(dept_obj.name)
                if faculty_obj:
                    assignees.append(faculty_obj.full_name)
                title = f"{complaint.ticket_code} Assigned"
                msg = f"Your complaint '{complaint.title}' was assigned to {', '.join(assignees)}."
            else:
                title = f"Update on {complaint.ticket_code}"
                msg = f"Administration posted an update on '{complaint.title}'."

            if new_remarks:
                msg += f" Remark: {new_remarks}"

            create_notification(
                user_id=complaint.user_id,
                complaint_id=complaint.id,
                title=title,
                message=msg,
                notif_type=notif_type,
                event_key=f"reporter_{complaint.id}_{new_status}_{new_dept_id}_{new_faculty_id}_{hash(new_remarks)}",
            )

        # Notify newly assigned faculty member (if different from reporter & newly assigned)
        if new_faculty_id and new_faculty_id != old_faculty_id and new_faculty_id != complaint.user_id:
            create_notification(
                user_id=new_faculty_id,
                complaint_id=complaint.id,
                title=f"Complaint Assigned to You ({complaint.ticket_code})",
                message=f"You have been assigned '{complaint.title}' ({complaint.priority} priority) at {complaint.location}.",
                notif_type="assigned",
                event_key=f"faculty_assigned_{complaint.id}_{new_faculty_id}",
            )

        record_audit(
            current_user.id,
            "COMPLAINT_TRIAGED",
            "complaint",
            complaint.id,
            f"{complaint.ticket_code}: {history_note}",
            request.remote_addr,
        )

        flash(f"Complaint {complaint.ticket_code} updated successfully.", "success")
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))

    similar_complaints = find_potential_duplicates(
        complaint.title,
        complaint.description,
        category=complaint.category,
        location=complaint.location,
        exclude_id=complaint.id,
    )
    return render_template(
        "admin/complaint_detail.html",
        complaint=complaint,
        form=form,
        similar_complaints=similar_complaints,
    )


def _filter_by_date_range(complaints_list, start_date_str: str, end_date_str: str):
    start_dt = None
    end_dt = None
    if start_date_str:
        try:
            start_dt = datetime.strptime(start_date_str, "%Y-%m-%d")
        except ValueError:
            pass
    if end_date_str:
        try:
            end_dt = datetime.strptime(end_date_str, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        except ValueError:
            pass

    filtered = complaints_list
    if start_dt:
        filtered = [c for c in filtered if c.created_at >= start_dt]
    if end_dt:
        filtered = [c for c in filtered if c.created_at <= end_dt]
    return filtered


@admin_bp.route("/analytics")
@login_required
@role_required("admin")
def analytics():
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()
    all_complaints = _filter_by_date_range(Complaint.all_ordered(), start_date, end_date)

    total = len(all_complaints)
    resolved = sum(1 for c in all_complaints if c.status == "Resolved")
    overdue = sum(1 for c in all_complaints if c.is_overdue)
    avg_hours = _compute_avg_resolution_hours(all_complaints)
    critical_open = sum(
        1 for c in all_complaints
        if c.priority in ("Critical", "High") and c.is_open
    )
    return render_template(
        "admin/analytics.html",
        start_date=start_date,
        end_date=end_date,
        summary={
            "total": total,
            "resolved": resolved,
            "overdue": overdue,
            "resolution_rate": round((resolved / total) * 100, 1) if total else 0.0,
            "avg_hours": avg_hours,
            "critical_open": critical_open,
        },
    )


@admin_bp.route("/api/analytics-data")
@login_required
@role_required("admin")
def api_analytics_data():
    """Return real SQLite-backed analytics series for Chart.js with optional date-range filters."""
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()
    filtered = _filter_by_date_range(Complaint.all_ordered(asc=True), start_date, end_date)

    # 1. Complaints by category
    cat_counter = Counter(c.category for c in filtered)
    cat_items = cat_counter.most_common()
    category_labels = [k for k, _ in cat_items]
    category_counts = [v for _, v in cat_items]

    # 2. Status breakdown
    status_counter = Counter(c.status for c in filtered)
    status_labels = Config.COMPLAINT_STATUSES
    status_counts = [status_counter.get(s, 0) for s in status_labels]

    # 3. Monthly & Weekly trends (submitted vs resolved)
    monthly_submitted = defaultdict(int)
    monthly_resolved = defaultdict(int)
    weekly_submitted = defaultdict(int)
    weekly_resolved = defaultdict(int)

    for c in filtered:
        month_key = c.created_at.strftime("%Y-%m")
        iso_year, iso_week, _ = c.created_at.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"
        monthly_submitted[month_key] += 1
        weekly_submitted[week_key] += 1
        if c.status == "Resolved" and c.resolved_at:
            monthly_resolved[c.resolved_at.strftime("%Y-%m")] += 1
            ry, rw, _ = c.resolved_at.isocalendar()
            weekly_resolved[f"{ry}-W{rw:02d}"] += 1

    sorted_months = sorted(set(monthly_submitted.keys()) | set(monthly_resolved.keys()))
    month_labels = [datetime.strptime(m, "%Y-%m").strftime("%b %Y") for m in sorted_months]

    sorted_weeks = sorted(set(weekly_submitted.keys()) | set(weekly_resolved.keys()))[-10:]

    # 4. Most reported campus locations
    loc_counter = Counter(c.location for c in filtered)
    top_locs = loc_counter.most_common(7)
    location_labels = [k for k, _ in top_locs]
    location_counts = [v for _, v in top_locs]

    # 5. Department-wise statistics, overdue & resolution performance
    departments = Department.all()
    dept_labels = []
    dept_active = []
    dept_resolved = []
    dept_overdue = []
    dept_avg_hours = []
    dept_sla_hours = []

    for d in departments:
        d_complaints = [c for c in filtered if c.department_id == d.id]
        active_c = sum(1 for c in d_complaints if c.is_open)
        res_c = sum(1 for c in d_complaints if c.status == "Resolved")
        ov_c = sum(1 for c in d_complaints if c.is_overdue)
        avg_h = _compute_avg_resolution_hours(d_complaints)
        dept_labels.append(d.code)
        dept_active.append(active_c)
        dept_resolved.append(res_c)
        dept_overdue.append(ov_c)
        dept_avg_hours.append(avg_h)
        dept_sla_hours.append(d.sla_hours)

    total_overdue = sum(1 for c in filtered if c.is_overdue)
    total_on_track = sum(1 for c in filtered if c.is_open and not c.is_overdue)
    total_resolved = sum(1 for c in filtered if c.status == "Resolved")

    return jsonify({
        "by_category": {"labels": category_labels, "counts": category_counts},
        "by_status": {"labels": status_labels, "counts": status_counts},
        "by_location": {"labels": location_labels, "counts": location_counts},
        "monthly_trends": {
            "labels": month_labels,
            "submitted": [monthly_submitted[m] for m in sorted_months],
            "resolved": [monthly_resolved[m] for m in sorted_months],
        },
        "weekly_trends": {
            "labels": sorted_weeks,
            "submitted": [weekly_submitted[w] for w in sorted_weeks],
            "resolved": [weekly_resolved[w] for w in sorted_weeks],
        },
        "by_department": {
            "labels": dept_labels,
            "active": dept_active,
            "resolved": dept_resolved,
            "overdue": dept_overdue,
        },
        "resolution_performance": {
            "labels": dept_labels,
            "avg_hours": dept_avg_hours,
            "sla_hours": dept_sla_hours,
        },
        "overdue_stats": {
            "overdue": total_overdue,
            "on_track": total_on_track,
            "resolved": total_resolved,
        },
    })


@admin_bp.route("/departments", methods=["GET", "POST"])
@login_required
@role_required("admin")
def departments():
    form = DepartmentForm()
    if form.validate_on_submit():
        code = form.code.data.strip().upper()
        name = form.name.data.strip()
        if Department.get_by_code_or_name(code, name):
            flash("A department with that name or code already exists.", "danger")
        else:
            dept = Department(
                name=name,
                code=code,
                head_name=form.head_name.data.strip(),
                contact_email=form.contact_email.data.strip().lower(),
                sla_hours=form.sla_hours.data,
                description=(form.description.data or "").strip() or None,
            ).save()
            record_audit(
                current_user.id,
                "DEPARTMENT_CREATED",
                "department",
                dept.id,
                f"Created department {dept.name} ({dept.code})",
                request.remote_addr,
            )
            flash(f"Department '{dept.name}' created.", "success")
            return redirect(url_for("admin.departments"))

    dept_list = Department.all()
    dept_cards = []
    for d in dept_list:
        items = Complaint.for_department(d.id)
        active_cnt = sum(1 for c in items if c.status in ("Pending", "Acknowledged", "In Progress"))
        resolved_cnt = sum(1 for c in items if c.status == "Resolved")
        avg_h = _compute_avg_resolution_hours(items)
        dept_cards.append({
            "dept": d,
            "total": len(items),
            "active": active_cnt,
            "resolved": resolved_cnt,
            "avg_hours": avg_h,
        })

    return render_template("admin/departments.html", dept_cards=dept_cards, form=form)


@admin_bp.route("/users")
@login_required
@role_required("admin")
def users():
    role_filter = request.args.get("role", "").strip()
    search_q = request.args.get("q", "").strip()

    user_list = User.filter_users(role=role_filter, search_q=search_q)
    return render_template(
        "admin/users.html",
        users=user_list,
        role_filter=role_filter,
        search_q=search_q,
    )


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@login_required
@role_required("admin")
def toggle_user_status(user_id: int):
    target = User.get_by_id(user_id)
    if target is None:
        abort(404)
    if target.id == current_user.id:
        flash("You cannot deactivate your own administrator account.", "warning")
        return redirect(url_for("admin.users"))

    target.is_active_account = not target.is_active_account
    target.save()
    state = "activated" if target.is_active_account else "deactivated"
    record_audit(
        current_user.id,
        "USER_STATUS_CHANGED",
        "user",
        target.id,
        f"{target.masked_email} ({target.role}) {state}",
        request.remote_addr,
    )
    flash(f"Account for {target.full_name} has been {state}.", "info")
    return redirect(url_for("admin.users"))


@admin_bp.route("/automation", methods=["GET"])
@login_required
@role_required("admin")
def automation():
    insights = analyze_campus_automation()
    faculty_list = User.filter_users(role="faculty")
    faculty_stats = []
    all_complaints = Complaint.all_ordered()
    for fac in faculty_list:
        assigned = [c for c in all_complaints if c.assigned_faculty_id == fac.id]
        open_cnt = sum(1 for c in assigned if c.is_open)
        overdue_cnt = sum(1 for c in assigned if c.is_overdue)
        resolved_cnt = sum(1 for c in assigned if c.status == "Resolved")
        faculty_stats.append({
            "faculty": fac,
            "total": len(assigned),
            "open": open_cnt,
            "overdue": overdue_cnt,
            "resolved": resolved_cnt,
        })
    return render_template("admin/automation.html", insights=insights, faculty_stats=faculty_stats)


@admin_bp.route("/automation/run", methods=["POST"])
@login_required
@role_required("admin")
def run_automation():
    summary = run_automation_cycle(actor_id=current_user.id, ip_address=request.remote_addr)
    flash(
        f"Smart Automation complete: {summary['auto_assigned']} auto-assigned, "
        f"{summary['escalated']} escalated, {summary['reminded_faculty']} faculty reminder(s) sent.",
        "success",
    )
    return redirect(url_for("admin.automation"))


@admin_bp.route("/reports")
@login_required
@role_required("admin")
def reports():
    departments = Department.all()
    all_complaints = Complaint.all_ordered(asc=True)
    months = sorted({c.created_at.strftime("%Y-%m") for c in all_complaints}, reverse=True)

    dept_rows = []
    for d in departments:
        items = Complaint.for_department(d.id)
        open_c = sum(1 for c in items if c.is_open)
        res_c = sum(1 for c in items if c.status == "Resolved")
        ov_c = sum(1 for c in items if c.is_overdue)
        dept_rows.append({
            "department": d,
            "total": len(items),
            "open": open_c,
            "resolved": res_c,
            "overdue": ov_c,
            "avg_hours": _compute_avg_resolution_hours(items),
        })

    monthly_rows = []
    for m in months:
        m_items = [c for c in all_complaints if c.created_at.strftime("%Y-%m") == m]
        res_m = sum(1 for c in m_items if c.status == "Resolved")
        monthly_rows.append({
            "month_key": m,
            "month_label": datetime.strptime(m, "%Y-%m").strftime("%B %Y"),
            "total": len(m_items),
            "resolved": res_m,
            "open": sum(1 for c in m_items if c.is_open),
            "avg_hours": _compute_avg_resolution_hours(m_items),
        })

    return render_template(
        "admin/reports.html",
        departments=departments,
        months=months,
        dept_rows=dept_rows,
        monthly_rows=monthly_rows,
    )


@admin_bp.route("/reports/pdf")
@login_required
@role_required("admin")
def export_pdf_report():
    report_type = request.args.get("report_type", "overall").strip().lower()
    dept_id = request.args.get("department_id", type=int)
    month_key = request.args.get("month", "").strip()

    all_complaints = Complaint.all_ordered(asc=False)

    if report_type == "department":
        dept = Department.get_by_id(dept_id) if dept_id else None
        if dept:
            items = Complaint.for_department(dept.id)
            title = f"Department Performance Report - {dept.name} ({dept.code})"
            subtitle = f"Head: {dept.head_name} | SLA Target: {dept.sla_hours} hours"
        else:
            items = all_complaints
            title = "Department-Wise Performance Summary"
            subtitle = "Breakdown across all CampusCare operational departments"

        if not dept:
            depts = Department.all()
            rows = []
            for d in depts:
                di = Complaint.for_department(d.id)
                rows.append([
                    d.code,
                    d.name,
                    str(len(di)),
                    str(sum(1 for c in di if c.is_open)),
                    str(sum(1 for c in di if c.status == "Resolved")),
                    f"{_compute_avg_resolution_hours(di)}h / {d.sla_hours}h",
                ])
            pdf_bytes = build_campuscare_pdf(
                report_title=title,
                subtitle=subtitle,
                kpi_lines=[
                    f"Total Departments: {len(depts)}   |   Total Complaints: {len(all_complaints)}",
                    f"Overall Resolution Rate: {round((sum(1 for c in all_complaints if c.status == 'Resolved') / len(all_complaints)) * 100, 1) if all_complaints else 0}%",
                ],
                section_heading="Department SLA & Resolution Matrix",
                table_headers=["Code", "Department Name", "Total", "Open", "Resolved", "Avg / SLA"],
                table_rows=rows,
                col_widths=[55, 200, 48, 48, 60, 95],
            )
            fname = f"campuscare_department_report_{utcnow().strftime('%Y%m%d')}.pdf"
        else:
            rows = [
                [
                    c.ticket_code,
                    c.title,
                    c.priority,
                    c.status,
                    c.location,
                    c.created_at.strftime("%Y-%m-%d"),
                ]
                for c in items
            ]
            pdf_bytes = build_campuscare_pdf(
                report_title=title,
                subtitle=subtitle,
                kpi_lines=[
                    f"Total Tickets: {len(items)}   |   Resolved: {sum(1 for c in items if c.status == 'Resolved')}   |   Overdue: {sum(1 for c in items if c.is_overdue)}",
                    f"Average Resolution Time: {_compute_avg_resolution_hours(items)} hours",
                ],
                section_heading="Department Complaint Records",
                table_headers=["Ticket", "Issue Title", "Priority", "Status", "Building", "Date"],
                table_rows=rows,
                col_widths=[82, 168, 55, 68, 92, 58],
            )
            fname = f"campuscare_{dept.code.lower()}_report_{utcnow().strftime('%Y%m%d')}.pdf"

    elif report_type == "monthly":
        if month_key:
            items = [c for c in all_complaints if c.created_at.strftime("%Y-%m") == month_key]
            subtitle = f"Reporting Period: {month_key}"
        else:
            items = all_complaints
            subtitle = "All Recorded Months Summary"

        resolved_m = sum(1 for c in items if c.status == "Resolved")
        overdue_m = sum(1 for c in items if c.is_overdue)
        rows = [
            [
                c.ticket_code,
                c.category,
                c.priority,
                c.status,
                c.department.code if c.department else "UNAS",
                c.created_at.strftime("%Y-%m-%d"),
            ]
            for c in items
        ]
        pdf_bytes = build_campuscare_pdf(
            report_title="Monthly Performance & Resolution Report",
            subtitle=subtitle,
            kpi_lines=[
                f"Submitted: {len(items)}   |   Resolved: {resolved_m}   |   Overdue: {overdue_m}",
                f"Mean Resolution Time: {_compute_avg_resolution_hours(items)} hours",
            ],
            section_heading="Monthly Ticket Log",
            table_headers=["Ticket", "Category", "Priority", "Status", "Dept", "Created"],
            table_rows=rows,
            col_widths=[88, 105, 65, 82, 65, 75],
        )
        fname = f"campuscare_monthly_report_{month_key or 'all'}.pdf"

    else:
        resolved_all = sum(1 for c in all_complaints if c.status == "Resolved")
        overdue_all = sum(1 for c in all_complaints if c.is_overdue)
        rows = [
            [
                c.ticket_code,
                c.title,
                c.category,
                c.priority,
                c.status,
                c.created_at.strftime("%Y-%m-%d"),
            ]
            for c in all_complaints
        ]
        pdf_bytes = build_campuscare_pdf(
            report_title="Executive Campus Operations Report",
            subtitle="Complete SQLite Complaint Registry & Performance Summary",
            kpi_lines=[
                f"Total: {len(all_complaints)}   |   Resolved: {resolved_all}   |   Overdue: {overdue_all}",
                f"Avg Turnaround: {_compute_avg_resolution_hours(all_complaints)} hours   |   Resolution Rate: {round((resolved_all / len(all_complaints)) * 100, 1) if all_complaints else 0}%",
            ],
            section_heading="Campus Complaint Register",
            table_headers=["Ticket", "Title", "Category", "Priority", "Status", "Date"],
            table_rows=rows,
            col_widths=[82, 165, 82, 58, 72, 60],
        )
        fname = f"campuscare_executive_report_{utcnow().strftime('%Y%m%d')}.pdf"

    record_audit(
        current_user.id,
        "PDF_REPORT_EXPORTED",
        "report",
        None,
        f"Exported {report_type} PDF report ({fname})",
        request.remote_addr,
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@admin_bp.route("/audit-logs")
@login_required
@role_required("admin")
def audit_logs():
    action_filter = request.args.get("action", "").strip()
    logs = AuditLog.recent(limit=120, action_filter=action_filter)
    return render_template("admin/audit_logs.html", logs=logs, action_filter=action_filter)


@admin_bp.route("/backup", methods=["POST"])
@login_required
@role_required("admin")
def download_backup():
    if current_app.config["DATABASE_PATH"] == ":memory:":
        return jsonify({"error": "Backup unavailable for in-memory database."}), 400

    backup_dir = current_app.config["BACKUP_FOLDER"]
    os.makedirs(backup_dir, exist_ok=True)
    fname = f"campuscare_backup_{utcnow().strftime('%Y%m%d_%H%M%S')}.db"
    dest_path = os.path.join(backup_dir, fname)
    backup_database(dest_path)

    record_audit(
        current_user.id,
        "DATABASE_BACKUP_CREATED",
        "database",
        None,
        f"Created SQLite backup {fname}",
        request.remote_addr,
    )
    return send_file(dest_path, as_attachment=True, download_name=fname)
