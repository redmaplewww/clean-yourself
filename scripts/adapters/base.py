"""Normalized cross-agent data model for clean-yourself adapters."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SkillRecord:
    source: str
    dir_name: str
    name: str
    path: str
    description: str
    desc_chars: int
    desc_tokens: int
    injected_tokens: int
    full_tokens: int
    is_tombstone: bool = False
    usage_hits: int = 0


@dataclass
class RuleRecord:
    source: str
    path: str
    tokens: int
    chars: int
    always_on: bool = True
    notes: str = ""


@dataclass
class McpRecord:
    name: str
    source: str
    tool_count: int
    injected_tokens: int
    schema_bytes: int = 0
    call_count: int = 0
    session_count: int = 0
    enabled: bool = True


@dataclass
class HookRecord:
    name: str
    source: str
    events: list[str] = field(default_factory=list)
    command_count: int = 0


@dataclass
class TurnRecord:
    turn_index: int
    timestamp: float | None
    model: str
    fresh_input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int
    thinking_chars: int = 0
    visible_chars: int = 0
    tool_names: list[str] = field(default_factory=list)
    had_checkpoint_before: bool = False
    had_system_msg_before: bool = False
    had_error_before: bool = False
    is_polling: bool = False
    polling_kind: str = ""
    is_dispatch_send: bool = False
    is_dispatch_meta: bool = False
    is_read_only_explore: bool = False
    direct_source_edits: int = 0
    direct_source_edit_out_tokens: float = 0.0
    subagent_calls: list[tuple[str, str]] = field(default_factory=list)  # (type, model)

    @property
    def context_tokens(self) -> int:
        return self.fresh_input_tokens + self.cache_read_tokens


@dataclass
class SessionRecord:
    session_id: str
    turns: list[TurnRecord] = field(default_factory=list)
    used_skills: set[str] = field(default_factory=set)
    used_mcps: dict[str, int] = field(default_factory=dict)
    file_read_counts: dict[str, int] = field(default_factory=dict)
    big_tool_outputs: int = 0
    tool_output_chars: int = 0
    shell_total: int = 0
    shell_nonzero: int = 0
    shell_err_causes: dict[str, int] = field(default_factory=dict)
    compaction_events: int = 0
    has_outsourcing: bool = False
    source_edit_exts: dict[str, int] = field(default_factory=dict)


@dataclass
class AgentSnapshot:
    agent_name: str
    detected: bool
    home_dir: str
    workspace_dir: str
    has_telemetry: bool
    days_filter: int
    skills: list[SkillRecord] = field(default_factory=list)
    rules: list[RuleRecord] = field(default_factory=list)
    mcps: list[McpRecord] = field(default_factory=list)
    hooks: list[HookRecord] = field(default_factory=list)
    plugins: dict[str, dict[str, Any]] = field(default_factory=dict)
    sessions: list[SessionRecord] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
