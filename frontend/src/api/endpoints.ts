import type {
  AuditLog,
  CollectionTask,
  CollectionTaskCreate,
  ConnectionTestResult,
  Host,
  HostCreate,
  HostGroup,
  HostGroupCreate,
  HostGroupUpdate,
  HostUpdate,
  LlmSettings,
  LlmSettingsUpdate,
  LlmTestResult,
  LogEntry,
  LogSource,
  LogSourceCreate,
  LogSourceUpdate,
  NotificationChannel,
  NotificationChannelCreate,
  NotificationChannelUpdate,
  ParsingRule,
  ReportDetail,
  ReportListItem,
  Schedule,
  ScheduleCreate,
  ScheduleUpdate,
  TokenResponse,
  UserRead,
} from './types';
import { api } from './client';

export const authApi = {
  login: (username: string, password: string) =>
    api.post<TokenResponse>('/auth/login', { username, password }),
  me: () => api.get<UserRead>('/auth/me'),
};

export const hostGroupApi = {
  list: () => api.get<HostGroup[]>('/host-groups'),
  create: (payload: HostGroupCreate) => api.post<HostGroup>('/host-groups', payload),
  update: (id: number, payload: HostGroupUpdate) => api.patch<HostGroup>(`/host-groups/${id}`, payload),
  remove: (id: number) => api.del<void>(`/host-groups/${id}`),
  hosts: (id: number) => api.get<Host[]>(`/host-groups/${id}/hosts`),
};

export const hostApi = {
  list: (groupId?: number) => api.get<Host[]>('/hosts', { group_id: groupId }),
  create: (payload: HostCreate) => api.post<Host>('/hosts', payload),
  update: (id: number, payload: HostUpdate) => api.patch<Host>(`/hosts/${id}`, payload),
  remove: (id: number) => api.del<void>(`/hosts/${id}`),
  testConnection: (id: number) => api.post<ConnectionTestResult>(`/hosts/${id}/test-connection`, {}),
};

export const ruleApi = {
  list: () => api.get<ParsingRule[]>('/parsing-rules'),
};

export const logSourceApi = {
  list: (groupId?: number) => api.get<LogSource[]>('/log-sources', { group_id: groupId }),
  create: (payload: LogSourceCreate) => api.post<LogSource>('/log-sources', payload),
  update: (id: number, payload: LogSourceUpdate) => api.patch<LogSource>(`/log-sources/${id}`, payload),
  remove: (id: number) => api.del<void>(`/log-sources/${id}`),
};

export const taskApi = {
  create: (payload: CollectionTaskCreate) => api.post<CollectionTask>('/collection-tasks', payload),
  get: (id: number) => api.get<CollectionTask>(`/collection-tasks/${id}`),
  list: (sourceId?: number) => api.get<CollectionTask[]>('/collection-tasks', { source_id: sourceId }),
};

export const reportApi = {
  list: (groupId?: number) => api.get<ReportListItem[]>('/reports', { group_id: groupId }),
  detail: (id: number) => api.get<ReportDetail>(`/reports/${id}`),
  logEntries: (id: number, params: { keyword?: string; level?: string; is_parsed?: boolean }) =>
    api.get<LogEntry[]>(`/reports/${id}/log-entries`, {
      keyword: params.keyword,
      level: params.level,
      is_parsed: params.is_parsed,
    }),
  exportMarkdown: (id: number) => api.getBlob(`/reports/${id}/export`),
  rerunAi: (id: number) => api.post<ReportDetail>(`/reports/${id}/ai-analysis`, {}),
};

export const scheduleApi = {
  list: () => api.get<Schedule[]>('/schedules'),
  create: (payload: ScheduleCreate) => api.post<Schedule>('/schedules', payload),
  update: (id: number, payload: ScheduleUpdate) => api.patch<Schedule>(`/schedules/${id}`, payload),
  remove: (id: number) => api.del<void>(`/schedules/${id}`),
};

export const channelApi = {
  list: (groupId?: number) => api.get<NotificationChannel[]>('/notification-channels', { group_id: groupId }),
  create: (payload: NotificationChannelCreate) =>
    api.post<NotificationChannel>('/notification-channels', payload),
  update: (id: number, payload: NotificationChannelUpdate) =>
    api.patch<NotificationChannel>(`/notification-channels/${id}`, payload),
  remove: (id: number) => api.del<void>(`/notification-channels/${id}`),
  test: (id: number) => api.post<{ ok: boolean; message: string }>(`/notification-channels/${id}/test`, {}),
};

export const auditApi = {
  list: (limit: number) => api.get<AuditLog[]>('/audit-logs', { limit }),
};

export const settingsApi = {
  getLlm: () => api.get<LlmSettings>('/settings/llm'),
  updateLlm: (payload: LlmSettingsUpdate) => api.put<LlmSettings>('/settings/llm', payload),
  testLlm: () => api.post<LlmTestResult>('/settings/llm/test', {}),
};
