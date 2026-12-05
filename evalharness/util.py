"""Small shared helpers: ids, timestamps, canonical JSON, hashing, atomic writes."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def now_iso() -> str:
    """UTC timestamp with millisecond precision, e.g. 2026-12-05T04:00:00.123Z."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def canonical_json(obj: Any) -> str:
    """Stable serialisation used for hashing; never depends on dict insertion order."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def short_hash(obj: Any, n: int = 12) -> str:
    return sha256_text(canonical_json(obj))[:n]


def stable_json_dumps(obj: Any, indent: int | None = 2) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=indent, default=str)


def atomic_write_text(path: Path, text: str) -> None:
    """Write via a temp file in the same directory, then replace.

    Cassettes and reports are read by other threads/processes; a torn file is
    never acceptable evidence.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, obj: Any) -> None:
    atomic_write_text(path, stable_json_dumps(obj) + "\n")


def estimate_tokens(text: str) -> int:
    """Cheap deterministic token estimate (~3.4 chars/token for mixed zh/en).

    Real providers return usage; this keeps the offline mock path honest about
    the fact that token accounting is an estimate, never a guess presented as
    measured usage.
    """
    if not text:
        return 0
    return max(1, int(math.ceil(len(text) / 3.4)))


def percentile(values: list[float], q: float) -> float:
    """Linear-interpolated percentile; q in [0, 1]. Returns 0.0 for empty input."""
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    ordered = sorted(float(v) for v in values)
    pos = (len(ordered) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def pct(part: float, whole: float, digits: int = 1) -> str:
    if not whole:
        return "0.0%"
    return f"{100.0 * part / whole:.{digits}f}%"


def truncate(text: str, limit: int = 2000) -> str:
    if text is None:
        return ""
    return text if len(text) <= limit else text[: limit - 1] + "…"
