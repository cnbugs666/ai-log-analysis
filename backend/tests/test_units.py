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
