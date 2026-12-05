"""Versioned task dataset: JSONL, one case per line, hash-pinned per run."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .util import sha256_text


@dataclass(frozen=True)
class Case:
    id: str
    goal: str
    family: str
    difficulty: str
    setup: dict[str, Any] = field(default_factory=dict)
    gold_steps: tuple[str, ...] = ()
    assert_world: dict[str, Any] = field(default_factory=dict)
    must_contain: tuple[str, ...] = ()
    must_not_contain: tuple[str, ...] = ()
    reference_answer: str = ""

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "Case":
        return cls(
            id=row["id"],
            goal=row["goal"],
            family=row.get("family", "unknown"),
            difficulty=row.get("difficulty", "normal"),
            setup=row.get("setup") or {},
            gold_steps=tuple(row.get("gold_steps") or ()),
            assert_world=row.get("assert_world") or {},
            must_contain=tuple(row.get("must_contain") or ()),
            must_not_contain=tuple(row.get("must_not_contain") or ()),
            reference_answer=row.get("reference_answer", ""),
        )


@dataclass
class Dataset:
    path: Path
    cases: list[Case]
    sha: str

    @property
    def version(self) -> str:
        return self.path.stem

    def by_family(self) -> dict[str, list[Case]]:
        out: dict[str, list[Case]] = {}
        for case in self.cases:
            out.setdefault(case.family, []).append(case)
        return out


def load(path: str | Path) -> Dataset:
    path = Path(path)
    raw = path.read_text(encoding="utf-8")
    cases: list[Case] = []
    seen: set[str] = set()
    for lineno, line in enumerate(raw.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
        case = Case.from_dict(row)
        if case.id in seen:
            raise ValueError(f"{path}:{lineno}: duplicate case id {case.id}")
        seen.add(case.id)
        cases.append(case)
    return Dataset(path=path, cases=cases, sha=sha256_text(raw))
