"""Agent versions used by the ablation ladder."""

from __future__ import annotations

from .react import AgentConfig

VARIANTS: dict[str, AgentConfig] = {
    "baseline": AgentConfig(name="react-baseline"),
    "fix-1-validation": AgentConfig(name="react-fix1-validation", validate_tools=True),
    "fix-2-control": AgentConfig(
        name="react-fix2-control",
        validate_tools=True,
        loop_guard=True,
        retry_transient=True,
        compact_context=True,
    ),
    "fix-3-completion": AgentConfig(
        name="react-fix3-completion",
        validate_tools=True,
        loop_guard=True,
        retry_transient=True,
        compact_context=True,
        completion_check=True,
        parse_repair=True,
    ),
    "fix-4-capability": AgentConfig(
        name="react-fix4-capability",
        validate_tools=True,
        loop_guard=True,
        retry_transient=True,
        compact_context=True,
        completion_check=True,
        parse_repair=True,
        plan_first=True,
        explain_refusals=True,
    ),
}


def get(name: str) -> AgentConfig:
    if name not in VARIANTS:
        raise KeyError(f"unknown agent variant {name!r}; available: {sorted(VARIANTS)}")
    return VARIANTS[name]


KEY_BY_NAME: dict[str, str] = {config.name: key for key, config in VARIANTS.items()}
