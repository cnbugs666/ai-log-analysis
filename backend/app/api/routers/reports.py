from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_session
from app.models.assets import HostGroup, LogSource, User
from app.models.enums import AiStatus
from app.models.tasks import AbnormalPattern, AnalysisReport, CollectionTask, LogEntry
from app.schemas.reports import (
    AbnormalPatternRead,
    LogEntryRead,
    ReportDetail,
    ReportListItem,
    ReportRead,
)
from app.services.ai import AiAnalysisService, PatternBrief
from app.services.llm_settings import load_llm_config

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("", response_model=list[ReportListItem])
async def list_reports(
    group_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[ReportListItem]:
    stmt = (
        select(AnalysisReport, CollectionTask.status, HostGroup.name, LogSource.name)
        .join(CollectionTask, CollectionTask.id == AnalysisReport.task_id)
        .join(LogSource, LogSource.id == CollectionTask.source_id)
        .outerjoin(HostGroup, HostGroup.id == LogSource.group_id)
        .order_by(AnalysisReport.id.desc())
    )
    if group_id is not None:
        stmt = stmt.where(LogSource.group_id == group_id)
    rows = await session.execute(stmt)
    counts = dict(
        (
            await session.execute(
                select(AbnormalPattern.task_id, func.count(AbnormalPattern.id)).group_by(AbnormalPattern.task_id)
            )
        ).all()
    )
    items: list[ReportListItem] = []
    for report, task_status, group_name, source_name in rows:
        items.append(
            ReportListItem(
                id=report.id,
                task_id=report.task_id,
                ai_status=report.ai_status,
                created_at=report.created_at,
                task_status=task_status,
                group_name=group_name or "",
                source_name=source_name or "",
                pattern_count=counts.get(report.task_id, 0),
            )
        )
    return items


@router.get("/{report_id}", response_model=ReportDetail)
async def get_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> ReportDetail:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    patterns = list(await session.scalars(
        select(AbnormalPattern).where(AbnormalPattern.task_id == report.task_id).order_by(AbnormalPattern.count.desc())
    ))
    task = await session.get(CollectionTask, report.task_id)
    return ReportDetail(
        id=report.id,
        task_id=report.task_id,
        ai_status=report.ai_status,
        root_cause=report.root_cause,
        confidence=report.confidence,
        suggestions=report.suggestions,
        created_at=report.created_at,
        updated_at=report.updated_at,
        patterns=[AbnormalPatternRead.model_validate(p) for p in patterns],
        task={} if task is None else {"status": task.status, "total_hosts": task.total_hosts, "source_id": task.source_id},
    )


@router.get("/{report_id}/log-entries", response_model=list[LogEntryRead])
async def search_log_entries(
    report_id: int,
    keyword: str = Query(default=""),
    level: str = Query(default=""),
    is_parsed: bool | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[LogEntry]:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    stmt = select(LogEntry).where(LogEntry.task_id == report.task_id)
    if keyword:
        stmt = stmt.where(LogEntry.message.like(f"%{keyword}%"))
    if level:
        stmt = stmt.where(LogEntry.level == level.upper())
    if is_parsed is not None:
        stmt = stmt.where(LogEntry.is_parsed == is_parsed)
    return list(await session.scalars(stmt.order_by(LogEntry.id).limit(1000)))


@router.get("/{report_id}/export")
async def export_report(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> Response:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    patterns = list(await session.scalars(
        select(AbnormalPattern).where(AbnormalPattern.task_id == report.task_id).order_by(AbnormalPattern.count.desc())
    ))
    lines = [
        f"# 日志分析报告 #{report.id}",
        "",
        f"AI 状态: {report.ai_status}",
        f"置信度: {report.confidence}",
        "",
        "## 根因推断",
        report.root_cause or "（无）",
        "",
        "## 处置建议",
    ]
    try:
        for item in json.loads(report.suggestions or "[]"):
            lines.append(f"- {item}")
    except (TypeError, ValueError):
        pass
    lines.extend(["", "## 异常模式", ""])
    for index, pattern in enumerate(patterns, start=1):
        lines.append(f"{index}. [{pattern.level}] 次数={pattern.count} 主机数={pattern.host_count} 突增={pattern.is_burst}")
        lines.append(f"   {pattern.template}")
    content = "\n".join(lines)
    return Response(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="report-{report_id}.md"'},
    )


@router.post("/{report_id}/ai-analysis", response_model=ReportRead)
async def rerun_ai_analysis(
    report_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> AnalysisReport:
    report = await session.get(AnalysisReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="报告不存在")
    patterns = list(await session.scalars(
        select(AbnormalPattern)
        .where(AbnormalPattern.task_id == report.task_id)
        .order_by(AbnormalPattern.count.desc())
        .limit(settings.llm_top_patterns)
    ))
    briefs = [
        PatternBrief(
            template=p.template,
            level=p.level,
            count=p.count,
            host_count=p.host_count,
            is_burst=p.is_burst,
            samples=json.loads(p.samples or "[]"),
        )
        for p in patterns
    ]
    service = AiAnalysisService(config=await load_llm_config(session))
    try:
        result = await service.analyze(briefs)
    except Exception:  # noqa: BLE001
        report.ai_status = AiStatus.FAILED.value
        await session.commit()
        return report
    report.ai_status = AiStatus.SUCCESS.value
    report.root_cause = result.root_cause[:8000]
    report.confidence = result.confidence
    report.suggestions = json.dumps(result.suggestions, ensure_ascii=False)[:8000]
    await session.commit()
    return report
