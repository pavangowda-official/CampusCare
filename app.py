import logging
from logging.handlers import RotatingFileHandler
import os
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request
from flask_login import current_user
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config, DevelopmentConfig, ProductionConfig
from database import csrf, init_db, login_manager
from models import Complaint, Notification, User
from models.notification import humanize_timeago
from routes.admin import admin_bp
from routes.assistant import assistant_bp
from routes.auth import auth_bp
from routes.complaints import complaints_bp
from utils.seed import seed_demo_data


def create_app(config_class=None) -> Flask:
    if config_class is None:
        env = os.environ.get("CAMPUSCARE_ENV", "development").lower()
        config_class = ProductionConfig if env == "production" else Config

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    if config_class is ProductionConfig:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["BACKUP_FOLDER"], exist_ok=True)

    if not app.testing:
        file_handler = RotatingFileHandler(
            app.config["LOG_FILE"], maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
        )
        file_handler.setLevel(logging.INFO)
        if not any(isinstance(h, RotatingFileHandler) for h in app.logger.handlers):
            app.logger.addHandler(file_handler)
        app.logger.setLevel(logging.INFO)

    init_db(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id: str):
        if user_id and user_id.isdigit():
            return User.get_by_id(int(user_id))
        return None

    app.register_blueprint(auth_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(assistant_bp)

    @app.context_processor
    def inject_globals():
        unread_count = 0
        recent_notifs = []
        health_score = 100
        if current_user.is_authenticated:
            unread_count = Notification.unread_count_for_user(current_user.id)
            recent_notifs = Notification.for_user(current_user.id, limit=5)
            active = [
                c for c in Complaint.all_ordered()
                if c.is_open
            ]
            crit = sum(1 for c in active if c.priority == "Critical")
            high = sum(1 for c in active if c.priority == "High")
            penalty = crit * 12 + high * 6 + max(0, len(active) - crit - high) * 2
            health_score = max(18, min(100, 100 - penalty))
        return {
            "unread_notif_count": unread_count,
            "header_notifications": recent_notifs,
            "campus_health_score": health_score,
            "google_oauth_enabled": bool(
                (app.config.get("GOOGLE_CLIENT_ID") or "").strip()
                and (app.config.get("GOOGLE_CLIENT_SECRET") or "").strip()
            ),
        }

    @app.template_filter("timeago")
    def timeago_filter(dt: datetime) -> str:
        return humanize_timeago(dt)

    @app.template_filter("fmt_dt")
    def fmt_dt_filter(dt: datetime) -> str:
        if not dt:
            return "—"
        return dt.strftime("%b %d, %Y · %I:%M %p")

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0, private"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @app.route("/healthz")
    def healthz():
        return jsonify({"status": "ok"}), 200

    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template("errors/error.html", code=403, title="Access Denied", message="You do not have permission to view this resource."), 403

    @app.errorhandler(404)
    def not_found_error(error):
        return render_template("errors/error.html", code=404, title="Page Not Found", message="The requested page or complaint record could not be found."), 404

    @app.errorhandler(413)
    def file_too_large(error):
        return render_template("errors/error.html", code=413, title="File Too Large", message="Uploaded file exceeds the 5 MB security limit."), 413

    @app.errorhandler(500)
    def internal_error(error):
        app.logger.exception("Unhandled server error: %s", error)
        return render_template("errors/error.html", code=500, title="Server Error", message="An unexpected error occurred. Our team has logged the issue."), 500

    with app.app_context():
        seed_demo_data()

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
