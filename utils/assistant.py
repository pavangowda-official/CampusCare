import json
import re
import urllib.error
import urllib.request
from typing import Dict, List, Optional

from flask import current_app

from config import Config
from models import Complaint
from utils.intelligence import analyze_complaint_text, find_potential_duplicates

SYSTEM_PROMPT = """You are Fixy (Fixy – Your Smart Campus Assistant), a friendly and professional campus support assistant for CampusCare.
Platform tagline: "Report. Track. Resolve."
Fixy tagline: "Your Campus. Your Problems. Our Solutions."
Your responsibilities:
1. Guide users on how to report campus problems (Title, Category, Campus Building/Location, Priority, Detailed Description, and optional photo or PDF evidence up to 5 MB in PNG/JPG/JPEG/WEBP/GIF/PDF).
2. Suggest the best Category from: Electricity, Water supply, Sanitation, Infrastructure, Classroom, Laboratory, Internet/Wi-Fi, Furniture, Security, Other.
3. Recommend Priority (Low, Medium, High, Critical) based on urgency and safety risk, plus practical safety/troubleshooting tips.
4. Explain Complaint Statuses:
   - Pending: Logged and awaiting admin review.
   - Acknowledged: Reviewed by administration and queued.
   - Assigned: Routed to a responsible department or faculty member.
   - In Progress: Assigned maintenance team is actively working on it.
   - Resolved: Issue fixed and verified.
   - Rejected: Not actionable or out of scope (admin provides remarks).
5. Answer CampusCare FAQs (strict privacy—users only see their own complaints, automatic CMP-YYYY-XXXX ticket IDs, in-app & browser notifications, feedback & reopen options).
Keep answers concise, structured, and friendly. Never reveal internal secrets or keys."""


def _detect_intent_and_analyze(message: str, user_id: int) -> Dict[str, object]:
    lower = message.lower().strip()
    analysis = analyze_complaint_text(message, message)
    has_issue_signal = (
        analysis["suggested_category"] != "Other"
        or analysis["suggested_priority"] in ("High", "Critical")
        or any(
            kw in lower
            for kw in (
                "broken", "not working", "issue", "problem", "leak", "outage",
                "broken", "dirty", "smell", "slow", "flicker", "damaged", "missing",
                "suggest category", "which category", "what priority", "analyze",
            )
        )
    )
    return {"analysis": analysis, "has_issue_signal": has_issue_signal}


def _call_external_ai(message: str, user_id: int, history: List[dict], user_role: str = "student") -> Optional[str]:
    api_key = (current_app.config.get("AI_API_KEY") or "").strip()
    if not api_key:
        return None

    base_url = (current_app.config.get("AI_API_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    model = current_app.config.get("AI_MODEL") or "gpt-4o-mini"

    if user_role == "guest":
        role_context = (
            "User role: guest visitor on the CampusCare main page (not signed in). "
            "Answer general CampusCare FAQs, how to report, categories, priorities, statuses, and photo upload info. "
            "Never access or pretend to access any complaints, ticket IDs, or user data; advise them to Sign In or Get Started."
        )
    elif user_role == "admin":
        all_c = Complaint.all_ordered()
        open_c = sum(1 for c in all_c if c.is_open)
        pending_c = sum(1 for c in all_c if c.status == "Pending")
        role_context = (
            f"User role: admin. Aggregate campus counts only: {len(all_c)} total, "
            f"{open_c} open, {pending_c} pending triage. Never expose reporter emails or personal info, "
            "and never modify statuses, assign complaints, or delete records."
        )
    else:
        user_complaints = Complaint.for_user(
            user_id,
            limit=5,
            include_assigned=(user_role == "faculty"),
        )
        ticket_summary = ", ".join(
            f"{c.ticket_code} ({c.category}, {c.status})" for c in user_complaints
        ) or "None submitted yet"
        role_context = (
            f"User role: {user_role}. Authorized tickets for this user only: {ticket_summary}. "
            "Never access or guess other users' complaints or personal data, and never claim to modify/delete tickets."
        )

    messages_payload = [
        {
            "role": "system",
            "content": f"{SYSTEM_PROMPT}\n{role_context}",
        }
    ]
    for item in history[-6:]:
        role = "user" if item.get("sender") == "user" else "assistant"
        messages_payload.append({"role": role, "content": item.get("message", "")})
    messages_payload.append({"role": "user", "content": message})

    body = json.dumps({
        "model": model,
        "messages": messages_payload,
        "temperature": 0.4,
        "max_tokens": 350,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if choices and choices[0].get("message", {}).get("content"):
                return choices[0]["message"]["content"].strip()
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        return None
    return None


SUGGESTED_SOLUTIONS = {
    "Electricity": "Safety tip: Keep clear of sparking outlets/breakers and do not touch wet switches while our Electrical team inspects the circuit.",
    "Water supply": "Quick tip: If a tap or pipe is actively leaking, close the local isolation valve if accessible and use the nearest alternate drinking station.",
    "Sanitation": "Quick tip: Avoid stagnant washroom areas and attach a quick photo so housekeeping dispatches the right equipment.",
    "Internet/Wi-Fi": "Quick troubleshoot: Try toggling Wi-Fi off/on, forgetting & reconnecting to the campus SSID, and noting your exact floor/room number.",
    "Classroom": "Quick tip: Check if the wall HDMI/display source button is set to HDMI-1 while IT/Classroom Support is dispatched.",
    "Laboratory": "Safety tip: Tag the faulty workstation or instrument as 'Out of Service' so classmates avoid it until calibration is done.",
    "Infrastructure": "Safety tip: Avoid areas with loose ceiling tiles or wet floors; our civil team will cordon and repair the spot.",
    "Furniture": "Quick tip: Move damaged chairs aside so nobody sits on them accidentally before carpentry replaces them.",
    "Security": "Urgent tip: For immediate campus safety emergencies, also alert the nearest campus security post directly.",
    "Other": "Tip: Include exact building, floor, and room details so the admin desk can route your request immediately.",
}


def _rule_based_reply(message: str, user_id: int, user_role: str = "student") -> Dict[str, object]:
    lower = message.lower().strip()
    ctx = _detect_intent_and_analyze(message, user_id)
    analysis = ctx["analysis"]
    is_admin = user_role == "admin"
    is_faculty = user_role == "faculty"
    is_guest = user_role == "guest"

    # 0. Strict safety & privacy boundary check (read-only assistant, no cross-user data)
    if any(
        p in lower
        for p in (
            "change status", "update status", "mark resolved", "mark as resolved",
            "assign complaint", "assign ticket", "delete complaint", "delete ticket",
            "delete record", "other student", "another student", "other user",
            "show email", "gmail address", "user password", "all users email",
        )
    ):
        admin_hint = (
            "As an administrator, please use **All Complaints → Manage** to update statuses or assign departments/faculty safely."
            if is_admin
            else "Only authorized CampusCare administrators can triage, assign, or update complaint statuses through the Admin dashboard."
        )
        return {
            "reply": (
                "For security and privacy, **Fixy is read-only** and cannot modify complaint statuses, "
                "assign complaints, delete records, or access another user's private complaints or personal details.\n\n"
                f"{admin_hint}"
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": [
                "How can I track my complaint?",
                "Explain all complaint statuses",
            ],
        }

    # 1. Ticket lookup by ticket code (CMP-YYYY-XXXX)
    ticket_match = re.search(r"\b(CMP-\d{4}-\d{4})\b", message, re.IGNORECASE)
    if ticket_match:
        code = ticket_match.group(1).upper()
        if is_guest:
            return {
                "reply": (
                    f"To view live details for ticket **{code}**, please **Sign In** to your CampusCare account first. "
                    "For student and faculty privacy, ticket lookups are disabled before authentication."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["How do I report a campus problem?", "How can I track my complaint?"],
            }
        if is_admin:
            found = next((c for c in Complaint.all_ordered() if c.ticket_code == code), None)
        else:
            user_tickets = Complaint.for_user(user_id, include_assigned=is_faculty)
            found = next((c for c in user_tickets if c.ticket_code == code), None)
        if found:
            dept = found.department.name if found.department else "Awaiting assignment"
            remarks = f"\n• Remarks: {found.resolution_remarks}" if found.resolution_remarks else ""
            return {
                "reply": (
                    f"Here is the live status of **{found.ticket_code}**:\n"
                    f"• Title: {found.title}\n"
                    f"• Status: **{found.status}** | Priority: **{found.priority}**\n"
                    f"• Assigned Department: {dept}{remarks}"
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["Explain all complaint statuses", "How do I contact the administrator?"],
            }
        return {
            "reply": (
                f"I couldn't find ticket **{code}** under your authorized account. "
                "For privacy, you can only view complaints you are authorized to access."
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["How can I track my complaint?"],
        }

    # 2. Greeting
    if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|hola)[!.\s]*", lower):
        if is_admin:
            role_line = "I can help you review aggregate queue counts, explain SLA targets, triage workflows, and report exports."
            chips = ["Check complaint queue summary", "Explain all complaint statuses", "How do I contact the administrator?"]
        elif is_faculty:
            role_line = "I can help you report classroom/lab issues, track assigned tickets, choose categories, and check statuses."
            chips = ["How do I report a campus problem?", "How can I track my complaint?", "Which complaint category should I choose?"]
        else:
            role_line = "I can guide you through reporting campus problems, choosing categories, uploading photos, and tracking your tickets."
            chips = ["How do I report a campus problem?", "How can I track my complaint?", "How do I upload a photo?"]
        return {
            "reply": (
                "Hey! I'm **Fixy** 👋\n"
                "*Your Smart Campus Assistant.*\n\n"
                f"How can I help you today? {role_line}"
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": chips,
        }

    # 3. Track complaint / recent tickets (role-aware & strictly scoped)
    if any(
        p in lower
        for p in (
            "track", "my complaint", "my ticket", "my report",
            "status of my", "check status", "queue summary", "check complaint",
        )
    ):
        if is_guest:
            return {
                "reply": (
                    "**How to Track a Complaint in CampusCare:**\n"
                    "1. Click **Sign In** (or **Get Started**) at the top of this page.\n"
                    "2. Open **My Complaints** to view every **CMP-YYYY-XXXX** ticket you submitted.\n"
                    "3. Watch the 4-step live tracker and check **Notifications** for official admin updates."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["How do I report a campus problem?", "Which complaint category should I choose?"],
            }
        if is_admin:
            all_c = Complaint.all_ordered()
            open_c = sum(1 for c in all_c if c.is_open)
            pending_c = sum(1 for c in all_c if c.status == "Pending")
            overdue_c = sum(1 for c in all_c if c.is_overdue)
            resolved_c = sum(1 for c in all_c if c.status == "Resolved")
            return {
                "reply": (
                    "**Admin Queue Overview (Aggregate Counts):**\n"
                    f"• Total Tickets: **{len(all_c)}** | Resolved: **{resolved_c}**\n"
                    f"• Open / Active: **{open_c}** | Pending Triage: **{pending_c}**\n"
                    f"• Overdue SLA: **{overdue_c}**\n\n"
                    "Open **All Complaints** in the sidebar to triage tickets, assign departments/faculty, or export CSV/PDF reports."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["Explain all complaint statuses", "How do I contact the administrator?"],
            }

        tickets = Complaint.for_user(user_id, limit=3, include_assigned=is_faculty)
        if not tickets:
            return {
                "reply": (
                    "You don't have any complaints in your account yet!\n\n"
                    "**How to track a complaint once submitted:**\n"
                    "1. Open **My Complaints** from the sidebar.\n"
                    "2. Click any **CMP-YYYY-XXXX** ticket ID to view its 4-step live tracker and timeline.\n"
                    "3. Check **Notifications** for real-time updates from administration."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["How do I report a campus problem?", "Which complaint category should I choose?"],
            }
        lines = ["Here are your recent authorized complaints:"]
        for t in tickets:
            lines.append(f"• **{t.ticket_code}** — {t.title} (**{t.status}**, {t.priority})")
        lines.append("\nOpen **My Complaints** or type any **CMP-YYYY-XXXX** ticket ID here to view its full status and remarks.")
        return {
            "reply": "\n".join(lines),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["Explain all complaint statuses", "How do I contact the administrator?"],
        }

    # 4. Which complaint category / priority guide
    if any(p in lower for p in ("which complaint category", "which category", "categories", "choose category", "priority level")):
        return {
            "reply": (
                "**CampusCare Categories:**\n"
                "• **Electricity** — Lights, fans, outlets, AC, breakers\n"
                "• **Water supply** — Leaking taps, pipes, drinking water, washrooms\n"
                "• **Sanitation** — Cleaning, garbage, odor, hygiene\n"
                "• **Internet/Wi-Fi** — Slow or disconnected campus Wi-Fi/LAN\n"
                "• **Classroom** — Projectors, smart boards, podiums, mics\n"
                "• **Laboratory** — Lab PCs, instruments, equipment faults\n"
                "• **Infrastructure** — Ceilings, doors, windows, stairs, walls\n"
                "• **Furniture** — Desks, chairs, benches, cupboards\n"
                "• **Security** — Locks, CCTV, gates, lighting hazards\n"
                "• **Other** — Any campus issue outside the above\n\n"
                "**Tip:** Just describe your issue in the chat and I will recommend both the Category and Priority automatically!"
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["How do I report a campus problem?", "How do I upload a photo?"],
        }

    # 5. Contact administrator (privacy-preserving in-app communication)
    if any(p in lower for p in ("contact", "administrator", "admin desk", "reach admin", "talk to admin")):
        if is_admin:
            return {
                "reply": (
                    "You are signed in as an **Administrator**. You can communicate with reporters directly via **Resolution Remarks** inside **All Complaints → Manage** (updates are delivered via in-app Notifications while keeping personal emails masked)."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["Check complaint queue summary", "Explain all complaint statuses"],
            }
        return {
            "reply": (
                "**How to Contact Campus Administration (Privacy-Safe):**\n"
                "CampusCare uses secure in-app communication so personal email addresses remain private:\n"
                "1. **New Issue:** Submit a report via **Report Problem** — active administrators are notified immediately.\n"
                "2. **Existing Ticket:** Open your ticket in **My Complaints** to view official Admin remarks, rate resolution, or use **Reopen Complaint** if an issue needs re-evaluation.\n"
                "3. **Urgent Safety Risk:** Mark priority as **Critical** and alert your nearest campus security desk."
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["How can I track my complaint?", "How do I report a campus problem?"],
        }

    # 6. Explain complaint statuses
    if any(p in lower for p in ("status", "statuses", "pending", "acknowledged", "assigned", "in progress", "resolved", "rejected", "mean")):
        return {
            "reply": (
                "Every CampusCare complaint moves through these statuses:\n"
                "1. **Pending** — Newly submitted and waiting for admin triage.\n"
                "2. **Acknowledged** — Reviewed by campus administration.\n"
                "3. **Assigned** — Routed to a responsible department or faculty member.\n"
                "4. **In Progress** — Assigned team has started work.\n"
                "5. **Resolved** — Issue is fixed and verified (you can rate & give feedback!).\n"
                "6. **Rejected** — Out of scope or invalid; admin attaches remarks.\n\n"
                "You receive real-time in-app notifications at each milestone!"
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["How can I track my complaint?", "How do I contact the administrator?"],
        }

    # 7. How to report a campus problem
    if any(p in lower for p in ("how to report", "how do i report", "submit", "file a complaint", "report a problem", "report a campus problem", "report an issue")):
        if is_admin:
            return {
                "reply": (
                    "Students and Faculty submit issues from the **Report Problem** page (`CMP-YYYY-XXXX` IDs are generated and auto-routed to departments by category). "
                    "As an Administrator, you review, prioritize, assign, and resolve those tickets under **All Complaints**."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["Check complaint queue summary", "Explain all complaint statuses"],
            }
        return {
            "reply": (
                "Reporting a problem in **CampusCare** takes less than a minute:\n"
                "1. Open **Report Problem** from the sidebar (or click **+ Report New Issue**).\n"
                "2. Enter a clear **Title** and **Detailed Description** (include building, floor, and room number).\n"
                "3. Select **Category**, **Campus Building/Location**, and **Priority** (our live AI Advisor suggests them while you type!).\n"
                "4. Optionally use **Take Photo (Camera)** or **Choose from Gallery / Files** (up to 5 MB).\n"
                "5. Submit to receive a unique **CMP-YYYY-XXXX** tracking ID."
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["Which complaint category should I choose?", "How do I upload a photo?"],
        }

    # 8. FAQs (images/camera upload, privacy, SLA, duplicates, notifications)
    if any(p in lower for p in ("faq", "photo", "image", "camera", "upload", "file size", "format", "privacy", "who can see", "sla", "how long", "duplicate", "notification")):
        if any(k in lower for k in ("photo", "image", "camera", "upload", "file size", "format")):
            return {
                "reply": (
                    "**How to Upload a Photo or Evidence:**\n"
                    "• On **Report Problem**, tap **Take Photo (Camera)** to capture directly, or **Choose from Gallery / Files** (or drag & drop).\n"
                    "• Supported formats: **JPG, JPEG, PNG, WEBP, GIF, and PDF**\n"
                    "• Maximum file size: **5 MB**\n"
                    "• Preview, **Retake**, **Replace**, or **Remove** before submitting — uploads stay private to your ticket."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["How do I report a campus problem?", "Which complaint category should I choose?"],
            }
        if any(k in lower for k in ("privacy", "who can see", "private", "secure")):
            return {
                "reply": (
                    "**Privacy & Security FAQ:**\n"
                    "Your complaints, email, and uploaded photos are strictly private — other students cannot view your tickets or attachments. "
                    "Only you, explicitly assigned faculty (with personal email/phone hidden), and authorized administrators can review your ticket."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["How can I track my complaint?"],
            }
        if any(k in lower for k in ("sla", "how long", "time", "fast")):
            return {
                "reply": (
                    "**Response & SLA Targets:**\n"
                    "• Campus Safety & Security: **4 hrs**\n"
                    "• IT & Network Services: **6 hrs**\n"
                    "• Sanitation & Housekeeping: **8 hrs**\n"
                    "• Electrical & Power Systems: **12 hrs**\n"
                    "• Plumbing & Water Supply: **16 hrs**\n"
                    "• Civil & Infrastructure: **48 hrs**\n\n"
                    "Critical safety issues are prioritized at the top of the Admin queue."
                ),
                "suggested_category": None,
                "suggested_priority": None,
                "followups": ["Explain all complaint statuses"],
            }
        return {
            "reply": (
                "**Common CampusCare FAQs:**\n"
                "• **Ticket ID:** Every report gets a unique `CMP-YYYY-XXXX` ID.\n"
                "• **Photo Evidence:** Camera capture or Gallery/Files (JPG/PNG/WEBP/GIF/PDF up to 5 MB).\n"
                "• **Privacy:** You only see complaints you are authorized to access.\n"
                "• **Notifications:** Automatic in-app alerts whenever your ticket status changes."
            ),
            "suggested_category": None,
            "suggested_priority": None,
            "followups": ["How do I report a campus problem?", "How can I track my complaint?"],
        }

    # 9. Problem analysis: Category & Priority suggestion
    if ctx["has_issue_signal"] or len(message.split()) >= 4:
        cat = analysis["suggested_category"]
        prio = analysis["suggested_priority"]
        conf = analysis["confidence"]
        reason = analysis["priority_reason"]

        lines = [
            f"Based on your description, here is my analysis (**{conf}% confidence**):",
            f"• Suggested Category: **{cat}**",
            f"• Suggested Priority: **{prio}** — {reason}",
            f"• Suggested Action: {SUGGESTED_SOLUTIONS.get(cat, SUGGESTED_SOLUTIONS['Other'])}",
        ]
        if not is_admin and not is_guest:
            dups = find_potential_duplicates(message, message, category=cat, user_id=user_id, limit=1)
            if dups:
                d = dups[0]
                lines.append(
                    f"• Heads up: Your active ticket **{d['ticket_code']}** (*{d['title']}*, {d['status']}) looks similar."
                )
            lines.append("\nYou can use the **Prefill Report Form** button below to submit this directly!")
        elif is_guest:
            lines.append("\nClick **Sign In** or **Get Started** at the top of this page to submit and track this complaint!")
        return {
            "reply": "\n".join(lines),
            "suggested_category": None if (is_admin or is_guest) else cat,
            "suggested_priority": None if (is_admin or is_guest) else prio,
            "followups": ["Which complaint category should I choose?", "How do I upload a photo?"] if not is_admin else ["Check complaint queue summary"],
        }

    # 10. General polite fallback
    return {
        "reply": (
            "I'm **Fixy**, your smart campus assistant! You can ask me:\n"
            "• *\"How do I report a campus problem?\"*\n"
            "• *\"How can I track my complaint?\"*\n"
            "• *\"Ceiling fan is sparking in Hostel Room 204\"* (for category, priority & safety tips)\n"
            "• *\"Which complaint category should I choose?\"* or *\"How do I upload a photo?\"*"
        ),
        "suggested_category": None,
        "suggested_priority": None,
        "followups": [
            "How do I report a campus problem?",
            "How can I track my complaint?",
            "How do I contact the administrator?",
        ],
    }


def generate_assistant_reply(
    message: str,
    user_id: int,
    history: List[dict],
    user_role: str = "student",
) -> Dict[str, object]:
    """
    Generate an assistant response using configured external AI API if available,
    otherwise clearly return a role-appropriate rule-based fallback response.
    """
    ctx = _detect_intent_and_analyze(message, user_id)
    ai_text = _call_external_ai(message, user_id, history, user_role=user_role)

    if ai_text:
        allow_prefill = user_role in ("student", "faculty")
        return {
            "reply": ai_text,
            "mode": "ai",
            "mode_label": "AI Powered",
            "suggested_category": (
                ctx["analysis"]["suggested_category"]
                if (ctx["has_issue_signal"] and allow_prefill)
                else None
            ),
            "suggested_priority": (
                ctx["analysis"]["suggested_priority"]
                if (ctx["has_issue_signal"] and allow_prefill)
                else None
            ),
            "followups": [],
        }

    fb = _rule_based_reply(message, user_id, user_role=user_role)
    return {
        "reply": fb["reply"],
        "mode": "fallback",
        "mode_label": "Rule-Based Assistant (Fallback)",
        "suggested_category": fb["suggested_category"],
        "suggested_priority": fb["suggested_priority"],
        "followups": fb.get("followups", []),
    }
