from __future__ import annotations

from datetime import datetime

from app.schemas.base import ORMModel


class AbnormalPatternRead(ORMModel):
    id: int
    task_id: int
    template: str
    level: str
    count: int
    host_count: int
    first_seen: datetime | None
    last_seen: datetime | None
    is_burst: bool
    samples: str


class ReportListItem(ORMModel):
    id: int
    task_id: int
    ai_status: str
    created_at: datetime
    task_status: str = ""
    group_name: str = ""
    source_name: str = ""
    pattern_count: int = 0


class ReportRead(ORMModel):
    id: int
    task_id: int
    ai_status: str
    root_cause: str
    confidence: float
    suggestions: str
    created_at: datetime
    updated_at: datetime


class ReportDetail(ReportRead):
    patterns: list[AbnormalPatternRead] = []
    task: dict[str, object] = {}


class LogEntryRead(ORMModel):
    id: int
    task_id: int
    host_id: int
    ts: datetime | None
    level: str
    source: str
    message: str
    is_parsed: bool
