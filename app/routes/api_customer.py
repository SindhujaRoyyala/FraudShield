"""JSON API used by the banking app (transactions, OTP, notifications, payees)."""
from flask import Blueprint, current_app, g, jsonify, request
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Beneficiary, Device, Notification, Transaction
from ..services import accounts, otp_service, pipeline
from ..services.notification_service import audit
from ..utils import validators as v
from ..utils.decorators import api_customer_required, api_login_required
from ..utils.errors import ApiError

bp = Blueprint("api_customer", __name__, url_prefix="/api")

APP_TXN_TYPES = ("transfer", "bill_payment", "merchant_payment")


def _payload() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Send a JSON object.", 400)
    return data


def _visible_transaction(reference: str) -> Transaction:
    """A customer sees only their own transactions; an admin sees all."""
    txn = Transaction.query.filter_by(reference=reference).first()
    if txn is None or (not current_user.is_admin and txn.account_id != current_user.account.id):
        raise ApiError("Transaction not found.", 404)
    return txn


def _own_beneficiary(beneficiary_id: int) -> Beneficiary:
    beneficiary = Beneficiary.query.filter_by(id=beneficiary_id, user_id=current_user.id).first()
    if beneficiary is None:
        raise ApiError("Beneficiary not found.", 404)
    return beneficiary


# ------------------------------------------------------------------ transactions
@bp.post("/transactions")
@api_customer_required
def create_transaction():
    data = _payload()
    account = current_user.account
    values, errors = v.collect(
        amount=v.clean_amount(data.get("amount")),
        txn_type=v.clean_choice(data.get("txn_type"), APP_TXN_TYPES, "transaction type"),
        city=v.clean_choice(data.get("city") or account.home_city, accounts.CITIES, "city"),
        note=v.clean_text(data.get("note"), "Note", 1, 140, required=False),
    )
    beneficiary = None
    try:
        beneficiary = _own_beneficiary(int(data.get("beneficiary_id")))
    except (TypeError, ValueError, ApiError):
        errors["beneficiary_id"] = "Choose a beneficiary."
    if errors:
        raise ApiError("Please correct the highlighted fields.", 422, errors)

    if current_user.has_transaction_pin:
        if current_user.is_pin_locked():
            mins = current_app.config["PIN_LOCK_MINUTES"]
            raise ApiError(f"Too many wrong PIN attempts. Try again in {mins} minutes.", 429,
                           {"pin": f"PIN locked for {mins} minutes."})
        pin, pin_error = v.clean_pin(data.get("pin"), "Transaction PIN")
        if pin_error:
            raise ApiError(pin_error, 422, {"pin": pin_error})
        if not current_user.check_transaction_pin(pin):
            left = current_user.register_failed_pin(
                current_app.config["PIN_MAX_FAILURES"], current_app.config["PIN_LOCK_MINUTES"]
            )
            audit("pin_failed", f"Incorrect transaction PIN entered for {current_user.full_name}.",
                  "warning", current_user)
            db.session.commit()
            if left == 0:
                mins = current_app.config["PIN_LOCK_MINUTES"]
                msg = f"Too many wrong PIN attempts. Locked for {mins} minutes."
                raise ApiError(msg, 429, {"pin": msg})
            msg = f"Incorrect Transaction PIN ({left} attempts left)."
            raise ApiError(msg, 422, {"pin": msg})
        current_user.register_successful_pin()

    label, channel = accounts.describe_user_agent(request.user_agent.string)
    fingerprint = accounts.fingerprint_for(g.device_token)
    accounts.touch_device(current_user, fingerprint, label)
    db.session.commit()
    try:
        txn = pipeline.submit(
            account, counterparty_name=beneficiary.name,
            counterparty_account=beneficiary.account_number, amount=values["amount"],
            txn_type=values["txn_type"], channel=channel, city=values["city"],
            device_fingerprint=fingerprint, note=values["note"], beneficiary=beneficiary,
        )
    except pipeline.StreamUnavailable as exc:
        raise ApiError(str(exc), 503) from exc
    except pipeline.TransactionRejected as exc:
        raise ApiError(str(exc), 422, {"amount": str(exc)}) from exc
    return jsonify(transaction=txn.to_dict()), 202


@bp.get("/transactions/<reference>")
@api_login_required
def transaction_status(reference):
    pipeline.expire_overdue()
    txn = _visible_transaction(reference)
    body = {"transaction": txn.to_dict(include_owner=current_user.is_admin,
                                       include_features=current_user.is_admin)}
    if not current_user.is_admin:
        body["balance"] = round(current_user.account.balance, 2)
        # In-app delivery: surface the still-valid OTP message like an incoming SMS.
        if txn.status == Transaction.STATUS_PENDING_OTP:
            note = (Notification.query.filter_by(transaction_id=txn.id, kind=Notification.KIND_OTP)
                    .order_by(Notification.id.desc()).first())
            body["otp_message"] = note.body if note else None
    return jsonify(body)


@bp.post("/transactions/<reference>/verify")
@api_customer_required
def verify_transaction(reference):
    txn = _visible_transaction(reference)
    code = str(_payload().get("code", "")).strip()
    if not (code.isdigit() and len(code) == 6):
        raise ApiError("Enter the 6-digit code.", 422, {"code": "Enter the 6-digit code."})

    result = pipeline.verify_otp(txn, code)
    messages = {
        otp_service.RESULT_VERIFIED: "Verified. Your transaction is complete.",
        otp_service.RESULT_WRONG: "That code is incorrect.",
        otp_service.RESULT_FAILED: "Too many incorrect codes. The transaction was blocked.",
        otp_service.RESULT_EXPIRED: "The code expired. The transaction was blocked.",
        otp_service.RESULT_NO_CHALLENGE: "This transaction is not waiting for verification.",
    }
    status = 409 if result == otp_service.RESULT_NO_CHALLENGE else 200
    return jsonify(result=result, message=messages[result], transaction=txn.to_dict(),
                   balance=round(current_user.account.balance, 2)), status


@bp.post("/transactions/<reference>/reject")
@api_customer_required
def reject_transaction(reference):
    txn = _visible_transaction(reference)
    if not pipeline.cancel_pending(txn, actor=current_user):
        raise ApiError("This transaction is not waiting for verification.", 409)
    return jsonify(message="Transaction blocked. No money left your account.",
                   transaction=txn.to_dict())


# ----------------------------------------------------------------- notifications
@bp.get("/notifications")
@api_customer_required
def list_notifications():
    after = request.args.get("after", 0, type=int)
    query = Notification.query.filter_by(user_id=current_user.id)
    fresh = query.filter(Notification.id > after).order_by(Notification.id.desc()).limit(10).all()
    return jsonify(
        notifications=[n.to_dict() for n in fresh],
        unread=query.filter_by(is_read=False).count(),
        latest_id=max([n.id for n in fresh], default=after),
    )


@bp.patch("/notifications/<int:notification_id>")
@api_customer_required
def mark_notification(notification_id):
    note = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first()
    if note is None:
        raise ApiError("Notification not found.", 404)
    note.is_read = bool(_payload().get("is_read", True))
    db.session.commit()
    return jsonify(notification=note.to_dict())


@bp.post("/notifications/read-all")
@api_customer_required
def mark_all_notifications():
    updated = Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True})
    db.session.commit()
    return jsonify(updated=updated, unread=0)


@bp.delete("/notifications/<int:notification_id>")
@api_customer_required
def delete_notification(notification_id):
    deleted = Notification.query.filter_by(id=notification_id, user_id=current_user.id).delete()
    db.session.commit()
    if not deleted:
        raise ApiError("Notification not found.", 404)
    return "", 204


# ----------------------------------------------------------------- beneficiaries
def _beneficiary_fields(data: dict):
    values, errors = v.collect(
        name=v.clean_text(data.get("name"), "Name", 2, 120),
        account_number=v.clean_account_number(data.get("account_number")),
        bank_name=v.clean_choice(data.get("bank_name"), accounts.BANKS, "bank"),
        nickname=v.clean_text(data.get("nickname"), "Nickname", 1, 40, required=False),
    )
    if not errors and values["account_number"] == current_user.account.account_number:
        errors["account_number"] = "You cannot add your own account."
    return values, errors


@bp.get("/beneficiaries")
@api_customer_required
def list_beneficiaries():
    items = Beneficiary.query.filter_by(user_id=current_user.id).order_by(Beneficiary.name).all()
    return jsonify(beneficiaries=[b.to_dict() for b in items])


@bp.post("/beneficiaries")
@api_customer_required
def create_beneficiary():
    values, errors = _beneficiary_fields(_payload())
    if errors:
        raise ApiError("Please correct the highlighted fields.", 422, errors)
    beneficiary = accounts.add_beneficiary(current_user, **values)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ApiError("This account is already saved.", 409,
                       {"account_number": "You already saved a beneficiary with this account number."})
    return jsonify(beneficiary=beneficiary.to_dict(), message="Beneficiary added."), 201


@bp.put("/beneficiaries/<int:beneficiary_id>")
@api_customer_required
def update_beneficiary(beneficiary_id):
    beneficiary = _own_beneficiary(beneficiary_id)
    values, errors = _beneficiary_fields(_payload())
    if errors:
        raise ApiError("Please correct the highlighted fields.", 422, errors)
    if values["account_number"] != beneficiary.account_number:
        beneficiary.is_verified = False  # a changed account is a new payee as far as risk goes
    beneficiary.name, beneficiary.account_number = values["name"], values["account_number"]
    beneficiary.bank_name, beneficiary.nickname = values["bank_name"], values["nickname"]
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ApiError("This account is already saved.", 409,
                       {"account_number": "You already saved a beneficiary with this account number."})
    return jsonify(beneficiary=beneficiary.to_dict(), message="Beneficiary updated.")


@bp.delete("/beneficiaries/<int:beneficiary_id>")
@api_customer_required
def delete_beneficiary(beneficiary_id):
    db.session.delete(_own_beneficiary(beneficiary_id))
    db.session.commit()
    return "", 204


# ----------------------------------------------------------------------- devices
@bp.delete("/devices/<int:device_id>")
@api_customer_required
def forget_device(device_id):
    device = Device.query.filter_by(id=device_id, user_id=current_user.id).first()
    if device is None:
        raise ApiError("Device not found.", 404)
    db.session.delete(device)
    db.session.commit()
    return "", 204
