import json
from pathlib import Path
from typing import Any

from scanner import normalize_suffixes


DEFAULT_CONFIG = {
    "archive_dir": "",
    "output_dir": "",
    "seven_zip_path": "7z",
    "passwords": [],
    "password_cache": {},
    "jpg_mode_enabled": True,
    "disguised_suffixes": [".jpg", ".jpeg"],
    "log_plaintext_passwords": False,
}


class ConfigStore:
    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path

    def load(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return dict(DEFAULT_CONFIG)

        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return dict(DEFAULT_CONFIG)

        merged = dict(DEFAULT_CONFIG)
        merged.update(data if isinstance(data, dict) else {})
        merged["passwords"] = [str(item) for item in merged.get("passwords", []) if str(item)]
        merged["password_cache"] = {
            str(key): str(value)
            for key, value in merged.get("password_cache", {}).items()
            if str(key) and str(value)
        }
        merged["disguised_suffixes"] = normalize_suffixes(merged.get("disguised_suffixes", []))
        return merged

    def save(self, config: dict[str, Any]) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
