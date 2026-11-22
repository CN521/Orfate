import type { ReactNode } from "react";
import { Alert, Button, Descriptions, List, Modal, Space, Tag, Typography } from "antd";
import type { FieldChange } from "./api";

export function LocalTime({ date }: { date: string }) {
  const instant = new Date(date);
  return <time dateTime={date} title={instant.toISOString()}>{instant.toLocaleString("zh-CN")}</time>;
}

function display(value: unknown) {
  if (value === null || value === undefined) return "—";
  return typeof value === "string" ? value : JSON.stringify(value);
}

export function Changes({ changes, undo = false }: { changes: FieldChange[]; undo?: boolean }) {
  return <List size="small" locale={{ emptyText: "暂无字段变更记录" }} dataSource={changes} renderItem={(change) => (
    <List.Item>
      <Space direction="vertical" size={2}>
        <Typography.Text strong>{change.table_name} #{change.record_id} · {change.field_name}</Typography.Text>
        <Typography.Text type="secondary">
          {change.old_value === null && change.new_value === null
            ? "此字段未在预览中展开"
            : `${display(undo ? change.new_value : change.old_value)} → ${display(undo ? change.old_value : change.new_value)}`}
        </Typography.Text>
      </Space>
    </List.Item>
  )} />;
}

export function BatchPreview({ targets, shopify, approval }: {
  targets: { key: string; label: string }[];
  shopify: string;
  approval: string;
}) {
  return <Descriptions column={1} size="small" items={[
    { key: "count", label: "受影响记录", children: targets.length },
    { key: "targets", label: "记录清单", children: <ul>{targets.map((item) => <li key={item.key}>{item.label}</li>)}</ul> },
    { key: "shopify", label: "Shopify 影响", children: shopify },
    { key: "approval", label: "审批要求", children: approval },
  ]} />;
}

export function VisibleField({ permitted, children }: { permitted: boolean; children: ReactNode }) {
  return permitted ? <>{children}</> : null;
}

export function MaskedBirth({ permitted, summary, onReveal }: {
  permitted: boolean; summary: string; onReveal?: () => void;
}) {
  return <VisibleField permitted={permitted}>
    <Space>{summary}{onReveal && <Button type="link" onClick={onReveal}>查看完整信息</Button>}</Space>
  </VisibleField>;
}

export function ChangeHistory({ records }: {
  records: (FieldChange & { occurred_at: string; actor: string; reason?: string })[];
}) {
  return <List header="变更历史" dataSource={[...records].sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))}
    renderItem={(record) => <List.Item>
      <Space direction="vertical" size={4}>
        <LocalTime date={record.occurred_at} />
        <span>{record.actor} · {record.field_name}</span>
        <span>{display(record.old_value)} → {display(record.new_value)}</span>
        {record.reason && <Typography.Text type="secondary">{record.reason}</Typography.Text>}
      </Space>
    </List.Item>}
  />;
}

export function EnglishPreview({ value }: { value: string }) {
  return <Space>
    <Tag>客户可见 · 英文</Tag>
    <Button type="link" onClick={() => Modal.info({
      title: "客户预览",
      content: <Alert message={<span lang="en">{value}</span>} />,
    })}>预览</Button>
  </Space>;
}
