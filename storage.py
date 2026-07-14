"""
ذخیره تنظیمات هر کاربر در یک فایل JSON جداگانه.
هر کاربر یک پوشه با user_id داره.
"""

import json
from pathlib import Path
from config import DATA_DIR


class UserStorage:
    def __init__(self, user_id: int):
        self.uid = user_id
        self.dir = DATA_DIR / str(user_id)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.dir / "settings.json"
        self._data: dict = self._load()

    def _load(self) -> dict:
        if self.settings_file.exists():
            try:
                return json.loads(self.settings_file.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def save(self, updates: dict):
        """Merge updates into existing settings and persist."""
        self._data.update(updates)
        self.settings_file.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def header_path(self) -> str:
        """Path where the user's letterhead .docx is stored."""
        return str(self.dir / "header.docx")

    def all(self) -> dict:
        return dict(self._data)
