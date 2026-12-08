"""Tests for Paytm/UPI-style 4-digit Transaction PIN settings and enforcement."""
from app.extensions import db
from app.models import User

from .conftest import PASSWORD


def test_profile_pin_set_change_and_disable(app, customer, customer_client):
    # Wrong account password cannot set a PIN.
    bad = customer_client.post("/app/profile", data={
        "section": "pin", "pin_password": "wrong", "new_pin": "2580", "confirm_pin": "2580"
    })
    assert bad.status_code == 400 and b"Account password is incorrect" in bad.data

    # Set a 4-digit PIN.
    ok = customer_client.post("/app/profile", data={
        "section": "pin", "pin_password": PASSWORD, "new_pin": "2580", "confirm_pin": "2580"
    })
    assert ok.status_code == 302
    with app.app_context():
        user = db.session.get(User, customer["id"])
        assert user.has_transaction_pin and user.check_transaction_pin("2580")

    # Send page reflects active PIN protection.
    send_page = customer_client.get("/app/send")
    assert send_page.status_code == 200
    assert b'data-has-pin="1"' in send_page.data
    assert b'id="pin-modal"' in send_page.data

    # Change PIN (requires current PIN).
    wrong_cur = customer_client.post("/app/profile", data={
        "section": "pin", "current_pin": "9999", "new_pin": "4321", "confirm_pin": "4321"
    })
    assert wrong_cur.status_code == 400 and b"Current PIN is incorrect" in wrong_cur.data

    changed = customer_client.post("/app/profile", data={
        "section": "pin", "current_pin": "2580", "new_pin": "4321", "confirm_pin": "4321"
    })
    assert changed.status_code == 302
    with app.app_context():
        user = db.session.get(User, customer["id"])
        assert user.check_transaction_pin("4321")

    # Turn off PIN with account password.
    disabled = customer_client.post("/app/profile", data={
        "section": "pin_disable", "disable_pin_password": PASSWORD
    })
    assert disabled.status_code == 302
    with app.app_context():
        user = db.session.get(User, customer["id"])
        assert not user.has_transaction_pin


def test_transaction_requires_valid_pin_and_locks_after_failures(app, customer, customer_client):
    assert customer_client.post("/app/profile", data={
        "section": "pin", "pin_password": PASSWORD, "new_pin": "1357", "confirm_pin": "1357"
    }).status_code == 302

    payload = {
        "beneficiary_id": customer["beneficiary_id"], "amount": 500,
        "txn_type": "transfer", "city": "Hyderabad",
    }

    # Missing PIN is rejected.
    missing = customer_client.post("/api/transactions", json=payload)
    assert missing.status_code == 422 and "pin" in missing.json["error"]["fields"]

    # Repeated wrong PINs lock the PIN.
    for _ in range(app.config["PIN_MAX_FAILURES"] - 1):
        wrong = customer_client.post("/api/transactions", json={**payload, "pin": "0000"})
        assert wrong.status_code == 422 and "attempts left" in wrong.json["error"]["fields"]["pin"]

    locked = customer_client.post("/api/transactions", json={**payload, "pin": "0000"})
    assert locked.status_code == 429 and "Locked" in locked.json["error"]["fields"]["pin"]

    # Even the right PIN is refused while locked.
    still_locked = customer_client.post("/api/transactions", json={**payload, "pin": "1357"})
    assert still_locked.status_code == 429

    # Clear lock and verify valid PIN allows the transaction through.
    with app.app_context():
        user = db.session.get(User, customer["id"])
        user.register_successful_pin()
        db.session.commit()

    ok = customer_client.post("/api/transactions", json={**payload, "pin": "1357"})
    assert ok.status_code == 202
    assert ok.json["transaction"]["status"] == "approved"
