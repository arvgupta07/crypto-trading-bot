"""Simple JSONL/file logger for bot observability."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class Journal:
    def __init__(self, base_path: str = "logs") -> None:
        self.base = Path(base_path)
        self.base.mkdir(parents=True, exist_ok=True)
        self.prompts = self.base / "prompts.log"
        self.llm_requests = self.base / "llm_requests.log"
        self.decisions = self.base / "decisions.jsonl"
        self.diary = self.base / "diary.jsonl"
        self.metrics = self.base / "metrics.json"

    def append_text(self, file_path: Path, text: str) -> None:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with file_path.open("a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")

    def append_jsonl(self, file_path: Path, payload: dict[str, Any]) -> None:
        self.append_text(file_path, json.dumps(payload, ensure_ascii=True))

    def set_metrics(self, payload: dict[str, Any]) -> None:
        with self.metrics.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

