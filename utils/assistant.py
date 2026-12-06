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


def _call_external_ai(message: str, user_id: int, history: List[dict]) -> Optional[str]:
    api_key = (current_app.config.get("AI_API_KEY") or "").strip()
    if not api_key:
        return None

    base_url = (current_app.config.get("AI_API_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    model = current_app.config.get("AI_MODEL") or "gpt-4o-mini"

    user_complaints = Complaint.for_user(user_id, limit=5)
    ticket_summary = ", ".join(
        f"{c.ticket_code} ({c.category}, {c.status})" for c in user_complaints
    ) or "None submitted yet"

    messages_payload = [
        {
            "role": "system",
            "content": f"{SYSTEM_PROMPT}\nCurrent user's recent tickets: {ticket_summary}.",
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


def _rule_based_reply(message: str, user_id: int) -> Dict[str, object]:
    lower = message.lower().strip()
    ctx = _detect_intent_and_analyze(message, user_id)
    analysis = ctx["analysis"]

    # 1. Ticket lookup by ticket code (CMP-YYYY-XXXX)
    ticket_match = re.search(r"\b(CMP-\d{4}-\d{4})\b", message, re.IGNORECASE)
    if ticket_match:
        code = ticket_match.group(1).upper()
        user_tickets = Complaint.for_user(user_id)
        found = next((c for c in user_tickets if c.ticket_code == code), None)
        if found:
            dept = found.department.name if found.department else "Awaiting assignment"
            remarks = f"\nRemarks: {found.resolution_remarks}" if found.resolution_remarks else ""
            return {
                "reply": (
                    f"Here is the live status of **{found.ticket_code}**:\n"
                    f"• Title: {found.title}\n"
                    f"• Status: **{found.status}** | Priority: **{found.priority}**\n"
                    f"• Assigned Department: {dept}{remarks}"
                ),
                "suggested_category": None,
                "suggested_priority": None,
            }
        return {
            "reply": (
                f"I couldn't find ticket **{code}** under your account. "
                "For privacy, you can only inspect complaints you submitted under **My Complaints**."
            ),
            "suggested_category": None,
            "suggested_priority": None,
        }

    # 2. Greeting
    if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|hola)[!.\s]*", lower):
        return {
            "reply": (
                "Hey! I'm **Fixy** 👋 How can I help you today?\n\n"
                "*Your Campus. Your Problems. Our Solutions.*\n\n"
                "I can help you:\n"
                "• Describe a campus issue for instant **Category, Priority & Solution** suggestions\n"
                "• Learn how to **submit a complaint** with photo/PDF evidence\n"
                "• Understand **complaint statuses** or check your recent tickets\n"
                "• Answer **CampusCare FAQs**\n\n"
                "Try describing an issue like *\"Wi-Fi keeps disconnecting in Block B\"* or tap a quick suggestion below!"
            ),
            "suggested_category": None,
            "suggested_priority": None,
        }

    # 3. User asks about their own recent complaints
    if any(p in lower for p in ("my complaint", "my ticket", "my report", "status of my", "check status")):
        tickets = Complaint.for_user(user_id, limit=3)
        if not tickets:
            return {
                "reply": (
                    "You haven't submitted any complaints yet! Click **Report Problem** in the sidebar "
                    "or describe your issue right here and I'll help categorize it for you."
                ),
                "suggested_category": None,
                "suggested_priority": None,
            }
        lines = ["Here are your most recent complaints:"]
        for t in tickets:
            lines.append(f"• **{t.ticket_code}** — {t.title} (**{t.status}**, {t.priority})")
        lines.append("\nOpen **My Complaints** for the full 4-step visual progress tracker.")
        return {
            "reply": "\n".join(lines),
            "suggested_category": None,
            "suggested_priority": None,
        }

    # 4. Explain complaint statuses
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
                "You receive real-time notifications at each milestone!"
            ),
            "suggested_category": None,
            "suggested_priority": None,
        }

    # 5. How to report a campus problem
    if any(p in lower for p in ("how to report", "how do i report", "submit", "file a complaint", "report a problem", "report an issue")):
        return {
            "reply": (
                "Reporting a problem in **CampusCare** takes less than a minute:\n"
                "1. Open **Report Problem** from the sidebar (or click **+ New Report**).\n"
                "2. Enter a clear **Title** and **Detailed Description** (include room/floor).\n"
                "3. Select the **Category**, **Building/Location**, and **Priority** (our live AI Advisor suggests these automatically while you type!).\n"
                "4. Optionally attach a **photo** (PNG, JPG, WEBP, GIF up to 5 MB).\n"
                "5. Submit to receive a unique **CMP-YYYY-XXXX** ticket ID."
            ),
            "suggested_category": None,
            "suggested_priority": None,
        }

    # 6. FAQs (images, privacy, SLA, duplicates, notifications)
    if any(p in lower for p in ("faq", "photo", "image", "upload", "file size", "format", "privacy", "who can see", "sla", "how long", "duplicate", "notification")):
        if any(k in lower for k in ("photo", "image", "upload", "file size", "format")):
            return {
                "reply": (
                    "**Photo Upload FAQ:**\n"
                    "• Supported formats: **PNG, JPG, JPEG, WEBP, GIF**\n"
                    "• Maximum file size: **5 MB**\n"
                    "• All uploads are verified for image integrity and only visible to you and authorized CampusCare administrators."
                ),
                "suggested_category": None,
                "suggested_priority": None,
            }
        if any(k in lower for k in ("privacy", "who can see", "private", "secure")):
            return {
                "reply": (
                    "**Privacy & Security FAQ:**\n"
                    "Your complaints and uploaded photos are strictly private — other students cannot view your tickets or attachments. "
                    "Only you and authorized administrators can inspect your complaint details."
                ),
                "suggested_category": None,
                "suggested_priority": None,
            }
        if any(k in lower for k in ("sla", "how long", "time", "fast")):
            return {
                "reply": (
                    "**Response & SLA Times:**\n"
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
            }
        return {
            "reply": (
                "**Common CampusCare FAQs:**\n"
                "• **Ticket ID:** Every report gets a unique `CMP-YYYY-XXXX` ID.\n"
                "• **Photo Evidence:** PNG/JPG/WEBP/GIF up to 5 MB.\n"
                "• **Privacy:** You only see your own complaints.\n"
                "• **Duplicate Detection:** CampusCare warns if a similar active issue already exists.\n"
                "• **Notifications:** You're alerted automatically when your ticket is acknowledged, assigned, worked on, or resolved."
            ),
            "suggested_category": None,
            "suggested_priority": None,
        }

    # 7. Problem analysis: Category & Priority suggestion
    if ctx["has_issue_signal"] or len(message.split()) >= 4:
        cat = analysis["suggested_category"]
        prio = analysis["suggested_priority"]
        conf = analysis["confidence"]
        reason = analysis["priority_reason"]
        dups = find_potential_duplicates(message, message, category=cat, limit=1)

        lines = [
            f"Based on your description, here is my analysis (**{conf}% confidence**):",
            f"• Suggested Category: **{cat}**",
            f"• Suggested Priority: **{prio}** — {reason}",
            f"• Suggested Action: {SUGGESTED_SOLUTIONS.get(cat, SUGGESTED_SOLUTIONS['Other'])}",
        ]
        if dups:
            d = dups[0]
            lines.append(
                f"• Heads up: Similar active ticket **{d['ticket_code']}** (*{d['title']}*, {d['status']}) is already open."
            )
        lines.append("\nYou can use the **Prefill Report Form** button below to submit this directly!")
        return {
            "reply": "\n".join(lines),
            "suggested_category": cat,
            "suggested_priority": prio,
        }

    # 8. General polite fallback
    return {
        "reply": (
            "I'm **Fixy**, your smart campus assistant! You can ask me:\n"
            "• *\"How do I report a campus issue?\"*\n"
            "• *\"Ceiling fan is sparking in Hostel Room 204\"* (for category, priority & safety tips)\n"
            "• *\"What do complaint statuses mean?\"*\n"
            "• *\"Show my complaint status\"* or *\"CampusCare FAQs\"*"
        ),
        "suggested_category": None,
        "suggested_priority": None,
    }


def generate_assistant_reply(message: str, user_id: int, history: List[dict]) -> Dict[str, object]:
    """
    Generate an assistant response using configured external AI API if available,
    otherwise clearly return a rule-based fallback response.
    """
    ctx = _detect_intent_and_analyze(message, user_id)
    ai_text = _call_external_ai(message, user_id, history)

    if ai_text:
        return {
            "reply": ai_text,
            "mode": "ai",
            "mode_label": "AI Powered",
            "suggested_category": ctx["analysis"]["suggested_category"] if ctx["has_issue_signal"] else None,
            "suggested_priority": ctx["analysis"]["suggested_priority"] if ctx["has_issue_signal"] else None,
        }

    fb = _rule_based_reply(message, user_id)
    return {
        "reply": fb["reply"],
        "mode": "fallback",
        "mode_label": "Rule-Based Assistant (Fallback)",
        "suggested_category": fb["suggested_category"],
        "suggested_priority": fb["suggested_priority"],
    }
