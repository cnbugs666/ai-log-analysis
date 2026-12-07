import { useMemo, useState } from 'react';
import { Button, Form, Input, InputNumber, Modal, Popconfirm, Select, Space, Table, Tabs, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useHostGroups, useLogSourceMutations, useLogSources, useParsingRules } from '../api/hooks';
import { errorMessage } from '../api/client';
import type { LogSource, LogSourceCreate, ParsingRule } from '../api/types';

interface SourceFormValues extends LogSourceCreate {}

function LogSourceTab() {
  const { data: groups = [] } = useHostGroups();
  const { data: rules = [] } = useParsingRules();
  const { data: sources = [], isLoading } = useLogSources();
  const { create, update, remove } = useLogSourceMutations();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<LogSource | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<SourceFormValues>();

  const groupName = useMemo(
    () => new Map(groups.map((group) => [group.id, group.name])),
    [groups],
  );
  const ruleName = useMemo(() => new Map(rules.map((rule) => [rule.id, rule.name])), [rules]);

  function openCreate() {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  }

  function openEdit(source: LogSource) {
    setEditing(source);
    form.setFieldsValue({
      group_id: source.group_id,
      rule_id: source.rule_id,
      name: source.name,
      path: source.path,
      scope_lines: source.scope_lines,
      scope_minutes: source.scope_minutes,
    });
    setModalOpen(true);
  }

  async function handleSubmit() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      if (editing) {
        await update.mutateAsync({ id: editing.id, payload: values });
        message.success('日志源已更新');
      } else {
        await create.mutateAsync(values);
        message.success('日志源已创建');
      }
      setModalOpen(false);
    } catch (error) {
      if (error instanceof Error) {
        message.error(errorMessage(error));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: number) {
    try {
      await remove.mutateAsync(id);
      message.success('日志源已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<LogSource> = [
    { title: '名称', dataIndex: 'name' },
    { title: '主机组', key: 'group_name', render: (_, record) => groupName.get(record.group_id) ?? record.group_id },
    { title: '路径', dataIndex: 'path' },
    { title: '解析规则', key: 'rule_name', render: (_, record) => ruleName.get(record.rule_id) ?? record.rule_id },
    { title: '行数范围', dataIndex: 'scope_lines' },
    { title: '时间窗口(分钟)', dataIndex: 'scope_minutes' },
    {
      title: '操作',
      key: 'actions',
      width: 160,
      render: (_, record) => (
        <Space>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该日志源？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <>
      <div style={{ marginBottom: 16 }}>
        <Button type="primary" onClick={openCreate}>
          新建日志源
        </Button>
      </div>
      <Table rowKey="id" columns={columns} dataSource={sources} loading={isLoading} />
      <Modal
        title={editing ? '编辑日志源' : '新建日志源'}
        open={modalOpen}
        onOk={handleSubmit}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="group_id" label="主机组" rules={[{ required: true, message: '请选择主机组' }]}>
            <Select
              placeholder="选择主机组"
              options={groups.map((group) => ({ value: group.id, label: group.name }))}
            />
          </Form.Item>
          <Form.Item name="rule_id" label="解析规则" rules={[{ required: true, message: '请选择解析规则' }]}>
            <Select
              placeholder="选择解析规则"
              options={rules.map((rule) => ({ value: rule.id, label: rule.name }))}
            />
          </Form.Item>
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="日志源名称" />
          </Form.Item>
          <Form.Item name="path" label="日志路径" rules={[{ required: true, message: '请输入路径' }]}>
            <Input placeholder="/var/log/messages" />
          </Form.Item>
          <Form.Item name="scope_lines" label="采集行数">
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

function ParsingRulesTab() {
  const { data: rules = [], isLoading } = useParsingRules();

  const columns: ColumnsType<ParsingRule> = [
    { title: '标识', dataIndex: 'code', width: 140 },
    { title: '名称', dataIndex: 'name' },
    {
      title: '类型',
      dataIndex: 'kind',
      width: 100,
      render: (value: string) => <Tag color={value === 'multiline' ? 'geekblue' : 'default'}>{value}</Tag>,
    },
    { title: '正则', dataIndex: 'pattern', ellipsis: true },
    { title: '时间戳格式', dataIndex: 'timestamp_format' },
    { title: '级别映射', dataIndex: 'level_mapping', ellipsis: true },
    {
      title: '内置',
      dataIndex: 'is_builtin',
      width: 80,
      render: (value: boolean) => (value ? <Tag color="green">是</Tag> : '否'),
    },
  ];

  return <Table rowKey="id" columns={columns} dataSource={rules} loading={isLoading} pagination={false} />;
}

export default function LogSources() {
  return (
    <Tabs
      items={[
        { key: 'sources', label: '日志源', children: <LogSourceTab /> },
        { key: 'rules', label: '解析规则', children: <ParsingRulesTab /> },
      ]}
    />
  );
}
