"""Per-game profiles stored as JSON files in pc/profiles/.

A profile pins the settings that work for one game:

    {
      "exe": "game.exe",
      "filter": "lanczos",
      "framegen": "interp2x",
      "mode": "aspect",
      "capture_fps": 60,
      "out_fps": 120,
      "sharpen": 0.3,
      "click_through": false
    }

Profiles are matched to windows by `exe` (case-insensitive) or `title`.
"""

from __future__ import annotations

import json
import os

PROFILE_KEYS = ("exe", "title", "filter", "framegen", "mode",
                "capture_fps", "out_fps", "sharpen", "click_through")


class ProfileStore:
    def __init__(self, directory: str):
        self.directory = directory
        os.makedirs(directory, exist_ok=True)

    def _path(self, name: str) -> str:
        safe = "".join(c for c in name if c.isalnum() or c in "-_ ").strip() or "profile"
        return os.path.join(self.directory, safe + ".json")

    def list(self) -> list[str]:
        return sorted(os.path.splitext(f)[0] for f in os.listdir(self.directory)
                      if f.endswith(".json"))

    def load(self, name: str) -> dict:
        with open(self._path(name), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return {k: v for k, v in data.items() if k in PROFILE_KEYS}

    def save(self, name: str, data: dict) -> None:
        clean = {k: v for k, v in data.items() if k in PROFILE_KEYS}
        with open(self._path(name), "w", encoding="utf-8") as fh:
            json.dump(clean, fh, indent=2)

    def match(self, exe: str | None, title: str | None) -> str | None:
        """Return the name of the first profile matching this window."""
        for name in self.list():
            try:
                p = self.load(name)
            except Exception:
                continue
            if exe and p.get("exe") and p["exe"].lower() == exe.lower():
                return name
            if title and p.get("title") and p["title"].lower() in title.lower():
                return name
        return None
