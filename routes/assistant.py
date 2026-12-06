from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user, login_required

from models import ChatMessage
from utils.assistant import generate_assistant_reply
from utils.decorators import role_required

assistant_bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")


def _assistant_status_meta() -> dict:
    has_key = bool((current_app.config.get("AI_API_KEY") or "").strip())
    return {
        "mode": "ai" if has_key else "fallback",
        "mode_label": "AI Powered" if has_key else "Rule-Based Assistant (Fallback)",
    }


@assistant_bp.route("/history", methods=["GET"])
@login_required
@role_required("student", "faculty")
def get_history():
    items = ChatMessage.for_user(current_user.id, limit=50)
    return jsonify({
        "messages": [m.to_dict() for m in items],
        **_assistant_status_meta(),
    })


@assistant_bp.route("/chat", methods=["POST"])
@login_required
@role_required("student", "faculty")
def chat():
    payload = request.get_json(silent=True) or {}
    user_text = (payload.get("message") or "").strip()

    if not user_text:
        return jsonify({"error": "Please enter a message before sending."}), 400
    if len(user_text) > 1000:
        return jsonify({"error": "Message is too long (maximum 1000 characters)."}), 400

    recent_history = [m.to_dict() for m in ChatMessage.for_user(current_user.id, limit=12)]

    user_msg = ChatMessage(
        user_id=current_user.id,
        sender="user",
        message=user_text,
        mode="user",
    ).save()

    result = generate_assistant_reply(user_text, current_user.id, recent_history)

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
        "assistant_message": bot_msg.to_dict(),
        "mode": result["mode"],
        "mode_label": result["mode_label"],
    })


@assistant_bp.route("/clear", methods=["POST"])
@login_required
@role_required("student", "faculty")
def clear_history():
    ChatMessage.clear_for_user(current_user.id)
    return jsonify({"ok": True, **_assistant_status_meta()})
