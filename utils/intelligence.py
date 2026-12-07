import os
import re
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from flask import current_app
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

from database import get_db
from models import Complaint, Notification

# Keyword weights for smart category & priority suggestions
CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "Electricity": [
        "power", "electric", "electricity", "outage", "blackout", "short circuit",
        "spark", "fuse", "breaker", "light", "lights", "bulb", "fan", "ac",
        "air conditioner", "socket", "switch", "wiring", "voltage", "generator",
    ],
    "Water supply": [
        "water", "tap", "pipe", "leak", "leaking", "drinking water", "cooler",
        "purifier", "ro", "tank", "pressure", "no water", "overflow", "plumbing",
    ],
    "Sanitation": [
        "washroom", "toilet", "restroom", "bathroom", "clean", "dirty", "garbage",
        "trash", "waste", "smell", "odor", "drain", "clog", "blocked", "hygiene",
        "sweeper", "janitor", "sanitation", "pest", "mosquito",
    ],
    "Infrastructure": [
        "wall", "roof", "ceiling", "floor", "tile", "stair", "elevator", "lift",
        "ramp", "door", "window", "glass", "crack", "broken", "paint", "building",
        "corridor", "railing", "parking", "road",
    ],
    "Classroom": [
        "classroom", "lecture", "projector", "smartboard", "whiteboard", "blackboard",
        "mic", "microphone", "speaker", "podium", "chalk", "marker", "room", "ac in room",
    ],
    "Laboratory": [
        "lab", "laboratory", "microscope", "equipment", "chemical", "fume hood",
        "oscilloscope", "workstation", "server", "biosafety", "reagent", "burner",
        "instrument", "calibration",
    ],
    "Internet/Wi-Fi": [
        "wifi", "wi-fi", "internet", "network", "lan", "ethernet", "slow",
        "disconnect", "router", "access point", "signal", "bandwidth", "portal",
    ],
    "Furniture": [
        "chair", "desk", "bench", "table", "cupboard", "locker", "shelf", "bed",
        "mattress", "stool", "seat", "broken chair", "wobbly",
    ],
    "Security": [
        "security", "cctv", "camera", "guard", "gate", "lock", "theft", "stolen",
        "stranger", "trespass", "emergency", "fire", "alarm", "extinguisher", "lighting outside",
    ],
}

CRITICAL_TERMS = {
    "fire", "smoke", "spark", "sparking", "short circuit", "shock", "electrocution",
    "gas leak", "chemical spill", "collapse", "flood", "flooding", "emergency",
    "unsafe", "hazard", "theft", "intruder", "locked inside", "injury", "urgent",
}
HIGH_TERMS = {
    "outage", "blackout", "no water", "broken", "down", "offline", "leaking",
    "overflow", "clogged", "exam", "lecture", "cannot access", "not working",
    "severe", "critical", "blocked", "damaged",
}
LOW_TERMS = {
    "paint", "minor", "cosmetic", "squeaky", "faded", "suggestion", "request",
    "slow", "flickering", "loose",
}


def analyze_complaint_text(title: str, description: str) -> Dict[str, object]:
    """Infer likely category and priority from complaint title and description."""
    combined = f"{title or ''} {description or ''}".lower()
    tokens = set(re.findall(r"[a-z0-9\-]+", combined))

    best_category = "Other"
    best_score = 0
    matched_terms: List[str] = []

    for category, keywords in CATEGORY_KEYWORDS.items():
        score = 0
        hits = []
        for kw in keywords:
            if " " in kw:
                if kw in combined:
                    score += 2
                    hits.append(kw)
            elif kw in tokens or kw in combined:
                score += 1
                hits.append(kw)
        if score > best_score:
            best_score = score
            best_category = category
            matched_terms = hits

    # Priority estimation
    priority = "Medium"
    priority_reason = "Standard campus maintenance request."
    if any(term in combined for term in CRITICAL_TERMS):
        priority = "Critical"
        priority_reason = "Safety or hazard indicator detected."
    elif any(term in combined for term in HIGH_TERMS):
        priority = "High"
        priority_reason = "Service disruption or urgent operational impact detected."
    elif any(term in combined for term in LOW_TERMS) and best_score <= 2:
        priority = "Low"
        priority_reason = "Minor or non-urgent maintenance indicator."

    confidence = min(96, 45 + best_score * 12) if best_score > 0 else 35
    return {
        "suggested_category": best_category,
        "suggested_priority": priority,
        "confidence": confidence,
        "matched_terms": matched_terms[:4],
        "priority_reason": priority_reason,
    }


def _tokenize(text: str) -> set:
    stopwords = {
        "the", "a", "an", "is", "are", "was", "were", "in", "on", "at", "to",
        "for", "of", "and", "or", "with", "not", "has", "have", "been", "this",
        "that", "from", "by", "be", "it", "very", "near", "room", "please",
    }
    words = set(re.findall(r"[a-z0-9]{3,}", (text or "").lower()))
    return words - stopwords


def find_potential_duplicates(
    title: str,
    description: str,
    category: str = "",
    location: str = "",
    exclude_id: Optional[int] = None,
    user_id: Optional[int] = None,
    limit: int = 3,
) -> List[Dict[str, object]]:
    """
    Find active complaints that strongly resemble the given complaint text.
    When user_id is provided, restrict the lookup to that user's own complaints
    so other users' titles and ticket IDs are never exposed.
    """
    query_tokens = _tokenize(f"{title} {description}")
    if len(query_tokens) < 2:
        return []

    sql = """
        SELECT * FROM complaints
        WHERE status IN ('Pending', 'Acknowledged', 'Assigned', 'In Progress')
    """
    params = []
    if user_id is not None:
        sql += " AND user_id = ?"
        params.append(user_id)
    if exclude_id is not None:
        sql += " AND id != ?"
        params.append(exclude_id)
    sql += " ORDER BY created_at DESC LIMIT 100"

    rows = get_db().execute(sql, params).fetchall()
    active_list = [Complaint.from_row(r) for r in rows]

    matches = []
    for existing in active_list:
        existing_tokens = _tokenize(f"{existing.title} {existing.description}")
        if not existing_tokens:
            continue
        union = query_tokens | existing_tokens
        jaccard = len(query_tokens & existing_tokens) / len(union) if union else 0.0

        bonus = 0.0
        if category and existing.category == category:
            bonus += 0.15
        if location and existing.location == location:
            bonus += 0.18

        score = jaccard + bonus
        if score >= 0.36 and (jaccard >= 0.16 or (category == existing.category and location == existing.location)):
            matches.append({
                "id": existing.id,
                "ticket_code": existing.ticket_code,
                "title": existing.title,
                "category": existing.category,
                "location": existing.location,
                "status": existing.status,
                "similarity": min(99, int(round(score * 100))),
            })

    matches.sort(key=lambda item: item["similarity"], reverse=True)
    return matches[:limit]


def generate_ticket_code() -> str:
    """Generate unique ticket ID like CMP-2026-0042."""
    year = datetime.now(timezone.utc).year
    prefix = f"CMP-{year}-"
    row = get_db().execute(
        "SELECT ticket_code FROM complaints WHERE ticket_code LIKE ? ORDER BY id DESC LIMIT 1",
        (f"{prefix}%",),
    ).fetchone()
    next_num = 1
    if row and row["ticket_code"].startswith(prefix):
        try:
            next_num = int(row["ticket_code"].split("-")[-1]) + 1
        except ValueError:
            next_num = Complaint.count_all() + 1
    else:
        next_num = Complaint.count_all() + 1
    return f"{prefix}{next_num:04d}"


def validate_and_save_image(file_storage) -> Tuple[Optional[str], Optional[str]]:
    """
    Validate uploaded image or PDF attachment, and save with UUID name.
    Returns (saved_filename, error_message).
    """
    if not file_storage or not file_storage.filename:
        return None, None

    original_name = secure_filename(file_storage.filename)
    if "." not in original_name:
        return None, "Uploaded file must have a valid extension."

    ext = original_name.rsplit(".", 1)[1].lower()
    allowed = current_app.config["ALLOWED_EXTENSIONS"]
    if ext not in allowed:
        return None, f"Unsupported file type '.{ext}'. Allowed: PNG, JPG, JPEG, WEBP, GIF, PDF."

    if ext == "pdf":
        file_storage.stream.seek(0)
        header = file_storage.stream.read(5)
        file_storage.stream.seek(0)
        if header != b"%PDF-":
            return None, "The uploaded PDF file is invalid or corrupted."
    else:
        # Verify image content with Pillow
        try:
            file_storage.stream.seek(0)
            img = Image.open(file_storage.stream)
            img.verify()
            file_storage.stream.seek(0)
        except (UnidentifiedImageError, Exception):
            return None, "The uploaded file is corrupted or not a valid image."

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    save_path = os.path.join(upload_dir, unique_name)
    file_storage.save(save_path)
    return unique_name, None


def create_notification(
    user_id: int,
    title: str,
    message: str,
    complaint_id: Optional[int] = None,
    notif_type: str = "info",
    event_key: Optional[str] = None,
) -> Optional[Notification]:
    """Create and persist a user-specific notification while avoiding duplicates."""
    if event_key and Notification.exists_by_event_key(user_id, event_key):
        return None

    # Also guard against rapid identical notifications for the same complaint
    recent = Notification.for_user(user_id, limit=5)
    for r in recent:
        if r.complaint_id == complaint_id and r.title == title and r.message == message:
            return None

    notif = Notification(
        user_id=user_id,
        complaint_id=complaint_id,
        title=title,
        message=message,
        notif_type=notif_type,
        event_key=event_key,
    )
    notif.save()
    return notif
