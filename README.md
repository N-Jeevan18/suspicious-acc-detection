# User Behavior Analytics

Analyze user activity to surface **suspicious accounts** for security and fraud operations. This project uses **Isolation Forest** and **Local Outlier Factor (LOF)** on a **rich behavioral feature set**, plus a small **rule engine** and a **composite risk score**. **PCA** is used only for **2D visualization**, not for the core outlier decision (no K-means).

## Features

- **Algorithms**: `sklearn.ensemble.IsolationForest`, `sklearn.neighbors.LocalOutlierFactor`, rule-based flags, blended ranking; PCA for charts only.
- **Wide schema**: login/location/actions, commerce fields, failed logins, geo spread, night ratio, sessions, exports, privilege changes, password resets, payment failures, VPN/proxy flag.
- **Web app (Flask)**: dashboard with filters, sortable table, **Chart.js** scatter (PCA) and risk bars, CSV upload, re-run on default file, **run history** (SQLite), CSV export.
- **REST API v1**: health, runs, latest, users, anomalies, analyze (multipart or server-side path when `API_KEY` is set).
- **Artifacts**: latest model bundle saved under `artifacts/latest_model.joblib` (scaler, isolation forest, PCA, feature names).
- **Outputs**: `anomalous_user_behavior.csv`, static plots in `static/`.

## Requirements

- Python **3.10+** (3.12 recommended; CI uses 3.12)

```bash
pip install -r requirements.txt
```

## Run

**Dashboard**

```bash
python app.py
```

Open `http://127.0.0.1:5000`.

**CLI pipeline** (writes anomalies + plots)

```bash
python user_behavior_analytics.py
python user_behavior_analytics.py path/to/data.csv --contamination 0.08
```

## Dataset (`user_behavior.csv`)

Required columns:

| Column | Description |
|--------|-------------|
| `user_id` | Identifier |
| `login_time` | Numeric time / minute-of-day style feature |
| `location` | Category (e.g. Office, Home, Cafe) |
| `action_count` | Activity volume |
| `orders`, `cancellations` | Commerce signals |
| `failed_login_count` | Auth abuse |
| `distinct_locations_7d` | Geo anomaly |
| `night_login_ratio` | 0–1 off-hours usage |
| `session_count`, `avg_session_minutes` | Session shape |
| `data_export_count` | Data exfil hint |
| `privilege_change_count` | Escalation |
| `password_reset_count` | Account takeover hint |
| `payment_failed_count` | Payment abuse |
| `vpn_or_proxy_flag` | 0/1 risky path |

Minimum **5 rows** (LOF/neighbors constraint).

## API (examples)

```http
GET /api/v1/health
GET /api/v1/latest
GET /api/v1/users
GET /api/v1/anomalies
GET /export/latest.csv
```

If `UBA_API_KEY` is set, send header `X-API-Key` for `POST /api/v1/analyze`.

## Configuration (environment)

| Variable | Meaning |
|----------|---------|
| `UBA_UPLOAD_FOLDER` | Upload directory |
| `UBA_DATABASE` | SQLite path (default `uba.db`) |
| `UBA_ARTIFACTS` | Model artifacts directory |
| `UBA_DEFAULT_CSV` | Default dataset path |
| `UBA_MAX_UPLOAD_MB` | Max upload size |
| `UBA_API_KEY` | Optional API key for `/api/v1/analyze` |
| `SECRET_KEY` | Flask secret |
| `MPLBACKEND` | Use `Agg` on headless servers |

## Docker

```bash
docker build -t uba .
docker run -p 5000:5000 -v "%cd%:/app" uba
```

## Tests

```bash
set MPLBACKEND=Agg
python -m pytest -q
```

## Architecture (brief)

1. Load CSV → validate schema → encode categoricals → scale all features.  
2. Train **Isolation Forest** and **LOF**; mark outliers; blend ranks; apply **rules**.  
3. Persist run + per-user JSON in SQLite; expose dashboard and API.  
4. Save `joblib` bundle for reproducibility demos.

Contributions welcome via issues and pull requests.
