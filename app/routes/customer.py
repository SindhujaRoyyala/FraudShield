"""Customer-facing banking pages."""
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from flask_login import current_user, logout_user

from ..extensions import db
from ..models import Beneficiary, Device, Notification, Transaction
from ..services import accounts, listing, pipeline, stats
from ..services.notification_service import audit
from ..utils import validators as v
from ..utils.decorators import customer_required

bp = Blueprint("customer", __name__, url_prefix="/app")


def _own_transaction(reference: str) -> Transaction:
    txn = Transaction.query.filter_by(reference=reference, account_id=current_user.account.id).first()
    if txn is None:
        abort(404)
    return txn


@bp.get("/")
@customer_required
def dashboard():
    pipeline.expire_overdue()
    account = current_user.account
    recent = (Transaction.query.filter_by(account_id=account.id)
              .order_by(Transaction.created_at.desc(), Transaction.id.desc()).limit(6).all())
    pending = (Transaction.query.filter_by(account_id=account.id, status=Transaction.STATUS_PENDING_OTP)
               .order_by(Transaction.created_at.desc()).all())
    alerts = (Notification.query.filter_by(user_id=current_user.id)
              .order_by(Notification.id.desc()).limit(4).all())
    return render_template("pages/customer/dashboard.html", account=account, recent=recent,
                           pending=pending, alerts=alerts, summary=stats.customer_summary(account))


@bp.get("/send")
@customer_required
def send():
    beneficiaries = (Beneficiary.query.filter_by(user_id=current_user.id)
                     .order_by(Beneficiary.name).all())
    return render_template(
        "pages/customer/send.html", account=current_user.account, beneficiaries=beneficiaries,
        cities=accounts.CITIES, banks=accounts.BANKS,
        selected=request.args.get("to", type=int), resume=request.args.get("resume", ""),
    )


@bp.get("/transactions")
@customer_required
def transactions():
    pipeline.expire_overdue()
    filters = listing.read_filters(request.args)
    query = listing.apply_filters(
        Transaction.query.filter_by(account_id=current_user.account.id), filters)
    return render_template(
        "pages/customer/transactions.html", page=listing.paginate(query, request.args.get("page")),
        filters=filters, status_filters=listing.STATUS_FILTERS,
        active_filters=listing.active_filter_count(filters),
    )


@bp.get("/transactions/<reference>")
@customer_required
def transaction_detail(reference):
    pipeline.expire_overdue()
    txn = _own_transaction(reference)
    notes = (Notification.query.filter_by(transaction_id=txn.id, user_id=current_user.id)
             .order_by(Notification.id).all())
    return render_template("pages/customer/transaction_detail.html", txn=txn, notes=notes)


@bp.get("/notifications")
@customer_required
def notifications():
    kind = request.args.get("kind", "")
    query = Notification.query.filter_by(user_id=current_user.id)
    if kind in (Notification.KIND_FRAUD_ALERT, Notification.KIND_OTP, Notification.KIND_APPROVED,
                Notification.KIND_BLOCKED):
        query = query.filter_by(kind=kind)
    else:
        kind = ""
    page = listing.paginate(query.order_by(Notification.id.desc()), request.args.get("page"))
    return render_template("pages/customer/notifications.html", page=page, kind=kind)


@bp.get("/beneficiaries")
@customer_required
def beneficiaries():
    items = Beneficiary.query.filter_by(user_id=current_user.id).order_by(Beneficiary.name).all()
    return render_template("pages/customer/beneficiaries.html", beneficiaries=items,
                           banks=accounts.BANKS)


@bp.route("/profile", methods=["GET", "POST"])
@customer_required
def profile():
    errors, section = {}, request.form.get("section", "")
    if request.method == "POST" and section == "details":
        values, errors = v.collect(
            full_name=v.clean_name(request.form.get("full_name"), "Full name"),
            phone=v.clean_phone(request.form.get("phone")),
            home_city=v.clean_choice(request.form.get("home_city"), accounts.CITIES, "city"),
        )
        if not errors:
            current_user.full_name = values["full_name"]
            current_user.phone = values["phone"]
            current_user.account.home_city = values["home_city"]
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("customer.profile"))
    elif request.method == "POST" and section == "password":
        if not current_user.check_password(request.form.get("current_password") or ""):
            errors["current_password"] = "Current password is incorrect."
        _, password_error = v.check_password(request.form.get("new_password"))
        if password_error:
            errors["new_password"] = password_error
        elif request.form.get("new_password") != request.form.get("confirm_password"):
            errors["confirm_password"] = "Passwords do not match."
        if not errors:
            current_user.set_password(request.form["new_password"])
            db.session.commit()
            flash("Password changed.", "success")
            return redirect(url_for("customer.profile"))
    elif request.method == "POST" and section == "pin":
        has_pin = current_user.has_transaction_pin
        if has_pin:
            if current_user.is_pin_locked():
                errors["current_pin"] = (
                    f"Too many wrong PIN attempts. Try again in "
                    f"{current_app.config['PIN_LOCK_MINUTES']} minutes."
                )
            else:
                current_pin = (request.form.get("current_pin") or "").strip()
                if not current_user.check_transaction_pin(current_pin):
                    left = current_user.register_failed_pin(
                        current_app.config["PIN_MAX_FAILURES"], current_app.config["PIN_LOCK_MINUTES"]
                    )
                    db.session.commit()
                    errors["current_pin"] = (
                        f"Too many wrong attempts. PIN locked for {current_app.config['PIN_LOCK_MINUTES']} minutes."
                        if left == 0 else f"Current PIN is incorrect ({left} attempts left)."
                    )
        elif not current_user.check_password(request.form.get("pin_password") or ""):
            errors["pin_password"] = "Account password is incorrect."

        new_pin, pin_error = v.clean_pin(request.form.get("new_pin"), "New PIN")
        if pin_error:
            errors["new_pin"] = pin_error
        elif (request.form.get("confirm_pin") or "").strip() != new_pin:
            errors["confirm_pin"] = "PINs do not match."
        elif has_pin and not errors.get("current_pin") and new_pin == (request.form.get("current_pin") or "").strip():
            errors["new_pin"] = "New PIN must be different from your current PIN."

        if not errors:
            current_user.set_transaction_pin(new_pin)
            audit(
                "pin_changed" if has_pin else "pin_set",
                f"{current_user.full_name} {'updated' if has_pin else 'enabled'} their 4-digit transaction PIN.",
                actor=current_user,
            )
            db.session.commit()
            flash("Transaction PIN updated." if has_pin else "4-digit Transaction PIN enabled.", "success")
            return redirect(url_for("customer.profile") + "#pin")
    elif request.method == "POST" and section == "pin_disable":
        if not current_user.check_password(request.form.get("disable_pin_password") or ""):
            errors["disable_pin_password"] = "Password is incorrect."
        elif current_user.has_transaction_pin:
            current_user.clear_transaction_pin()
            audit("pin_disabled", f"{current_user.full_name} turned off their transaction PIN.",
                  "warning", current_user)
            db.session.commit()
            flash("Transaction PIN turned off.", "info")
            return redirect(url_for("customer.profile") + "#pin")
    elif request.method == "POST" and section == "close":
        if not current_user.check_password(request.form.get("close_password") or ""):
            errors["close_password"] = "Password is incorrect."
        else:
            user = current_user._get_current_object()
            logout_user()
            db.session.delete(user)
            db.session.commit()
            flash("Your account and its data have been deleted.", "info")
            return redirect(url_for("main.landing"))

    devices = (Device.query.filter_by(user_id=current_user.id)
               .order_by(Device.last_seen_at.desc()).all())
    return render_template(
        "pages/customer/profile.html", errors=errors, section=section, devices=devices,
        cities=accounts.CITIES,
        current_fingerprint=accounts.fingerprint_for(g.device_token),
    ), (400 if errors else 200)
