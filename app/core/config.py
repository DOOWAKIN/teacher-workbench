import json
import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[2]


class Config:
    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir or os.environ.get("TW_DATA_DIR", APP_ROOT / "data")).resolve()
        self.upload_dir = self.data_dir / "uploads"
        self.backup_dir = self.data_dir / "backups"
        self.log_dir = self.data_dir / "logs"
        for p in (self.data_dir, self.upload_dir, self.backup_dir, self.log_dir):
            p.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "workbench.db"
        self.config_path = self.data_dir / "config.json"
        defaults = {
            "host": os.environ.get("TW_HOST", "0.0.0.0"),
            "port": int(os.environ.get("TW_PORT", "8080")),
            "teacher_username": "admin",
            "teacher_password": "admin123",
            "backup_keep": 10,
            "session_hours": 12,
            "max_upload_mb": 100,
        }
        saved = {}
        if self.config_path.exists():
            try:
                saved = json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:
                saved = {}
        defaults.update(saved)
        self.settings = defaults
        self.save_config()

    def save_config(self):
        self.config_path.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
