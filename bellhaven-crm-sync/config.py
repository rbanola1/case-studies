"""Settings. The token comes from the environment or a local .env file, never from code."""
import os
from pathlib import Path

HERE = Path(__file__).parent
if (HERE / ".env").exists():
    for line in (HERE / ".env").read_text(encoding="utf8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())

BASE_URL = os.environ.get("BASE_URL", "https://analyst-assessment-production.up.railway.app").rstrip("/")
TOKEN = os.environ.get("CRM_TOKEN", "")
DB_PATH = os.environ.get("DB_PATH", str(HERE / "decisions.db"))
PORT = int(os.environ.get("PORT", "8765"))
PARENT_NAME = "Bellhaven Senior Living"
