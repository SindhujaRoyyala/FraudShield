"""Display formatting shared by templates, notifications and reports."""
from flask import current_app, has_app_context


def money(value) -> str:
    symbol = current_app.config["CURRENCY_SYMBOL"] if has_app_context() else "₹"
    return f"{symbol}{float(value or 0):,.2f}"


def percent(value, digits: int = 1) -> str:
    return "—" if value is None else f"{float(value) * 100:.{digits}f}%"


def titleize(value: str) -> str:
    return (value or "").replace("_", " ").capitalize()
