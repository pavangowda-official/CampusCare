from collections import Counter, defaultdict
from datetime import timedelta
from typing import Dict, List, Optional

from database import utcnow
from models import Complaint, ComplaintStatusHistory, Department, User, record_audit
from utils.intelligence import create_notification

ESCALATION_NEXT = {
    "Low": "Medium",
    "Medium": "High",
    "High": "Critical",
}


def analyze_campus_automation() -> Dict[str, object]:
    """Inspect real SQLite records to detect overdue tickets, recurring categories, and department delays."""
    now = utcnow()
    thirty_days_ago = now - timedelta(days=30)
    all_complaints = Complaint.all_ordered(asc=False)
    departments = Department.all()

    overdue_complaints = [c for c in all_complaints if c.is_overdue]
    unassigned_open = [c for c in all_complaints if c.is_open and c.department_id is None]

    # Recurring categories in the last 30 days
    recent_30d = [c for c in all_complaints if c.created_at >= thirty_days_ago]
    cat_counter = Counter(c.category for c in recent_30d)
    cat_locations = defaultdict(Counter)
    for c in recent_30d:
        cat_locations[c.category][c.location] += 1

    recurring_categories = []
    for cat, cnt in cat_counter.most_common():
        if cnt >= 2:
            top_loc = cat_locations[cat].most_common(1)[0][0]
            recurring_categories.append({
                "category": cat,
                "count": cnt,
                "hotspot": top_loc,
            })

    # Departments with repeated delays
    delayed_departments = []
    for d in departments:
        d_items = Complaint.for_department(d.id)
        d_overdue = [c for c in d_items if c.is_overdue]
        d_resolved = [
            (c.resolved_at - c.created_at).total_seconds() / 3600.0
            for c in d_items
            if c.resolved_at and c.created_at and c.resolved_at >= c.created_at
        ]
        avg_h = round(sum(d_resolved) / len(d_resolved), 1) if d_resolved else 0.0
        if len(d_overdue) > 0 or (avg_h > d.sla_hours and len(d_resolved) > 0):
            delayed_departments.append({
                "department": d,
                "overdue_count": len(d_overdue),
                "avg_hours": avg_h,
                "sla_hours": d.sla_hours,
            })

    # Faculty workload & pending reminders
    faculty_reminders_due = [
        c for c in all_complaints if c.is_open and c.assigned_faculty_id and c.is_overdue
    ]

    # Actionable recommendations
    recommendations: List[Dict[str, str]] = []
    if overdue_complaints:
        recommendations.append({
            "severity": "danger",
            "title": f"{len(overdue_complaints)} Overdue Complaint(s) Exceeding SLA",
            "action": "Run Auto-Escalation to bump priority levels and alert responsible teams immediately.",
        })
    if faculty_reminders_due:
        recommendations.append({
            "severity": "warning",
            "title": f"{len(faculty_reminders_due)} Faculty-Assigned Ticket(s) Past SLA",
            "action": "Send automated reminder notifications to assigned faculty coordinators.",
        })
    for rc in recurring_categories[:2]:
        recommendations.append({
            "severity": "info",
            "title": f"Recurring Pattern: {rc['category']} ({rc['count']} reports / 30d)",
            "action": f"Schedule preventive inspection at {rc['hotspot']} to reduce repeat tickets.",
        })
    for dd in delayed_departments[:2]:
        recommendations.append({
            "severity": "warning",
            "title": f"Delay Alert: {dd['department'].name}",
            "action": f"{dd['overdue_count']} overdue ticket(s); avg {dd['avg_hours']}h vs {dd['sla_hours']}h SLA target.",
        })
    if not recommendations:
        recommendations.append({
            "severity": "success",
            "title": "All Campus SLAs Operating Smoothly",
            "action": "No overdue tickets or recurring spikes require manual intervention right now.",
        })

    return {
        "overdue_complaints": overdue_complaints,
        "unassigned_open": unassigned_open,
        "recurring_categories": recurring_categories,
        "delayed_departments": delayed_departments,
        "faculty_reminders_due": faculty_reminders_due,
        "recommendations": recommendations,
    }


def run_automation_cycle(actor_id: Optional[int] = None, ip_address: Optional[str] = None) -> Dict[str, int]:
    """
    Execute real automation actions:
    - Auto-assign unassigned open complaints via CATEGORY_DEPARTMENT_RULES
    - Escalate overdue unresolved complaints
    - Send reminders to assigned faculty & notify admins
    """
    from config import Config

    now = utcnow()
    all_complaints = Complaint.all_ordered(asc=False)
    auto_assigned = 0
    escalated = 0
    reminded_faculty = 0
    active_admins = [u for u in User.filter_users(role="admin") if u.is_active_account]

    for c in all_complaints:
        if not c.is_open:
            continue

        # 1. Auto-assign department if missing
        if c.department_id is None:
            dept_code = Config.CATEGORY_DEPARTMENT_RULES.get(c.category, "INFRA")
            dept = Department.get_by_code_or_name(dept_code, "")
            if dept:
                old_status = c.status
                c.department_id = dept.id
                if c.status == "Pending":
                    c.status = "Assigned"
                c.updated_at = now
                c.save()
                ComplaintStatusHistory(
                    complaint_id=c.id,
                    old_status=old_status,
                    new_status=c.status,
                    changed_by_id=actor_id,
                    remarks=f"Auto-assigned to {dept.name} by Smart Automation.",
                    created_at=now,
                ).save()
                create_notification(
                    user_id=c.user_id,
                    complaint_id=c.id,
                    title=f"{c.ticket_code} Auto-Assigned",
                    message=f"Your complaint '{c.title}' was routed to {dept.name}.",
                    notif_type="assigned",
                    event_key=f"auto_assign_{c.id}_{dept.id}",
                )
                auto_assigned += 1

        # 2. Escalate overdue complaints
        if c.is_overdue and c.escalated_at is None:
            old_prio = c.priority
            new_prio = ESCALATION_NEXT.get(old_prio, old_prio)
            c.priority = new_prio
            c.escalated_at = now
            c.updated_at = now
            c.save()

            note = (
                f"SLA overdue ({c.elapsed_hours}h > {c.sla_target_hours}h). "
                f"Auto-escalated priority from {old_prio} to {new_prio}."
            )
            ComplaintStatusHistory(
                complaint_id=c.id,
                old_status=c.status,
                new_status=c.status,
                changed_by_id=actor_id,
                remarks=note,
                created_at=now,
            ).save()

            for adm in active_admins:
                create_notification(
                    user_id=adm.id,
                    complaint_id=c.id,
                    title=f"SLA Escalation ({c.ticket_code})",
                    message=f"'{c.title}' exceeded {c.sla_target_hours}h SLA and escalated to {new_prio} priority.",
                    notif_type="danger",
                    event_key=f"escalate_admin_{c.id}_{adm.id}",
                )
            escalated += 1

        # 3. Send reminder to responsible faculty on overdue tickets
        if c.is_overdue and c.assigned_faculty_id:
            res = create_notification(
                user_id=c.assigned_faculty_id,
                complaint_id=c.id,
                title=f"SLA Reminder ({c.ticket_code})",
                message=f"Assigned complaint '{c.title}' has been open for {c.elapsed_hours}h (SLA: {c.sla_target_hours}h). Please review.",
                notif_type="warning",
                event_key=f"faculty_sla_reminder_{c.id}_{now.strftime('%Y%m%d')}",
            )
            if res is not None:
                reminded_faculty += 1

    record_audit(
        actor_id,
        "SMART_AUTOMATION_RUN",
        "system",
        None,
        f"Auto-assigned: {auto_assigned}, Escalated: {escalated}, Faculty reminders: {reminded_faculty}",
        ip_address,
    )
    return {
        "auto_assigned": auto_assigned,
        "escalated": escalated,
        "reminded_faculty": reminded_faculty,
    }
