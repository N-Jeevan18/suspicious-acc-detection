import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.environ.get("UBA_UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))
DATABASE_PATH = os.environ.get("UBA_DATABASE", os.path.join(BASE_DIR, "uba.db"))
ARTIFACTS_DIR = os.environ.get("UBA_ARTIFACTS", os.path.join(BASE_DIR, "artifacts"))
DEFAULT_CSV = os.environ.get("UBA_DEFAULT_CSV", os.path.join(BASE_DIR, "user_behavior.csv"))
MAX_UPLOAD_MB = int(os.environ.get("UBA_MAX_UPLOAD_MB", "16"))
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-me")
API_KEY = os.environ.get("UBA_API_KEY", "")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(ARTIFACTS_DIR, exist_ok=True)
os.makedirs(os.path.join(BASE_DIR, "static"), exist_ok=True)
