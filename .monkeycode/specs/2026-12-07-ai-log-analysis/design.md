# AI 日志分析与故障定位平台

Feature Name: 2026-12-07-ai-log-analysis
Updated: 2026-12-07

## Description

面向运维工程师的日志排障平台。运维工程师登记主机与 SSH 凭证后，可手动或按 cron 定时对主机组批量拉取日志文件；后端完成解析、异常检测与模板聚类，再调用大模型服务生成根因推断与处置建议；出现新增或突增异常时向钉钉、飞书或 Webhook 推送告警。产物为可检索、可导出的分析报告。

一期范围限定为三类能力：SSH 批量采集、异常聚类、AI 根因分析，附带定时巡检与告警通知。不涉及 Kubernetes 日志接入、已有 ELK 平台对接、多处机房分布式部署。

## Architecture

### 部署架构

```mermaid
graph TD
    Browser["运维工程师浏览器"] --> Frontend["前端容器 React 18 + TypeScript + Ant Design 5"]
    Frontend -->|"HTTP /api 反向代理"| Backend["后端容器 FastAPI + Python 3.12"]
    Backend -->|"SQLAlchemy 2.0 异步"| PG[("PostgreSQL 16 数据卷")]
    Backend -->|"asyncssh 并发连接"| Hosts["目标 Linux 主机 /var/log"]
    Backend -->|"OpenAI 兼容 HTTPS 接口"| LLM["云端大模型服务"]
    Backend -->|"HTTPS Webhook"| Channels["钉钉 / 飞书 / 通用 Webhook"]
    Scheduler["APScheduler 常驻调度器"] -->|"读取 PostgreSQL 任务表"| PG
    Scheduler -->|"触发采集与告警"| Backend
```

所有组件通过一份 `docker-compose.yml` 单机编排，前端对外暴露单一端口，`/api` 前缀由 Vite 开发代理或 Nginx 转发至后端 8000 端口。

### 采集与分析流水线

```mermaid
sequenceDiagram
    participant OPS as "运维工程师"
    participant API as "FastAPI 服务"
    participant CO as "采集编排器"
    participant HS as "目标主机"
    participant PA as "解析引擎"
    participant CL as "聚类引擎"
    participant AI as "AI 分析服务"
    participant NO as "通知服务"

    OPS->>API: "发起采集或由定时调度触发"
    API->>CO: "创建采集任务并下发主机列表"
    CO->>HS: "并发 SSH 执行 tail 命令拉取日志"
    HS-->>CO: "返回日志文本或错误信息"
    CO->>PA: "提交原始文本与解析规则"
    PA-->>CO: "返回结构化日志条目"
    CO->>CL: "提交异常级别日志条目"
    CL-->>CO: "返回异常模式 Top20 与突增标记"
    CO->>AI: "提交 TopN 模式与上下文，含脱敏"
    AI-->>CO: "返回根因推断与处置建议"
    CO->>NO: "提交新增与突增模式"
    NO-->>Channels: "推送告警并重试失败请求"
    CO-->>OPS: "通过 SSE 推送进度，产出分析报告"
```

### 采集任务状态机

```mermaid
stateDiagram-v2
    [*] --> pending: "任务创建"
    pending --> collecting: "编排器开始 SSH 采集"
    collecting --> parsing: "主机采集结束"
    collecting --> failed: "全部主机采集失败"
    parsing --> clustering: "日志条目入库完成"
    clustering --> analyzing: "异常模式生成完成"
    analyzing --> done: "AI 分析完成或跳过"
    analyzing --> partial_done: "AI 分析失败但模式结果保留"
    failed --> [*]
    done --> [*]
    partial_done --> [*]
```

## Components and Interfaces

### 后端组件

| 组件 | 职责 | 关键实现 |
|------|------|----------|
| 认证与鉴权 | 登录签发 JWT、校验访问令牌、写审计日志 | `python-jose` 签发 HS256 令牌，`passlib` 校验口令哈希 |
| 采集编排器 | 拆分批次、控制并发、聚合主机结果、推进任务状态 | `asyncio.Semaphore` 限流，`asyncio.TaskGroup` 并发，失败隔离 |
| SSH 采集器 | 建立连接、按行数或时间窗口取日志、上报耗时 | `asyncssh.connect`，执行 `tail -n N path`，可选 `sudo -n` 提权 |
| 解析引擎 | 按规则把原始文本转为日志条目 | 正则命名分组，预置 5 种规则 + 自定义规则，多行堆栈归并 |
| 聚类引擎 | 把异常条目聚合为模板化的异常模式 | 变量掩码 + 分桶 + 相似度阈值合并，纯 Python 实现 |
| AI 分析服务 | 组装上下文、脱敏、调用大模型、校验结构化输出 | `openai` SDK 兼容接口，JSON 模式输出，Pydantic 校验 |
| 定时调度器 | 管理 cron 任务、防重触发、跳过运行中任务 | `APScheduler` + `SQLAlchemyJobStore` 持久化到 PostgreSQL |
| 告警通知服务 | 差异比对、渠道适配、失败重试 | 适配器模式，固定间隔重试 3 次 |

### 解析规则

解析规则以正则命名分组定义，必含 `timestamp`、`level`、`message` 三个分组，可选 `source`、`thread`、`logger`。

| 规则标识 | 适用日志 | kind | 说明 |
|----------|----------|------|------|
| `syslog` | `/var/log/messages`、`syslog` | single | RFC3164 格式，时间戳含年份缺失时按当年补全 |
| `nginx_access` | Nginx 访问日志 | single | 级别由状态码推导，4xx 记 WARN，5xx 记 ERROR |
| `nginx_error` | Nginx 错误日志 | single | 级别取自方括号内字段 |
| `logback_java` | Java 应用日志 | multiline | 续行匹配以空白、`Caused by:`、`\tat ` 开头的行 |
| `generic_iso8601` | 自定义应用日志 | single | ISO8601 时间戳 + 方括号级别 |

### 聚类算法

1. 变量掩码：将数字串、IPv4 含端口、UUID、十六进制串、引号内容、时间戳替换为占位符 `<*>`
2. 分桶：按掩码后 token 数量分桶，桶内再按首 token 分组，缩小比较范围
3. 合并：逐 token 比较，位置相同率不低于配置阈值（默认 0.7）时并入同一模板
4. 统计：为每个模板记录出现次数、涉及主机数、首末出现时间与 3 条样本日志

### REST API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/login` | 登录并返回访问令牌 |
| GET POST | `/api/hosts` | 主机列表与新增 |
| PATCH DELETE | `/api/hosts/{host_id}` | 修改与删除主机 |
| POST | `/api/hosts/{host_id}/test-connection` | SSH 连通性测试 |
| GET POST PATCH DELETE | `/api/host-groups[/id]` | 主机组管理 |
| GET POST PATCH DELETE | `/api/log-sources[/id]` | 日志源与采集范围管理 |
| GET POST PATCH DELETE | `/api/parsing-rules[/id]` | 解析规则管理 |
| POST | `/api/collection-tasks` | 创建采集任务 |
| GET | `/api/collection-tasks/{task_id}` | 查询任务状态与各主机结果 |
| GET | `/api/collection-tasks/{task_id}/stream` | SSE 实时进度 |
| GET | `/api/reports` | 报告列表，支持按主机组与时间过滤 |
| GET | `/api/reports/{report_id}` | 报告详情含异常模式与 AI 结论 |
| POST | `/api/reports/{report_id}/ai-analysis` | 对已有报告重新发起 AI 分析 |
| GET | `/api/reports/{report_id}/log-entries` | 按关键词与级别检索日志条目 |
| GET | `/api/reports/{report_id}/export` | 导出 Markdown 报告 |
| GET POST PATCH DELETE | `/api/schedules[/id]` | 定时巡检任务管理 |
| GET POST PATCH DELETE | `/api/notification-channels[/id]` | 通知渠道管理 |
| POST | `/api/notification-channels/{id}/test` | 渠道连通性验证 |
| GET | `/api/audit-logs` | 操作审计日志 |

### 配置约定

后端通过环境变量读取配置，敏感项以占位符写入 `.env.example`，由运维工程师自行填写真实值：

```bash
# 大模型服务，由运维工程师自行申请并填写
LLM_API_KEY=your-api-key-here
LLM_BASE_URL=https://api.example.com/v1
LLM_MODEL=your-model-name

# 凭证加密主密钥，首次启动生成
CREDENTIAL_MASTER_KEY=generate-me

# 采集参数
MAX_CONCURRENT_SSH=20
BATCH_SIZE=50
HOST_TIMEOUT_SECONDS=60
LOG_RETENTION_DAYS=30
```

严禁读取或复用平台自身的环境变量作为大模型凭据。

## Data Models

| 表 | 主要字段 | 说明 |
|----|----------|------|
| `users` | id, username, password_hash, created_at | 一期为单管理员账号 |
| `host_groups` | id, name, description | 主机分组 |
| `hosts` | id, group_id, name, address, port, username, credential_cipher, key_version, status, use_sudo | 凭证仅存密文 |
| `parsing_rules` | id, code, name, kind, pattern, timestamp_format, level_mapping, continuation_pattern | 解析规则 |
| `log_sources` | id, group_id, rule_id, path, scope_lines, scope_minutes | 日志源与采集范围 |
| `collection_tasks` | id, source_id, trigger_type, status, started_at, finished_at, total_hosts | 采集任务 |
| `task_host_results` | id, task_id, host_id, status, line_count, duration_ms, error_message | 单主机结果，任务与主机联合唯一 |
| `log_entries` | id, task_id, host_id, ts, level, source, message, raw_text, is_parsed | 日志条目，批量写入 |
| `abnormal_patterns` | id, task_id, template, level, count, host_count, first_seen, last_seen, is_burst, samples | 异常模式 |
| `analysis_reports` | id, task_id, ai_status, root_cause, confidence, suggestions, created_at | 分析报告与 AI 结论 |
| `schedules` | id, source_id, cron_expr, enabled, next_fire_at, last_task_id | 定时巡检 |
| `notification_channels` | id, group_id, kind, config_cipher, enabled | 通知渠道配置密文 |
| `alert_records` | id, report_id, channel_id, status, retry_count, error_message | 告警发送记录 |
| `audit_logs` | id, user_id, action, target_type, target_id, created_at | 操作审计 |

索引设计：`log_entries` 建 `(task_id, level)` 与全文检索用的 `message` GIN 索引（trigram）；`abnormal_patterns` 建 `(task_id, count DESC)`；`task_host_results` 建 `(task_id, host_id)` 唯一索引。

## Correctness Properties

1. 同一采集任务中，每台主机至多存在一条 `task_host_results` 记录
2. 任务状态仅按状态机允许的迁移跳转，终态为 `done`、`partial_done`、`failed` 之一
3. 任意时刻并发 SSH 连接数不超过 `MAX_CONCURRENT_SSH`
4. 单主机采集耗时超过 `HOST_TIMEOUT_SECONDS` 时连接被中断，任务整体继续推进
5. 凭证明文不出现在 API 响应、应用日志、AI 提交内容与告警内容中
6. AI 分析失败时，异常模式结果与报告仍可查询与导出
7. 同一 cron 触发时刻只创建一个采集任务，由 `(schedule_id, fire_time)` 唯一约束保证
8. 日志条目保留天数超过 `LOG_RETENTION_DAYS` 后被清理任务删除，所属报告保留摘要

## Error Handling

| 场景 | 处理方式 |
|------|----------|
| SSH 连接超时或拒绝 | 该主机标记 `unreachable`，任务继续，报告顶部汇总失败主机数 |
| SSH 认证失败 | 该主机标记 `auth_failed`，提示检查凭证或改用 sudo 配置 |
| 日志文件不存在或无权读取 | 该主机标记 `read_failed`，错误信息含路径与系统返回的原始提示 |
| 日志编码异常 | 按 UTF-8 解码并忽略非法字节，记录被忽略字节数 |
| 解析规则不匹配 | 原始文本入 `log_entries` 且 `is_parsed=false`，不计入异常聚类 |
| 大模型超时或限流 | 指数退避重试 3 次，仍失败则报告标记 `partial_done` 并保留模式结果 |
| 大模型返回无法解析 | 记录原始返回片段至报告调试字段，AI 状态置为失败 |
| 通知渠道发送失败 | 固定间隔重试 3 次，写入 `alert_records` 供界面查询 |
| PostgreSQL 不可用 | 采集任务中止并标记 `failed`，调度器暂停触发直至连接恢复 |
| 服务重启时任务运行中 | 重启后运行中任务标记 `interrupted`，定时巡检按 job 存储恢复下一次触发 |

## Test Strategy

后端测试以 `pytest` + `pytest-asyncio` 为主：

1. **解析引擎单测**：为 5 种预置规则各准备样例日志文件，断言时间戳、级别、消息解析结果；覆盖多行堆栈归并、非法编码、不匹配行
2. **聚类引擎单测**：构造同模板不同变量的日志集合，断言聚合为单一模式；构造不同模板断言不合并；验证 Top20 截断与突增标记
3. **SSH 采集单测**：以本地 SSH 容器或 `asyncssh` mock 验证按行数取日志、按时间窗口过滤、超时中断、权限不足报错
4. **AI 服务单测**：mock 大模型客户端，验证脱敏替换、JSON 输出校验、超时重试 3 次后降级为 `partial_done`
5. **API 集成测试**：使用真实 PostgreSQL 实例跑通"建主机组 → 建日志源 → 发起采集 → 出报告 → 导出"链路
6. **调度器测试**：验证 cron 触发、运行中跳过、相同触发时刻幂等
7. **安全检查**：断言所有主机相关接口响应中不含凭证明文字段

前端以 `vitest` 覆盖表单校验、报告详情渲染与 SSE 进度组件。

## References

[^1]: (Website) - [FastAPI 官方文档](https://fastapi.tiangolo.com/)
[^2]: (Website) - [AsyncSSH 文档](https://asyncssh.readthedocs.io/)
[^3]: (Website) - [APScheduler 文档](https://apscheduler.readthedocs.io/)
[^4]: (Website) - [Ant Design 组件库](https://ant.design/)
