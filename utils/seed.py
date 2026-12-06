from datetime import datetime, timedelta, timezone

from models import Complaint, ComplaintStatusHistory, Department, Notification, User


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def seed_demo_data() -> None:
    """Populate initial departments, demo accounts, complaints, history, and notifications if DB is empty."""
    if User.count_all() > 0:
        return

    now = _now()

    # 1. Departments
    departments_data = [
        {
            "name": "Electrical & Power Systems",
            "code": "ELEC",
            "head_name": "Er. Rajesh Kulkarni",
            "contact_email": "electrical@campuscare.edu",
            "sla_hours": 12,
            "description": "Power distribution, lighting, HVAC electricals, UPS and backup generators.",
        },
        {
            "name": "Plumbing & Water Supply",
            "code": "WATR",
            "head_name": "Suresh Nair",
            "contact_email": "waterworks@campuscare.edu",
            "sla_hours": 16,
            "description": "RO drinking water stations, overhead tanks, pipelines and washroom plumbing.",
        },
        {
            "name": "Sanitation & Housekeeping",
            "code": "SANI",
            "head_name": "Meena Deshmukh",
            "contact_email": "sanitation@campuscare.edu",
            "sla_hours": 8,
            "description": "Campus cleanliness, waste management, washroom hygiene and pest control.",
        },
        {
            "name": "Civil & Infrastructure Maintenance",
            "code": "INFRA",
            "head_name": "Vikramaditya Rao",
            "contact_email": "infra@campuscare.edu",
            "sla_hours": 48,
            "description": "Structural repairs, classrooms, carpentry, furniture, roofs and walkways.",
        },
        {
            "name": "IT & Network Services",
            "code": "ITNS",
            "head_name": "Ananya Iyer",
            "contact_email": "ithelpdesk@campuscare.edu",
            "sla_hours": 6,
            "description": "Campus Wi-Fi, LAN ports, smart classrooms, projectors and lab systems.",
        },
        {
            "name": "Campus Safety & Security",
            "code": "SECU",
            "head_name": "Col. Harpreet Singh",
            "contact_email": "security@campuscare.edu",
            "sla_hours": 4,
            "description": "CCTV surveillance, perimeter lighting, access gates and fire safety.",
        },
    ]

    dept_map = {}
    for d in departments_data:
        dept = Department(**d).save()
        dept_map[d["code"]] = dept

    # 2. Demo Users
    admin = User(
        full_name="Dr. Arvind Mehta",
        email="admin@campuscare.edu",
        role="admin",
        department_or_course="Campus Operations Directorate",
        campus_id_number="ADM-001",
        phone="+91 98765 00001",
    )
    admin.set_password("Admin@123")

    student = User(
        full_name="Aarav Sharma",
        email="student@campuscare.edu",
        role="student",
        department_or_course="B.Tech Computer Science (Sem 6)",
        campus_id_number="CS2024042",
        phone="+91 98765 11042",
    )
    student.set_password("Student@123")

    faculty = User(
        full_name="Prof. Kavita Krishnan",
        email="faculty@campuscare.edu",
        role="faculty",
        department_or_course="Department of Electronics & Communication",
        campus_id_number="FAC-EC-108",
        phone="+91 98765 22108",
    )
    faculty.set_password("Faculty@123")

    student2 = User(
        full_name="Neha Verma",
        email="neha.verma@campuscare.edu",
        role="student",
        department_or_course="M.Sc Biotechnology",
        campus_id_number="BT2025019",
        phone="+91 98765 33019",
    )
    student2.set_password("Student@123")

    faculty2 = User(
        full_name="Dr. Rohan Joshi",
        email="rohan.joshi@campuscare.edu",
        role="faculty",
        department_or_course="Department of Mechanical Engineering",
        campus_id_number="FAC-ME-204",
        phone="+91 98765 44204",
    )
    faculty2.set_password("Faculty@123")

    for u in (admin, student, faculty, student2, faculty2):
        u.save()

    # 3. Sample Complaints across months and statuses
    samples = [
        {
            "ticket_code": "CMP-2026-0001",
            "reporter": student,
            "dept": dept_map["ITNS"],
            "title": "Frequent Wi-Fi disconnections on 3rd floor Library",
            "description": "Students preparing for semester exams are experiencing severe Wi-Fi drops every 10 minutes near the silent reading bays.",
            "category": "Internet/Wi-Fi",
            "location": "Central Library & Media Center",
            "priority": "High",
            "status": "Resolved",
            "days_ago": 115,
            "resolved_hours": 5.5,
            "remarks": "Replaced faulty Aruba access point AP-LIB-3B and balanced channel load.",
        },
        {
            "ticket_code": "CMP-2026-0002",
            "reporter": faculty,
            "dept": dept_map["ITNS"],
            "title": "HDMI projector signal flickering in Lecture Hall B-204",
            "description": "During morning lectures the ceiling-mounted projector loses HDMI signal intermittently and switches to standby.",
            "category": "Classroom",
            "location": "Engineering & CS Wing (Block B)",
            "priority": "High",
            "status": "Resolved",
            "days_ago": 92,
            "resolved_hours": 14.0,
            "remarks": "Replaced damaged 15m HDMI wall conduit cable and tested 4K output.",
        },
        {
            "ticket_code": "CMP-2026-0003",
            "reporter": student2,
            "dept": dept_map["WATR"],
            "title": "RO water cooler not dispensing cold water near Lab C-102",
            "description": "The drinking water dispenser on the ground floor of Block C has warm water only and low flow rate.",
            "category": "Water supply",
            "location": "Science & Research Laboratories (Block C)",
            "priority": "Medium",
            "status": "Resolved",
            "days_ago": 74,
            "resolved_hours": 18.2,
            "remarks": "Flushed sediment pre-filter and recharged compressor cooling unit.",
        },
        {
            "ticket_code": "CMP-2026-0004",
            "reporter": student,
            "dept": dept_map["ELEC"],
            "title": "Ceiling fan sparking and tripping MCB in Hostel Room N-312",
            "description": "When switched above speed 3, the ceiling fan emits a burning smell and trips the corridor breaker.",
            "category": "Electricity",
            "location": "Boys Hostel - North Campus",
            "priority": "Critical",
            "status": "Resolved",
            "days_ago": 55,
            "resolved_hours": 3.5,
            "remarks": "Emergency electrical team isolated circuit and installed a brand-new BLDC fan unit.",
        },
        {
            "ticket_code": "CMP-2026-0005",
            "reporter": faculty2,
            "dept": dept_map["INFRA"],
            "title": "Broken laboratory stools and unstable workbench in Metrology Lab",
            "description": "Four adjustable lab stools have broken hydraulic cylinders and one granite workbench leg needs leveling.",
            "category": "Furniture",
            "location": "Engineering & CS Wing (Block B)",
            "priority": "Medium",
            "status": "Resolved",
            "days_ago": 38,
            "resolved_hours": 36.0,
            "remarks": "Replaced 4 lab stools from central store and anchored workbench frame.",
        },
        {
            "ticket_code": "CMP-2026-0006",
            "reporter": student2,
            "dept": dept_map["SANI"],
            "title": "Washroom floor drainage clogged on 2nd floor Girls Hostel",
            "description": "Water is stagnating near the washbasin area causing slippery floor and foul odor since yesterday evening.",
            "category": "Sanitation",
            "location": "Girls Hostel - South Campus",
            "priority": "High",
            "status": "Resolved",
            "days_ago": 24,
            "resolved_hours": 7.0,
            "remarks": "Cleared drain trap blockage and sanitized the entire washroom block.",
        },
        {
            "ticket_code": "CMP-2026-0007",
            "reporter": student,
            "dept": dept_map["SECU"],
            "title": "Non-functional street lights along North Hostel walkway",
            "description": "Three LED pole lights between the Library exit and North Hostel gate have been dark for two nights.",
            "category": "Security",
            "location": "Campus Grounds & Parking",
            "priority": "High",
            "status": "In Progress",
            "days_ago": 5,
            "resolved_hours": None,
            "remarks": "Underground junction box inspected; replacement LED drivers scheduled for installation today.",
        },
        {
            "ticket_code": "CMP-2026-0008",
            "reporter": faculty,
            "dept": dept_map["ITNS"],
            "title": "Oscilloscope calibration & lab network drop in Embedded Systems Lab",
            "description": "Bench stations 5 through 10 in Embedded Lab C-301 are unable to reach the local license server.",
            "category": "Laboratory",
            "location": "Science & Research Laboratories (Block C)",
            "priority": "High",
            "status": "In Progress",
            "days_ago": 3,
            "resolved_hours": None,
            "remarks": "IT engineer traced issue to damaged rack patch switch; spare switch provisioning underway.",
        },
        {
            "ticket_code": "CMP-2026-0009",
            "reporter": student,
            "dept": dept_map["INFRA"],
            "title": "Leaking ceiling tile near Main Academic Block Seminar Hall",
            "description": "Rainwater seepage near the AC duct has stained two acoustic ceiling panels outside Seminar Hall A-101.",
            "category": "Infrastructure",
            "location": "Main Academic Block (Block A)",
            "priority": "Medium",
            "status": "Acknowledged",
            "days_ago": 2,
            "resolved_hours": None,
            "remarks": "Civil maintenance supervisor inspected terrace waterproofing and scheduled repair crew.",
        },
        {
            "ticket_code": "CMP-2026-0010",
            "reporter": faculty2,
            "dept": dept_map["ELEC"],
            "title": "Power socket cluster dead in Faculty Lounge A-210",
            "description": "All four wall sockets on the east wall of the faculty lounge have no power output.",
            "category": "Electricity",
            "location": "Main Academic Block (Block A)",
            "priority": "Medium",
            "status": "Acknowledged",
            "days_ago": 2,
            "resolved_hours": None,
            "remarks": "Assigned to Electrical & Power Systems team for circuit breaker inspection.",
        },
        {
            "ticket_code": "CMP-2026-0011",
            "reporter": student,
            "dept": None,
            "title": "Broken ergonomic chairs in Auditorium balcony row D",
            "description": "Two auditorium seats have detached armrests and loose floor bolts posing a tripping hazard.",
            "category": "Furniture",
            "location": "Student Activity & Auditorium Complex",
            "priority": "Medium",
            "status": "Pending",
            "days_ago": 1,
            "resolved_hours": None,
            "remarks": None,
        },
        {
            "ticket_code": "CMP-2026-0012",
            "reporter": student2,
            "dept": None,
            "title": "Cafeteria handwash tap leaking continuously",
            "description": "The leftmost sink tap at the main cafeteria entrance cannot be shut off completely, wasting water.",
            "category": "Water supply",
            "location": "Cafeteria & Dining Hall",
            "priority": "Low",
            "status": "Pending",
            "days_ago": 0,
            "resolved_hours": None,
            "remarks": None,
        },
        {
            "ticket_code": "CMP-2026-0013",
            "reporter": faculty,
            "dept": dept_map["INFRA"],
            "title": "Request to repaint personal faculty parking bay numbers",
            "description": "Requesting custom colored nameplate markings in Block A staff parking area.",
            "category": "Other",
            "location": "Administrative & Admissions Block",
            "priority": "Low",
            "status": "Rejected",
            "days_ago": 15,
            "resolved_hours": None,
            "remarks": "Standardized campus-wide parking bay numbering is scheduled in Q1 renovation; custom paint not permitted.",
        },
        {
            "ticket_code": "CMP-2026-0014",
            "reporter": student,
            "dept": dept_map["SANI"],
            "title": "Overflowing waste bins near Sports Complex pavilion",
            "description": "After evening inter-department matches, the recycling and dry waste bins near the basketball court need urgent clearance.",
            "category": "Sanitation",
            "location": "Sports Complex & Gymnasium",
            "priority": "High",
            "status": "Pending",
            "days_ago": 0,
            "resolved_hours": None,
            "remarks": None,
        },
    ]

    for item in samples:
        created_at = now - timedelta(days=item["days_ago"], hours=3)
        resolved_at = (
            created_at + timedelta(hours=item["resolved_hours"])
            if item["resolved_hours"] is not None
            else None
        )
        updated_at = resolved_at or (created_at + timedelta(hours=4) if item["status"] != "Pending" else created_at)

        c = Complaint(
            ticket_code=item["ticket_code"],
            user_id=item["reporter"].id,
            department_id=item["dept"].id if item["dept"] else None,
            title=item["title"],
            description=item["description"],
            category=item["category"],
            location=item["location"],
            priority=item["priority"],
            status=item["status"],
            resolution_remarks=item["remarks"],
            ai_suggested_category=item["category"],
            ai_suggested_priority=item["priority"],
            created_at=created_at,
            updated_at=updated_at,
            resolved_at=resolved_at,
        ).save()

        # Build realistic status history chain
        ComplaintStatusHistory(
            complaint_id=c.id,
            old_status=None,
            new_status="Pending",
            changed_by_id=item["reporter"].id,
            remarks="Complaint submitted via CampusCare portal.",
            created_at=created_at,
        ).save()

        if item["status"] in ("Acknowledged", "In Progress", "Resolved"):
            ack_time = created_at + timedelta(hours=1)
            ComplaintStatusHistory(
                complaint_id=c.id,
                old_status="Pending",
                new_status="Acknowledged",
                changed_by_id=admin.id,
                remarks=f"Acknowledged and routed to {item['dept'].name}." if item["dept"] else "Acknowledged by admin.",
                created_at=ack_time,
            ).save()
        if item["status"] in ("In Progress", "Resolved"):
            prog_time = created_at + timedelta(hours=2)
            ComplaintStatusHistory(
                complaint_id=c.id,
                old_status="Acknowledged",
                new_status="In Progress",
                changed_by_id=admin.id,
                remarks="Field technician dispatched to location.",
                created_at=prog_time,
            ).save()
        if item["status"] == "Resolved":
            ComplaintStatusHistory(
                complaint_id=c.id,
                old_status="In Progress",
                new_status="Resolved",
                changed_by_id=admin.id,
                remarks=item["remarks"] or "Issue resolved and verified.",
                created_at=resolved_at,
            ).save()
        if item["status"] == "Rejected":
            ComplaintStatusHistory(
                complaint_id=c.id,
                old_status="Pending",
                new_status="Rejected",
                changed_by_id=admin.id,
                remarks=item["remarks"],
                created_at=updated_at,
            ).save()
