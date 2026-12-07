# Requirements Document

## Introduction

面向运维工程师的 AI 日志分析与故障定位平台。运维工程师在平台上登记主机与 SSH 凭证，选择主机组后按路径规则批量拉取 `/var/log` 下的日志，平台自动完成解析、异常检测与聚类，并调用大模型服务生成根因推断与处置建议，最终输出可检索、可导出的分析报告，替代人工逐台登录 grep 的排障方式。

## Glossary

- **平台（Platform）**：本需求所描述的 AI 日志分析与故障定位 Web 系统，包含前端界面与后端服务
- **运维工程师（Operator）**：平台的登录使用者
- **主机（Host）**：被采集日志的目标服务器，由地址、端口、用户名与凭证唯一确定
- **凭证（Credential）**：登录主机所需的 SSH 认证信息
- **主机组（Host Group）**：一组共享日志源配置的主机集合
- **日志源（Log Source）**：主机上的一个日志文件路径及其解析规则
- **采集任务（Collection Task）**：一次针对选定主机组拉取日志的操作
- **日志条目（Log Entry）**：由一行或多行原始文本解析得到的结构化记录
- **解析规则（Parsing Rule）**：将原始日志文本转换为日志条目的规则，分为单行规则与多行规则
- **异常模式（Abnormal Pattern）**：一组消息模板高度相似的异常日志条目
- **分析报告（Analysis Report）**：一次分析任务的结果，包含异常模式清单、根因推断与处置建议
- **大模型服务（LLM Provider）**：提供 OpenAI 兼容接口的云端大模型服务，由运维工程师自行配置访问密钥

## Requirements

### Requirement 1：主机与凭证登记

**User Story:** AS 运维工程师，I want 在平台中集中登记主机及其 SSH 凭证，so that 我可以将排障目标服务器纳入统一管理

#### Acceptance Criteria

1. WHEN 运维工程师提交主机地址、端口、用户名与凭证，平台 SHALL 保存该主机记录并生成唯一主机标识
2. WHEN 运维工程师对某台主机发起连通性测试，平台 SHALL 在 5 秒内返回连接成功或失败的结果
3. WHEN 运维工程师为主机指定所属分组，平台 SHALL 将该主机与对应主机组建立关联
4. IF SSH 认证失败，平台 SHALL 返回包含具体失败阶段的错误提示

### Requirement 2：凭证安全存储

**User Story:** AS 运维工程师，I want 凭证以密文形式保存且不回显到界面，so that 服务器登录凭据不会外泄

#### Acceptance Criteria

1. WHEN 平台持久化主机凭证，平台 SHALL 仅保存密文形式并记录所用密钥版本
2. WHEN 平台向前端返回主机详情，平台 SHALL 在响应中省略凭证字段
3. IF 凭证解密失败，平台 SHALL 将该主机标记为不可用并在界面提示重新录入凭证

### Requirement 3：批量日志采集

**User Story:** AS 运维工程师，I want 对主机组按路径规则批量拉取日志，so that 我无需逐台登录服务器 tail 日志

#### Acceptance Criteria

1. WHEN 运维工程师选定主机组并指定日志路径与采集范围（按行数或按时间窗口），平台 SHALL 创建采集任务并返回任务标识
2. WHILE 采集任务处于运行态，平台 SHALL 向前端持续推送各主机的采集进度
3. WHEN 单台主机采集完成，平台 SHALL 记录该主机的采集状态、拉取行数与耗时
4. IF 单台主机采集失败，平台 SHALL 记录失败原因并继续采集主机组内剩余主机

### Requirement 4：日志解析与结构化

**User Story:** AS 运维工程师，I want 不同格式的日志被正确解析为结构化条目，so that 后续异常统计基于准确的时间与级别

#### Acceptance Criteria

1. WHEN 平台获得原始日志文本，平台 SHALL 按选定解析规则生成含时间戳、级别、来源与消息正文的日志条目
2. WHEN 平台应用多行解析规则，平台 SHALL 将堆栈跟踪行归入其上方最近一条符合规则的日志条目
3. WHEN 平台应用单行解析规则，平台 SHALL 将每个符合规则的行转换为独立日志条目
4. IF 某行不匹配当前解析规则，平台 SHALL 保留原始文本并将其归入未解析条目集合

### Requirement 5：异常检测与聚类

**User Story:** AS 运维工程师，I want 海量日志被聚合成少量异常模式，so that 我可以直接看到主要故障而非逐条阅读

#### Acceptance Criteria

1. WHEN 采集任务完成，平台 SHALL 筛选出级别为 ERROR、WARN、FATAL 的日志条目
2. WHEN 平台获得异常条目集合，平台 SHALL 按消息模板相似度将异常条目聚类为异常模式
3. WHEN 平台生成异常模式，平台 SHALL 为每个异常模式统计出现次数、涉及主机数、首次与末次出现时间
4. WHEN 平台输出异常模式清单，平台 SHALL 按出现次数降序排列并返回前 20 个异常模式
5. IF 某异常模式在 5 分钟窗口内的出现次数超过运维工程师配置的阈值，平台 SHALL 将该异常模式标记为突增

### Requirement 6：AI 根因推断与处置建议

**User Story:** AS 运维工程师，I want 平台调用大模型对异常模式给出根因与处置建议，so that 我可以快速进入验证而非从头推断

#### Acceptance Criteria

1. WHEN 运维工程师对分析报告发起 AI 分析，平台 SHALL 将排名前 N 的异常模式及其上下文日志提交给大模型服务，N 由运维工程师配置
2. WHEN 平台向大模型服务提交内容，平台 SHALL 依据运维工程师启用的脱敏项对主机地址、账号与域名执行替换
3. WHEN 大模型服务返回结果，平台 SHALL 将根因推断、置信度与处置建议写入分析报告
4. IF 大模型服务返回超时或重试 3 次后仍失败，平台 SHALL 将报告标记为 AI 分析失败并保留异常模式分析结果

### Requirement 7：报告查看、检索与导出

**User Story:** AS 运维工程师，I want 查看历史报告并检索特定日志，so that 我可以回溯本机故障并沉淀结论

#### Acceptance Criteria

1. WHEN 运维工程师打开报告列表，平台 SHALL 按创建时间倒序展示报告的主机组、状态与异常模式数量
2. WHEN 运维工程师输入关键词检索，平台 SHALL 返回消息正文包含该关键词的日志条目
3. WHEN 运维工程师导出报告，平台 SHALL 生成 Markdown 格式文件供下载

### Requirement 8：采集资源控制

**User Story:** AS 运维工程师，I want 大规模采集受到并发限制，so that 排障操作不会压垮目标主机与平台本身

#### Acceptance Criteria

1. WHILE 采集任务运行，平台 SHALL 将并发 SSH 连接数限制在运维工程师配置的并发上限以内
2. WHEN 单次采集任务的主机数量超过批量阈值，平台 SHALL 将主机拆分为多个批次依次采集
3. IF 单台主机的采集耗时超过运维工程师配置的单主机超时时间，平台 SHALL 中断该主机采集并记为超时

### Requirement 9：平台访问控制

**User Story:** AS 运维工程师，I want 平台接口受身份认证保护，so that 主机凭证与分析数据仅限授权人员访问

#### Acceptance Criteria

1. WHEN 使用者提交账号与密码，平台 SHALL 校验通过后返回访问令牌
2. WHILE 请求携带有效访问令牌，平台 SHALL 放行该请求至对应业务接口
3. IF 请求未携带有效访问令牌，平台 SHALL 返回 401 状态码并拒绝执行业务逻辑
4. WHEN 平台记录用户操作，平台 SHALL 保存操作时间、操作类型与涉及的主机组

### Requirement 10：定时巡检任务

**User Story:** AS 运维工程师，I want 为主机组配置周期性巡检，so that 平台在无人工介入的情况下持续产出分析报告

#### Acceptance Criteria

1. WHEN 运维工程师为日志源配置 cron 表达式与生效主机组，平台 SHALL 创建定时巡检任务并计算下次触发时间
2. WHEN 到达定时巡检任务的触发时刻，平台 SHALL 自动创建采集任务并执行后续的异常检测流程
3. WHILE 上一次巡检任务仍处于运行态，平台 SHALL 跳过本次触发并记录跳过事件
4. WHEN 运维工程师停用某定时巡检任务，平台 SHALL 停止该任务的后续触发

### Requirement 11：异常告警通知

**User Story:** AS 运维工程师，I want 在出现新增或突增异常时收到通知，so that 我在故障扩散前介入处置

#### Acceptance Criteria

1. WHEN 巡检任务生成的报告包含相对上一次报告首次出现的异常模式，平台 SHALL 向该主机组已启用的通知渠道发送告警
2. WHEN 报告包含被标记为突增的异常模式，平台 SHALL 在告警内容中标明突增模式名称与其出现次数
3. WHEN 运维工程师配置通知渠道（钉钉、飞书或通用 Webhook），平台 SHALL 完成连通性验证后保存该渠道
4. IF 告警发送失败，平台 SHALL 以固定间隔重试 3 次并记录每次失败原因
