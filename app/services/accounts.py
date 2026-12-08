"""Customer onboarding, devices and beneficiaries."""
import hashlib
import secrets

from flask import current_app

from ..extensions import db
from ..models import Account, Beneficiary, Device, User
from ..utils.timeutil import utcnow

CITIES = ["Hyderabad", "Bengaluru", "Chennai", "Mumbai", "Delhi", "Pune", "Kolkata", "Vijayawada",
          "Visakhapatnam", "Ahmedabad"]
BANKS = ["FraudShield Bank", "State Bank of India", "HDFC Bank", "ICICI Bank", "Axis Bank",
         "Kotak Mahindra Bank", "Punjab National Bank", "Bank of Baroda", "Canara Bank",
         "Union Bank of India"]


def new_account_number() -> str:
    while True:
        number = "40" + "".join(secrets.choice("0123456789") for _ in range(10))
        if not Account.query.filter_by(account_number=number).first():
            return number


def create_customer(full_name: str, email: str, password: str, home_city: str, phone: str | None = None,
                    opening_balance: float | None = None, is_simulated: bool = False,
                    opened_at=None) -> User:
    user = User(full_name=full_name.strip(), email=email.strip().lower(), phone=phone or None,
                role=User.ROLE_CUSTOMER, is_simulated=is_simulated)
    user.set_password(password)
    balance = current_app.config["OPENING_BALANCE"] if opening_balance is None else opening_balance
    user.account = Account(account_number=new_account_number(), balance=balance, home_city=home_city,
                           opened_at=opened_at or utcnow())
    db.session.add(user)
    db.session.flush()
    return user


def fingerprint_for(device_token: str) -> str:
    return hashlib.sha256(device_token.encode("utf-8")).hexdigest()


def describe_user_agent(user_agent) -> tuple[str, str]:
    """Return (label, channel) for a werkzeug UserAgent string."""
    text = (user_agent or "").lower()
    browser = next((name for key, name in (("edg", "Edge"), ("chrome", "Chrome"), ("firefox", "Firefox"),
                                           ("safari", "Safari")) if key in text), "Browser")
    system = next((name for key, name in (("android", "Android"), ("iphone", "iPhone"), ("ipad", "iPad"),
                                          ("windows", "Windows"), ("mac os", "macOS"), ("linux", "Linux"))
                   if key in text), "Unknown OS")
    channel = "mobile" if any(k in text for k in ("android", "iphone", "ipad", "mobile")) else "web"
    return f"{browser} on {system}", channel


def touch_device(user: User, fingerprint: str, label: str, trust: bool = False) -> Device:
    """Record that ``user`` used this device; optionally mark it trusted."""
    device = Device.query.filter_by(user_id=user.id, fingerprint=fingerprint).first()
    if device is None:
        device = Device(user_id=user.id, fingerprint=fingerprint, label=label, is_trusted=trust)
        db.session.add(device)
    else:
        device.last_seen_at = utcnow()
        device.label = label
        device.is_trusted = device.is_trusted or trust
    return device


def add_beneficiary(user: User, name: str, account_number: str, bank_name: str,
                    nickname: str | None = None, is_verified: bool = False) -> Beneficiary:
    beneficiary = Beneficiary(user_id=user.id, name=name.strip(), account_number=account_number,
                              bank_name=bank_name, nickname=(nickname or "").strip() or None,
                              is_verified=is_verified)
    db.session.add(beneficiary)
    return beneficiary
