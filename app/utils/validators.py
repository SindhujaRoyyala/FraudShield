"""Server-side input validation. Each helper returns ``(clean_value, error)``."""
import re
from datetime import date

import email_validator
from email_validator import EmailNotValidError, validate_email

# Local/demo deployments use addresses such as admin@fraudshield.local.
if "local" in email_validator.SPECIAL_USE_DOMAIN_NAMES:
    email_validator.SPECIAL_USE_DOMAIN_NAMES.remove("local")

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,118}$")
PHONE_RE = re.compile(r"^\+?\d{10,14}$")
ACCOUNT_RE = re.compile(r"^\d{9,18}$")
PIN_RE = re.compile(r"^\d{4}$")


def clean_name(value, label="Name"):
    value = " ".join((value or "").split())
    if not value:
        return None, f"{label} is required."
    if not NAME_RE.match(value):
        return None, f"{label} may contain only letters, spaces, dots, apostrophes and hyphens."
    return value, None


def clean_text(value, label, minimum=1, maximum=120, required=True):
    value = " ".join((value or "").split())
    if not value:
        return (None, f"{label} is required.") if required else (None, None)
    if not minimum <= len(value) <= maximum:
        return None, f"{label} must be {minimum}–{maximum} characters."
    return value, None


def clean_email(value):
    value = (value or "").strip()
    if not value:
        return None, "Email is required."
    try:
        return validate_email(value, check_deliverability=False).normalized.lower(), None
    except EmailNotValidError:
        return None, "Enter a valid email address."


def clean_phone(value):
    value = re.sub(r"[\s\-()]", "", value or "")
    if not value:
        return None, None
    if not PHONE_RE.match(value):
        return None, "Enter a valid phone number (10–14 digits)."
    return value, None


def check_password(value):
    value = value or ""
    if len(value) < 8:
        return None, "Password must be at least 8 characters."
    if len(value) > 128:
        return None, "Password must be at most 128 characters."
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        return None, "Password must include at least one letter and one number."
    return value, None


def clean_pin(value, label="Transaction PIN"):
    pin = str(value or "").strip()
    if not pin:
        return None, f"{label} is required."
    if not PIN_RE.match(pin):
        return None, f"{label} must be 4 digits."
    return pin, None


def clean_account_number(value):
    value = re.sub(r"\s", "", str(value or ""))
    if not value:
        return None, "Account number is required."
    if not ACCOUNT_RE.match(value):
        return None, "Account number must be 9–18 digits."
    return value, None


def clean_amount(value):
    try:
        amount = round(float(str(value).replace(",", "").strip()), 2)
    except (TypeError, ValueError):
        return None, "Enter a valid amount."
    if amount != amount or amount in (float("inf"), float("-inf")) or amount <= 0:
        return None, "Amount must be greater than zero."
    return amount, None


def clean_choice(value, choices, label):
    value = (value or "").strip()
    if value not in choices:
        return None, f"Choose a valid {label}."
    return value, None


def clean_date(value, label):
    try:
        return date.fromisoformat((value or "").strip()), None
    except ValueError:
        return None, f"{label} must be a valid date."


def clean_int(value, label, minimum, maximum):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None, f"{label} must be a whole number."
    if not minimum <= number <= maximum:
        return None, f"{label} must be between {minimum:,} and {maximum:,}."
    return number, None


def clean_float(value, label, minimum, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None, f"{label} must be a number."
    if not minimum <= number <= maximum:
        return None, f"{label} must be between {minimum} and {maximum}."
    return number, None


def collect(**results):
    """Split ``name=(value, error)`` pairs into (values, errors) dictionaries."""
    values = {name: value for name, (value, _) in results.items()}
    errors = {name: error for name, (_, error) in results.items() if error}
    return values, errors
