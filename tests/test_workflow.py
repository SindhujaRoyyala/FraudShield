"""The proposed workflow: stream -> model -> approve | alert -> OTP -> approve / block."""
from datetime import timedelta

from app.extensions import db
from app.models import Account, Notification, OtpChallenge, Transaction
from app.services import pipeline
from app.utils.timeutil import utcnow

from .conftest import delivered_code, risky_payment


def balance(app, account_id):
    with app.app_context():
        return db.session.get(Account, account_id).balance


def test_ordinary_payment_is_auto_approved(app, customer, customer_client):
    response = customer_client.post("/api/transactions", json={
        "beneficiary_id": customer["beneficiary_id"], "amount": 1500, "txn_type": "transfer",
        "city": "Hyderabad", "note": "rent share"})
    assert response.status_code == 202
    txn = response.json["transaction"]
    assert txn["status"] == "approved"
    assert txn["prediction"] == "non_fraud"
    assert txn["verification_status"] == "not_required"
    assert txn["fraud_probability"] < txn["threshold"]
    assert txn["stream_backend"] == "inline" and txn["stream_offset"] is not None
    assert balance(app, customer["account_id"]) == 250000.0 - 1500


def test_suspicious_payment_alerts_then_pauses_for_otp(app, customer, customer_client):
    txn = risky_payment(customer_client)
    assert txn["status"] == "pending_otp"
    assert txn["prediction"] == "suspicious"
    assert txn["otp"]["status"] == "pending" and txn["otp"]["attempts_left"] == 3
    assert txn["risk_factors"]
    assert balance(app, customer["account_id"]) == 250000.0  # paused: nothing debited

    with app.app_context():
        kinds = [n.kind for n in Notification.query.filter_by(user_id=customer["id"]).order_by(Notification.id)]
        # The alert must be raised before the OTP is issued.
        assert kinds == [Notification.KIND_FRAUD_ALERT, Notification.KIND_OTP]
        challenge = OtpChallenge.query.join(Transaction).filter(Transaction.reference == txn["reference"]).one()
        assert len(challenge.code_hash) == 64  # only an HMAC digest is stored


def test_correct_otp_approves_and_moves_money(app, customer, customer_client):
    txn = risky_payment(customer_client, amount=180000)
    code = delivered_code(app, txn["reference"])
    response = customer_client.post(f"/api/transactions/{txn['reference']}/verify", json={"code": code})
    assert response.status_code == 200
    assert response.json["result"] == "verified"
    assert response.json["transaction"]["status"] == "approved"
    assert response.json["transaction"]["verification_status"] == "verified"
    assert balance(app, customer["account_id"]) == 70000.0
    with app.app_context():
        note = Notification.query.filter_by(user_id=customer["id"], kind=Notification.KIND_OTP).one()
        assert code not in note.body  # used codes are redacted from the inbox


def test_wrong_otp_three_times_blocks(app, customer, customer_client):
    txn = risky_payment(customer_client)
    wrong = "000000" if delivered_code(app, txn["reference"]) != "000000" else "111111"
    results = [customer_client.post(f"/api/transactions/{txn['reference']}/verify", json={"code": wrong}).json
               for _ in range(3)]
    assert [r["result"] for r in results] == ["wrong", "wrong", "failed"]
    assert results[-1]["transaction"]["status"] == "blocked"
    assert results[-1]["transaction"]["verification_status"] == "failed"
    assert balance(app, customer["account_id"]) == 250000.0
    # A blocked transaction can no longer be verified, even with the right code.
    late = customer_client.post(f"/api/transactions/{txn['reference']}/verify", json={"code": wrong})
    assert late.status_code == 409


def test_expired_otp_blocks(app, customer, customer_client):
    txn = risky_payment(customer_client)
    code = delivered_code(app, txn["reference"])
    with app.app_context():
        challenge = OtpChallenge.query.join(Transaction).filter(Transaction.reference == txn["reference"]).one()
        challenge.expires_at = utcnow() - timedelta(seconds=1)
        db.session.commit()
    response = customer_client.post(f"/api/transactions/{txn['reference']}/verify", json={"code": code})
    assert response.json["result"] == "expired"
    assert response.json["transaction"]["status"] == "blocked"
    assert response.json["transaction"]["verification_status"] == "expired"
    assert balance(app, customer["account_id"]) == 250000.0


def test_expiry_sweeper_blocks_unanswered_challenges(app, customer, customer_client):
    txn = risky_payment(customer_client)
    with app.app_context():
        challenge = OtpChallenge.query.join(Transaction).filter(Transaction.reference == txn["reference"]).one()
        challenge.expires_at = utcnow() - timedelta(seconds=1)
        db.session.commit()
        assert pipeline.expire_overdue() == 1
        stored = Transaction.query.filter_by(reference=txn["reference"]).one()
        assert stored.status == Transaction.STATUS_BLOCKED
        assert Notification.query.filter_by(user_id=customer["id"], kind=Notification.KIND_BLOCKED).count() == 1


def test_customer_can_reject_a_paused_payment(app, customer, customer_client):
    txn = risky_payment(customer_client)
    response = customer_client.post(f"/api/transactions/{txn['reference']}/reject")
    assert response.status_code == 200
    assert response.json["transaction"]["status"] == "blocked"
    assert balance(app, customer["account_id"]) == 250000.0


def test_every_outcome_is_stored(app, customer, customer_client):
    txn = risky_payment(customer_client)
    with app.app_context():
        stored = Transaction.query.filter_by(reference=txn["reference"]).one()
        assert stored.features and stored.fraud_probability is not None
        assert stored.model_run_id is not None and stored.processed_at is not None
        assert set(stored.features) >= {"amount", "balance_ratio", "is_new_beneficiary", "txn_count_1h"}


def test_business_rules_reject_before_streaming(customer, customer_client):
    base = {"beneficiary_id": customer["beneficiary_id"], "txn_type": "transfer", "city": "Hyderabad"}
    too_much = customer_client.post("/api/transactions", json={**base, "amount": 999999})
    assert too_much.status_code == 422 and "balance" in too_much.json["error"]["message"].lower()
    for bad in (0, -5, "abc", None):
        assert customer_client.post("/api/transactions", json={**base, "amount": bad}).status_code == 422
    assert customer_client.post("/api/transactions", json={**base, "amount": 10, "beneficiary_id": 999999}).status_code == 422
    assert customer_client.post("/api/transactions", json={**base, "amount": 10, "city": "Atlantis"}).status_code == 422
