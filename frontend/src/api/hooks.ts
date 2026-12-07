import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { QueryKey } from '@tanstack/react-query';
import {
  auditApi,
  channelApi,
  hostApi,
  hostGroupApi,
  logSourceApi,
  reportApi,
  ruleApi,
  scheduleApi,
  settingsApi,
  taskApi,
} from './endpoints';
import type {
  CollectionTaskCreate,
  HostCreate,
  HostGroupCreate,
  HostUpdate,
  LlmSettingsUpdate,
  LogSourceCreate,
  LogSourceUpdate,
  NotificationChannelCreate,
  NotificationChannelUpdate,
  ScheduleCreate,
  ScheduleUpdate,
} from './types';

export const queryKeys = {
  hostGroups: ['host-groups'] as QueryKey,
  hosts: (groupId?: number) => ['hosts', groupId ?? 'all'] as QueryKey,
  rules: ['parsing-rules'] as QueryKey,
  logSources: (groupId?: number) => ['log-sources', groupId ?? 'all'] as QueryKey,
  schedules: ['schedules'] as QueryKey,
  channels: (groupId?: number) => ['channels', groupId ?? 'all'] as QueryKey,
  reports: (groupId?: number) => ['reports', groupId ?? 'all'] as QueryKey,
  report: (id: number) => ['report', id] as QueryKey,
  logEntries: (id: number, keyword: string, level: string) =>
    ['log-entries', id, keyword, level] as QueryKey,
  auditLogs: (limit: number) => ['audit-logs', limit] as QueryKey,
  llmSettings: ['llm-settings'] as QueryKey,
  task: (id: number) => ['task', id] as QueryKey,
};

export function useHostGroups() {
  return useQuery({ queryKey: queryKeys.hostGroups, queryFn: () => hostGroupApi.list() });
}

export function useHosts(groupId?: number) {
  return useQuery({ queryKey: queryKeys.hosts(groupId), queryFn: () => hostApi.list(groupId) });
}

export function useParsingRules() {
  return useQuery({ queryKey: queryKeys.rules, queryFn: () => ruleApi.list() });
}

export function useLogSources(groupId?: number) {
  return useQuery({ queryKey: queryKeys.logSources(groupId), queryFn: () => logSourceApi.list(groupId) });
}

export function useSchedules() {
  return useQuery({ queryKey: queryKeys.schedules, queryFn: () => scheduleApi.list() });
}

export function useChannels(groupId?: number) {
  return useQuery({ queryKey: queryKeys.channels(groupId), queryFn: () => channelApi.list(groupId) });
}

export function useReports(groupId?: number) {
  return useQuery({ queryKey: queryKeys.reports(groupId), queryFn: () => reportApi.list(groupId) });
}

export function useAuditLogs(limit: number) {
  return useQuery({ queryKey: queryKeys.auditLogs(limit), queryFn: () => auditApi.list(limit) });
}

export function useLlmSettings() {
  return useQuery({ queryKey: queryKeys.llmSettings, queryFn: () => settingsApi.getLlm() });
}

export function useLlmSettingsMutations() {
  const refresh = useRefresh([queryKeys.llmSettings]);
  const update = useMutation({
    mutationFn: (payload: LlmSettingsUpdate) => settingsApi.updateLlm(payload),
    onSuccess: refresh,
  });
  const test = useMutation({ mutationFn: () => settingsApi.testLlm() });
  return { update, test };
}

export function useTask(taskId?: number, refetchInterval: number | false = false) {
  return useQuery({
    queryKey: queryKeys.task(taskId ?? 0),
    queryFn: () => taskApi.get(taskId as number),
    enabled: !!taskId,
    refetchInterval,
  });
}

function useRefresh(keys: QueryKey[]) {
  const queryClient = useQueryClient();
  return () => keys.forEach((key) => queryClient.invalidateQueries({ queryKey: key }));
}

export function useHostGroupMutations() {
  const refresh = useRefresh([queryKeys.hostGroups]);
  const create = useMutation({ mutationFn: (payload: HostGroupCreate) => hostGroupApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: HostGroupCreate }) => hostGroupApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => hostGroupApi.remove(id), onSuccess: refresh });
  return { create, update, remove };
}

export function useHostMutations(groupId?: number) {
  const refresh = useRefresh([queryKeys.hosts(groupId), queryKeys.hosts(), queryKeys.hostGroups]);
  const create = useMutation({ mutationFn: (payload: HostCreate) => hostApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: HostUpdate }) => hostApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => hostApi.remove(id), onSuccess: refresh });
  const testConnection = useMutation({
    mutationFn: (id: number) => hostApi.testConnection(id),
    onSuccess: refresh,
  });
  return { create, update, remove, testConnection };
}

export function useLogSourceMutations(groupId?: number) {
  const refresh = useRefresh([queryKeys.logSources(groupId), queryKeys.logSources()]);
  const create = useMutation({ mutationFn: (payload: LogSourceCreate) => logSourceApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: LogSourceUpdate }) => logSourceApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => logSourceApi.remove(id), onSuccess: refresh });
  return { create, update, remove };
}

export function useTaskMutations() {
  const queryClient = useQueryClient();
  const create = useMutation({
    mutationFn: (payload: CollectionTaskCreate) => taskApi.create(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.reports(undefined) });
    },
  });
  return { create };
}

export function useScheduleMutations() {
  const refresh = useRefresh([queryKeys.schedules]);
  const create = useMutation({ mutationFn: (payload: ScheduleCreate) => scheduleApi.create(payload), onSuccess: refresh });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: ScheduleUpdate }) => scheduleApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => scheduleApi.remove(id), onSuccess: refresh });
  return { create, update, remove };
}

export function useChannelMutations(groupId?: number) {
  const refresh = useRefresh([queryKeys.channels(groupId), queryKeys.channels()]);
  const create = useMutation({
    mutationFn: (payload: NotificationChannelCreate) => channelApi.create(payload),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (vars: { id: number; payload: NotificationChannelUpdate }) =>
      channelApi.update(vars.id, vars.payload),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: number) => channelApi.remove(id), onSuccess: refresh });
  const test = useMutation({ mutationFn: (id: number) => channelApi.test(id) });
  return { create, update, remove, test };
}

export function useReportMutations(id: number) {
  const queryClient = useQueryClient();
  const rerunAi = useMutation({
    mutationFn: () => reportApi.rerunAi(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.report(id) });
      queryClient.invalidateQueries({ queryKey: ['reports'] });
    },
  });
  return { rerunAi };
}
