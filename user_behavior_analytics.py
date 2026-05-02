"""
CLI entry: run analytics on default or given CSV (writes anomalies + static plots).
Core logic lives in analytics.py (Isolation Forest + LOF, not K-means).
"""

import argparse
import logging
import sys

from config import DEFAULT_CSV
from analytics import load_csv, run_pipeline

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def main() -> int:
    p = argparse.ArgumentParser(description="User behavior analytics pipeline")
    p.add_argument("csv", nargs="?", default=DEFAULT_CSV, help="Path to user_behavior CSV")
    p.add_argument("--contamination", type=float, default=0.08, help="Expected outlier fraction hint")
    args = p.parse_args()
    df = load_csv(args.csv)
    res = run_pipeline(df, contamination=args.contamination, save_artifacts=True, save_plots=True)
    print(res.results_df[["user_id", "suspicious", "risk_label", "why_flagged"]].to_string())
    print(f"\nSummary: {res.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
