from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, EqualTo, Length, NumberRange, Optional

from config import Config


class LoginForm(FlaskForm):
    email = StringField(
        "Campus Email",
        validators=[DataRequired(message="Email is required."), Email(message="Enter a valid email address.")],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password is required.")],
    )
    remember = BooleanField("Keep me signed in")


class RegisterForm(FlaskForm):
    role = SelectField(
        "Account Role",
        choices=[
            ("student", "Student"),
            ("faculty", "Faculty Member"),
            ("admin", "Administrator"),
        ],
        default="student",
        validators=[DataRequired()],
    )
    full_name = StringField(
        "Full Name",
        validators=[DataRequired(message="Full name is required."), Length(min=2, max=120)],
    )
    email = StringField(
        "Institutional Email",
        validators=[DataRequired(message="Email is required."), Email(message="Enter a valid email address."), Length(max=150)],
    )
    campus_id_number = StringField(
        "Roll No / Employee ID",
        validators=[Optional(), Length(max=40)],
    )
    department_or_course = StringField(
        "Department / Program",
        validators=[Optional(), Length(max=120)],
    )
    phone = StringField(
        "Phone Number",
        validators=[Optional(), Length(max=25)],
    )
    admin_invite_code = PasswordField(
        "Admin Authorization Code",
        validators=[Optional(), Length(max=128)],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, message="Password must be at least 8 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )

    def validate(self, extra_validators=None):
        ok = super().validate(extra_validators=extra_validators)
        if self.role.data in ("student", "faculty"):
            cid = (self.campus_id_number.data or "").strip()
            dept = (self.department_or_course.data or "").strip()
            if len(cid) < 3:
                self.campus_id_number.errors.append("Campus ID / Roll Number must be at least 3 characters.")
                ok = False
            if len(dept) < 2:
                self.department_or_course.errors.append("Department or program is required.")
                ok = False
        elif self.role.data == "admin":
            code = (self.admin_invite_code.data or "").strip()
            if not code:
                self.admin_invite_code.errors.append("Admin Authorization Code is required.")
                ok = False
        return ok


class ProfileForm(FlaskForm):
    full_name = StringField(
        "Full Name",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    department_or_course = StringField(
        "Department / Program",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    campus_id_number = StringField(
        "Roll No / Employee ID",
        validators=[Optional(), Length(max=40)],
    )
    phone = StringField(
        "Phone Number",
        validators=[Optional(), Length(max=25)],
    )
    current_password = PasswordField("Current Password", validators=[Optional()])
    new_password = PasswordField(
        "New Password",
        validators=[Optional(), Length(min=8, message="New password must be at least 8 characters.")],
    )
    confirm_new_password = PasswordField(
        "Confirm New Password",
        validators=[EqualTo("new_password", message="New passwords must match.")],
    )


class ComplaintForm(FlaskForm):
    title = StringField(
        "Complaint Title",
        validators=[DataRequired(message="Please provide a concise title."), Length(min=5, max=160)],
    )
    category = SelectField(
        "Category",
        choices=[(c, c) for c in Config.COMPLAINT_CATEGORIES],
        validators=[DataRequired()],
    )
    location = SelectField(
        "Campus Building / Location",
        choices=[(b, b) for b in Config.CAMPUS_BUILDINGS],
        validators=[DataRequired()],
    )
    priority = SelectField(
        "Priority",
        choices=[(p, p) for p in Config.COMPLAINT_PRIORITIES],
        default="Medium",
        validators=[DataRequired()],
    )
    description = TextAreaField(
        "Detailed Description",
        validators=[
            DataRequired(message="Please describe the problem in detail."),
            Length(min=15, max=3000, message="Description must be between 15 and 3000 characters."),
        ],
    )
    image = FileField(
        "Attach Photo or PDF Evidence (Optional)",
        validators=[
            Optional(),
            FileAllowed(
                list(Config.ALLOWED_EXTENSIONS),
                "Only PNG, JPG, JPEG, WEBP, GIF images and PDF attachments are allowed.",
            ),
        ],
    )


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Institutional Email",
        validators=[DataRequired(message="Email is required."), Email(message="Enter a valid email address.")],
    )
    campus_id_number = StringField(
        "Roll No / Employee ID",
        validators=[DataRequired(message="Campus ID is required to verify ownership.")],
    )


class ResetPasswordForm(FlaskForm):
    password = PasswordField(
        "New Password",
        validators=[DataRequired(), Length(min=8, message="Password must be at least 8 characters.")],
    )
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )


class FeedbackForm(FlaskForm):
    rating = SelectField(
        "Resolution Satisfaction",
        choices=[
            (5, "5 ★ — Excellent & Fast"),
            (4, "4 ★ — Good"),
            (3, "3 ★ — Satisfactory"),
            (2, "2 ★ — Needs Improvement"),
            (1, "1 ★ — Unsatisfactory"),
        ],
        coerce=int,
        validators=[DataRequired()],
    )
    comment = TextAreaField(
        "Feedback Comment (Optional)",
        validators=[Optional(), Length(max=500)],
    )


class ReopenComplaintForm(FlaskForm):
    reason = TextAreaField(
        "Reason for Reopening",
        validators=[
            DataRequired(message="Please explain why the issue needs to be reopened."),
            Length(min=8, max=500),
        ],
    )


class AdminComplaintUpdateForm(FlaskForm):
    status = SelectField(
        "Status",
        choices=[(s, s) for s in Config.COMPLAINT_STATUSES],
        validators=[DataRequired()],
    )
    priority = SelectField(
        "Priority",
        choices=[(p, p) for p in Config.COMPLAINT_PRIORITIES],
        validators=[DataRequired()],
    )
    department_id = SelectField(
        "Assigned Department",
        coerce=int,
        validators=[Optional()],
    )
    assigned_faculty_id = SelectField(
        "Assign Faculty Member",
        coerce=int,
        validators=[Optional()],
    )
    resolution_remarks = TextAreaField(
        "Official Remarks / Resolution Notes",
        validators=[Optional(), Length(max=2000)],
    )


class DepartmentForm(FlaskForm):
    name = StringField("Department Name", validators=[DataRequired(), Length(min=3, max=120)])
    code = StringField("Code", validators=[DataRequired(), Length(min=2, max=20)])
    head_name = StringField("Department Head", validators=[DataRequired(), Length(min=2, max=120)])
    contact_email = StringField("Contact Email", validators=[DataRequired(), Email(), Length(max=150)])
    sla_hours = IntegerField("SLA Target (Hours)", validators=[DataRequired(), NumberRange(min=1, max=720)])
    description = TextAreaField("Scope / Description", validators=[Optional(), Length(max=255)])
