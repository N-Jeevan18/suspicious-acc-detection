import logging
import os
from functools import wraps
from typing import Any, Optional

from flask import Flask, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from analytics import load_csv, results_to_records, run_pipeline
from config import API_KEY, DEFAULT_CSV, MAX_UPLOAD_MB, SECRET_KEY, UPLOAD_FOLDER
from database import get_latest_run, get_run_by_id, init_db, insert_run, list_runs

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["SECRET_KEY"] = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


def _allowed_file(name: str) -> bool:
    return name.lower().endswith(".csv")


def _require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not API_KEY:
            return f(*args, **kwargs)
        key = request.headers.get("X-API-Key", "")
        if key != API_KEY:
            return jsonify({"error": "unauthorized"}), 401
        return f(*args, **kwargs)

    return decorated


def _run_and_persist(
    path: str,
    *,
    source_filename: Optional[str],
    contamination: float,
) -> dict[str, Any]:
    df = load_csv(path)
    pr = run_pipeline(df, contamination=contamination, save_artifacts=True, save_plots=True)
    records = results_to_records(pr.results_df)
    params = {"contamination": contamination, "algorithm": pr.summary["algorithm"]}
    run_id = insert_run(
        source_filename=source_filename,
        row_count=len(records),
        anomaly_count=int(pr.results_df["suspicious"].sum()),
        contamination=contamination,
        params=params,
        results=records,
    )
    return {
        "run_id": run_id,
        "summary": pr.summary,
        "chart_points": pr.chart_points,
        "results": records,
    }


def _ensure_initial_run() -> None:
    latest = get_latest_run()
    if latest is not None:
        return
    if os.path.isfile(DEFAULT_CSV):
        try:
            _run_and_persist(DEFAULT_CSV, source_filename="user_behavior.csv", contamination=0.08)
            logger.info("seeded initial analysis from default CSV")
        except Exception as e:
            logger.warning("could not seed DB: %s", e)


@app.before_request
def _before():
    init_db()


@app.route("/")
def dashboard():
    _ensure_initial_run()
    latest = get_latest_run()
    if latest is None:
        return render_template(
            "index.html",
            users=[],
            chart_points=[],
            run_meta=None,
            error="No data. Upload a CSV or add user_behavior.csv.",
        )
    return render_template(
        "index.html",
        users=latest["results"],
        chart_points=_chart_from_results(latest["results"]),
        run_meta={
            "id": latest["id"],
            "created_at": latest["created_at"],
            "source_filename": latest["source_filename"],
            "row_count": latest["row_count"],
            "anomaly_count": latest["anomaly_count"],
            "contamination": latest["contamination"],
            "params": latest["params"],
        },
        error=None,
    )


def _chart_from_results(results: list[dict]) -> list[dict]:
    return [
        {
            "user_id": r["user_id"],
            "x": r["pca_x"],
            "y": r["pca_y"],
            "suspicious": r["suspicious"],
            "risk_label": r["risk_label"],
        }
        for r in results
    ]


@app.route("/history")
def history():
    runs = list_runs(100)
    return render_template("history.html", runs=runs)


@app.route("/run/<int:run_id>")
def run_detail(run_id: int):
    run = get_run_by_id(run_id)
    if run is None:
        return redirect(url_for("dashboard"))
    return render_template(
        "index.html",
        users=run["results"],
        chart_points=_chart_from_results(run["results"]),
        run_meta={
            "id": run["id"],
            "created_at": run["created_at"],
            "source_filename": run["source_filename"],
            "row_count": run["row_count"],
            "anomaly_count": run["anomaly_count"],
            "contamination": run["contamination"],
            "params": run["params"],
        },
        error=None,
    )


@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return redirect(url_for("dashboard"))
    f = request.files["file"]
    if not f or not f.filename:
        return redirect(url_for("dashboard"))
    if not _allowed_file(f.filename):
        return render_template(
            "index.html",
            users=[],
            chart_points=[],
            run_meta=None,
            error="Only .csv files are allowed.",
        ), 400
    name = secure_filename(f.filename)
    path = os.path.join(UPLOAD_FOLDER, name)
    f.save(path)
    try:
        contamination = float(request.form.get("contamination", 0.08))
    except ValueError:
        contamination = 0.08
    contamination = min(max(contamination, 0.01), 0.45)
    try:
        _run_and_persist(path, source_filename=name, contamination=contamination)
    except ValueError as e:
        return render_template(
            "index.html",
            users=[],
            chart_points=[],
            run_meta=None,
            error=str(e),
        ), 400
    return redirect(url_for("dashboard"))


@app.route("/reanalyze", methods=["POST"])
def reanalyze():
    if not os.path.isfile(DEFAULT_CSV):
        return jsonify({"error": "default CSV missing"}), 400
    try:
        contamination = float(request.form.get("contamination", 0.08))
    except ValueError:
        contamination = 0.08
    contamination = min(max(contamination, 0.01), 0.45)
    _run_and_persist(DEFAULT_CSV, source_filename="user_behavior.csv", contamination=contamination)
    return redirect(url_for("dashboard"))


# --- API v1 ---


@app.route("/api/v1/health")
def api_health():
    return jsonify({"status": "ok", "service": "user-behavior-analytics"})


@app.route("/api/v1/runs")
def api_runs():
    return jsonify({"runs": list_runs(100)})


@app.route("/api/v1/runs/<int:run_id>")
def api_run(run_id: int):
    run = get_run_by_id(run_id)
    if run is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(run)


@app.route("/api/v1/latest")
def api_latest():
    run = get_latest_run()
    if run is None:
        return jsonify({"error": "no runs"}), 404
    return jsonify(run)


@app.route("/api/v1/users")
def api_users():
    run = get_latest_run()
    if run is None:
        return jsonify({"users": []})
    return jsonify({"users": run["results"], "run_id": run["id"]})


@app.route("/api/v1/anomalies")
def api_anomalies():
    run = get_latest_run()
    if run is None:
        return jsonify({"anomalies": []})
    anom = [r for r in run["results"] if r.get("suspicious")]
    return jsonify({"anomalies": anom, "run_id": run["id"], "count": len(anom)})


@app.route("/api/v1/analyze", methods=["POST"])
@_require_api_key
def api_analyze():
    contamination = request.args.get("contamination", 0.08, type=float) or 0.08
    contamination = min(max(contamination, 0.01), 0.45)
    if request.is_json and request.json and "csv_path" in request.json:
        path = request.json["csv_path"]
        if not os.path.isfile(path):
            return jsonify({"error": "csv_path not found"}), 400
        out = _run_and_persist(path, source_filename=os.path.basename(path), contamination=contamination)
        return jsonify(out)
    if "file" in request.files and request.files["file"].filename:
        f = request.files["file"]
        if not _allowed_file(f.filename):
            return jsonify({"error": "csv only"}), 400
        name = secure_filename(f.filename)
        path = os.path.join(UPLOAD_FOLDER, name)
        f.save(path)
        out = _run_and_persist(path, source_filename=name, contamination=contamination)
        return jsonify(out)
    return jsonify({"error": "send multipart file or JSON {csv_path}"}), 400


@app.route("/export/latest.csv")
def export_latest_csv():
    import csv
    import io

    run = get_latest_run()
    if run is None:
        return "No data", 404
    buf = io.StringIO()
    rows = run["results"]
    if not rows:
        return "No rows", 404
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
    buf.seek(0)
    return send_file(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"uba_run_{run['id']}.csv",
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
