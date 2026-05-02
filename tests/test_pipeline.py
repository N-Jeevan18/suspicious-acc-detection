import os
import tempfile

import pandas as pd
import pytest

from analytics import load_csv, run_pipeline, validate_dataframe


def _minimal_df(n: int = 12) -> pd.DataFrame:
    rows = []
    for i in range(n):
        rows.append(
            {
                "user_id": i + 1,
                "login_time": 120 + i * 3,
                "location": "Office" if i % 2 == 0 else "Home",
                "action_count": 5 + i,
                "orders": 2,
                "cancellations": 0 if i < n - 2 else 5,
                "failed_login_count": 0 if i < n - 1 else 15,
                "distinct_locations_7d": 1,
                "night_login_ratio": 0.1,
                "session_count": 3,
                "avg_session_minutes": 25,
                "data_export_count": 0,
                "privilege_change_count": 0,
                "password_reset_count": 0,
                "payment_failed_count": 0,
                "vpn_or_proxy_flag": 0,
            }
        )
    return pd.DataFrame(rows)


def test_validate_columns():
    df = _minimal_df()
    validate_dataframe(df)
    bad = df.drop(columns=["failed_login_count"])
    with pytest.raises(ValueError):
        validate_dataframe(bad)


def test_load_csv_roundtrip():
    df = _minimal_df()
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w", newline="") as f:
        df.to_csv(f.name, index=False)
        path = f.name
    try:
        loaded = load_csv(path)
        assert list(loaded.columns) == list(df.columns)
    finally:
        os.unlink(path)


def test_pipeline_outputs():
    df = _minimal_df(15)
    res = run_pipeline(df, contamination=0.1, save_artifacts=False, save_plots=False)
    assert "suspicious" in res.results_df.columns
    assert len(res.results_df) == 15
    assert res.summary["n_rows"] == 15
    assert "why_flagged" in res.results_df.columns
