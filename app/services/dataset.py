"""Training data: synthetic generation and validation of uploaded CSV files.

No banking dataset was supplied with the project, so the default model is
trained on SYNTHETIC data produced here. The generator draws legitimate and
fraudulent behaviour from overlapping distributions (so the task is not
trivially separable) and is deterministic for a given seed. Metrics measured
on it describe the synthetic data only — never real-world performance.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from .features import CHANNELS, LABEL_COLUMN, MINUTES_CAP, NUMERIC_RAW, RAW_COLUMNS, TXN_TYPES

MIN_ROWS = 500
MIN_FRAUD_ROWS = 30

_DAY_HOURS = np.arange(24)
_LEGIT_HOUR_P = np.array(
    [0.8, 0.5, 0.4, 0.4, 0.6, 1.5, 3, 4.5, 5.5, 6, 6.5, 6.5,
     6.5, 6, 5.5, 5.5, 5.5, 6, 6.5, 6.5, 5.5, 4.5, 3, 1.8]
)
_LEGIT_HOUR_P = _LEGIT_HOUR_P / _LEGIT_HOUR_P.sum()
_NIGHT_HOUR_P = np.array([5.0] * 5 + [1.0] * 19)
_NIGHT_HOUR_P = _NIGHT_HOUR_P / _NIGHT_HOUR_P.sum()


class DatasetError(ValueError):
    """Raised when a dataset cannot be used for training."""


def _channel_and_type(rng, n, channel_p, online_type_p):
    channel = rng.choice(CHANNELS, size=n, p=channel_p)
    online = rng.choice(TXN_TYPES[:3], size=n, p=online_type_p)
    txn_type = np.where(
        channel == "atm", "cash_withdrawal", np.where(channel == "pos", "merchant_payment", online)
    )
    return channel, txn_type


def _segment(rng, n, *, ratio, balance, count_1h, extra_24h, gap_scale, age, hours_p,
             p_new_benef, p_new_device, p_location, channel_p, type_p, min_count_1h=0,
             gap_range=(0.5, 60.0)):
    """Draw ``n`` raw feature rows for one behavioural segment."""
    average = rng.lognormal(np.log(2500), 0.9, n)
    amount_ratio = rng.lognormal(ratio[0], ratio[1], n)
    c1 = rng.poisson(count_1h, n) + min_count_1h
    gap = np.minimum(rng.exponential(gap_scale, n), MINUTES_CAP)
    gap = np.where(c1 > 0, rng.uniform(gap_range[0], gap_range[1], n), gap)
    channel, txn_type = _channel_and_type(rng, n, channel_p, type_p)
    return pd.DataFrame(
        {
            "amount": np.clip(average * amount_ratio, 10, 1_000_000).round(2),
            "amount_to_avg_ratio": amount_ratio.round(4),
            "balance_ratio": np.clip(rng.beta(balance[0], balance[1], n), 0.0005, 1).round(4),
            "txn_count_1h": c1,
            "txn_count_24h": c1 + rng.poisson(extra_24h, n),
            "minutes_since_last_txn": gap.round(2),
            "account_age_days": age(n).astype(int),
            "hour": rng.choice(_DAY_HOURS, size=n, p=hours_p),
            "is_new_beneficiary": (rng.random(n) < p_new_benef).astype(int),
            "is_new_device": (rng.random(n) < p_new_device).astype(int),
            "is_location_mismatch": (rng.random(n) < p_location).astype(int),
            "channel": channel,
            "txn_type": txn_type,
        }
    )


def generate_synthetic(rows: int = 60000, fraud_rate: float = 0.05, seed: int = 123) -> pd.DataFrame:
    """Generate a labelled synthetic bank-transaction dataset."""
    if rows < MIN_ROWS:
        raise DatasetError(f"At least {MIN_ROWS} rows are required.")
    if not 0.005 <= fraud_rate <= 0.5:
        raise DatasetError("Fraud rate must be between 0.5% and 50%.")

    rng = np.random.default_rng(seed)
    n_fraud = max(int(round(rows * fraud_rate)), MIN_FRAUD_ROWS)
    n_legit = rows - n_fraud

    mature = lambda n: np.minimum(rng.gamma(2.0, 420.0, n) + 30, 6000)  # noqa: E731
    fresh = lambda hi: (lambda n: rng.uniform(0, hi, n))  # noqa: E731
    everyday_channels, everyday_types = [0.5, 0.25, 0.1, 0.15], [0.55, 0.25, 0.20]

    def legit_normal(n, p_new_benef=0.10):
        return _segment(
            rng, n, ratio=(0.0, 0.55), balance=(1.2, 12), count_1h=0.4, extra_24h=1.4,
            gap_scale=1400, age=mature, hours_p=_LEGIT_HOUR_P, p_new_benef=p_new_benef,
            p_new_device=0.03, p_location=0.05, channel_p=everyday_channels, type_p=everyday_types,
        )

    n_unusual = int(n_legit * 0.05)       # genuine but out-of-pattern (travel, big purchase)
    n_onboarding = int(n_legit * 0.06)    # brand-new customers making first small payments
    n_busy = int(n_legit * 0.08)          # genuine busy sessions: several payments in an hour
    legit = pd.concat(
        [
            legit_normal(n_legit - n_unusual - n_onboarding - n_busy),
            _segment(
                rng, n_busy, ratio=(0.0, 0.5), balance=(1.2, 12), count_1h=2.5, extra_24h=2.5,
                gap_scale=30, age=mature, hours_p=_LEGIT_HOUR_P, p_new_benef=0.15, p_new_device=0.03,
                p_location=0.05, channel_p=everyday_channels, type_p=everyday_types, min_count_1h=1,
                gap_range=(1.5, 40.0),
            ),
            _segment(
                rng, n_unusual, ratio=(1.3, 0.6), balance=(3, 6), count_1h=0.3, extra_24h=2.0,
                gap_scale=900, age=mature, hours_p=0.8 * _LEGIT_HOUR_P + 0.2 * _NIGHT_HOUR_P,
                p_new_benef=0.5, p_new_device=0.15, p_location=0.4,
                channel_p=everyday_channels, type_p=everyday_types,
            ),
            _segment(
                rng, n_onboarding, ratio=(0.0, 0.2), balance=(1.2, 14), count_1h=0.1,
                extra_24h=0.6, gap_scale=3000, age=fresh(30), hours_p=_LEGIT_HOUR_P,
                p_new_benef=0.7, p_new_device=0.05, p_location=0.04,
                channel_p=[0.6, 0.3, 0.04, 0.06], type_p=everyday_types,
            ),
        ]
    )

    n_takeover = int(n_fraud * 0.38)   # account takeover: new device, new payee, large amount
    n_velocity = int(n_fraud * 0.22)   # rapid bursts of payments
    n_mule = int(n_fraud * 0.13)       # freshly opened account drained quickly
    n_scam = int(n_fraud * 0.15)       # customer coerced into paying a stranger from their own device
    n_stealth = n_fraud - n_takeover - n_velocity - n_mule - n_scam  # mimics normal behaviour
    fraud = pd.concat(
        [
            _segment(
                rng, n_scam, ratio=(1.9, 0.7), balance=(5, 3), count_1h=0.3, extra_24h=1.0,
                gap_scale=900, age=mature, hours_p=_LEGIT_HOUR_P, p_new_benef=0.96,
                p_new_device=0.04, p_location=0.06, channel_p=[0.6, 0.38, 0.01, 0.01],
                type_p=[0.9, 0.02, 0.08],
            ),
            _segment(
                rng, n_takeover, ratio=(1.7, 0.8), balance=(5, 3), count_1h=1.2, extra_24h=1.5,
                gap_scale=600, age=mature, hours_p=0.65 * _LEGIT_HOUR_P + 0.35 * _NIGHT_HOUR_P,
                p_new_benef=0.88, p_new_device=0.75, p_location=0.5,
                channel_p=[0.55, 0.4, 0.03, 0.02], type_p=[0.8, 0.05, 0.15],
            ),
            _segment(
                rng, n_velocity, ratio=(-0.3, 0.6), balance=(1.5, 8), count_1h=3.0, extra_24h=3.0,
                gap_scale=10, age=mature, hours_p=0.75 * _LEGIT_HOUR_P + 0.25 * _NIGHT_HOUR_P,
                p_new_benef=0.8, p_new_device=0.7, p_location=0.35,
                channel_p=[0.25, 0.4, 0.05, 0.3], type_p=[0.3, 0.1, 0.6], min_count_1h=4,
                gap_range=(0.1, 3.0),
            ),
            _segment(
                rng, n_mule, ratio=(0.8, 0.7), balance=(6, 2), count_1h=0.6, extra_24h=1.0,
                gap_scale=500, age=fresh(20), hours_p=0.8 * _LEGIT_HOUR_P + 0.2 * _NIGHT_HOUR_P,
                p_new_benef=0.9, p_new_device=0.3, p_location=0.25,
                channel_p=[0.5, 0.4, 0.08, 0.02], type_p=[0.85, 0.05, 0.10],
            ),
            legit_normal(n_stealth, p_new_benef=0.3),
        ]
    )

    legit[LABEL_COLUMN] = 0
    fraud[LABEL_COLUMN] = 1
    data = pd.concat([legit, fraud], ignore_index=True)
    return data.sample(frac=1.0, random_state=seed).reset_index(drop=True)


def validate_dataframe(data: pd.DataFrame) -> pd.DataFrame:
    """Check an uploaded dataset against the raw schema and return a cleaned copy.

    Cleaning mirrors the base paper's steps: duplicate removal, missing-value
    assessment, format consistency checks and removal of impossible values.
    """
    data = data.rename(columns=lambda c: str(c).strip().lower())
    required = list(RAW_COLUMNS) + [LABEL_COLUMN]
    missing = [c for c in required if c not in data.columns]
    if missing:
        raise DatasetError("Missing required column(s): " + ", ".join(missing))
    data = data[required].copy()

    for column in NUMERIC_RAW + [LABEL_COLUMN]:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    for column in ("channel", "txn_type"):
        data[column] = data[column].astype(str).str.strip().str.lower()

    before = len(data)
    data = data.dropna().drop_duplicates()
    data = data[
        (data["amount"] > 0)
        & (data["amount_to_avg_ratio"] >= 0)
        & (data["balance_ratio"] >= 0)
        & (data["txn_count_1h"] >= 0)
        & (data["txn_count_24h"] >= 0)
        & (data["minutes_since_last_txn"] >= 0)
        & (data["account_age_days"] >= 0)
        & data["hour"].between(0, 23)
        & data["channel"].isin(CHANNELS)
        & data["txn_type"].isin(TXN_TYPES)
        & data[LABEL_COLUMN].isin([0, 1])
    ]
    for column in ("is_new_beneficiary", "is_new_device", "is_location_mismatch"):
        data = data[data[column].isin([0, 1])]

    if len(data) < MIN_ROWS:
        raise DatasetError(
            f"Only {len(data)} of {before} rows are valid; at least {MIN_ROWS} are required."
        )
    fraud_rows = int(data[LABEL_COLUMN].sum())
    if fraud_rows < MIN_FRAUD_ROWS or fraud_rows > len(data) - MIN_FRAUD_ROWS:
        raise DatasetError(
            f"Both classes need at least {MIN_FRAUD_ROWS} rows "
            f"(found {fraud_rows} fraud, {len(data) - fraud_rows} non-fraud)."
        )
    data[LABEL_COLUMN] = data[LABEL_COLUMN].astype(int)
    return data.reset_index(drop=True)


def load_csv(path: Path) -> pd.DataFrame:
    try:
        data = pd.read_csv(path)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        raise DatasetError("The file could not be read as CSV.") from exc
    return validate_dataframe(data)
