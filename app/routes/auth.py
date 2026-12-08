"""Sign-in, registration and sign-out."""
from urllib.parse import urlsplit

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User
from ..services import accounts
from ..services.notification_service import audit
from ..utils import validators as v
from .main import home_for

bp = Blueprint("auth", __name__)


def _safe_next(target: str | None) -> str | None:
    """Only follow same-site relative redirects."""
    if not target:
        return None
    parts = urlsplit(target)
    return target if not parts.netloc and not parts.scheme and target.startswith("/") else None


def _remember_device(user: User, trust: bool = False) -> None:
    if user.is_admin:
        return
    label, _ = accounts.describe_user_agent(request.user_agent.string)
    accounts.touch_device(user, accounts.fingerprint_for(g.device_token), label, trust=trust)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))

    errors, email = {}, ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if not email:
            errors["email"] = "Email is required."
        if not password:
            errors["password"] = "Password is required."

        if not errors:
            config = current_app.config
            user = User.query.filter_by(email=email).first()
            if user and user.is_locked():
                errors["form"] = (f"Too many failed attempts. Try again in "
                                  f"{config['LOGIN_LOCK_MINUTES']} minutes.")
            elif user is None or not user.check_password(password):
                if user:
                    user.register_failed_login(config["LOGIN_MAX_FAILURES"], config["LOGIN_LOCK_MINUTES"])
                    db.session.commit()
                errors["form"] = "Incorrect email or password."
            elif not user.is_active_flag:
                errors["form"] = "This account has been deactivated. Contact the bank."
            else:
                user.register_successful_login()
                _remember_device(user)
                db.session.commit()
                login_user(user, remember=bool(request.form.get("remember")))
                return redirect(_safe_next(request.args.get("next")) or home_for(user))

    return render_template("pages/auth/login.html", errors=errors, email=email), (400 if errors else 200)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))

    errors, form = {}, {}
    if request.method == "POST":
        form = request.form
        values, errors = v.collect(
            full_name=v.clean_name(form.get("full_name"), "Full name"),
            email=v.clean_email(form.get("email")),
            phone=v.clean_phone(form.get("phone")),
            home_city=v.clean_choice(form.get("home_city"), accounts.CITIES, "city"),
            password=v.check_password(form.get("password")),
        )
        if not errors.get("password") and form.get("password") != form.get("confirm_password"):
            errors["confirm_password"] = "Passwords do not match."
        if not form.get("terms"):
            errors["terms"] = "Please accept the terms to continue."
        if not errors.get("email") and User.query.filter_by(email=values["email"]).first():
            errors["email"] = "An account with this email already exists."

        if not errors:
            user = accounts.create_customer(values["full_name"], values["email"], values["password"],
                                            values["home_city"], values["phone"])
            # The device used to open the account is the customer's first trusted device.
            _remember_device(user, trust=True)
            audit("customer_registered", f"{user.full_name} opened account {user.account.masked_number}.")
            db.session.commit()
            login_user(user)
            flash(f"Welcome, {user.first_name}. Your account is ready with an opening balance.", "success")
            return redirect(url_for("customer.dashboard"))

    return render_template("pages/auth/register.html", errors=errors, form=form,
                           cities=accounts.CITIES), (400 if errors else 200)


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.landing"))
