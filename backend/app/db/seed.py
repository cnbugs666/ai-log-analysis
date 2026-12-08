from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assets import ParsingRule
from app.models.enums import RuleKind

BUILTIN_RULES: list[dict[str, str]] = [
    {
        "code": "syslog",
        "name": "Syslog 标准格式",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<timestamp>(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}|"
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?))\s+"
        r"(?:(?P<hostname>\S+)\s+)?(?P<source>[\w\-\./]+)(?:\[(?P<pid>\d+)\])?:\s+"
        r"(?P<message>.*)$",
        "timestamp_format": "%b %d %H:%M:%S",
        # Timestamp accepts classic syslog ("Dec  7 10:00:01") or ISO8601
        # ("2026-10-26T20:30:01.666738+08:00"). timestamp_format stays classic;
        # parse_timestamp falls back to fromisoformat for ISO values.
        # Syslog carries no level token: parser infers severity from message
        # keywords (error/failed -> ERROR, warning -> WARN, ...), else INFO.
        "level_mapping": "{}",
        "continuation_pattern": "",
    },
    {
        "code": "nginx_access",
        "name": "Nginx 访问日志",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<remote>\S+)\s+\S+\s+\S+\s+\[(?P<timestamp>[^\]]+)\]\s+"
        r'"(?P<request>[^"]*)"\s+(?P<status>\d{3})\s+(?P<size>\d+)',
        "timestamp_format": "%d/%b/%Y:%H:%M:%S %z",
        "level_mapping": '{"5": "ERROR", "4": "WARN"}',
        "continuation_pattern": "",
    },
    {
        "code": "nginx_error",
        "name": "Nginx 错误日志",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<timestamp>\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})\s+"
        r"\[(?P<level>\w+)\]\s+(?P<pid>\d+)#(?P<tid>\d+):\s+(?P<message>.*)$",
        "timestamp_format": "%Y/%m/%d %H:%M:%S",
        "level_mapping": '{"error": "ERROR", "crit": "FATAL", "alert": "FATAL", "emerg": "FATAL",'
        ' "warn": "WARN", "notice": "INFO", "info": "INFO", "debug": "DEBUG"}',
        "continuation_pattern": "",
    },
    {
        "code": "logback_java",
        "name": "Java Logback / Log4j 应用日志",
        "kind": RuleKind.MULTILINE.value,
        "pattern": r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}[.,]\d{3})\s+"
        r"(?:\[(?P<thread>[^\]]+)\]\s+)?(?P<level>[A-Z]+)\s+(?P<source>[\w\.\$\-]+)\s+-\s+"
        r"(?P<message>.*)$",
        "timestamp_format": "%Y-%m-%d %H:%M:%S,%f",
        "level_mapping": '{"WARNING": "WARN", "SEVERE": "ERROR", "FINE": "DEBUG", "CONFIG": "INFO"}',
        "continuation_pattern": r"^(?:Caused by:|Suppressed:|\s+(?:at|\.\.\.|\d+\s+more)|\s{2,}\S)",
    },
    {
        "code": "squid_access",
        "name": "Squid 访问日志",
        "kind": RuleKind.SINGLE.value,
        # Squid 原生 access.log：epoch 时间戳 耗时 客户端IP 动作/状态码 大小 方法 URL ident 层级 MIME
        # 例：1796685324.766 0 172.16.236.16 TCP_DENIED/403 3878 CONNECT 38.244.21.29:8070 - HIER_NONE/- text/html
        # 来源取客户端 IP；级别按 HTTP 状态码（4xx→WARN，5xx→ERROR）。
        "pattern": r"^(?P<timestamp>\d+(?:\.\d+)?)\s+\S+\s+(?P<source>\S+)\s+\S+/(?P<status>\d{3})"
        r"\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+.*$",
        "timestamp_format": "epoch",
        "level_mapping": '{"5": "ERROR", "4": "WARN"}',
        "continuation_pattern": "",
    },
    {
        "code": "generic_iso8601",
        "name": "通用 ISO8601 日志",
        "kind": RuleKind.SINGLE.value,
        "pattern": r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"
        r"(?:Z|[+-]\d{2}:?\d{2})?)\s+\[(?P<level>[A-Z]+)\]\s+"
        r"(?:(?P<source>[\w\.\-\$]+)\s*)?-?\s*(?P<message>.*)$",
        "timestamp_format": "iso",
        "level_mapping": "{}",
        "continuation_pattern": "",
    },
]


async def seed_parsing_rules(session: AsyncSession) -> None:
    existing = set(await session.scalars(select(ParsingRule.code)))
    for rule in BUILTIN_RULES:
        if rule["code"] in existing:
            continue
        session.add(ParsingRule(is_builtin=True, **rule))
    await session.commit()
