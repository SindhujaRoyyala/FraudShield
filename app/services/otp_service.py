"""OTP challenges for suspicious transactions."""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from flask import current_app

from ..extensions import db
from ..models import Notification, OtpChallenge
from ..utils.timeutil import utcnow

RESULT_VERIFIED = "verified"
RESULT_WRONG = "wrong"
RESULT_FAILED = "failed"      # attempts exhausted
RESULT_EXPIRED = "expired"
RESULT_NO_CHALLENGE = "no_challenge"

CODE_PHRASE = "verification code is "
_CODE_IN_TEXT = re.compile(rf"(?<={CODE_PHRASE})\d+")


def read_code(text: str) -> str | None:
    """Pull the code out of a delivered OTP message (what a customer does by eye)."""
    match = _CODE_IN_TEXT.search(text)
    return match.group(0) if match else None


def _digest(reference: str, code: str) -> str:
    key = current_app.config["SECRET_KEY"].encode("utf-8")
    return hmac.new(key, f"{reference}:{code}".encode("utf-8"), hashlib.sha256).hexdigest()


def issue(transaction) -> tuple[OtpChallenge, str]:
    """Create a challenge and return it with the plaintext code (for delivery only)."""
    config = current_app.config
    code = "".join(secrets.choice("0123456789") for _ in range(config["OTP_LENGTH"]))
    challenge = OtpChallenge(
        transaction_id=transaction.id,
        code_hash=_digest(transaction.reference, code),
        max_attempts=config["OTP_MAX_ATTEMPTS"],
        delivery_channel=config["OTP_DELIVERY"],
        expires_at=utcnow() + timedelta(seconds=config["OTP_TTL_SECONDS"]),
    )
    db.session.add(challenge)
    return challenge, code


def check(transaction, code: str) -> str:
    """Check ``code`` against the transaction's pending challenge and update its state."""
    challenge = transaction.active_challenge
    if challenge is None or challenge.status != OtpChallenge.STATUS_PENDING:
        return RESULT_NO_CHALLENGE
    if challenge.expires_at <= utcnow():
        _resolve(challenge, OtpChallenge.STATUS_EXPIRED)
        return RESULT_EXPIRED

    challenge.attempts += 1
    if hmac.compare_digest(challenge.code_hash, _digest(transaction.reference, code)):
        _resolve(challenge, OtpChallenge.STATUS_VERIFIED)
        return RESULT_VERIFIED
    if challenge.attempts >= challenge.max_attempts:
        _resolve(challenge, OtpChallenge.STATUS_FAILED)
        return RESULT_FAILED
    return RESULT_WRONG


def expire(challenge: OtpChallenge) -> None:
    _resolve(challenge, OtpChallenge.STATUS_EXPIRED)


def _resolve(challenge: OtpChallenge, status: str) -> None:
    challenge.status = status
    challenge.resolved_at = utcnow()
    # A used or dead code has no business staying readable in the inbox.
    for note in Notification.query.filter_by(
        transaction_id=challenge.transaction_id, kind=Notification.KIND_OTP
    ):
        note.body = _CODE_IN_TEXT.sub("••••••", note.body)
