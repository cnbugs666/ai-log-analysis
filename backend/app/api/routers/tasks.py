from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_session
from app.models.assets import Host, User
from app.models.tasks import CollectionTask, TaskHostResult
from app.schemas.tasks import CollectionTaskCreate, CollectionTaskRead, TaskHostResultRead
from app.services.orchestrator import get_orchestrator

router = APIRouter(prefix="/collection-tasks", tags=["collection-tasks"])


@router.get("", response_model=list[CollectionTaskRead])
async def list_tasks(
    source_id: int | None = None,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[CollectionTask]:
    stmt = select(CollectionTask).order_by(CollectionTask.id.desc())
    if source_id is not None:
        stmt = stmt.where(CollectionTask.source_id == source_id)
    return list(await session.scalars(stmt))


@router.post("", response_model=CollectionTaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: CollectionTaskCreate,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> CollectionTask:
    orchestrator = get_orchestrator()
    try:
        task_id = await orchestrator.create_task(
            source_id=payload.source_id,
            host_ids=payload.host_ids,
            scope_lines=payload.scope_lines,
            scope_minutes=payload.scope_minutes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="日志源不存在") from exc
    task = await session.get(CollectionTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="任务创建失败")
    asyncio.create_task(orchestrator.run_task(task_id))
    return task


@router.get("/{task_id}", response_model=CollectionTaskRead)
async def get_task(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> CollectionTask:
    task = await session.get(CollectionTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return task


@router.get("/{task_id}/hosts", response_model=list[TaskHostResultRead])
async def get_task_hosts(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[TaskHostResult]:
    return list(await session.scalars(select(TaskHostResult).where(TaskHostResult.task_id == task_id).order_by(TaskHostResult.host_id)))


@router.get("/{task_id}/stream")
async def stream_task_progress(
    task_id: int,
    _: User = Depends(get_current_user),
) -> StreamingResponse:
    orchestrator = get_orchestrator()

    async def event_stream():
        while True:
            items = orchestrator.get_progress(task_id)
            payload = json.dumps([item.model_dump() for item in items], ensure_ascii=False, default=str)
            yield f"data: {payload}\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
