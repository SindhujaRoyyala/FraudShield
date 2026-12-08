"""Random Forest training and evaluation.

Protocol (adapted from the base paper's tabular scenario):
  1. stratified 70 / 15 / 15 train / validation / test split
  2. MinMax scaling fitted on the training split only
  3. SMOTE-ENN resampling (ratio 0.3) on the training split only
  4. Random Forest fit
  5. decision threshold chosen on the validation split: maximise F1 subject
     to a minimum precision; frozen before the test split is touched
  6. Accuracy, precision, recall, F1, PR-AUC and ROC-AUC measured on the test split

Every number stored in ``ModelRun.metrics`` is computed here from data;
nothing is hard-coded.
"""
import secrets
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from flask import current_app
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler

from ..extensions import db
from ..models import Dataset, ModelRun
from ..utils.timeutil import utcnow
from .features import FEATURE_LABELS, LABEL_COLUMN, MODEL_FEATURES, to_matrix

RF_PARAMS = {
    "n_estimators": 200,
    "max_depth": 18,
    "min_samples_leaf": 2,
    "max_features": "sqrt",
    "n_jobs": -1,
}
SMOTE_RATIO = 0.3
THRESHOLD_GRID = np.round(np.arange(0.05, 0.951, 0.01), 2)


def _resample(x, y, seed):
    """SMOTE-ENN on the training split; returns (x, y, strategy_label)."""
    minority_ratio = y.sum() / max(len(y) - y.sum(), 1)
    if minority_ratio >= SMOTE_RATIO:
        return x, y, "none (minority share already above the SMOTE target)"
    try:
        from imblearn.combine import SMOTEENN
        from imblearn.over_sampling import SMOTE
    except ImportError:  # pragma: no cover - imbalanced-learn is a listed requirement
        return x, y, "none (imbalanced-learn not installed; class_weight used instead)"
    sampler = SMOTEENN(
        smote=SMOTE(sampling_strategy=SMOTE_RATIO, random_state=seed), random_state=seed
    )
    x_res, y_res = sampler.fit_resample(x, y)
    return x_res, y_res, f"SMOTE-ENN (sampling ratio {SMOTE_RATIO})"


def _scores(y_true, probability, threshold):
    predicted = (probability >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, predicted, labels=[0, 1]).ravel()
    return {
        "accuracy": float(accuracy_score(y_true, predicted)),
        "precision": float(precision_score(y_true, predicted, zero_division=0)),
        "recall": float(recall_score(y_true, predicted, zero_division=0)),
        "f1": float(f1_score(y_true, predicted, zero_division=0)),
        "pr_auc": float(average_precision_score(y_true, probability)),
        "roc_auc": float(roc_auc_score(y_true, probability)),
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "support": {"fraud": int(y_true.sum()), "non_fraud": int(len(y_true) - y_true.sum())},
    }


def _select_threshold(y_val, probability, min_precision):
    """Grid-search the threshold on validation data (F1 max, precision floor)."""
    sweep, best, fallback = [], None, None
    for threshold in THRESHOLD_GRID:
        predicted = (probability >= threshold).astype(int)
        precision = precision_score(y_val, predicted, zero_division=0)
        recall = recall_score(y_val, predicted, zero_division=0)
        f1 = f1_score(y_val, predicted, zero_division=0)
        sweep.append(
            {"threshold": float(threshold), "precision": float(precision),
             "recall": float(recall), "f1": float(f1)}
        )
        if precision >= min_precision and (best is None or f1 > best[1]):
            best = (float(threshold), f1)
        if fallback is None or recall > fallback[1]:
            fallback = (float(threshold), recall)
    return (best or fallback)[0], sweep


def _pr_curve(y_true, probability, points=60):
    precision, recall, _ = precision_recall_curve(y_true, probability)
    index = np.unique(np.linspace(0, len(recall) - 1, points).astype(int))
    return [{"recall": float(recall[i]), "precision": float(precision[i])} for i in index][::-1]


def train_model(data: pd.DataFrame, dataset: Dataset, trained_by=None, activate=True) -> ModelRun:
    """Train, evaluate and persist a Random Forest on ``data`` (raw schema + label)."""
    seed = current_app.config["RANDOM_SEED"]
    min_precision = current_app.config["MIN_PRECISION"]
    started = time.perf_counter()

    x = to_matrix(data)
    y = data[LABEL_COLUMN].astype(int).to_numpy()
    x_train, x_rest, y_train, y_rest = train_test_split(
        x, y, test_size=0.30, stratify=y, random_state=seed
    )
    x_val, x_test, y_val, y_test = train_test_split(
        x_rest, y_rest, test_size=0.50, stratify=y_rest, random_state=seed
    )

    scaler = MinMaxScaler().fit(x_train)
    x_train_scaled = scaler.transform(x_train)
    x_res, y_res, resampling = _resample(x_train_scaled, y_train, seed)

    params = dict(RF_PARAMS, random_state=seed)
    if resampling.startswith("none"):
        params["class_weight"] = "balanced_subsample"
    model = RandomForestClassifier(**params).fit(x_res, y_res)

    val_probability = model.predict_proba(scaler.transform(x_val))[:, 1]
    test_probability = model.predict_proba(scaler.transform(x_test))[:, 1]
    threshold, sweep = _select_threshold(y_val, val_probability, min_precision)

    importances = sorted(
        (
            {"feature": name, "label": FEATURE_LABELS[name], "importance": float(value)}
            for name, value in zip(MODEL_FEATURES, model.feature_importances_)
        ),
        key=lambda item: item["importance"],
        reverse=True,
    )
    metrics = {
        "test": _scores(y_test, test_probability, threshold),
        "validation": _scores(y_val, val_probability, threshold),
        "threshold_sweep": sweep,
        "pr_curve": _pr_curve(y_test, test_probability),
        "feature_importance": importances,
        "splits": {"train": int(len(y_train)), "validation": int(len(y_val)), "test": int(len(y_test))},
        "resampling": {
            "strategy": resampling,
            "before": {"fraud": int(y_train.sum()), "non_fraud": int(len(y_train) - y_train.sum())},
            "after": {"fraud": int(y_res.sum()), "non_fraud": int(len(y_res) - y_res.sum())},
        },
        "min_precision": min_precision,
    }

    # The random suffix keeps versions unique when two runs finish in the same second.
    version = f"rf-{utcnow():%Y%m%d-%H%M%S}-{secrets.token_hex(1)}"
    model_dir = Path(current_app.config["MODEL_DIR"])
    model_dir.mkdir(parents=True, exist_ok=True)
    artifact = model_dir / f"{version}.joblib"
    joblib.dump(
        {"model": model, "scaler": scaler, "features": MODEL_FEATURES, "threshold": threshold,
         "version": version},
        artifact,
        compress=3,
    )

    run = ModelRun(
        version=version,
        dataset_id=dataset.id,
        dataset_label=f"{dataset.name} ({dataset.kind})",
        rows_total=int(len(data)),
        fraud_rate=float(y.mean()),
        params={k: v for k, v in params.items() if k != "n_jobs"},
        metrics=metrics,
        threshold=threshold,
        artifact_path=artifact.name,
        training_seconds=round(time.perf_counter() - started, 2),
        trained_by_id=trained_by.id if trained_by else None,
    )
    db.session.add(run)
    db.session.flush()
    if activate:
        activate_run(run)
    db.session.commit()
    return run


def activate_run(run: ModelRun) -> None:
    ModelRun.query.filter(ModelRun.id != run.id).update({"is_active": False})
    run.is_active = True
