"""Run logs: one folder per job with run.jsonl, frames/ and summary.json."""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from .config import atomic_write_text


class RunWriter:
    def __init__(self, directory: Path) -> None:
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._log_path = self.dir / "run.jsonl"
        self._fh = open(self._log_path, "a", encoding="utf-8", newline="\n")
        self._closed = False

    def log(self, event: dict[str, Any]) -> None:
        record = dict(event)
        record.setdefault("t", time.time())
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            if self._closed:
                return
            self._fh.write(line)
            self._fh.flush()

    def save_frame(self, step: int, jpeg: bytes) -> Path:
        frames_dir = self.dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        path = frames_dir / f"step_{int(step):04d}.jpg"
        path.write_bytes(jpeg)
        return path

    def write_summary(self, summary: dict[str, Any]) -> None:
        atomic_write_text(self.dir / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2, default=str))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._fh.flush()
                self._fh.close()
            except Exception:
                pass


class RunStore:
    def __init__(self, base_dir: Path, keep: int = 20) -> None:
        self.base_dir = Path(base_dir)
        self.keep = max(0, int(keep))

    def list_runs(self) -> list[Path]:
        if not self.base_dir.is_dir():
            return []
        runs = [
            p
            for p in self.base_dir.iterdir()
            if p.is_dir() and p.name and p.name[0].isdigit()
        ]
        runs.sort(key=lambda p: p.name, reverse=True)
        return runs

    def latest_dir(self) -> Path | None:
        runs = self.list_runs()
        return runs[0] if runs else None

    def prune(self) -> None:
        if not self.base_dir.is_dir():
            return
        runs = list(reversed(self.list_runs()))  # oldest first
        excess = len(runs) - self.keep
        for path in runs[: max(0, excess)]:
            try:
                shutil.rmtree(path, ignore_errors=True)
            except Exception:
                pass

    def start_run(self, meta: dict[str, Any]) -> RunWriter:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        base_name = time.strftime("%Y%m%d-%H%M%S", time.localtime())
        run_dir = self.base_dir / base_name
        suffix = 2
        while run_dir.exists():
            run_dir = self.base_dir / f"{base_name}-{suffix}"
            suffix += 1
        run_dir.mkdir(parents=True, exist_ok=True)
        writer = RunWriter(run_dir)
        writer.log({"event": "start", **meta})
        # Prune after creating so that at most ``keep`` runs remain afterwards.
        self.prune()
        return writer
