from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.crypto import get_cipher
from app.db.session import get_session_factory
from app.models.assets import Host, HostGroup, LogSource, ParsingRule
from app.models.enums import (
    ABNORMAL_LEVELS,
    AiStatus,
    HostResultStatus,
    HostStatus,
    TaskStatus,
    TriggerType,
)
from app.models.tasks import AbnormalPattern, AnalysisReport, CollectionTask, LogEntry, TaskHostResult
from app.schemas.tasks import TaskProgressItem
from app.services.ai import AiAnalysisService, PatternBrief
from app.services.cluster import ClusterInput, LogCluster, PatternResult, detect_burst
from app.services.llm_settings import load_llm_config
from app.services.parser import LogParser, RuleSpec
from app.services.ssh_collector import HostTarget, collect_host_logs

logger = logging.getLogger(__name__)

ENTRY_BATCH = 500


@dataclass
class BatchResult:
    host_id: int
    status: str
    line_count: int
    duration_ms: int
    error_message: str = ""


class TaskStateError(Exception):
    pass


class Orchestrator:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._session_factory = session_factory or get_session_factory()
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_ssh)
        self._progress: dict[int, list[TaskProgressItem]] = {}
        self._running: set[int] = set()

    def get_progress(self, task_id: int) -> list[TaskProgressItem]:
        return self._progress.get(task_id, [])

    def is_running(self, task_id: int) -> bool:
        return task_id in self._running

    async def create_task(
        self,
        source_id: int,
        host_ids: list[int],
        trigger_type: str = TriggerType.MANUAL.value,
        scope_lines: int | None = None,
        scope_minutes: int | None = None,
    ) -> int:
        async with self._session_factory() as session:
            source = await session.get(LogSource, source_id)
            if source is None:
                raise ValueError("日志源不存在")
            stmt = select(Host).where(Host.group_id == source.group_id)
            if host_ids:
                stmt = stmt.where(Host.id.in_(host_ids))
            hosts = list(await session.scalars(stmt))
            task = CollectionTask(
                source_id=source_id,
                trigger_type=trigger_type,
                status=TaskStatus.PENDING.value,
                total_hosts=len(hosts),
                scope_lines=scope_lines or source.scope_lines,
                scope_minutes=scope_minutes if scope_minutes is not None else source.scope_minutes,
            )
            session.add(task)
            await session.flush()
            for host in hosts:
                session.add(TaskHostResult(task_id=task.id, host_id=host.id, status=HostResultStatus.PENDING.value))
            await session.commit()
            self._progress[task.id] = [
                TaskProgressItem(host_id=host.id, host_name=host.name, status=HostResultStatus.PENDING.value,
                                 line_count=0, duration_ms=0, error_message="")
                for host in hosts
            ]
            return task.id

    async def run_task(self, task_id: int) -> None:
        if task_id in self._running:
            return
        self._running.add(task_id)
        try:
            await self._execute(task_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("任务 %s 执行失败", task_id)
            await self._mark_failed(task_id, str(exc))
        finally:
            self._running.discard(task_id)

    async def _mark_failed(self, task_id: int, message: str) -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is not None:
                task.status = TaskStatus.FAILED.value
                task.error_message = message[:2000]
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()

    async def _execute(self, task_id: int) -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is None:
                return
            source = await session.get(LogSource, task.source_id)
            rule = await session.get(ParsingRule, source.rule_id)
            host_rows = list(await session.scalars(select(TaskHostResult).where(TaskHostResult.task_id == task_id).order_by(TaskHostResult.host_id)))
            host_ids = [row.host_id for row in host_rows]
            task.status = TaskStatus.COLLECTING.value
            task.started_at = datetime.now(timezone.utc)
            await session.commit()
            spec = RuleSpec(
                code=rule.code,
                kind=rule.kind,
                pattern=rule.pattern,
                timestamp_format=rule.timestamp_format,
                level_mapping=json.loads(rule.level_mapping or "{}"),
                continuation_pattern=rule.continuation_pattern,
            )
            path = source.path
            scope_lines = task.scope_lines
            group_id = source.group_id
            group = await session.get(HostGroup, group_id)
            group_name = group.name if group else ""
        parser = LogParser(spec)
        results: list[BatchResult] = []
        for batch_start in range(0, len(host_ids), settings.batch_size):
            batch = host_ids[batch_start : batch_start + settings.batch_size]
            batch_results = await asyncio.gather(
                *(self._process_host(task_id, host_id, path, scope_lines, parser) for host_id in batch)
            )
            results.extend(batch_results)
        success_count = sum(1 for r in results if r.status == HostResultStatus.SUCCESS.value)
        await self._set_status(task_id, TaskStatus.PARSING.value)
        if success_count == 0:
            await self._finish_with_status(task_id, TaskStatus.FAILED.value, "全部主机采集失败")
            return
        await self._set_status(task_id, TaskStatus.CLUSTERING.value)
        pattern_results = await self._cluster_and_save(task_id)
        await self._set_status(task_id, TaskStatus.ANALYZING.value)
        ai_ok = await self._analyze_and_save(task_id, pattern_results, group_name, path, group_id)
        await self._finish_with_status(task_id, TaskStatus.DONE.value if ai_ok else TaskStatus.PARTIAL_DONE.value)

    async def _process_host(self, task_id: int, host_id: int, path: str, scope_lines: int, parser: LogParser) -> BatchResult:
        async with self._semaphore:
            async with self._session_factory() as session:
                host = await session.get(Host, host_id)
                row = await session.scalar(select(TaskHostResult).where(TaskHostResult.task_id == task_id, TaskHostResult.host_id == host_id))
                try:
                    credential = get_cipher().decrypt(host.credential_cipher) if host.credential_cipher else ""
                except Exception:  # noqa: BLE001
                    await self._update_host_result(session, task_id, host_id, BatchResult(host_id, HostResultStatus.READ_FAILED.value, 0, 0, "凭证解密失败"))
                    host.status = HostStatus.CREDENTIAL_ERROR.value
                    await session.commit()
                    return BatchResult(host_id, HostResultStatus.READ_FAILED.value, 0, 0, "凭证解密失败")
                result = await collect_host_logs(
                    HostTarget(host_id=host.id, address=host.address, port=host.port, username=host.username, credential=credential, use_sudo=host.use_sudo),
                    path=path,
                    scope_lines=scope_lines,
                    timeout=float(settings.host_timeout_seconds),
                )
                entries = parser.parse("\n".join(result.lines))
                for start in range(0, len(entries), ENTRY_BATCH):
                    session.add_all([
                        LogEntry(task_id=task_id, host_id=host_id, ts=e.ts, level=e.level, source=e.source,
                                 message=e.message[:20000], raw_text=e.raw_text[:20000], is_parsed=e.is_parsed)
                        for e in entries[start : start + ENTRY_BATCH]
                    ])
                batch = BatchResult(host_id, result.status, result.line_count, result.duration_ms, result.error_message)
                await self._update_host_result(session, task_id, host_id, batch)
                host.status = self._host_status(result.status)
                await session.commit()
                return batch

    @staticmethod
    def _host_status(result_status: str) -> str:
        mapping = {
            HostResultStatus.SUCCESS.value: HostStatus.OK.value,
            HostResultStatus.AUTH_FAILED.value: HostStatus.AUTH_FAILED.value,
            HostResultStatus.UNREACHABLE.value: HostStatus.UNREACHABLE.value,
            HostResultStatus.READ_FAILED.value: HostStatus.READ_FAILED.value,
            HostResultStatus.TIMEOUT.value: HostStatus.UNREACHABLE.value,
        }
        return mapping.get(result_status, HostStatus.UNKNOWN.value)

    async def _update_host_result(self, session: AsyncSession, task_id: int, host_id: int, batch: BatchResult) -> None:
        row = await session.scalar(select(TaskHostResult).where(TaskHostResult.task_id == task_id, TaskHostResult.host_id == host_id))
        if row is not None:
            row.status = batch.status
            row.line_count = batch.line_count
            row.duration_ms = batch.duration_ms
            row.error_message = batch.error_message[:2000]
        name = ""
        host = await session.get(Host, host_id)
        if host is not None:
            name = host.name
        items = self._progress.setdefault(task_id, [])
        for item in items:
            if item.host_id == host_id:
                item.status = batch.status
                item.line_count = batch.line_count
                item.duration_ms = batch.duration_ms
                item.error_message = batch.error_message[:500]

    async def _set_status(self, task_id: int, status: str) -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is not None:
                task.status = status
                await session.commit()

    async def _finish_with_status(self, task_id: int, status: str, message: str = "") -> None:
        async with self._session_factory() as session:
            task = await session.get(CollectionTask, task_id)
            if task is not None:
                task.status = status
                task.error_message = message[:2000]
                task.finished_at = datetime.now(timezone.utc)
                await session.commit()

    async def _cluster_and_save(self, task_id: int) -> list[PatternResult]:
        async with self._session_factory() as session:
            rows = list(await session.scalars(select(LogEntry).where(LogEntry.task_id == task_id).where(LogEntry.level.in_([l.value for l in ABNORMAL_LEVELS]))))
            inputs = [ClusterInput(level=r.level, message=r.message, host_id=r.host_id, ts=r.ts) for r in rows]
            cluster = LogCluster(threshold=settings.similarity_threshold, limit=settings.top_pattern_limit)
            results = cluster.fit(inputs)
            detect_burst(results, settings.burst_window_minutes, settings.burst_threshold)
            await session.execute(delete(AbnormalPattern).where(AbnormalPattern.task_id == task_id))
            for result in results:
                session.add(AbnormalPattern(
                    task_id=task_id, template=result.template[:8000], level=result.level, count=result.count,
                    host_count=result.host_count, first_seen=result.first_seen, last_seen=result.last_seen,
                    is_burst=result.is_burst, samples=json.dumps(result.samples, ensure_ascii=False, default=str)[:8000],
                ))
            await session.commit()
            return results

    async def _analyze_and_save(self, task_id: int, pattern_results: list[PatternResult], group_name: str, path: str, group_id: int) -> bool:
        briefs = [
            PatternBrief(template=r.template, level=r.level, count=r.count, host_count=r.host_count,
                         first_seen=str(r.first_seen), last_seen=str(r.last_seen), is_burst=r.is_burst, samples=r.samples)
            for r in pattern_results[: settings.llm_top_patterns]
        ]
        async with self._session_factory() as session:
            report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))
            if report is None:
                report = AnalysisReport(task_id=task_id, ai_status=AiStatus.RUNNING.value)
                session.add(report)
                await session.flush()
            if not briefs:
                report.ai_status = AiStatus.SKIPPED.value
                await session.commit()
                return True
            terms = await self._build_terms(session, group_id)
            llm_config = await load_llm_config(session)
            service = AiAnalysisService(config=llm_config)
            try:
                result = await asyncio.wait_for(
                    service.analyze(briefs, group_name=group_name, path=path, desensitize_terms=terms),
                    timeout=float(llm_config.timeout_seconds),
                )
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                logger.exception("任务 %s 的 AI 分析失败", task_id)
                report.ai_status = AiStatus.FAILED.value
                await session.commit()
                return False
            report.ai_status = AiStatus.SUCCESS.value
            report.root_cause = result.root_cause[:8000]
            report.confidence = result.confidence
            report.suggestions = json.dumps(result.suggestions, ensure_ascii=False)[:8000]
            report.raw_response = result.raw_response[:8000]
            await session.commit()
            return True

    async def _build_terms(self, session: AsyncSession, group_id: int) -> dict[str, str]:
        hosts = list(await session.scalars(select(Host).where(Host.group_id == group_id)))
        terms: dict[str, str] = {}
        for index, host in enumerate(hosts, start=1):
            if host.address:
                terms[host.address] = f"HOST_{index}"
            if host.username:
                terms[host.username] = f"USER_{index}"
        return terms


_orchestrator: Orchestrator | None = None


def get_orchestrator() -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator
