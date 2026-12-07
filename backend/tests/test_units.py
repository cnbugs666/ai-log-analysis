from __future__ import annotations

import json
import warnings
from datetime import datetime, timedelta, timezone

warnings.filterwarnings("ignore")

import pytest

from app.db.seed import BUILTIN_RULES
from app.models.enums import HostResultStatus, LogLevel
from app.services.cluster import ClusterInput, LogCluster, detect_burst, mask
from app.services.parser import LogParser, RuleSpec
from app.services.ssh_collector import build_tail_command, decode_output

SAMPLES = {
    "syslog": ("Dec  7 10:00:01 web01 sshd[123]: Failed password for root", "ERROR", "sshd"),
    "nginx_access": ('127.0.0.1 - - [07/Dec/2026:10:00:01 +0800] "GET /health HTTP/1.1" 503 12', "ERROR", ""),
    "nginx_error": ("2026/12/07 10:00:01 [error] 12#0: upstream timed out", "ERROR", ""),
    "generic_iso8601": ("2026-12-07T10:00:01.123Z [ERROR] app.Svc - disk full", "ERROR", "app.Svc"),
}

MULTILINE_SAMPLE = (
    "2026-12-07 10:00:01.123 [main] ERROR com.foo.Svc - boom\n"
    "    at com.foo.Svc.run(Svc.java:42)\n"
    "Caused by: java.lang.NullPointerException"
)


def build(rule: dict) -> LogParser:
    spec = RuleSpec(
        code=rule["code"],
        kind=rule["kind"],
        pattern=rule["pattern"],
        timestamp_format=rule["timestamp_format"],
        level_mapping=json.loads(rule["level_mapping"] or "{}"),
        continuation_pattern=rule["continuation_pattern"],
    )
    return LogParser(spec)


def test_builtin_rules_parse_expected_fields():
    for rule in BUILTIN_RULES:
        parser = build(rule)
        code = rule["code"]
        if code == "logback_java":
            entries = parser.parse(MULTILINE_SAMPLE)
            assert len(entries) == 1, "堆栈续行应归并到单条"
            assert "Caused by" in entries[0].message
            assert entries[0].level == LogLevel.ERROR.value
            assert entries[0].source == "com.foo.Svc"
            continue
        sample, expected_level, expected_source = SAMPLES[code]
        entries = parser.parse(sample)
        assert len(entries) == 1
        assert entries[0].is_parsed is True
        assert entries[0].level == expected_level
        assert entries[0].source == expected_source
        assert entries[0].ts is not None


def test_syslog_iso8601_timestamp_parses():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    entries = parser.parse(
        "2026-10-26T20:30:01.666738+08:00 xjfhnas02 CRON[2847025]: pam_unix(cron:session): session opened for user root"
    )
    assert len(entries) == 1
    assert entries[0].is_parsed is True
    assert entries[0].ts is not None
    assert entries[0].ts.year == 2026
    assert entries[0].source == "CRON"
    assert entries[0].level == LogLevel.INFO.value


def test_syslog_iso8601_timestamp_with_error_keyword():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    entries = parser.parse(
        "2026-10-26T20:30:01.666738+08:00 xjfhnas02 sshd[123]: Failed password for root"
    )
    assert len(entries) == 1
    assert entries[0].is_parsed is True
    assert entries[0].ts is not None
    assert entries[0].source == "sshd"
    assert entries[0].level == LogLevel.ERROR.value


def test_syslog_iso8601_timestamp_variants():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    for line in [
        "2026-10-26T20:30:01Z xjfhnas02 app[1]: started",
        "2026-10-26T20:30:01.123456-05:00 xjfhnas02 app[1]: started",
        "2026-10-26T20:30:01+08:00 xjfhnas02 app[1]: started",
    ]:
        entries = parser.parse(line)
        assert len(entries) == 1, line
        assert entries[0].is_parsed is True, line
        assert entries[0].ts is not None, line


def test_syslog_level_inferred_from_message_keywords():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    cases = [
        ("Dec  7 10:00:01 web01 kernel: Kernel panic - not syncing", LogLevel.FATAL.value),
        ("Dec  7 10:00:01 web01 sshd[123]: Failed password for root", LogLevel.ERROR.value),
        ("Dec  7 10:00:01 web01 app[1]: connection refused by upstream", LogLevel.ERROR.value),
        ("Dec  7 10:00:01 web01 app[1]: warning: disk usage above 90%", LogLevel.WARN.value),
        ("Dec  7 10:00:01 web01 app[1]: deprecated API called by client", LogLevel.WARN.value),
        ("Dec  7 10:00:01 web01 systemd[1]: Started Daily apt download.", LogLevel.INFO.value),
        ("Dec  7 10:00:01 web01 app[1]: debug: cache miss for key user:42", LogLevel.DEBUG.value),
    ]
    for line, expected in cases:
        entries = parser.parse(line)
        assert len(entries) == 1
        assert entries[0].level == expected, line


def test_explicit_level_token_beats_message_keywords():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "generic_iso8601"))
    entries = parser.parse("2026-12-07T10:00:01.123Z [INFO] app.Svc - error count is 0")
    assert len(entries) == 1
    assert entries[0].level == LogLevel.INFO.value


def test_unmatched_line_level_inferred_from_keywords():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "generic_iso8601"))
    entries = parser.parse("something failed badly on node 3")
    assert len(entries) == 1
    assert entries[0].is_parsed is False
    assert entries[0].level == LogLevel.ERROR.value


def test_singleline_unmatched_line_is_unparsed():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "generic_iso8601"))
    entries = parser.parse("not a structured log line")
    assert len(entries) == 1
    assert entries[0].is_parsed is False
    assert entries[0].raw_text == "not a structured log line"


def test_cluster_conservation_and_merging():
    base = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    inputs = [
        ClusterInput(level="ERROR", message="connect to 10.0.0.1:3306 failed", host_id=1, ts=base),
        ClusterInput(level="ERROR", message="connect to 10.0.0.2:3306 failed", host_id=2, ts=base + timedelta(minutes=1)),
        ClusterInput(level="ERROR", message="disk full on device sda1", host_id=1, ts=base + timedelta(minutes=2)),
    ]
    results = LogCluster(threshold=0.7, limit=20).fit(inputs)
    assert sum(r.count for r in results) == len(inputs)
    top = results[0]
    assert top.count == 2
    assert top.host_count == 2
    assert "failed" in top.template


def test_burst_detection():
    base = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    inputs = [
        ClusterInput(level="ERROR", message="timeout calling upstream service", host_id=1, ts=base + timedelta(seconds=i))
        for i in range(6)
    ]
    results = LogCluster().fit(inputs)
    detect_burst(results, window_minutes=5, threshold=5)
    assert results[0].is_burst is True
    detect_burst(results, window_minutes=5, threshold=100)
    assert results[0].is_burst is False


def test_mask_replaces_variables():
    assert mask("ip 10.0.0.1:3306 count 42 uuid 550e8400-e29b-41d4-a716-446655440000") == "ip <*> count <*> uuid <*>"


def test_tail_command_quotes_path():
    assert build_tail_command("/var/log/app.log", 100, False) == "tail -n 100 /var/log/app.log"
    assert build_tail_command("/var/log/app.log", 100, True) == "sudo -n tail -n 100 /var/log/app.log"


def test_tail_command_prevents_injection():
    dangerous = build_tail_command("/tmp/a; rm -rf /", 10, False)
    assert dangerous == "tail -n 10 '/tmp/a; rm -rf /'"
    assert dangerous.startswith("tail -n 10 '") and dangerous.endswith("'")


def test_decode_output_counts_invalid_bytes():
    lines, invalid = decode_output(b"hello world\nsecond line")
    assert lines == ["hello world", "second line"]
    assert invalid == 0


async def test_llm_config_db_overrides_env(seeded_app):
    from app.db.session import get_session_factory
    from app.models.settings import SystemSetting
    from app.services.llm_settings import load_llm_config, save_llm_config

    async with get_session_factory()() as session:
        await save_llm_config(
            session,
            base_url="https://llm.example.com/v1",
            model="test-model",
            timeout_seconds=12,
            api_key="sk-test-secret-key",
        )
        await session.commit()
        stored = await session.get(SystemSetting, "llm_api_key")
        assert stored is not None
        assert stored.value != "sk-test-secret-key", "API Key must be stored encrypted"
        assert stored.value not in ("", "sk-test-secret-key")

    async with get_session_factory()() as session:
        config = await load_llm_config(session)
    assert config.api_key == "sk-test-secret-key"
    assert config.base_url == "https://llm.example.com/v1"
    assert config.model == "test-model"
    assert config.timeout_seconds == 12


async def test_llm_config_empty_api_key_keeps_existing(seeded_app):
    from app.db.session import get_session_factory
    from app.services.llm_settings import load_llm_config, save_llm_config

    async with get_session_factory()() as session:
        await save_llm_config(session, api_key="sk-first-key")
        await session.commit()
        await save_llm_config(session, base_url="https://llm.example.com/v1", api_key="")
        await session.commit()
        config = await load_llm_config(session)
    assert config.api_key == "sk-first-key"
    assert config.base_url == "https://llm.example.com/v1"


async def test_settings_llm_endpoints(client, auth_headers):
    response = await client.get("/api/settings/llm", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configured_in"] == "env"
    assert body["api_key_configured"] is False
    assert body["api_key_preview"] == ""
    assert "api_key" not in body, "API Key must never be returned"

    bad = await client.put(
        "/api/settings/llm",
        json={"base_url": "not-a-url", "model": "gpt-4o-mini", "timeout_seconds": 30},
        headers=auth_headers,
    )
    assert bad.status_code == 422

    saved = await client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
            "timeout_seconds": 5,
            "api_key": "sk-test-invalid-key-1234",
        },
        headers=auth_headers,
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["configured_in"] == "db"
    assert body["api_key_configured"] is True
    assert body["api_key_preview"] == "...1234"

    kept = await client.put(
        "/api/settings/llm",
        json={"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "timeout_seconds": 5, "api_key": ""},
        headers=auth_headers,
    )
    assert kept.status_code == 200
    assert kept.json()["api_key_preview"] == "...1234", "空 API Key 应保留原有密钥"

    tested = await client.post("/api/settings/llm/test", headers=auth_headers)
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["ok"] is False, "无效 Key 不应测试通过"
    assert result["message"], "应返回中文错误信息"
    assert "sk-test-invalid" not in result["message"]


async def test_settings_llm_test_without_key_returns_chinese_error(client, auth_headers):
    tested = await client.post("/api/settings/llm/test", headers=auth_headers)
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["ok"] is False
    assert "未配置大模型 API Key" in result["message"]


async def test_settings_llm_requires_auth(client):
    response = await client.get("/api/settings/llm")
    assert response.status_code == 401
