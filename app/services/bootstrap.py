"""First-run setup: admin account, simulated customers and the initial model.

Credentials come from the environment (``.env``); nothing is hard-coded.
Everything created here for demonstration is marked ``is_simulated`` /
``source='seed'`` so it can never be mistaken for real customer activity.
"""
import random
import secrets
from datetime import timedelta
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import Dataset, ModelRun, Transaction, User
from ..utils.timeutil import utcnow
from . import accounts, dataset as dataset_service, training
from .notification_service import audit
from .pipeline import new_reference

SIMULATED_NAMES = ["Aarav Sharma", "Diya Reddy", "Kabir Nair", "Meera Iyer", "Rohan Gupta",
                   "Ananya Rao", "Vikram Patel", "Sneha Kulkarni"]
PAYEES = ["Lakshmi Stores", "Sri Balaji Rentals", "Ravi Kumar", "Priya Menon", "City Power Utility",
          "Arjun Electronics", "Green Grocers", "Metro Water Board", "Kiran Traders", "Asha Tuition"]


def ensure_directories() -> None:
    for key in ("DATASET_DIR", "MODEL_DIR", "REPORT_DIR"):
        Path(current_app.config[key]).mkdir(parents=True, exist_ok=True)


def ensure_admin(email: str, password: str, name: str = "Fraud Operations") -> tuple[User, bool]:
    user = User.query.filter_by(email=email.lower()).first()
    if user:
        return user, False
    user = User(full_name=name, email=email.lower(), role=User.ROLE_ADMIN)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user, True


def _seed_history(rng: random.Random, user: User, beneficiaries, device_fp: str, count: int) -> None:
    """Back-dated, already-settled payments so the customer has a behavioural baseline."""
    typical = rng.uniform(900, 4500)
    for _ in range(count):
        payee = rng.choice(beneficiaries)
        when = utcnow() - timedelta(days=rng.uniform(1, 60), minutes=rng.uniform(0, 600))
        db.session.add(Transaction(
            reference=new_reference(), account_id=user.account.id, beneficiary_id=payee.id,
            counterparty_name=payee.name, counterparty_account=payee.account_number,
            amount=round(typical * rng.lognormvariate(0, 0.35), 2), txn_type="transfer",
            channel=rng.choice(["mobile", "web"]), city=user.account.home_city,
            device_fingerprint=device_fp, source="seed", status=Transaction.STATUS_APPROVED,
            decision_reason="Opening history (demo seed)", created_at=when, processed_at=when,
            completed_at=when,
        ))


def seed_customer_baseline(user: User, seed: int | None = None, history: int = 18):
    """Give a customer saved payees, a trusted device and a payment history."""
    rng = random.Random(seed if seed is not None else user.id)
    device_fp = accounts.fingerprint_for(f"seed-device-{user.id}")
    accounts.touch_device(user, device_fp, "Registered phone (demo)", trust=True)
    beneficiaries = []
    for name in rng.sample(PAYEES, 4):
        number = "".join(rng.choice("0123456789") for _ in range(12))
        beneficiaries.append(accounts.add_beneficiary(
            user, name, number, rng.choice(accounts.BANKS[1:]), is_verified=True))
    db.session.flush()
    _seed_history(rng, user, beneficiaries, device_fp, history)


def ensure_simulated_customers() -> int:
    """Create the personas the stream simulator sends traffic for."""
    created = 0
    rng = random.Random(current_app.config["RANDOM_SEED"])
    for index, name in enumerate(SIMULATED_NAMES):
        email = name.lower().replace(" ", ".") + "@sim.fraudshield.local"
        if User.query.filter_by(email=email).first():
            continue
        user = accounts.create_customer(
            name, email, secrets.token_urlsafe(24),  # nobody logs in as a simulated persona
            home_city=accounts.CITIES[index % len(accounts.CITIES)],
            opening_balance=round(rng.uniform(200000, 800000), 2), is_simulated=True,
            opened_at=utcnow() - timedelta(days=rng.randint(200, 2400)),
        )
        seed_customer_baseline(user, seed=index)
        created += 1
    db.session.commit()
    return created


def ensure_demo_customer(email: str, password: str, name: str = "Demo Customer") -> tuple[User, bool]:
    """A loginable customer with history, for walking through the workflow."""
    user = User.query.filter_by(email=email.lower()).first()
    if user:
        return user, False
    user = accounts.create_customer(name, email, password, home_city="Hyderabad",
                                    opening_balance=250000.0,
                                    opened_at=utcnow() - timedelta(days=540))
    seed_customer_baseline(user, seed=99)
    db.session.commit()
    return user, True


def train_synthetic_model(rows: int | None = None, fraud_rate: float | None = None,
                          trained_by=None) -> ModelRun:
    """Generate a synthetic dataset, store it and train + activate a model on it."""
    config = current_app.config
    rows = rows or config["SYNTHETIC_ROWS"]
    fraud_rate = fraud_rate or config["SYNTHETIC_FRAUD_RATE"]
    seed = config["RANDOM_SEED"]
    data = dataset_service.generate_synthetic(rows, fraud_rate, seed)

    ensure_directories()
    name = f"synthetic-{rows}-seed{seed}-{utcnow():%Y%m%d%H%M%S}.csv"
    path = Path(config["DATASET_DIR"]) / name
    data.to_csv(path, index=False)
    record = Dataset(
        name=f"Synthetic bank transactions ({rows:,} rows, seed {seed})", kind="synthetic",
        stored_path=name, rows=len(data), fraud_rows=int(data[dataset_service.LABEL_COLUMN].sum()),
        size_bytes=path.stat().st_size, uploaded_by_id=trained_by.id if trained_by else None,
    )
    db.session.add(record)
    db.session.flush()
    run = training.train_model(data, record, trained_by=trained_by)
    audit("model_trained", f"Model {run.version} trained on {record.name} and activated.", "success",
          trained_by)
    db.session.commit()
    return run
