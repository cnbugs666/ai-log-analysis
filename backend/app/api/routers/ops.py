from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.api.utils import apply_patch, dumps
from app.core.crypto import CredentialDecryptError, get_cipher
from app.db.session import get_session
from app.models.assets import HostGroup, LogSource, User
from app.models.ops import AuditLog, NotificationChannel, Schedule
from app.schemas.ops import (
    AlertRecordRead,
    AuditLogRead,
    NotificationChannelCreate,
    NotificationChannelRead,
    NotificationChannelUpdate,
    ScheduleCreate,
    ScheduleRead,
    ScheduleUpdate,
)
from app.services.notifier import send_once
from app.services.scheduler import InspectionScheduler, SchedulerError

schedules_router = APIRouter(prefix="/schedules", tags=["schedules"])
channels_router = APIRouter(prefix="/notification-channels", tags=["notification-channels"])
audit_router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


def get_scheduler() -> InspectionScheduler:
    from app.main import _scheduler

    return _scheduler


@schedules_router.get("", response_model=list[ScheduleRead])
async def list_schedules(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[Schedule]:
    return list(await session.scalars(select(Schedule).order_by(Schedule.id)))


@schedules_router.post("", response_model=ScheduleRead, status_code=status.HTTP_201_CREATED)
async def create_schedule(
    payload: ScheduleCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Schedule:
    if await session.get(LogSource, payload.source_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="日志源不存在")
    schedule = Schedule(**payload.model_dump())
    session.add(schedule)
    await session.flush()
    if payload.enabled:
        try:
            get_scheduler()._add(schedule.id, payload.cron_expr)
        except SchedulerError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        schedule.next_fire_at = get_scheduler().next_fire_time(schedule.id)
    await write_audit(session, current_user, "create_schedule", "schedule", str(schedule.id))
    await session.commit()
    return schedule


@schedules_router.patch("/{schedule_id}", response_model=ScheduleRead)
async def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Schedule:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检任务不存在")
    enabled = payload.enabled
    cron_expr = payload.cron_expr
    apply_patch(schedule, payload)
    if enabled is False:
        get_scheduler().remove(schedule_id)
        schedule.next_fire_at = None
    elif enabled is True or cron_expr is not None:
        if not schedule.enabled:
            schedule.enabled = True
        try:
            get_scheduler()._add(schedule.id, schedule.cron_expr)
        except SchedulerError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        schedule.next_fire_at = get_scheduler().next_fire_time(schedule.id)
    await write_audit(session, current_user, "update_schedule", "schedule", str(schedule_id))
    await session.commit()
    return schedule


@schedules_router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(
    schedule_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    schedule = await session.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检任务不存在")
    get_scheduler().remove(schedule_id)
    await session.delete(schedule)
    await write_audit(session, current_user, "delete_schedule", "schedule", str(schedule_id))
    await session.commit()


@channels_router.get("", response_model=list[NotificationChannelRead])
async def list_channels(
    group_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[NotificationChannel]:
    stmt = select(NotificationChannel).order_by(NotificationChannel.id)
    if group_id is not None:
        stmt = stmt.where(NotificationChannel.group_id == group_id)
    return list(await session.scalars(stmt))


@channels_router.post("", response_model=NotificationChannelRead, status_code=status.HTTP_201_CREATED)
async def create_channel(
    payload: NotificationChannelCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> NotificationChannel:
    if await session.get(HostGroup, payload.group_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="主机组不存在")
    channel = NotificationChannel(
        group_id=payload.group_id,
        kind=payload.kind,
        name=payload.name,
        config_cipher=get_cipher().encrypt(dumps(payload.config)) if payload.config else "",
        enabled=payload.enabled,
    )
    session.add(channel)
    await session.flush()
    await write_audit(session, current_user, "create_channel", "channel", str(channel.id))
    await session.commit()
    return channel


@channels_router.patch("/{channel_id}", response_model=NotificationChannelRead)
async def update_channel(
    channel_id: int,
    payload: NotificationChannelUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> NotificationChannel:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知渠道不存在")
    config = payload.config
    apply_patch(channel, payload.model_copy(update={"config": None}))
    if config is not None:
        channel.config_cipher = get_cipher().encrypt(dumps(config)) if config else ""
    await write_audit(session, current_user, "update_channel", "channel", str(channel_id))
    await session.commit()
    return channel


@channels_router.delete("/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(
    channel_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知渠道不存在")
    await session.delete(channel)
    await write_audit(session, current_user, "delete_channel", "channel", str(channel_id))
    await session.commit()


@channels_router.post("/{channel_id}/test")
async def test_channel(
    channel_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="通知渠道不存在")
    try:
        config = json.loads(get_cipher().decrypt(channel.config_cipher)) if channel.config_cipher else {}
    except (CredentialDecryptError,) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="渠道配置解密失败") from exc
    if not isinstance(config, dict):
        config = {}
    try:
        await send_once(channel, config, "ai-log-analysis 渠道连通性测试")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"发送失败: {exc}") from exc
    return {"ok": True, "message": "渠道连通性正常"}


@audit_router.get("", response_model=list[AuditLogRead])
async def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=1000),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[AuditLog]:
    return list(await session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)))
