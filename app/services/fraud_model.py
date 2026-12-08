"""Real-time scoring with the active Random Forest model."""
import threading
from pathlib import Path

import joblib
import pandas as pd
from flask import current_app

from ..models import ModelRun
from .features import to_matrix

_lock = threading.Lock()
_cache = {"run_id": None, "bundle": None}


class ModelUnavailable(RuntimeError):
    """No trained model is active, so transactions cannot be scored."""


def active_run() -> ModelRun | None:
    return ModelRun.query.filter_by(is_active=True).first()


def _bundle_for(run: ModelRun):
    with _lock:
        if _cache["run_id"] != run.id:
            path = Path(current_app.config["MODEL_DIR"]) / run.artifact_path
            if not path.exists():
                raise ModelUnavailable(f"Model artifact {run.artifact_path} is missing.")
            _cache["bundle"] = joblib.load(path)
            _cache["run_id"] = run.id
            # Single-row scoring is faster without process fan-out.
            _cache["bundle"]["model"].set_params(n_jobs=1)
        return _cache["bundle"]


def score(raw_features: dict) -> tuple[float, float, ModelRun]:
    """Return (fraud probability, decision threshold, model run) for one transaction."""
    run = active_run()
    if run is None:
        raise ModelUnavailable("No active fraud model. Train one from Admin → Model.")
    bundle = _bundle_for(run)
    matrix = to_matrix(pd.DataFrame([raw_features]))
    probability = float(bundle["model"].predict_proba(bundle["scaler"].transform(matrix))[0, 1])
    return probability, float(run.threshold), run
