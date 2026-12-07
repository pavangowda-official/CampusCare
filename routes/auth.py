import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urlparse

from flask import Blueprint, abort, current_app, flash, make_response, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from forms import ForgotPasswordForm, LoginForm, ProfileForm, RegisterForm, ResetPasswordForm
from models import ChatMessage, Complaint, Department, User, record_audit
from models.user import mask_email
from utils.decorators import dashboard_route_for_role

auth_bp = Blueprint("auth", __name__)


def _is_safe_next_url(target: str) -> bool:
    if not target or target.startswith("//") or target.startswith("/\\"):
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/")


@auth_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    total_complaints = Complaint.count_all()
    resolved_count = Complaint.count_resolved()
    dept_count = Department.count_all()
    return render_template(
        "landing.html",
        total_complaints=total_complaints,
        resolved_count=resolved_count,
        dept_count=dept_count,
    )


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    form = LoginForm()
    selected_portal = request.args.get("portal", "student")
    if selected_portal not in ("student", "faculty", "admin"):
        selected_portal = "student"

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.get_by_email(email)

        if user is None or not user.check_password(form.password.data):
            flash("Invalid email address or password.", "danger")
            return render_template("auth/login.html", form=form, selected_portal=selected_portal), 401

        if not user.is_active_account:
            flash("Your account has been deactivated. Contact Campus Administration.", "danger")
            return render_template("auth/login.html", form=form, selected_portal=selected_portal), 403

        next_url = request.args.get("next")
        session.clear()
        login_user(user, remember=form.remember.data)
        flash(f"Welcome back, {user.full_name}!", "success")

        if _is_safe_next_url(next_url):
            return redirect(next_url)
        return redirect(url_for(dashboard_route_for_role(user.role)))

    return render_template("auth/login.html", form=form, selected_portal=selected_portal)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    configured_admin_code = (current_app.config.get("ADMIN_INVITATION_CODE") or "").strip()
    admin_signup_enabled = bool(configured_admin_code)

    form = RegisterForm()
    default_role = request.args.get("role", "student").strip().lower()
    if request.method == "GET" and default_role in ("student", "faculty", "admin"):
        form.role.data = default_role

    if form.validate_on_submit():
        role = (form.role.data or "").strip().lower()
        if role not in ("student", "faculty", "admin"):
            flash("Invalid role selected for registration.", "danger")
            return render_template("auth/register.html", form=form, admin_signup_enabled=admin_signup_enabled), 400

        email = form.email.data.strip().lower()

        # Strict server-side authorization check for Administrator account creation
        if role == "admin":
            if not admin_signup_enabled:
                record_audit(
                    None,
                    "ADMIN_REG_DISABLED_ATTEMPT",
                    "user",
                    None,
                    f"Blocked admin signup while disabled for {mask_email(email)}",
                    request.remote_addr,
                )
                flash(
                    "Public Admin registration is disabled because no invitation code is configured. "
                    "An authorized administrator must create this account.",
                    "danger",
                )
                return render_template("auth/register.html", form=form, admin_signup_enabled=admin_signup_enabled), 403

            submitted_code = (form.admin_invite_code.data or "").strip()
            if not submitted_code or not secrets.compare_digest(submitted_code, configured_admin_code):
                record_audit(
                    None,
                    "ADMIN_REG_DENIED",
                    "user",
                    None,
                    f"Invalid admin authorization code for {mask_email(email)}",
                    request.remote_addr,
                )
                form.admin_invite_code.errors.append(
                    "Invalid Admin Authorization Code. Administrator registration denied."
                )
                return render_template("auth/register.html", form=form, admin_signup_enabled=admin_signup_enabled), 403

        if User.get_by_email(email):
            form.email.errors.append("An account with this email already exists.")
            return render_template("auth/register.html", form=form, admin_signup_enabled=admin_signup_enabled), 400

        campus_id = (form.campus_id_number.data or "").strip().upper()
        dept_course = (form.department_or_course.data or "").strip()
        if role == "admin":
            campus_id = campus_id or f"ADM-{secrets.token_hex(3).upper()}"
            dept_course = dept_course or "Campus Administration"

        user = User(
            full_name=form.full_name.data.strip(),
            email=email,
            role=role,
            department_or_course=dept_course,
            campus_id_number=campus_id,
            phone=(form.phone.data or "").strip() or None,
        )
        user.set_password(form.password.data)
        user.save()

        if role == "admin":
            record_audit(
                user.id,
                "ADMIN_ACCOUNT_CREATED",
                "user",
                user.id,
                f"Authorized admin account created for {user.masked_email}",
                request.remote_addr,
            )

        session.clear()
        login_user(user)
        flash("Account created successfully! Welcome to CampusCare.", "success")
        return redirect(url_for(dashboard_route_for_role(user.role)))

    status_code = 400 if request.method == "POST" and form.errors else 200
    return render_template(
        "auth/register.html",
        form=form,
        admin_signup_enabled=admin_signup_enabled,
    ), status_code


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    uid = current_user.id
    logout_user()
    ChatMessage.clear_for_user(uid)
    session.clear()
    flash("You have been signed out securely.", "info")
    resp = make_response(redirect(url_for("auth.login")))
    session_cookie_name = current_app.config.get("SESSION_COOKIE_NAME", "session")
    remember_cookie_name = current_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")
    resp.delete_cookie(session_cookie_name, path="/")
    resp.delete_cookie(remember_cookie_name, path="/")
    return resp


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        current_user.full_name = form.full_name.data.strip()
        current_user.department_or_course = form.department_or_course.data.strip()
        current_user.campus_id_number = (form.campus_id_number.data or "").strip().upper() or None
        current_user.phone = (form.phone.data or "").strip() or None

        if form.new_password.data:
            if not form.current_password.data or not current_user.check_password(form.current_password.data):
                form.current_password.errors.append("Current password is incorrect.")
                return render_template("auth/profile.html", form=form), 400
            current_user.set_password(form.new_password.data)

        current_user.save()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("auth.profile"))

    user_complaints = Complaint.for_user(current_user.id)
    user_stats = {
        "total": len(user_complaints),
        "resolved": sum(1 for c in user_complaints if c.status == "Resolved"),
        "active": sum(1 for c in user_complaints if c.status in ("Pending", "Acknowledged", "In Progress")),
    }
    return render_template("auth/profile.html", form=form, user_stats=user_stats)


def _get_reset_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="campuscare-pw-reset")


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    form = ForgotPasswordForm()
    reset_url = None
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        campus_id = form.campus_id_number.data.strip().upper()
        user = User.get_by_email(email)

        if user and (user.campus_id_number or "").strip().upper() == campus_id and user.is_active_account:
            token = _get_reset_serializer().dumps({"uid": user.id, "email": user.email})
            reset_url = url_for("auth.reset_password", token=token, _external=False)
            record_audit(
                user.id,
                "PASSWORD_RESET_REQUESTED",
                "user",
                user.id,
                f"Verified identity for {user.masked_email}",
                request.remote_addr,
            )
            flash("Identity verified! Use the secure reset link below (valid for 30 minutes).", "success")
        else:
            flash("No active account matched that email and Campus ID combination.", "danger")

    return render_template("auth/forgot_password.html", form=form, reset_url=reset_url)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    serializer = _get_reset_serializer()
    try:
        data = serializer.loads(token, max_age=1800)
    except SignatureExpired:
        flash("Your password reset link has expired. Please request a new one.", "danger")
        return redirect(url_for("auth.forgot_password"))
    except BadSignature:
        flash("Invalid password reset link.", "danger")
        return redirect(url_for("auth.forgot_password"))

    user = User.get_by_id(int(data.get("uid", 0)))
    if user is None or user.email != data.get("email"):
        flash("Account could not be verified.", "danger")
        return redirect(url_for("auth.forgot_password"))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.save()
        record_audit(
            user.id,
            "PASSWORD_RESET_COMPLETED",
            "user",
            user.id,
            f"Password reset completed for {user.masked_email}",
            request.remote_addr,
        )
        flash("Password reset successfully! Please sign in with your new password.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", form=form, user_email=user.masked_email)


def _google_redirect_uri() -> str:
    """Build exact OAuth callback URI, enforcing HTTPS behind Render/reverse proxies."""
    explicit_uri = (current_app.config.get("GOOGLE_REDIRECT_URI") or "").strip()
    if explicit_uri:
        return explicit_uri

    is_https = (
        current_app.config.get("PREFERRED_URL_SCHEME") == "https"
        or request.is_secure
        or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"
    )
    if is_https:
        return url_for("auth.google_callback", _external=True, _scheme="https")
    return url_for("auth.google_callback", _external=True)


def _complete_google_login(
    email: str,
    full_name: str,
    google_sub: str,
    portal: str,
    provider_label: str,
    next_url: str = "",
):
    email_clean = email.strip().lower()
    user = User.get_by_email(email_clean)

    if user is not None:
        if not user.is_active_account:
            flash("Your account has been deactivated. Contact Campus Administration.", "danger")
            return redirect(url_for("auth.login", portal=portal))
        if not user.google_sub:
            user.google_sub = google_sub
            if user.auth_provider == "local":
                user.auth_provider = provider_label
            user.save()
    else:
        if portal == "admin":
            flash(
                "No administrator account is registered for that Google email. "
                "Administrator privileges are never granted automatically via Google Sign-In.",
                "danger",
            )
            return redirect(url_for("auth.login", portal="admin"))

        # New Google users always register as normal student accounts (never Admin)
        user = User(
            full_name=(full_name or email_clean.split("@")[0]).strip()[:120],
            email=email_clean,
            role="student",
            department_or_course="General Studies",
            campus_id_number=f"G-{secrets.token_hex(3).upper()}",
            auth_provider=provider_label,
            google_sub=google_sub,
        )
        user.set_password(secrets.token_urlsafe(24))
        user.save()

    session.clear()
    login_user(user, remember=True)
    record_audit(
        user.id,
        "GOOGLE_OAUTH_LOGIN",
        "user",
        user.id,
        f"Signed in via {provider_label} ({user.masked_email})",
        request.remote_addr,
    )
    flash(f"Signed in with Google as {user.full_name} ({user.role_label})!", "success")
    if _is_safe_next_url(next_url):
        return redirect(next_url)
    return redirect(url_for(dashboard_route_for_role(user.role)))


@auth_bp.route("/auth/google")
def google_login():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    portal = request.args.get("portal", "student").strip().lower()
    if portal not in ("student", "faculty", "admin"):
        portal = "student"

    client_id = (current_app.config.get("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (current_app.config.get("GOOGLE_CLIENT_SECRET") or "").strip()

    if not client_id or not client_secret:
        if current_app.config.get("ALLOW_GOOGLE_DEMO_LOGIN"):
            return redirect(url_for("auth.google_demo", portal=portal))
        flash(
            "Google Sign-In is not configured on this server yet (missing GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET). "
            "Please sign in with your CampusCare email and password.",
            "warning",
        )
        return redirect(url_for("auth.login", portal=portal))

    state = secrets.token_urlsafe(24)
    session["google_oauth_state"] = state
    session["google_oauth_portal"] = portal
    next_url = request.args.get("next", "")
    if _is_safe_next_url(next_url):
        session["google_oauth_next"] = next_url

    params = urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": _google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@auth_bp.route("/auth/google/callback")
def google_callback():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    expected_state = session.pop("google_oauth_state", None)
    portal = session.pop("google_oauth_portal", "student")
    next_url = session.pop("google_oauth_next", "")
    returned_state = request.args.get("state")
    code = request.args.get("code")

    oauth_error = request.args.get("error")
    if oauth_error:
        current_app.logger.warning("Google OAuth callback returned error=%s", oauth_error)
        if oauth_error == "access_denied":
            flash(
                "Google Sign-In returned access_denied. If the Google OAuth app is in Testing mode, "
                "ensure your Gmail is added under Test Users in Google Cloud Console, or try email/password login.",
                "warning",
            )
        else:
            flash(f"Google sign-in could not be completed ({oauth_error}).", "warning")
        return redirect(url_for("auth.login", portal=portal))

    if not expected_state or not returned_state or not secrets.compare_digest(expected_state, returned_state) or not code:
        flash("Invalid or expired Google OAuth session state. Please try signing in again.", "danger")
        return redirect(url_for("auth.login", portal=portal))

    client_id = (current_app.config.get("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (current_app.config.get("GOOGLE_CLIENT_SECRET") or "").strip()
    if not client_id or not client_secret:
        flash("Google OAuth credentials are missing on the server.", "danger")
        return redirect(url_for("auth.login", portal=portal))

    try:
        token_data = urllib.parse.urlencode({
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": _google_redirect_uri(),
            "grant_type": "authorization_code",
        }).encode("utf-8")

        token_req = urllib.request.Request(
            "https://oauth2.googleapis.com/token",
            data=token_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(token_req, timeout=10) as resp:
            token_json = json.loads(resp.read().decode("utf-8"))

        access_token = token_json.get("access_token")
        if not access_token:
            raise ValueError("Missing access_token in Google OAuth token response")

        info_req = urllib.request.Request(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        with urllib.request.urlopen(info_req, timeout=10) as resp:
            userinfo = json.loads(resp.read().decode("utf-8"))

        if not userinfo.get("email") or not userinfo.get("email_verified", False):
            flash("Google account email is missing or not verified by Google.", "danger")
            return redirect(url_for("auth.login", portal=portal))

        return _complete_google_login(
            email=userinfo["email"],
            full_name=userinfo.get("name") or userinfo["email"].split("@")[0],
            google_sub=userinfo.get("sub") or "",
            portal=portal,
            provider_label="google",
            next_url=next_url,
        )
    except urllib.error.HTTPError as exc:
        err_code = "oauth_http_error"
        try:
            err_body = json.loads(exc.read().decode("utf-8"))
            err_code = err_body.get("error") or err_code
        except Exception:
            pass
        current_app.logger.warning("Google OAuth token/userinfo HTTP %s (%s)", exc.code, err_code)
        flash(
            f"Google authentication failed ({err_code}). Verify GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, "
            "and that your Authorized Redirect URI matches https://<domain>/auth/google/callback.",
            "danger",
        )
        return redirect(url_for("auth.login", portal=portal))
    except (urllib.error.URLError, ValueError, KeyError) as exc:
        current_app.logger.warning("Google OAuth verification failed: %s", type(exc).__name__)
        flash("Unable to complete Google OAuth verification. Please try again.", "danger")
        return redirect(url_for("auth.login", portal=portal))


@auth_bp.route("/auth/google/demo", methods=["GET", "POST"])
def google_demo():
    if current_user.is_authenticated:
        return redirect(url_for(dashboard_route_for_role(current_user.role)))

    # If live Google OAuth keys are configured, redirect to real Google OAuth
    if (current_app.config.get("GOOGLE_CLIENT_ID") or "").strip() and (
        current_app.config.get("GOOGLE_CLIENT_SECRET") or ""
    ).strip():
        return redirect(url_for("auth.google_login", portal=request.args.get("portal", "student")))

    if not current_app.config.get("ALLOW_GOOGLE_DEMO_LOGIN"):
        abort(403)

    portal = request.args.get("portal", "student").strip().lower()
    if portal not in ("student", "faculty", "admin"):
        portal = "student"

    if request.method == "POST":
        email = (request.form.get("google_email") or "").strip().lower()
        full_name = (request.form.get("google_name") or "").strip()
        chosen_portal = (request.form.get("portal") or portal).strip().lower()
        if chosen_portal not in ("student", "faculty", "admin"):
            chosen_portal = "student"

        if not email or "@" not in email:
            flash("Please enter a valid Google email address.", "danger")
            return redirect(url_for("auth.google_demo", portal=chosen_portal))

        return _complete_google_login(
            email=email,
            full_name=full_name or email.split("@")[0].replace(".", " ").title(),
            google_sub=f"demo-google-{email}",
            portal=chosen_portal,
            provider_label="google-preview",
        )

    demo_accounts = []
    return render_template("auth/google_preview.html", portal=portal, demo_accounts=demo_accounts)
