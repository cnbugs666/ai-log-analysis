from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator

from app.models.enums import ChannelKind
from app.schemas.base import ORMModel


class ScheduleCreate(ORMModel):
    source_id: int
    name: str = Field(min_length=1, max_length=128)
    cron_expr: str = Field(min_length=1, max_length=128)
    enabled: bool = True


class ScheduleUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    cron_expr: str | None = Field(default=None, min_length=1, max_length=128)
    enabled: bool | None = None


class ScheduleRead(ORMModel):
    id: int
    source_id: int
    name: str
    cron_expr: str
    enabled: bool
    next_fire_at: datetime | None
    last_task_id: int | None


class NotificationChannelCreate(ORMModel):
    group_id: int
    kind: str = ChannelKind.WEBHOOK.value
    name: str = Field(min_length=1, max_length=128)
    config: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str) -> str:
        if value not in {item.value for item in ChannelKind}:
            raise ValueError("kind 必须为 dingtalk、feishu 或 webhook")
        return value


class NotificationChannelUpdate(ORMModel):
    kind: str | None = None
    name: str | None = Field(default=None, min_length=1, max_length=128)
    config: dict[str, str] | None = None
    enabled: bool | None = None


class NotificationChannelRead(ORMModel):
    id: int
    group_id: int
    kind: str
    name: str
    enabled: bool


class AlertRecordRead(ORMModel):
    id: int
    report_id: int
    channel_id: int
    status: str
    retry_count: int
    error_message: str
    created_at: datetime


class AuditLogRead(ORMModel):
    id: int
    user_id: int | None
    action: str
    target_type: str
    target_id: str
    created_at: datetime
