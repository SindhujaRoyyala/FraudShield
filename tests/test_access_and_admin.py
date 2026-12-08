"""Authentication, authorization, validation, model training, uploads and reports."""
import io

import pytest

from app.extensions import db
from app.models import ModelRun, User
from app.services import dataset as dataset_service, otp_service

from .conftest import PASSWORD, login, new_beneficiary, risky_payment


# ------------------------------------------------------------------ public + auth
@pytest.mark.parametrize("path", ["/", "/research", "/login", "/register", "/health"])
def test_public_pages_render(client, path):
    assert client.get(path).status_code == 200


def test_unknown_page_is_a_designed_404(client):
    response = client.get("/definitely-not-here")
    assert response.status_code == 404 and b"Page not found" in response.data


def test_security_headers_are_set(client):
    headers = client.get("/").headers
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["X-Frame-Options"] == "DENY"


def test_registration_validates_and_creates_an_account(app, client):
    bad = client.post("/register", data={"full_name": "X", "email": "nope", "password": "short",
                                         "confirm_password": "other", "home_city": "Nowhere"})
    assert bad.status_code == 400
    good = {"full_name": "Asha Rao", "email": "asha@test.local", "phone": "9876543210", "home_city": "Pune",
            "password": PASSWORD, "confirm_password": PASSWORD, "terms": "on"}
    assert client.post("/register", data=good).status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="asha@test.local").one()
        assert user.account.balance == app.config["OPENING_BALANCE"]
        assert user.password_hash != PASSWORD and user.check_password(PASSWORD)
        assert user.devices[0].is_trusted
    client.post("/logout")
    duplicate = client.post("/register", data=good)
    assert duplicate.status_code == 400 and b"already exists" in duplicate.data


def test_login_rejects_bad_credentials_and_locks_out(app, customer):
    client = app.test_client()
    for _ in range(app.config["LOGIN_MAX_FAILURES"]):
        assert login(client, customer["email"], "wrong-password1").status_code == 400
    locked = login(client, customer["email"])  # correct password, but locked
    assert locked.status_code == 400 and b"Too many failed attempts" in locked.data


def test_open_redirects_are_not_followed(customer, client):
    response = client.post("/login?next=https://evil.example/", data={"email": customer["email"], "password": PASSWORD})
    assert response.status_code == 302 and response.headers["Location"] == "/app/"


# ------------------------------------------------------------------ authorization
def test_anonymous_users_are_sent_to_login(client):
    assert client.get("/app/").status_code == 302
    assert client.get("/admin/").status_code == 302
    assert client.get("/api/notifications").status_code == 401
    assert client.get("/api/admin/overview").status_code == 401


def test_customers_cannot_use_the_admin_console(customer_client):
    assert customer_client.get("/admin/").status_code == 403
    assert customer_client.get("/api/admin/overview").status_code == 403
    assert customer_client.post("/api/admin/models/train", json={"rows": 600, "fraud_percent": 5}).status_code == 403


def test_admins_do_not_get_customer_banking(admin_client):
    assert admin_client.get("/app/").status_code == 403
    assert admin_client.post("/api/transactions", json={}).status_code == 403


def test_customers_cannot_touch_each_others_data(app, customer, customer_client):
    txn = risky_payment(customer_client)
    with app.app_context():
        from app.services import accounts
        other = accounts.create_customer("Other Person", "other@test.local", PASSWORD, "Chennai")
        db.session.commit()
    other_client = app.test_client()
    login(other_client, "other@test.local")
    assert other_client.get(f"/api/transactions/{txn['reference']}").status_code == 404
    assert other_client.post(f"/api/transactions/{txn['reference']}/verify", json={"code": "123456"}).status_code == 404
    assert other_client.get(f"/app/transactions/{txn['reference']}").status_code == 404
    assert other_client.delete(f"/api/beneficiaries/{customer['beneficiary_id']}").status_code == 404


# ------------------------------------------------------------------ customer CRUD
def test_beneficiary_crud_and_duplicates(customer_client):
    beneficiary_id = new_beneficiary(customer_client, "Lata Stores", "123456789012")
    duplicate = customer_client.post("/api/beneficiaries", json={
        "name": "Again", "account_number": "123456789012", "bank_name": "Axis Bank"})
    assert duplicate.status_code == 409
    invalid = customer_client.post("/api/beneficiaries", json={"name": "", "account_number": "12", "bank_name": "?"})
    assert invalid.status_code == 422 and set(invalid.json["error"]["fields"]) == {"name", "account_number", "bank_name"}
    updated = customer_client.put(f"/api/beneficiaries/{beneficiary_id}", json={
        "name": "Lata Super Stores", "account_number": "123456789012", "bank_name": "HDFC Bank", "nickname": "Shop"})
    assert updated.status_code == 200 and updated.json["beneficiary"]["bank_name"] == "HDFC Bank"
    assert customer_client.delete(f"/api/beneficiaries/{beneficiary_id}").status_code == 204
    assert customer_client.delete(f"/api/beneficiaries/{beneficiary_id}").status_code == 404


def test_customer_pages_search_and_filter(customer, customer_client):
    risky_payment(customer_client)
    for path in ["/app/", "/app/send", "/app/transactions", "/app/notifications", "/app/beneficiaries", "/app/profile"]:
        assert customer_client.get(path).status_code == 200, path
    listing = customer_client.get("/app/transactions?status=pending_otp&q=Stranger")
    assert listing.status_code == 200 and b"Stranger Payee" in listing.data
    nothing = customer_client.get("/app/transactions?q=zzzz-no-such-payee")
    assert b"No matching transactions" in nothing.data
    notifications = customer_client.get("/api/notifications").json
    assert notifications["unread"] == 2
    assert customer_client.post("/api/notifications/read-all").json["unread"] == 0


# ------------------------------------------------------------------ admin console
def test_admin_pages_and_dashboard_api(admin_client, customer_client):
    risky_payment(customer_client)
    for path in ["/admin/", "/admin/transactions", "/admin/stream", "/admin/model", "/admin/users", "/admin/reports",
                 "/admin/datasets/template.csv", "/admin/transactions/export.csv?prediction=suspicious"]:
        assert admin_client.get(path).status_code == 200, path
    overview = admin_client.get("/api/admin/overview?range=24h").json
    assert overview["kpis"]["total"] >= 1 and overview["kpis"]["flagged"] >= 1
    assert len(overview["timeseries"]["labels"]) == 24 and len(overview["risk_histogram"]) == 10
    assert admin_client.get("/api/admin/overview?range=bogus").status_code == 422
    assert admin_client.get("/api/admin/stream").json["backend"] == "inline"
    assert admin_client.get("/api/admin/live").json["transactions"]


def test_admin_can_block_a_paused_transaction(admin_client, customer_client):
    txn = risky_payment(customer_client)
    response = admin_client.post(f"/api/admin/transactions/{txn['reference']}/block")
    assert response.status_code == 200 and response.json["transaction"]["status"] == "blocked"
    assert admin_client.post(f"/api/admin/transactions/{txn['reference']}/block").status_code == 409


def test_training_records_measured_metrics(app, admin_client):
    response = admin_client.post("/api/admin/models/train", json={"rows": 3000, "fraud_percent": 8})
    assert response.status_code == 201
    with app.app_context():
        run = db.session.get(ModelRun, response.json["run"]["id"])
        test = run.metrics["test"]
        confusion = test["confusion"]
        assert run.is_active and ModelRun.query.filter_by(is_active=True).count() == 1
        assert sum(confusion.values()) == run.metrics["splits"]["test"]
        # Stored metrics must be consistent with the stored confusion matrix.
        precision = confusion["tp"] / (confusion["tp"] + confusion["fp"])
        assert abs(precision - test["precision"]) < 1e-9
        assert 0.05 <= run.threshold <= 0.95 and len(run.metrics["feature_importance"]) == 21
    assert admin_client.post("/api/admin/models/train", json={"rows": 10, "fraud_percent": 5}).status_code == 422


def test_dataset_upload_validation_and_training(app, admin_client):
    def upload(content, name="data.csv"):
        return admin_client.post("/api/admin/datasets", data={"file": (io.BytesIO(content), name), "activate": "0"},
                                 content_type="multipart/form-data")

    assert upload(b"anything", "data.exe").status_code == 422
    assert upload(b"").status_code == 422
    assert "Missing required column" in upload(b"a,b\n1,2\n").json["error"]["message"]
    assert admin_client.post("/api/admin/datasets", data={}, content_type="multipart/form-data").status_code == 422

    with app.app_context():
        active_before = ModelRun.query.filter_by(is_active=True).one().id
    good = dataset_service.generate_synthetic(1500, 0.1, seed=7).to_csv(index=False).encode()
    response = upload(good, "bank_history.csv")
    assert response.status_code == 201 and response.json["dataset"]["rows"] > 0
    run_id = response.json["run"]["id"]
    with app.app_context():
        assert ModelRun.query.filter_by(is_active=True).one().id == active_before  # activate=0 respected
    assert admin_client.post(f"/api/admin/models/{run_id}/activate").status_code == 200
    assert admin_client.delete(f"/api/admin/models/{run_id}").status_code == 409  # active model is protected
    assert admin_client.post(f"/api/admin/models/{active_before}/activate").status_code == 200
    assert admin_client.delete(f"/api/admin/models/{run_id}").status_code == 204


def test_reports_are_really_generated(app, admin_client, customer_client):
    risky_payment(customer_client)
    today = __import__("datetime").date.today().isoformat()
    bad = admin_client.post("/api/admin/reports", json={"fmt": "pdf", "date_from": today, "date_to": "2000-01-01"})
    assert bad.status_code == 422
    for fmt, magic in (("pdf", b"%PDF"), ("csv", b"\xef\xbb\xbfReference")):
        created = admin_client.post("/api/admin/reports", json={"fmt": fmt, "date_from": "2000-01-01", "date_to": "2000-12-31"})
        assert created.status_code == 201 and created.json["report"]["row_count"] == 0
        wide = admin_client.post("/api/admin/reports", json={"fmt": fmt, "date_from": today, "date_to": today})
        if wide.json["report"]["row_count"] == 0:  # UTC date may differ from the local date around midnight
            continue
        download = admin_client.get(f"/admin/reports/{wide.json['report']['id']}/download")
        assert download.status_code == 200 and download.data.startswith(magic)
        download.close()  # release the file handle (Windows locks open files)
        assert admin_client.delete(f"/api/admin/reports/{wide.json['report']['id']}").status_code == 204


def test_user_management(app, admin_client):
    created = admin_client.post("/api/admin/users", json={
        "full_name": "New Analyst", "email": "analyst@test.local", "role": "admin", "password": PASSWORD})
    assert created.status_code == 201
    user_id = created.json["user"]["id"]
    assert admin_client.post("/api/admin/users", json={
        "full_name": "New Analyst", "email": "analyst@test.local", "role": "admin", "password": PASSWORD}).status_code == 422
    assert admin_client.patch(f"/api/admin/users/{user_id}", json={"is_active": False}).status_code == 200
    assert login(app.test_client(), "analyst@test.local").status_code == 400  # deactivated
    assert admin_client.delete(f"/api/admin/users/{user_id}").status_code == 204
    with app.app_context():
        me = User.query.filter_by(email="admin@test.local").one().id
    assert admin_client.delete(f"/api/admin/users/{me}").status_code == 409
    assert admin_client.patch(f"/api/admin/users/{me}", json={"is_active": False}).status_code == 409


def test_deleting_a_customer_removes_their_data(app, admin_client, customer, customer_client):
    risky_payment(customer_client)
    assert admin_client.delete(f"/api/admin/users/{customer['id']}").status_code == 204
    with app.app_context():
        from app.models import Notification, Transaction
        assert Transaction.query.filter_by(account_id=customer["account_id"]).count() == 0
        assert Notification.query.filter_by(user_id=customer["id"]).count() == 0


# ------------------------------------------------------------------------- units
def test_otp_codes_are_read_only_from_the_delivery_phrase():
    assert otp_service.read_code("Your verification code is 482913. It confirms ...") == "482913"
    assert otp_service.read_code("Reference FS26100512345678 for 45000") is None


def test_uploaded_data_is_cleaned(app):
    frame = dataset_service.generate_synthetic(800, 0.1, seed=3)
    frame.loc[0, "amount"] = -5
    frame.loc[1, "channel"] = "carrier-pigeon"
    frame.loc[2, "hour"] = 31
    cleaned = dataset_service.validate_dataframe(frame)
    assert len(cleaned) == 797
    with pytest.raises(dataset_service.DatasetError):
        dataset_service.validate_dataframe(frame.drop(columns=["is_fraud"]))
