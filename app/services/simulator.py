"""Transaction stream simulator.

Plays the role of the "simulated banking application" from the proposal: it
publishes transactions for the simulated personas through the SAME pipeline
(broker -> model -> decision) that real customer payments use. Each message
carries the scenario the simulator intended (``sim_is_fraud``), which lets the
dashboard compare the model's live predictions with that ground truth.

Optionally the simulated customers also respond to OTP challenges: a genuine
customer reads the code from their inbox and enters it; a fraudster cannot.
"""
import logging
import random
import secrets
import threading
import time

from ..extensions import db
from ..models import Notification, Transaction, User
from . import accounts, otp_service, pipeline

log = logging.getLogger(__name__)

_lock = threading.Lock()
_state = {"running": False, "total": 0, "sent": 0, "fraud_share": 0.0, "respond": True,
          "error": None, "stop": threading.Event()}
STRANGERS = ["Quick Cash Agent", "R. Verma", "Global Remit Ltd", "Lucky Draw Claims", "S. Khan",
             "Crypto Desk 24", "Online Wallet Topup", "Unknown Merchant 7731"]
MIN_WORKING_BALANCE = 60000.0
REFILL_BALANCE = 400000.0


def status() -> dict:
    with _lock:
        return {k: v for k, v in _state.items() if k != "stop"}


def stop() -> None:
    _state["stop"].set()


def start(app, total: int, fraud_share: float, rate_per_second: float, respond: bool) -> bool:
    """Start a burst in the background; returns False if one is already running."""
    with _lock:
        if _state["running"]:
            return False
        _state.update(running=True, total=total, sent=0, fraud_share=fraud_share, respond=respond,
                      error=None, stop=threading.Event())
    threading.Thread(target=_run, args=(app, total, fraud_share, rate_per_second, respond),
                     name="stream-simulator", daemon=True).start()
    return True


def _run(app, total, fraud_share, rate_per_second, respond):
    rng = random.Random()
    delay = 1.0 / max(rate_per_second, 0.2)
    responders = []
    try:
        with app.app_context():
            persona_ids = [u.id for u in User.query.filter_by(is_simulated=True, is_active_flag=True)]
            if not persona_ids:
                raise RuntimeError("No simulated customers exist. Run `python manage.py setup`.")
            sent = 0
            while sent < total and not _state["stop"].is_set():
                user = db.session.get(User, rng.choice(persona_ids))
                is_fraud = rng.random() < fraud_share
                references = _send_scenario(rng, user, is_fraud, remaining=total - sent)
                sent += len(references)
                with _lock:
                    _state["sent"] = sent
                if respond:
                    for reference in references:
                        worker = threading.Thread(target=_respond, args=(app, reference, is_fraud),
                                                  daemon=True)
                        worker.start()
                        responders.append(worker)
                db.session.remove()
                time.sleep(delay)
    except Exception as exc:
        log.exception("Simulator stopped with an error")
        with _lock:
            _state["error"] = str(exc)
    finally:
        for worker in responders:
            worker.join(timeout=20)
        with _lock:
            _state["running"] = False


def _send_scenario(rng, user, is_fraud, remaining) -> list[str]:
    account = user.account
    if account.balance < MIN_WORKING_BALANCE:
        # Stand-in for incoming salary/credits, so a long demo never runs a persona dry.
        account.balance = REFILL_BALANCE
        db.session.commit()

    typical = _typical_amount(account)
    own_device = accounts.fingerprint_for(f"seed-device-{user.id}")
    payees = [b for b in user.beneficiaries if b.is_verified]
    other_cities = [c for c in accounts.CITIES if c != account.home_city]
    common = {"source": "simulator", "sim_is_fraud": is_fraud}
    sent = []

    def send(**kwargs):
        try:
            sent.append(pipeline.submit(account, **common, **kwargs).reference)
        except pipeline.TransactionRejected as exc:
            log.info("Simulated transaction rejected: %s", exc)

    def stranger():
        return {"counterparty_name": rng.choice(STRANGERS),
                "counterparty_account": "".join(rng.choice("0123456789") for _ in range(12))}

    if not is_fraud:
        payee = rng.choice(payees)
        known = {"counterparty_name": payee.name, "counterparty_account": payee.account_number,
                 "beneficiary": payee}
        roll = rng.random()
        if roll < 0.10:    # genuine but unusual: a large payment while travelling
            send(**known, amount=typical * rng.uniform(3, 6), city=rng.choice(other_cities),
                 channel="mobile", device_fingerprint=own_device)
        elif roll < 0.25:  # card at a shop / ATM cash
            channel = rng.choice(["pos", "atm"])
            send(counterparty_name="ATM withdrawal" if channel == "atm" else rng.choice(
                     ["Green Grocers", "Fuel Station", "Pharmacy Plus"]),
                 counterparty_account="000000000000", amount=typical * rng.lognormvariate(-0.3, 0.4),
                 txn_type="cash_withdrawal" if channel == "atm" else "merchant_payment",
                 channel=channel, device_fingerprint=own_device)
        else:
            send(**known, amount=typical * rng.lognormvariate(0, 0.4),
                 txn_type=rng.choice(["transfer", "transfer", "bill_payment"]),
                 channel=rng.choice(["mobile", "web"]), device_fingerprint=own_device)
    elif rng.random() < 0.7:  # account takeover
        send(**stranger(), amount=min(account.balance * rng.uniform(0.35, 0.8), 900000),
             city=rng.choice(other_cities), channel=rng.choice(["mobile", "web"]),
             device_fingerprint=secrets.token_hex(16))
    else:                     # velocity burst from an unknown device
        device = secrets.token_hex(16)
        for _ in range(min(rng.randint(3, 5), remaining)):
            send(**stranger(), amount=typical * rng.uniform(0.3, 0.9), txn_type="merchant_payment",
                 channel="web", city=rng.choice(other_cities), device_fingerprint=device)
            time.sleep(0.15)
    return sent


def _typical_amount(account) -> float:
    amounts = [row.amount for row in Transaction.query.filter_by(
        account_id=account.id, source="seed").with_entities(Transaction.amount)]
    return sum(amounts) / len(amounts) if amounts else 2500.0


def _respond(app, reference: str, is_fraud: bool) -> None:
    """Play the customer's side of an OTP challenge for a simulated transaction."""
    rng = random.Random()
    with app.app_context():
        try:
            txn = _wait_until_scored(reference)
            if txn is None or txn.status != Transaction.STATUS_PENDING_OTP:
                return
            time.sleep(rng.uniform(1.5, 4.0))  # human reaction time
            if is_fraud:
                if rng.random() < 0.3:
                    return  # the fraudster gives up; the expiry sweeper blocks it
                for _ in range(txn.active_challenge.max_attempts):
                    guess = "".join(rng.choice("0123456789") for _ in range(6))
                    if pipeline.verify_otp(txn, guess) != otp_service.RESULT_WRONG:
                        break
                    time.sleep(rng.uniform(0.5, 1.2))
            else:
                note = (Notification.query.filter_by(transaction_id=txn.id, kind=Notification.KIND_OTP)
                        .order_by(Notification.id.desc()).first())
                code = otp_service.read_code(note.body) if note else None
                if code:
                    pipeline.verify_otp(txn, code)
        except Exception:
            db.session.rollback()
            log.exception("Simulated OTP response failed for %s", reference)
        finally:
            db.session.remove()


def _wait_until_scored(reference: str, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        db.session.expire_all()
        txn = Transaction.query.filter_by(reference=reference).first()
        if txn is not None and txn.status != Transaction.STATUS_QUEUED:
            return txn
        time.sleep(0.25)
    return None
