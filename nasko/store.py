"""A tiny thread-safe list of records saved as JSON in data/."""
from __future__ import annotations

import json
import threading
import uuid

from . import config

_LOCK = threading.RLock()


class JsonList:
    def __init__(self, filename: str, keep: int = 2000) -> None:
        self.filename, self.keep = filename, keep

    @property
    def path(self):
        return config.DATA_DIR / self.filename

    def all(self) -> list[dict]:
        with _LOCK:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return data if isinstance(data, list) else []
            except (OSError, ValueError):
                return []

    def save(self, items: list[dict]) -> None:
        with _LOCK:
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(items[-self.keep:], indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def add(self, item: dict) -> dict:
        with _LOCK:
            item = {"id": uuid.uuid4().hex[:8], **item}
            self.save(self.all() + [item])
            return item

    def get(self, item_id: str) -> dict | None:
        return next((i for i in self.all() if i.get("id") == item_id), None)

    def update(self, item_id: str, **changes) -> dict | None:
        with _LOCK:
            items = self.all()
            for i in items:
                if i.get("id") == item_id:
                    i.update(changes)
                    self.save(items)
                    return i
            return None

    def remove(self, item_id: str) -> bool:
        with _LOCK:
            items = self.all()
            keep = [i for i in items if i.get("id") != item_id]
            self.save(keep)
            return len(keep) != len(items)
