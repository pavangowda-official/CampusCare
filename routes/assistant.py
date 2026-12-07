from flask import Blueprint, abort, current_app, jsonify, request, session
from flask_login import current_user

from database import utcnow
from models import ChatMessage
from utils.assistant import generate_assistant_reply

assistant_bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")


ALLOWED_ROLES = ("student", "faculty", "admin")


def _assistant_status_meta() -> dict:
    has_key = bool((current_app.config.get("AI_API_KEY") or "").strip())
    return {
        "mode": "ai" if has_key else "fallback",
        "mode_label": "AI Powered" if has_key else "Rule-Based Assistant (Fallback)",
    }


@assistant_bp.route("/history", methods=["GET"])
def get_history():
    if current_user.is_authenticated:
        if current_user.role not in ALLOWED_ROLES:
            abort(403)
        items = ChatMessage.for_user(current_user.id, limit=50)
        return jsonify({
            "messages": [m.to_dict() for m in items],
            "role": current_user.role,
            **_assistant_status_meta(),
        })

    guest_items = session.get("fixy_guest_history", [])
    return jsonify({
        "messages": guest_items[-50:],
        "role": "guest",
        **_assistant_status_meta(),
    })


@assistant_bp.route("/chat", methods=["POST"])
def chat():
    payload = request.get_json(silent=True) or {}
    user_text = (payload.get("message") or "").strip()

    if not user_text:
        return jsonify({"error": "Please enter a message before sending."}), 400
    if len(user_text) > 1000:
        return jsonify({"error": "Message is too long (maximum 1000 characters)."}), 400

    if current_user.is_authenticated:
        if current_user.role not in ALLOWED_ROLES:
            abort(403)
        recent_history = [m.to_dict() for m in ChatMessage.for_user(current_user.id, limit=12)]

        user_msg = ChatMessage(
            user_id=current_user.id,
            sender="user",
            message=user_text,
            mode="user",
        ).save()

        result = generate_assistant_reply(
            user_text,
            current_user.id,
            recent_history,
            user_role=current_user.role,
        )

        bot_msg = ChatMessage(
            user_id=current_user.id,
            sender="assistant",
            message=result["reply"],
            mode=result["mode"],
            suggested_category=result.get("suggested_category"),
            suggested_priority=result.get("suggested_priority"),
        ).save()

        return jsonify({
            "user_message": user_msg.to_dict(),
            "assistant_message": {
                **bot_msg.to_dict(),
                "followups": result.get("followups", []),
            },
            "mode": result["mode"],
            "mode_label": result["mode_label"],
        })

    # Public/guest session on main landing page (strictly zero DB complaint/user access)
    guest_history = list(session.get("fixy_guest_history", []))
    now_ts = utcnow().strftime("%I:%M %p")
    user_dict = {
        "id": None,
        "sender": "user",
        "message": user_text,
        "mode": "user",
        "suggested_category": None,
        "suggested_priority": None,
        "timestamp": now_ts,
    }
    result = generate_assistant_reply(
        user_text,
        0,
        guest_history[-12:],
        user_role="guest",
    )
    bot_dict = {
        "id": None,
        "sender": "assistant",
        "message": result["reply"],
        "mode": result["mode"],
        "suggested_category": None,
        "suggested_priority": None,
        "timestamp": now_ts,
        "followups": result.get("followups", []),
    }
    guest_history.extend([user_dict, bot_dict])
    session["fixy_guest_history"] = guest_history[-30:]
    session.modified = True

    return jsonify({
        "user_message": user_dict,
        "assistant_message": bot_dict,
        "mode": result["mode"],
        "mode_label": result["mode_label"],
    })


@assistant_bp.route("/clear", methods=["POST"])
def clear_history():
    if current_user.is_authenticated:
        if current_user.role not in ALLOWED_ROLES:
            abort(403)
        ChatMessage.clear_for_user(current_user.id)
        return jsonify({"ok": True, "role": current_user.role, **_assistant_status_meta()})

    session.pop("fixy_guest_history", None)
    session.modified = True
    return jsonify({"ok": True, "role": "guest", **_assistant_status_meta()})
