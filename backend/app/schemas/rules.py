from __future__ import annotations

from pydantic import Field, field_validator

from app.models.enums import RuleKind
from app.schemas.base import ORMModel


class ParsingRuleCreate(ORMModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    kind: str = RuleKind.SINGLE.value
    pattern: str = Field(min_length=1)
    timestamp_format: str = ""
    level_mapping: dict[str, str] = Field(default_factory=dict)
    continuation_pattern: str = ""

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str) -> str:
        if value not in {item.value for item in RuleKind}:
            raise ValueError("kind 必须为 single 或 multiline")
        return value


class ParsingRuleUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    kind: str | None = None
    pattern: str | None = None
    timestamp_format: str | None = None
    level_mapping: dict[str, str] | None = None
    continuation_pattern: str | None = None


class ParsingRuleRead(ORMModel):
    id: int
    code: str
    name: str
    kind: str
    pattern: str
    timestamp_format: str
    level_mapping: str
    continuation_pattern: str
    is_builtin: bool


class LogSourceCreate(ORMModel):
    group_id: int
    rule_id: int
    name: str = Field(min_length=1, max_length=128)
    path: str = Field(min_length=1, max_length=1024)
    scope_lines: int = Field(default=2000, ge=1, le=200000)
    scope_minutes: int = Field(default=60, ge=0, le=10080)


class LogSourceUpdate(ORMModel):
    group_id: int | None = None
    rule_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=128)
    path: str | None = Field(default=None, min_length=1, max_length=1024)
    scope_lines: int | None = Field(default=None, ge=1, le=200000)
    scope_minutes: int | None = Field(default=None, ge=0, le=10080)


class LogSourceRead(ORMModel):
    id: int
    group_id: int
    rule_id: int
    name: str
    path: str
    scope_lines: int
    scope_minutes: int
