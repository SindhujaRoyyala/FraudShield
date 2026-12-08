"""Time helpers. All timestamps are stored as naive UTC datetimes."""
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value):
    """Serialise a stored (naive UTC) datetime so browsers parse it as UTC."""
    return value.isoformat(timespec="seconds") + "Z" if value else None
