import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Progress,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  queryKeys,
  useHostGroups,
  useHosts,
  useLogSources,
  useReportMutations,
  useReports,
  useTaskMutations,
} from '../api/hooks';
import { reportApi } from '../api/endpoints';
import { errorMessage } from '../api/client';
import { AiStatusTag, LevelTag, TaskStatusTag } from '../components/StatusTag';
import { formatTime } from '../utils/format';
import { parseJsonArray } from '../utils/json';
import type {
  AbnormalPattern,
  CollectionTaskCreate,
  LogEntry,
  ReportDetail,
  ReportListItem,
} from '../api/types';

const LEVEL_OPTIONS = ['DEBUG', 'INFO', 'WARN', 'ERROR', 'FATAL'].map((value) => ({ value, label: value }));

function ReportsList() {
  const navigate = useNavigate();
  const { data: groups = [] } = useHostGroups();
  const { data: sources = [] } = useLogSources();
  const [groupId, setGroupId] = useState<number | undefined>(undefined);
  const { data: reports = [], isLoading } = useReports(groupId);
  const { create } = useTaskMutations();
  const [submitting, setSubmitting] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [form] = Form.useForm<CollectionTaskCreate>();
  // 单主机采集：先选日志源定主机组，再挑组里的主机；不挑则采该组全部主机。
  // 后端本就支持 host_ids 过滤（空数组 = 全组），之前只是弹窗里没给入口。
  const selectedSourceId = Form.useWatch('source_id', form);
  const selectedSource = sources.find((source) => source.id === selectedSourceId);
  const { data: hosts = [] } = useHosts(selectedSource?.group_id);

  async function handleCreateTask() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      await create.mutateAsync(values);
      message.success('采集任务已创建，可前往报告列表查看进度');
      setModalOpen(false);
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  const columns: ColumnsType<ReportListItem> = [
    { title: 'ID', dataIndex: 'id', width: 80 },
    { title: '主机组', dataIndex: 'group_name' },
    { title: '日志源', dataIndex: 'source_name' },
    { title: '任务状态', key: 'task_status', render: (_, record) => <TaskStatusTag status={record.task_status} /> },
    { title: 'AI 状态', key: 'ai_status', render: (_, record) => <AiStatusTag status={record.ai_status} /> },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      render: (value: string) => formatTime(value),
    },
    {
      title: '操作',
      key: 'actions',
      width: 100,
      render: (_, record) => (
        <Button size="small" type="link" onClick={() => navigate(`/reports/${record.id}`)}>
          查看详情
        </Button>
      ),
    },
  ];

  return (
    <>
      <Space style={{ marginBottom: 16 }} wrap>
        <span>主机组：</span>
        <Select
          allowClear
          placeholder="全部主机组"
          style={{ width: 220 }}
          value={groupId}
          onChange={(value) => setGroupId(value)}
          options={groups.map((group) => ({ value: group.id, label: group.name }))}
        />
        <Button type="primary" onClick={() => setModalOpen(true)}>
          发起采集
        </Button>
      </Space>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={reports}
        loading={isLoading}
        onRow={(record) => ({ onClick: () => navigate(`/reports/${record.id}`), style: { cursor: 'pointer' } })}
      />
      <Modal
        title="发起采集"
        open={modalOpen}
        onOk={handleCreateTask}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{ scope_lines: 2000, scope_minutes: 30 }}
        >
          <Form.Item name="source_id" label="日志源" rules={[{ required: true, message: '请选择日志源' }]}>
            <Select
              placeholder="选择日志源"
              options={sources.map((source) => ({ value: source.id, label: source.name }))}
              onChange={() => form.setFieldsValue({ host_ids: [] })}
            />
          </Form.Item>
          <Form.Item name="host_ids" label="采集主机" extra="不选则采集该组全部主机；只选一台就是单主机采集">
            <Select
              mode="multiple"
              allowClear
              disabled={!selectedSource}
              placeholder={selectedSource ? '不选则采集该组全部主机' : '请先选择日志源'}
              options={hosts.map((host) => ({ value: host.id, label: `${host.name} (${host.address})` }))}
            />
          </Form.Item>
          <Form.Item name="scope_lines" label="采集行数（优先）">
            <InputNumber min={1} max={100000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="scope_minutes" label="采集时间窗口（分钟）">
            <InputNumber min={1} max={10080} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function ReportDetail({ reportId }: { reportId: number }) {
  const navigate = useNavigate();
  const { data: report, isLoading } = useQuery({
    queryKey: queryKeys.report(reportId),
    queryFn: () => reportApi.detail(reportId),
  });
  const { rerunAi } = useReportMutations(reportId);
  const [keyword, setKeyword] = useState('');
  const [level, setLevel] = useState<string | undefined>(undefined);
  const [appliedKeyword, setAppliedKeyword] = useState('');
  const [appliedLevel, setAppliedLevel] = useState<string | undefined>(undefined);
  const [samplesModal, setSamplesModal] = useState<AbnormalPattern | null>(null);

  const { data: logEntries = [], isLoading: entriesLoading } = useQuery({
    queryKey: queryKeys.logEntries(reportId, appliedKeyword, appliedLevel ?? ''),
    queryFn: () => reportApi.logEntries(reportId, { keyword: appliedKeyword, level: appliedLevel }),
    enabled: !!report,
  });

  async function handleExport() {
    try {
      const blob = await reportApi.exportMarkdown(reportId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `report-${reportId}.md`;
      link.click();
      URL.revokeObjectURL(url);
      message.success('报告已导出');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleRerunAi() {
    try {
      await rerunAi.mutateAsync();
      message.success('已重新发起 AI 分析');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  if (isLoading || !report) {
    return <Typography>加载中...</Typography>;
  }

  const patternColumns: ColumnsType<AbnormalPattern> = [
    { title: '模板', dataIndex: 'template', ellipsis: true },
    { title: '级别', key: 'level', render: (_, record) => <LevelTag level={record.level} /> },
    { title: '次数', dataIndex: 'count', width: 90 },
    { title: '主机数', dataIndex: 'host_count', width: 90 },
    {
      title: '首次出现',
      dataIndex: 'first_seen',
      width: 170,
      render: (value: string | null) => formatTime(value),
    },
    {
      title: '最近出现',
      dataIndex: 'last_seen',
      width: 170,
      render: (value: string | null) => formatTime(value),
    },
    {
      title: '突增',
      dataIndex: 'is_burst',
      width: 80,
      render: (value: boolean) => (value ? <Tag color="red">突增</Tag> : '-'),
    },
    {
      title: '样本',
      key: 'samples',
      width: 80,
      render: (_, record) => (
        <Button size="small" type="link" onClick={() => setSamplesModal(record)}>
          查看
        </Button>
      ),
    },
  ];

  const entryColumns: ColumnsType<LogEntry> = [
    {
      title: '时间',
      dataIndex: 'ts',
      width: 170,
      render: (value: string | null) => formatTime(value),
    },
    { title: '级别', key: 'level', width: 90, render: (_, record) => <LevelTag level={record.level} /> },
    { title: '来源', dataIndex: 'source' },
    { title: '消息', dataIndex: 'message', render: (value: string) => (
      <span style={{ whiteSpace: 'normal', wordBreak: 'break-all' }}>{value}</span>
    ) },
    {
      title: '解析',
      dataIndex: 'is_parsed',
      width: 80,
      render: (value: boolean) => (value ? <Tag color="green">是</Tag> : <Tag>否</Tag>),
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: '100%' }}>
      <Space wrap>
        <Button onClick={() => navigate('/reports')}>返回列表</Button>
        <Button onClick={handleExport}>导出 Markdown</Button>
        <Button loading={rerunAi.isPending} onClick={handleRerunAi}>
          重新 AI 分析
        </Button>
        <AiStatusTag status={report.ai_status} />
      </Space>

      <Card title="AI 结论">
        <Space direction="vertical" style={{ width: '100%' }}>
          <div>
            置信度：
            <Progress
              percent={Math.round((report.confidence ?? 0) * 100)}
              style={{ maxWidth: 480, display: 'inline-block', marginLeft: 8 }}
            />
          </div>
          <Typography.Title level={5}>根因推断</Typography.Title>
          <Typography.Paragraph>{report.root_cause || '-'}</Typography.Paragraph>
          <Typography.Title level={5}>处置建议</Typography.Title>
          {parseJsonArray(report.suggestions).length > 0 ? (
            <ul>
              {parseJsonArray(report.suggestions).map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          ) : (
            <Typography.Text type="secondary">暂无建议</Typography.Text>
          )}
        </Space>
      </Card>

      <Card title="异常模式">
        <Table
          rowKey="id"
          columns={patternColumns}
          dataSource={report.patterns}
          pagination={false}
          size="small"
        />
      </Card>

      <Card title="日志检索">
        <Space style={{ marginBottom: 16 }} wrap>
          <Input.Search
            placeholder="关键词"
            allowClear
            style={{ width: 240 }}
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            onSearch={(value) => {
              setAppliedKeyword(value);
            }}
          />
          <Select
            allowClear
            placeholder="级别"
            style={{ width: 140 }}
            value={level}
            onChange={(value) => setLevel(value)}
            options={LEVEL_OPTIONS}
          />
          <Button
            onClick={() => {
              setAppliedKeyword(keyword);
              setAppliedLevel(level);
            }}
          >
            搜索
          </Button>
        </Space>
        <Table
          rowKey="id"
          columns={entryColumns}
          dataSource={logEntries}
          loading={entriesLoading}
          size="small"
          pagination={{ pageSize: 50 }}
        />
      </Card>

      <Modal
        title="样本日志"
        open={!!samplesModal}
        onCancel={() => setSamplesModal(null)}
        footer={null}
      >
        <pre style={{ maxHeight: 400, overflow: 'auto', whiteSpace: 'pre-wrap' }}>
          {samplesModal ? parseJsonArray(samplesModal.samples).join('\n') : ''}
        </pre>
      </Modal>
    </Space>
  );
}

export default function Reports() {
  const { id } = useParams();
  if (id) {
    return <ReportDetail reportId={Number(id)} />;
  }
  return <ReportsList />;
}
