"""The end-to-end fraud detection and prevention workflow.

    submit()  -> row stored as ``queued`` -> published to the transactions topic
    consumer  -> features -> Random Forest -> decision
        non-fraud   -> approve (funds move)                      -> ``approved``
        suspicious  -> fraud alert -> pause -> OTP challenge     -> ``pending_otp``
            correct OTP                                          -> ``approved``
            wrong ×N / expired OTP                               -> ``blocked``
    every outcome is persisted and published to the decisions topic.
"""
import logging
import secrets
import threading

from flask import current_app

from ..extensions import db
from ..models import Account, Device, Notification, OtpChallenge, Transaction
from ..utils.formatting import money
from ..utils.timeutil import iso, utcnow
from . import fraud_model, otp_service
from .features import build_raw_features, risk_indicators
from .notification_service import audit, notify

log = logging.getLogger(__name__)


class TransactionRejected(ValueError):
    """The request failed a business rule before entering the stream."""


class StreamUnavailable(TransactionRejected):
    """Apache Kafka could not accept the message, so the payment was not streamed."""


def _broker():
    return current_app.extensions["broker"]


def new_reference() -> str:
    return f"FS{utcnow():%y%m%d}{secrets.token_hex(4).upper()}"


# --------------------------------------------------------------------------- submit
def submit(account: Account, *, counterparty_name: str, counterparty_account: str, amount: float,
           txn_type: str = "transfer", channel: str = "web", city: str | None = None,
           device_fingerprint: str | None = None, note: str | None = None, beneficiary=None,
           source: str = "app", sim_is_fraud: bool | None = None) -> Transaction:
    """Validate, persist and publish a transaction to the real-time stream."""
    config = current_app.config
    amount = round(float(amount), 2)
    if amount <= 0:
        raise TransactionRejected("Amount must be greater than zero.")
    if amount > config["MAX_TRANSACTION_AMOUNT"]:
        raise TransactionRejected(
            f"Amount exceeds the per-transaction limit of {money(config['MAX_TRANSACTION_AMOUNT'])}."
        )
    if amount > account.balance:
        raise TransactionRejected("Insufficient balance for this transaction.")
    if counterparty_account == account.account_number:
        raise TransactionRejected("You cannot send money to your own account.")
    if txn_type not in Transaction.TYPES or channel not in Transaction.CHANNELS:
        raise TransactionRejected("Unsupported transaction type or channel.")

    txn = Transaction(
        reference=new_reference(),
        account_id=account.id,
        beneficiary_id=beneficiary.id if beneficiary else None,
        counterparty_name=counterparty_name,
        counterparty_account=counterparty_account,
        amount=amount,
        txn_type=txn_type,
        channel=channel,
        city=city or account.home_city,
        device_fingerprint=device_fingerprint,
        note=note or None,
        source=source,
        sim_is_fraud=sim_is_fraud,
    )
    db.session.add(txn)
    db.session.commit()

    message = {
        "reference": txn.reference,
        "account": account.account_number,
        "amount": txn.amount,
        "txn_type": txn.txn_type,
        "channel": txn.channel,
        "city": txn.city,
        "created_at": iso(txn.created_at),
    }
    try:
        delivery = _broker().publish(config["TOPIC_TRANSACTIONS"], account.account_number, message)
        Transaction.query.filter_by(id=txn.id).update(
            {"stream_backend": delivery.backend, "stream_partition": delivery.partition,
             "stream_offset": delivery.offset}
        )
        db.session.commit()
    except Exception as exc:  # Kafka is the only backend: fail the payment, never score inline
        log.exception("Kafka publish failed for %s", txn.reference)
        db.session.rollback()
        Transaction.query.filter_by(id=txn.id).update({
            "status": Transaction.STATUS_FAILED,
            "decision_reason": "Payment stream unavailable — the transaction was not processed",
            "completed_at": utcnow(),
            "processed_at": utcnow(),
        })
        audit(
            "stream_unavailable",
            f"Kafka publish failed for {txn.reference}; the transaction was not processed.",
            "danger",
        )
        db.session.commit()
        raise StreamUnavailable(
            "The payment stream is temporarily unavailable. Nothing was debited — please try again."
        ) from exc
    db.session.refresh(txn)
    return txn


# -------------------------------------------------------------------------- consume
def handle_message(app, message: dict) -> None:
    """Consumer entry point (runs on the broker's consumer thread)."""
    with app.app_context():
        try:
            process(message["reference"])
        except Exception:
            db.session.rollback()
            raise
        finally:
            db.session.remove()


def process(reference: str) -> None:
    """Score one queued transaction and act on the prediction."""
    txn = Transaction.query.filter_by(reference=reference).first()
    if txn is None or txn.status != Transaction.STATUS_QUEUED:
        return  # unknown or already handled (at-least-once delivery makes this normal)

    raw = build_raw_features(txn)
    try:
        probability, threshold, run = fraud_model.score(raw)
    except fraud_model.ModelUnavailable as exc:
        _finish(txn, Transaction.STATUS_FAILED, str(exc))
        audit("model_unavailable", f"{txn.reference} could not be scored: {exc}", "danger")
        db.session.commit()
        return

    txn.features = raw
    txn.fraud_probability = round(probability, 4)
    txn.threshold = threshold
    txn.model_run_id = run.id
    txn.processed_at = utcnow()
    txn.risk_factors = risk_indicators(raw, txn.city, txn.account.home_city)

    if probability >= threshold:
        txn.prediction = Transaction.PREDICTION_FRAUD
        _flag_suspicious(txn)
    else:
        txn.prediction = Transaction.PREDICTION_LEGIT
        _approve(txn, "Predicted non-fraud — approved automatically")
    db.session.commit()
    _publish_decision(txn)


def _flag_suspicious(txn: Transaction) -> None:
    """Alert the customer first, then pause the transaction behind an OTP."""
    user = txn.account.user
    config = current_app.config
    reasons = "; ".join(txn.risk_factors[:3]) or "Unusual pattern for this account"
    notify(
        user, Notification.KIND_FRAUD_ALERT, "Suspicious transaction detected",
        f"{money(txn.amount)} to {txn.counterparty_name} ({txn.reference}) was flagged and paused. "
        f"Why: {reasons}.",
        txn,
    )

    txn.status = Transaction.STATUS_PENDING_OTP
    txn.verification_status = Transaction.VERIFY_PENDING
    txn.decision_reason = "Predicted suspicious — paused for OTP verification"
    challenge, code = otp_service.issue(txn)

    minutes = max(config["OTP_TTL_SECONDS"] // 60, 1)
    message = (
        f"Your {otp_service.CODE_PHRASE}{code}. It confirms {money(txn.amount)} to "
        f"{txn.counterparty_name} and expires in {minutes} min. Never share this code."
    )
    if challenge.delivery_channel == "email":
        notify(
            user, Notification.KIND_OTP, "Verification code sent",
            f"A verification code for {txn.reference} was e-mailed to {user.email}.",
            txn, email_body=message,
        )
    else:
        notify(user, Notification.KIND_OTP, "Verification code", message, txn)
    audit(
        "fraud_flagged",
        f"{txn.reference} · {money(txn.amount)} flagged at risk {txn.fraud_probability:.0%}; OTP issued.",
        "warning",
    )


def _approve(txn: Transaction, reason: str) -> None:
    account = txn.account
    if account.balance < txn.amount:
        _finish(txn, Transaction.STATUS_FAILED, "Insufficient balance at settlement")
        return
    account.balance = round(account.balance - txn.amount, 2)
    recipient = Account.query.filter_by(account_number=txn.counterparty_account).first()
    if recipient is not None:
        recipient.balance = round(recipient.balance + txn.amount, 2)
    if txn.beneficiary is not None:
        txn.beneficiary.is_verified = True
    if txn.device_fingerprint:
        Device.query.filter_by(
            user_id=account.user_id, fingerprint=txn.device_fingerprint
        ).update({"is_trusted": True})
    _finish(txn, Transaction.STATUS_APPROVED, reason)


def _block(txn: Transaction, reason: str, verification_status: str) -> None:
    txn.verification_status = verification_status
    _finish(txn, Transaction.STATUS_BLOCKED, reason)
    notify(
        txn.account.user, Notification.KIND_BLOCKED, "Transaction blocked",
        f"{money(txn.amount)} to {txn.counterparty_name} ({txn.reference}) was blocked. "
        f"{reason}. No money left your account.",
        txn,
    )
    audit("transaction_blocked", f"{txn.reference} · {money(txn.amount)} blocked — {reason}.", "danger")


def _finish(txn: Transaction, status: str, reason: str) -> None:
    txn.status = status
    txn.decision_reason = reason
    txn.completed_at = utcnow()
    txn.processed_at = txn.processed_at or txn.completed_at


def _publish_decision(txn: Transaction) -> None:
    try:
        _broker().publish(
            current_app.config["TOPIC_DECISIONS"],
            txn.reference,
            {"reference": txn.reference, "status": txn.status, "prediction": txn.prediction,
             "fraud_probability": txn.fraud_probability,
             "verification_status": txn.verification_status, "at": iso(utcnow())},
        )
    except Exception:  # the decision is already durable in SQLite
        log.warning("Could not publish decision event for %s", txn.reference, exc_info=True)


# --------------------------------------------------------------------- verification
def verify_otp(txn: Transaction, code: str) -> str:
    """Apply a customer's OTP attempt; returns an ``otp_service.RESULT_*`` value."""
    if txn.status != Transaction.STATUS_PENDING_OTP:
        return otp_service.RESULT_NO_CHALLENGE
    result = otp_service.check(txn, code)

    if result == otp_service.RESULT_VERIFIED:
        txn.verification_status = Transaction.VERIFY_VERIFIED
        _approve(txn, "OTP verified by customer — approved")
        if txn.status == Transaction.STATUS_APPROVED:
            notify(
                txn.account.user, Notification.KIND_APPROVED, "Transaction approved",
                f"{money(txn.amount)} to {txn.counterparty_name} ({txn.reference}) was verified "
                "and completed.",
                txn,
            )
            audit("otp_verified", f"{txn.reference} verified by OTP and approved.", "success")
    elif result == otp_service.RESULT_FAILED:
        _block(txn, "OTP verification failed", Transaction.VERIFY_FAILED)
    elif result == otp_service.RESULT_EXPIRED:
        _block(txn, "OTP expired before verification", Transaction.VERIFY_EXPIRED)

    db.session.commit()
    if txn.is_final:
        _publish_decision(txn)
    return result


def cancel_pending(txn: Transaction, actor=None) -> bool:
    """Customer says "this wasn't me" (or an admin intervenes): block immediately."""
    if txn.status != Transaction.STATUS_PENDING_OTP:
        return False
    challenge = txn.active_challenge
    if challenge and challenge.status == OtpChallenge.STATUS_PENDING:
        otp_service.expire(challenge)
        challenge.status = OtpChallenge.STATUS_FAILED
    who = "an administrator" if actor is not None and actor.is_admin else "the customer"
    _block(txn, f"Rejected by {who}", Transaction.VERIFY_FAILED)
    db.session.commit()
    _publish_decision(txn)
    return True


def expire_overdue() -> int:
    """Block every paused transaction whose OTP window has closed."""
    overdue = (
        OtpChallenge.query.filter(
            OtpChallenge.status == OtpChallenge.STATUS_PENDING, OtpChallenge.expires_at <= utcnow()
        )
        .limit(200)
        .all()
    )
    blocked = []
    for challenge in overdue:
        otp_service.expire(challenge)
        txn = challenge.transaction
        if txn.status == Transaction.STATUS_PENDING_OTP:
            _block(txn, "OTP expired before verification", Transaction.VERIFY_EXPIRED)
            blocked.append(txn)
    if overdue:
        db.session.commit()
    for txn in blocked:
        _publish_decision(txn)
    return len(blocked)


def start_expiry_sweeper(app, interval: float = 2.0) -> None:
    """Background thread that enforces OTP expiry even when nobody is looking."""

    def loop():
        stop = app.extensions["stream_stop"]
        while not stop.wait(interval):
            with app.app_context():
                try:
                    expire_overdue()
                except Exception:
                    db.session.rollback()
                    log.exception("OTP expiry sweep failed")
                finally:
                    db.session.remove()

    threading.Thread(target=loop, name="otp-expiry-sweeper", daemon=True).start()
