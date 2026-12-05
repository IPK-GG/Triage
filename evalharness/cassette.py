"""Record / replay of LLM responses.

Key = sha256(stable(model | messages | tools | temperature | seed | max_tokens))
after stripping volatile fields (timestamps, request ids, ...). A cassette pins
the model side of a run, so an agent-side ablation changes exactly one variable.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

from .util import atomic_write_text, canonical_json, read_json, sha256_text, stable_json_dumps

VOLATILE_KEYS = {
    "timestamp",
    "created_at",
    "created",
    "request_id",
    "response_id",
    "id",
    "trace_id",
    "span_id",
    "latency_ms",
    "duration_ms",
    "elapsed_ms",
}


class CassetteMiss(RuntimeError):
    """Raised in strict replay mode when no recorded response exists for a key."""


def strip_volatile(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: strip_volatile(v) for k, v in obj.items() if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [strip_volatile(v) for v in obj]
    return obj


def request_key(request: dict[str, Any]) -> str:
    payload = {
        "model": request.get("model"),
        "messages": strip_volatile(request.get("messages") or []),
        "tools": strip_volatile(request.get("tools") or []),
        "temperature": request.get("temperature"),
        "seed": request.get("seed"),
        "max_tokens": request.get("max_tokens"),
    }
    return sha256_text(canonical_json(payload))


class CassetteStore:
    def __init__(self, directory: str | Path, mode: str = "auto"):
        if mode not in {"record", "replay", "auto"}:
            raise ValueError(f"bad cassette mode: {mode!r}")
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.mode = mode
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.writes = 0

    def path_for(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def get_or_call(
        self, key: str, request: dict[str, Any], call: Callable[[], dict[str, Any]]
    ) -> tuple[dict[str, Any], bool]:
        """Return (response, replayed)."""
        path = self.path_for(key)
        if self.mode in {"replay", "auto"}:
            cached = read_json(path)
            if cached is not None:
                with self._lock:
                    self.hits += 1
                return cached["response"], True
            if self.mode == "replay":
                with self._lock:
                    self.misses += 1
                raise CassetteMiss(
                    f"no cassette for key {key} in {self.dir}; run once with --mode record"
                )

        response = call()
        record = {
            "key": key,
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "request": request,
            "response": response,
        }
        with self._lock:
            self.writes += 1
            atomic_write_text(path, stable_json_dumps(record) + "\n")
        return response, False

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"hits": self.hits, "misses": self.misses, "writes": self.writes}
