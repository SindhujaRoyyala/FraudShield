"""Shared fixtures: an isolated app (in-memory DB, synchronous test broker) with a trained model."""
import re
from collections import defaultdict

import pytest

from app import create_app
from app.extensions import db
from app.models import Notification
from app.services import accounts, bootstrap, otp_service
from app.services.streaming import Broker, Delivery
from config import TestConfig

PASSWORD = "Passw0rd!x"


class InlineBroker(Broker):
    """Test-only broker that delivers messages synchronously.

    It lives in the test suite: the application itself has no in-process
    backend and refuses to start without Apache Kafka.
    """

    name = "inline"

    def __init__(self):
        self._handlers = {}
        self._published = defaultdict(int)
        self._consumed = defaultdict(int)

    def publish(self, topic, key, value):
        offset = self._published[topic]
        self._published[topic] += 1
        handler = self._handlers.get(topic)
        if handler is not None:
            handler(value)
            self._consumed[topic] += 1
        return Delivery(self.name, topic, 0, offset)

    def start_consumer(self, topic, handler):
        self._handlers[topic] = handler

    def health(self):
        topics = [
            {"name": topic, "partitions": 1, "published": self._published[topic],
             "consumed": self._consumed[topic], "lag": 0}
            for topic in sorted(self._published.keys() | self._handlers.keys())
        ]
        return {"backend": self.name, "bootstrap": "inline", "connected": True, "topics": topics}

    def close(self):
        pass


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp("instance")

    class Config(TestConfig):
        DATASET_DIR = root / "datasets"
        MODEL_DIR = root / "models"
        REPORT_DIR = root / "reports"

    app = create_app(Config, broker=InlineBroker())
    with app.app_context():
        bootstrap.ensure_admin("admin@test.local", PASSWORD)
        bootstrap.train_synthetic_model()
    yield app
    app.extensions["broker"].close()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def customer(app):
    """A fresh customer with history, a trusted device and saved payees."""
    with app.app_context():
        index = accounts.Account.query.count()
        user = accounts.create_customer(f"Test Customer", f"customer{index}@test.local", PASSWORD,
                                        home_city="Hyderabad", opening_balance=250000.0)
        bootstrap.seed_customer_baseline(user, seed=index)
        db.session.commit()
        return {"id": user.id, "email": user.email, "account_id": user.account.id,
                "beneficiary_id": user.beneficiaries[0].id}


def login(client, email, password=PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


@pytest.fixture()
def customer_client(app, customer):
    client = app.test_client()
    assert login(client, customer["email"]).status_code == 302
    return client


@pytest.fixture()
def admin_client(app):
    client = app.test_client()
    assert login(client, "admin@test.local").status_code == 302
    return client


def new_beneficiary(client, name="Stranger Payee", account="998877665544"):
    response = client.post("/api/beneficiaries", json={
        "name": name, "account_number": account, "bank_name": "Axis Bank"})
    assert response.status_code == 201, response.json
    return response.json["beneficiary"]["id"]


def risky_payment(client, amount=180000):
    """A payment built to be flagged: new payee, most of the balance, other city."""
    payee = new_beneficiary(client)
    response = client.post("/api/transactions", json={
        "beneficiary_id": payee, "amount": amount, "txn_type": "transfer", "city": "Delhi"})
    assert response.status_code == 202, response.json
    return response.json["transaction"]


def delivered_code(app, reference):
    """Read the OTP the way the customer would: from the delivered message."""
    with app.app_context():
        note = (Notification.query.filter_by(kind=Notification.KIND_OTP)
                .filter(Notification.body.contains("verification code is"))
                .order_by(Notification.id.desc()).first())
        assert note is not None and note.transaction.reference == reference
        code = otp_service.read_code(note.body)
        assert re.fullmatch(r"\d{6}", code)
        return code
