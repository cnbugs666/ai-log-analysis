export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface UserRead {
  id: number;
  username: string;
  created_at: string;
}

export interface HostGroup {
  id: number;
  name: string;
  description: string;
}

export interface HostGroupCreate {
  name: string;
  description?: string;
}

export interface HostGroupUpdate {
  name?: string;
  description?: string;
}

export interface Host {
  id: number;
  group_id: number;
  name: string;
  address: string;
  port: number;
  username: string;
  status: string;
  use_sudo: boolean;
}

export interface HostCreate {
  group_id: number;
  name: string;
  address: string;
  port?: number;
  username: string;
  credential?: string;
  use_sudo?: boolean;
}

export interface HostUpdate extends Partial<HostCreate> {}

export interface ConnectionTestResult {
  ok: boolean;
  stage: string;
  message: string;
  elapsed_ms: number;
}

export interface ParsingRule {
  id: number;
  code: string;
  name: string;
  kind: string;
  pattern: string;
  timestamp_format: string;
  level_mapping: string;
  continuation_pattern: string;
  is_builtin: boolean;
}

export interface LogSource {
  id: number;
  group_id: number;
  rule_id: number;
  name: string;
  path: string;
  scope_lines: number;
  scope_minutes: number;
}

export interface LogSourceCreate {
  group_id: number;
  rule_id: number;
  name: string;
  path: string;
  scope_lines?: number;
  scope_minutes?: number;
}

export interface LogSourceUpdate extends Partial<LogSourceCreate> {}

export interface CollectionTask {
  id: number;
  source_id: number;
  trigger_type: string;
  status: string;
  total_hosts: number;
  scope_lines: number;
  scope_minutes: number;
  error_message: string;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface CollectionTaskCreate {
  source_id: number;
  host_ids?: number[];
  scope_lines?: number | null;
  scope_minutes?: number | null;
}

export interface TaskProgressItem {
  host_id: number;
  host_name: string;
  status: string;
  line_count: number;
  duration_ms: number;
  error_message: string;
}

export interface ReportListItem {
  id: number;
  task_id: number;
  ai_status: string;
  created_at: string;
  task_status: string;
  group_name: string;
  source_name: string;
  pattern_count: number;
}

export interface AbnormalPattern {
  id: number;
  task_id: number;
  template: string;
  level: string;
  count: number;
  host_count: number;
  first_seen: string | null;
  last_seen: string | null;
  is_burst: boolean;
  samples: string;
}

export interface ReportDetail {
  id: number;
  task_id: number;
  ai_status: string;
  root_cause: string;
  confidence: number;
  suggestions: string;
  created_at: string;
  updated_at: string;
  patterns: AbnormalPattern[];
  task: {
    status?: string;
    total_hosts?: number;
    source_id?: number;
  };
}

export interface LogEntry {
  id: number;
  task_id: number;
  host_id: number;
  ts: string | null;
  level: string;
  source: string;
  message: string;
  is_parsed: boolean;
}

export interface LlmSettings {
  base_url: string;
  model: string;
  timeout_seconds: number;
  api_key_configured: boolean;
  api_key_preview: string;
  configured_in: string;
}

export interface LlmSettingsUpdate {
  base_url: string;
  model: string;
  timeout_seconds: number;
  api_key?: string;
}

export interface LlmTestResult {
  ok: boolean;
  message: string;
}

export interface Schedule {
  id: number;
  source_id: number;
  name: string;
  cron_expr: string;
  enabled: boolean;
  next_fire_at: string | null;
  last_task_id: number | null;
}

export interface ScheduleCreate {
  source_id: number;
  name: string;
  cron_expr: string;
  enabled?: boolean;
}

export interface ScheduleUpdate {
  name?: string;
  cron_expr?: string;
  enabled?: boolean;
}

export interface NotificationChannel {
  id: number;
  group_id: number;
  kind: string;
  name: string;
  enabled: boolean;
}

export interface NotificationChannelCreate {
  group_id: number;
  kind: string;
  name: string;
  config?: Record<string, string>;
  enabled?: boolean;
}

export interface NotificationChannelUpdate {
  kind?: string;
  name?: string;
  config?: Record<string, string>;
  enabled?: boolean;
}

export interface AuditLog {
  id: number;
  user_id: number | null;
  action: string;
  target_type: string;
  target_id: string;
  created_at: string;
}
