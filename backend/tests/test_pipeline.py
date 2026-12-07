from __future__ import annotations

import json
import warnings

warnings.filterwarnings("ignore")

import pytest
from httpx import AsyncClient

from app.db.session import get_session_factory
from app.models.assets import Host, HostGroup, LogSource
from app.models.enums import RuleKind, TaskStatus
from app.models.tasks import AnalysisReport, CollectionTask
from app.services.orchestrator import Orchestrator, get_orchestrator
from app.services.ssh_collector import HostTarget
from sqlalchemy import select

import app.services.orchestrator as orchestrator_module


JAVA_LOG = (
    "2026-12-07 10:00:01.123 [main] ERROR com.foo.OrderService - order fetch failed\n"
    "    at com.foo.OrderService.run(OrderService.java:42)\n"
    "Caused by: java.net.ConnectException: Connection refused\n"
    "2026-12-07 10:00:02.500 [main] ERROR com.foo.OrderService - order fetch failed\n"
    "    at com.foo.OrderService.run(OrderService.java:42)\n"
    "Caused by: java.net.ConnectException: Connection refused\n"
    "2026-12-07 10:00:03.900 [main] WARN com.foo.Cache - cache miss for key 12345\n"
)


class FakeAiClient:
    async def complete(self, system: str, user: str) -> str:
        return json.dumps(
            {
                "root_cause": "下游订单服务连接被拒绝",
                "confidence": 0.91,
                "suggestions": ["检查订单服务端口", "核对防火墙策略"],
            }
        )


async def fake_collect(target, path, scope_lines, timeout=None):
    from app.services.ssh_collector import CollectResult
    from app.models.enums import HostResultStatus

    return CollectResult(
        host_id=target.host_id,
        status=HostResultStatus.SUCCESS.value,
        lines=[line for line in JAVA_LOG.splitlines() if line.strip()],
        line_count=6,
        duration_ms=12,
    )


async def seed_assets() -> tuple[int, int, int]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        group = HostGroup(name="web-group", description="test")
        session.add(group)
        await session.flush()
        from app.core.crypto import get_cipher

        host = Host(
            group_id=group.id,
            name="web-01",
            address="10.0.0.10",
            port=22,
            username="root",
            credential_cipher=get_cipher().encrypt("secret"),
        )
        session.add(host)
        await session.flush()
        rule = await session.scalar(select(__import__("app.models.assets", fromlist=["x"]).ParsingRule).where(
            __import__("app.models.assets", fromlist=["x"]).ParsingRule.code == "logback_java"
        ))
        source = LogSource(group_id=group.id, rule_id=rule.id, name="app-log", path="/var/log/app.log")
        session.add(source)
        await session.flush()
        await session.commit()
        return group.id, host.id, source.id


@pytest.mark.asyncio
async def test_full_pipeline_produces_report(client, auth_headers, monkeypatch):
    group_id, host_id, source_id = await seed_assets()

    monkeypatch.setattr(orchestrator_module, "collect_host_logs", fake_collect)
    from app.services.ai import AiAnalysisService

    async def fake_analyze(self, patterns, group_name="", path="", desensitize_terms=None):
        result = AiAnalysisService._parse(
            json.dumps({"root_cause": "下游订单服务连接被拒绝", "confidence": 0.91, "suggestions": ["检查订单服务端口"]})
        )
        return result

    monkeypatch.setattr(AiAnalysisService, "analyze", fake_analyze)

    orchestrator = Orchestrator()
    task_id = await orchestrator.create_task(source_id=source_id, host_ids=[host_id])
    await orchestrator.run_task(task_id)

    async with get_session_factory()() as session:
        task = await session.get(CollectionTask, task_id)
        report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))

    assert task.status == TaskStatus.DONE.value
    assert report is not None
    assert report.ai_status == "success"
    assert "订单服务" in report.root_cause
    assert report.confidence == pytest.approx(0.91)

    response = await client.get(f"/api/reports/{report.id}", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["patterns"], "应生成异常模式"
    assert body["patterns"][0]["count"] >= 2

    export = await client.get(f"/api/reports/{report.id}/export", headers=auth_headers)
    assert export.status_code == 200
    assert "根因推断" in export.text

    search = await client.get(f"/api/reports/{report.id}/log-entries?keyword=order", headers=auth_headers)
    assert search.status_code == 200
    assert any("order" in entry["message"] for entry in search.json())


@pytest.mark.asyncio
async def test_unauthenticated_request_rejected(client):
    response = await client.get("/api/hosts")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_host_crud_hides_credential(client, auth_headers):
    created = await client.post(
        "/api/host-groups", json={"name": "db-group", "description": "数据库组"}, headers=auth_headers
    )
    assert created.status_code == 201
    group_id = created.json()["id"]

    host = await client.post(
        "/api/hosts",
        json={
            "group_id": group_id,
            "name": "db-01",
            "address": "10.0.0.20",
            "port": 22,
            "username": "root",
            "credential": "super-secret",
        },
        headers=auth_headers,
    )
    assert host.status_code == 201
    body = host.json()
    assert "credential" not in body
    assert "super-secret" not in json.dumps(body, ensure_ascii=False)

    listed = await client.get("/api/hosts", headers=auth_headers)
    assert listed.status_code == 200
    assert all("credential" not in listing for listing in listed.json())
