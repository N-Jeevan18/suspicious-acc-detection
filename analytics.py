"""
User behavior analytics using Isolation Forest + Local Outlier Factor (no K-means).
Optional PCA for 2D visualization only.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

from config import ARTIFACTS_DIR, BASE_DIR

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = [
    "user_id",
    "login_time",
    "location",
    "action_count",
    "orders",
    "cancellations",
    "failed_login_count",
    "distinct_locations_7d",
    "night_login_ratio",
    "session_count",
    "avg_session_minutes",
    "data_export_count",
    "privilege_change_count",
    "password_reset_count",
    "payment_failed_count",
    "vpn_or_proxy_flag",
]

NUMERIC_COLUMNS = [c for c in REQUIRED_COLUMNS if c != "user_id" and c != "location"]


@dataclass
class PipelineResult:
    results_df: pd.DataFrame
    chart_points: list[dict[str, Any]]
    summary: dict[str, Any]


def validate_dataframe(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    if len(df) < 5:
        raise ValueError("Need at least 5 rows for stable LOF / Isolation Forest.")


def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    validate_dataframe(df)
    return df


def _safe_minmax(s: pd.Series) -> pd.Series:
    lo, hi = float(s.min()), float(s.max())
    if hi - lo < 1e-12:
        return pd.Series(0.0, index=s.index)
    return (s - lo) / (hi - lo)


def _rule_flags(row: pd.Series) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if row.get("failed_login_count", 0) >= 8:
        reasons.append("high failed logins")
    if row.get("night_login_ratio", 0) >= 0.55:
        reasons.append("mostly night logins")
    if row.get("distinct_locations_7d", 0) >= 5:
        reasons.append("many distinct locations")
    if row.get("privilege_change_count", 0) >= 3:
        reasons.append("repeated privilege changes")
    if row.get("password_reset_count", 0) >= 3:
        reasons.append("many password resets")
    if row.get("data_export_count", 0) >= 5:
        reasons.append("high data export volume")
    if row.get("payment_failed_count", 0) >= 6:
        reasons.append("many failed payments")
    if row.get("vpn_or_proxy_flag", 0) >= 1 and row.get("failed_login_count", 0) >= 3:
        reasons.append("VPN/proxy with failed logins")
    return (len(reasons) > 0, reasons)


def _top_z_reasons(z_row: np.ndarray, names: list[str], k: int = 3) -> list[str]:
    idx = np.argsort(-np.abs(z_row))[:k]
    out = []
    for i in idx:
        if np.abs(z_row[i]) < 0.5:
            continue
        direction = "high" if z_row[i] > 0 else "low"
        out.append(f"{names[i]} unusually {direction} (z={z_row[i]:.2f})")
    return out


def run_pipeline(
    df: pd.DataFrame,
    *,
    contamination: float = 0.08,
    random_state: int = 42,
    save_artifacts: bool = True,
    save_plots: bool = True,
) -> PipelineResult:
    validate_dataframe(df)
    work = df.copy()
    work["location"] = work["location"].fillna("Unknown").astype(str)

    user_ids = work["user_id"].values
    feature_df = work.drop(columns=["user_id"])
    feature_df = pd.get_dummies(feature_df, columns=["location"], drop_first=True)
    feature_names = list(feature_df.columns)
    X = feature_df.to_numpy(dtype=float)
    n = len(X)

    scaler = StandardScaler()
    Xs = scaler.fit_transform(X)

    n_neighbors = max(2, min(20, n - 1))
    iforest = IsolationForest(
        n_estimators=300,
        contamination=min(max(contamination, 0.01), 0.5),
        random_state=random_state,
        bootstrap=True,
    )
    if_labels = iforest.fit_predict(Xs)

    lof = LocalOutlierFactor(
        n_neighbors=n_neighbors,
        contamination=min(max(contamination, 0.01), 0.5),
        novelty=False,
    )
    lof_labels = lof.fit_predict(Xs)

    if_anomaly = if_labels == -1
    lof_anomaly = lof_labels == -1

    if_depth = -iforest.decision_function(Xs)
    lof_score = -lof.negative_outlier_factor_

    r_if = rankdata(if_depth) / n
    r_lof = rankdata(lof_score) / n
    blended_rank = 0.55 * r_if + 0.45 * r_lof
    quantile_cut = float(np.quantile(blended_rank, 1.0 - contamination))
    rank_anomaly = blended_rank >= quantile_cut

    z = (Xs - Xs.mean(axis=0)) / (Xs.std(axis=0) + 1e-9)

    rule_hit = np.zeros(n, dtype=bool)
    rule_reasons: list[list[str]] = []
    for i in range(n):
        row = work.iloc[i]
        hit, rs = _rule_flags(row)
        rule_hit[i] = hit
        rule_reasons.append(rs)

    suspicious = if_anomaly | lof_anomaly | rank_anomaly | rule_hit

    action_norm = _safe_minmax(work["action_count"])
    cancel_norm = _safe_minmax(work["cancellations"])
    failed_norm = _safe_minmax(work["failed_login_count"])
    risk_raw = 0.35 * cancel_norm + 0.25 * action_norm + 0.4 * failed_norm
    risk_percent = (risk_raw * 100).round(2)

    def risk_label(p: float) -> str:
        if p < 30:
            return "Normal"
        if p < 70:
            return "Medium"
        return "High"

    explain: list[str] = []
    for i in range(n):
        parts: list[str] = []
        if if_anomaly[i]:
            parts.append("Isolation Forest outlier")
        if lof_anomaly[i]:
            parts.append("LOF density outlier")
        if rank_anomaly[i] and not (if_anomaly[i] and lof_anomaly[i]):
            parts.append("high blended anomaly rank")
        parts.extend(_top_z_reasons(z[i], feature_names))
        if rule_reasons[i]:
            parts.append("rules: " + ", ".join(rule_reasons[i]))
        explain.append("; ".join(parts) if parts else "within normal range")

    pca = PCA(n_components=2, random_state=random_state)
    xy = pca.fit_transform(Xs)

    out = pd.DataFrame(
        {
            "user_id": user_ids,
            "login_time": work["login_time"].values,
            "location": work["location"].values,
            "action_count": work["action_count"].values,
            "orders": work["orders"].values,
            "cancellations": work["cancellations"].values,
            "failed_login_count": work["failed_login_count"].values,
            "distinct_locations_7d": work["distinct_locations_7d"].values,
            "night_login_ratio": work["night_login_ratio"].values,
            "session_count": work["session_count"].values,
            "avg_session_minutes": work["avg_session_minutes"].values,
            "data_export_count": work["data_export_count"].values,
            "privilege_change_count": work["privilege_change_count"].values,
            "password_reset_count": work["password_reset_count"].values,
            "payment_failed_count": work["payment_failed_count"].values,
            "vpn_or_proxy_flag": work["vpn_or_proxy_flag"].values,
            "if_outlier": if_anomaly,
            "lof_outlier": lof_anomaly,
            "blended_rank": blended_rank.round(4),
            "suspicious": suspicious,
            "risk_percent": risk_percent,
            "risk_label": risk_percent.apply(risk_label),
            "why_flagged": explain,
            "pca_x": xy[:, 0],
            "pca_y": xy[:, 1],
        }
    )

    chart_points = [
        {
            "user_id": int(out.iloc[i]["user_id"]),
            "x": float(xy[i, 0]),
            "y": float(xy[i, 1]),
            "suspicious": bool(suspicious[i]),
            "risk_label": out.iloc[i]["risk_label"],
        }
        for i in range(n)
    ]

    summary = {
        "algorithm": "IsolationForest + LocalOutlierFactor + rule_engine",
        "n_rows": n,
        "n_suspicious": int(suspicious.sum()),
        "contamination": contamination,
        "n_neighbors_lof": n_neighbors,
        "feature_count": len(feature_names),
        "feature_names": feature_names,
    }

    if save_artifacts:
        bundle = {
            "scaler": scaler,
            "iforest": iforest,
            "pca": pca,
            "feature_names": feature_names,
            "contamination": contamination,
            "random_state": random_state,
        }
        joblib.dump(bundle, os.path.join(ARTIFACTS_DIR, "latest_model.joblib"))

    anomalies = out[out["suspicious"]]
    anomalies.to_csv(os.path.join(BASE_DIR, "anomalous_user_behavior.csv"), index=False)

    if save_plots:
        _save_plots(out, xy, suspicious)

    logger.info(
        "pipeline_done rows=%s suspicious=%s contamination=%s",
        n,
        int(suspicious.sum()),
        contamination,
    )

    return PipelineResult(results_df=out, chart_points=chart_points, summary=summary)


def _save_plots(out: pd.DataFrame, xy: np.ndarray, suspicious: np.ndarray) -> None:
    import matplotlib.pyplot as plt
    import seaborn as sns

    static_dir = os.path.join(BASE_DIR, "static")
    os.makedirs(static_dir, exist_ok=True)

    num_cols = [
        "login_time",
        "action_count",
        "failed_login_count",
        "night_login_ratio",
    ]
    fig, axes = plt.subplots(2, 2, figsize=(10, 8))
    axes = axes.ravel()
    for ax, col in zip(axes, num_cols):
        out[col].hist(bins=15, ax=ax)
        ax.set_title(col)
    plt.tight_layout()
    plt.savefig(os.path.join(static_dir, "histogram.png"))
    plt.close()

    plt.figure(figsize=(8, 5))
    sns.scatterplot(x=xy[:, 0], y=xy[:, 1], hue=suspicious, palette="coolwarm", s=60)
    plt.title("PCA view (2D) — hue = suspicious")
    plt.xlabel("PC1")
    plt.ylabel("PC2")
    plt.savefig(os.path.join(static_dir, "pca_anomaly.png"))
    plt.close()


def results_to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    cols = [
        "user_id",
        "login_time",
        "location",
        "action_count",
        "orders",
        "cancellations",
        "failed_login_count",
        "distinct_locations_7d",
        "night_login_ratio",
        "session_count",
        "avg_session_minutes",
        "data_export_count",
        "privilege_change_count",
        "password_reset_count",
        "payment_failed_count",
        "vpn_or_proxy_flag",
        "if_outlier",
        "lof_outlier",
        "blended_rank",
        "suspicious",
        "risk_percent",
        "risk_label",
        "why_flagged",
        "pca_x",
        "pca_y",
    ]
    sub = df[cols].copy()
    bool_cols = {"if_outlier", "lof_outlier", "suspicious"}
    out: list[dict[str, Any]] = []
    for rec in sub.to_dict(orient="records"):
        clean: dict[str, Any] = {}
        for k, v in rec.items():
            if hasattr(v, "item"):
                v = v.item()
            if k in bool_cols:
                clean[k] = bool(v)
            elif k == "user_id":
                clean[k] = int(v)
            elif isinstance(v, float):
                clean[k] = float(v)
            elif isinstance(v, (int, np.integer)):
                clean[k] = int(v)
            else:
                clean[k] = v
        out.append(clean)
    return out
