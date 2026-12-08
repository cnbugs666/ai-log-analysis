import { useState } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Select, Space, Switch, Table, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useChannelMutations, useHostGroups, useChannels } from '../api/hooks';
import { errorMessage } from '../api/client';
import type { NotificationChannel, NotificationChannelCreate } from '../api/types';

interface ChannelFormValues extends NotificationChannelCreate {
  config_text?: string;
}

const KIND_OPTIONS = [
  { value: 'dingtalk', label: '钉钉' },
  { value: 'feishu', label: '飞书' },
  { value: 'webhook', label: '通用 Webhook' },
];

const CONFIG_PLACEHOLDERS: Record<string, string> = {
  feishu: '{"url": "https://open.feishu.cn/open-apis/bot/v2/hook/xxxx"}',
  dingtalk: '{"url": "https://oapi.dingtalk.com/robot/send?access_token=xxxx", "secret": "SECxxx"}',
  webhook: '{"url": "https://example.com/hook"}',
};

function parseConfig(raw: string): Record<string, string> {
  const parsed = JSON.parse(raw);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('配置必须是 JSON 对象');
  }
  return Object.fromEntries(
    Object.entries(parsed as Record<string, unknown>).map(([key, value]) => [key, String(value)]),
  );
}

export default function Channels() {
  const { data: groups = [] } = useHostGroups();
  const { data: channels = [], isLoading } = useChannels();
  const { create, update, remove, test } = useChannelMutations();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<NotificationChannel | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<ChannelFormValues>();
  // 配置示例按类型给：之前占位写的是 {"webhook": ...}，后端却只认 url，
  // 已建渠道按示例填了 webhook 导致测试报“缺少 url 配置”。后端现已兼容
  // 三个别名，但新渠道仍应按 url 填。
  const selectedKind = Form.useWatch('kind', form);

  const groupName = new Map(groups.map((group) => [group.id, group.name]));

  function openCreate() {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  }

  function openEdit(channel: NotificationChannel) {
    setEditing(channel);
    form.setFieldsValue({
      group_id: channel.group_id,
      kind: channel.kind,
      name: channel.name,
      enabled: channel.enabled,
    });
    setModalOpen(true);
  }

  async function handleSubmit() {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      const payload: NotificationChannelCreate = {
        group_id: values.group_id,
        kind: values.kind,
        name: values.name,
        enabled: values.enabled,
      };
      if (values.config_text) {
        try {
          payload.config = parseConfig(values.config_text);
        } catch (error) {
          message.error(error instanceof Error ? error.message : '配置解析失败');
          return;
        }
      }
      if (editing) {
        await update.mutateAsync({ id: editing.id, payload });
        message.success('通知渠道已更新');
      } else {
        await create.mutateAsync(payload);
        message.success('通知渠道已创建');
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
      message.success('通知渠道已删除');
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  async function handleTest(id: number) {
    try {
      const result = await test.mutateAsync(id);
      if (result.ok) {
        message.success(`发送成功：${result.message}`);
      } else {
        message.warning(`发送失败：${result.message}`);
      }
    } catch (error) {
      message.error(errorMessage(error));
    }
  }

  const columns: ColumnsType<NotificationChannel> = [
    { title: '名称', dataIndex: 'name' },
    {
      title: '类型',
      dataIndex: 'kind',
      render: (value: string) => {
        const option = KIND_OPTIONS.find((item) => item.value === value);
        return <Tag color="blue">{option?.label ?? value}</Tag>;
      },
    },
    {
      title: '主机组',
      key: 'group_name',
      render: (_, record) => groupName.get(record.group_id) ?? record.group_id,
    },
    {
      title: '启用',
      dataIndex: 'enabled',
      width: 90,
      render: (value: boolean) => (value ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>),
    },
    {
      title: '操作',
      key: 'actions',
      width: 240,
      render: (_, record) => (
        <Space>
          <Button size="small" onClick={() => handleTest(record.id)}>
            测试
          </Button>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该通知渠道？" onConfirm={() => handleDelete(record.id)}>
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
          新建通知渠道
        </Button>
      </div>
      <Table rowKey="id" columns={columns} dataSource={channels} loading={isLoading} />
      <Modal
        title={editing ? '编辑通知渠道' : '新建通知渠道'}
        open={modalOpen}
        onOk={handleSubmit}
        confirmLoading={submitting}
        onCancel={() => setModalOpen(false)}
      >
        <Form form={form} layout="vertical" initialValues={{ enabled: true }}>
          <Form.Item name="group_id" label="主机组" rules={[{ required: true, message: '请选择主机组' }]}>
            <Select
              placeholder="选择主机组"
              options={groups.map((group) => ({ value: group.id, label: group.name }))}
            />
          </Form.Item>
          <Form.Item name="kind" label="类型" rules={[{ required: true, message: '请选择类型' }]}>
            <Select placeholder="选择类型" options={KIND_OPTIONS} />
          </Form.Item>
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="渠道名称" />
          </Form.Item>
          <Form.Item
            name="config_text"
            label="配置（JSON）"
            extra="Webhook 地址放在 url 字段；编辑时留空则保留原有配置"
          >
            <Input.TextArea
              rows={4}
              placeholder={CONFIG_PLACEHOLDERS[selectedKind] ?? '{"url": "https://..."}'}
            />
          </Form.Item>
          <Form.Item name="enabled" label="启用" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
