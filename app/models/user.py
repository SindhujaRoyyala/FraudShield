from datetime import timedelta

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..utils.timeutil import utcnow


class User(UserMixin, db.Model):
    __tablename__ = "users"

    ROLE_CUSTOMER = "customer"
    ROLE_ADMIN = "admin"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(254), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(20))
    password_hash = db.Column(db.String(255), nullable=False)
    transaction_pin_hash = db.Column(db.String(255))
    failed_pin_attempts = db.Column(db.Integer, nullable=False, default=0)
    pin_locked_until = db.Column(db.DateTime)
    role = db.Column(db.String(20), nullable=False, default=ROLE_CUSTOMER, index=True)
    is_active_flag = db.Column(db.Boolean, nullable=False, default=True)
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    last_login_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    account = db.relationship(
        "Account", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    devices = db.relationship("Device", back_populates="user", cascade="all, delete-orphan")
    beneficiaries = db.relationship(
        "Beneficiary", back_populates="user", cascade="all, delete-orphan"
    )
    notifications = db.relationship(
        "Notification", back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        db.CheckConstraint("role in ('customer', 'admin')", name="ck_users_role"),
    )

    # Flask-Login uses ``is_active`` to refuse deactivated accounts.
    @property
    def is_active(self):
        return self.is_active_flag

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    @property
    def initials(self):
        parts = [p for p in self.full_name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @property
    def first_name(self):
        return self.full_name.split()[0] if self.full_name.strip() else ""

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def is_locked(self) -> bool:
        return bool(self.locked_until and self.locked_until > utcnow())

    def register_failed_login(self, max_failures: int, lock_minutes: int) -> None:
        self.failed_logins += 1
        if self.failed_logins >= max_failures:
            self.locked_until = utcnow() + timedelta(minutes=lock_minutes)
            self.failed_logins = 0

    def register_successful_login(self) -> None:
        self.failed_logins = 0
        self.locked_until = None
        self.last_login_at = utcnow()

    @property
    def has_transaction_pin(self) -> bool:
        return bool(self.transaction_pin_hash)

    def set_transaction_pin(self, pin: str) -> None:
        self.transaction_pin_hash = generate_password_hash(pin)
        self.failed_pin_attempts = 0
        self.pin_locked_until = None

    def clear_transaction_pin(self) -> None:
        self.transaction_pin_hash = None
        self.failed_pin_attempts = 0
        self.pin_locked_until = None

    def check_transaction_pin(self, pin: str) -> bool:
        return bool(self.transaction_pin_hash and check_password_hash(self.transaction_pin_hash, pin))

    def is_pin_locked(self) -> bool:
        return bool(self.pin_locked_until and self.pin_locked_until > utcnow())

    def register_failed_pin(self, max_failures: int, lock_minutes: int) -> int:
        self.failed_pin_attempts += 1
        if self.failed_pin_attempts >= max_failures:
            self.pin_locked_until = utcnow() + timedelta(minutes=lock_minutes)
            self.failed_pin_attempts = 0
            return 0
        return max_failures - self.failed_pin_attempts

    def register_successful_pin(self) -> None:
        self.failed_pin_attempts = 0
        self.pin_locked_until = None

    def to_dict(self):
        return {
            "id": self.id,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "role": self.role,
            "is_active": self.is_active_flag,
            "is_simulated": self.is_simulated,
            "created_at": self.created_at.isoformat() + "Z",
            "last_login_at": self.last_login_at.isoformat() + "Z" if self.last_login_at else None,
            "account_number": self.account.account_number if self.account else None,
            "balance": float(self.account.balance) if self.account else None,
        }
