import { useEffect, useState } from "react";
import { Alert, Button, Card, List, Space, Tag } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

type SyncStatus = {
  can_write: boolean;
  batches: {batch_key: string; target_count: number; created_at: string}[];
  drifts: {id: number; resource_gid: string; field: string; expected: unknown; observed: unknown; opened_at: string; can_restore: boolean}[];
  runs: {run_key: string; started_at: string; finished_at: string | null; record_count: number | null; failure: string | null}[];
};

const renderValue = (value: unknown) => value == null ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);

export function ShopifySync({ onAction, revision }: {onAction: (action: GovernanceAction) => void; revision: number}) {
  const [state, setState] = useState<SyncStatus>();
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api<SyncStatus>("/shopify/status")
      .then((result) => { if (live) { setState(result); setError(""); } })
      .catch((failure) => { if (live) setError(errorText(failure)); });
    return () => { live = false; };
  }, [revision]);

  return <Space direction="vertical" className="full-width" style={{marginTop: 16}}>
    {error && <Alert type="error" message={error} />}
    <Card size="small" title="Shopify 对账">
      <List dataSource={state?.runs ?? []} locale={{emptyText: "暂无对账记录。"}} renderItem={(row) => <List.Item>
        <List.Item.Meta title={<Space>{row.run_key}<Tag color={row.failure ? "error" : row.finished_at ? "success" : "processing"}>
          {row.failure ? "失败" : row.finished_at ? "已完成" : "执行中"}
        </Tag></Space>} description={<Space><LocalTime date={row.finished_at ?? row.started_at} />{row.failure ?? (row.record_count != null && `${row.record_count} 条`)}</Space>} />
      </List.Item>} />
    </Card>
    <Card size="small" title="批量写入待确认">
      <List dataSource={state?.batches ?? []} locale={{emptyText: "没有待确认的批次。"}} renderItem={(row) => <List.Item actions={state?.can_write ? [
        <Button key="continue" onClick={() => onAction({
          title: `确认向 Shopify 写入 ${row.target_count} 件商品`,
          path: `/shopify/batches/${encodeURIComponent(row.batch_key)}/confirm`,
        })}>确认继续</Button>,
      ] : []}>
        <List.Item.Meta title={`${row.target_count} 件商品`} description={<LocalTime date={row.created_at} />} />
      </List.Item>} />
    </Card>
    <Card size="small" title="Shopify 越界告警">
      <List dataSource={state?.drifts ?? []} locale={{emptyText: "没有待处理的越界告警。"}} renderItem={(row) => <List.Item actions={state?.can_write && !row.field.startsWith("checkout_inventory:") ? [
        <Button key="accept" onClick={() => onAction({
          title: "接受 Shopify 当前值", path: `/shopify/drift/${row.id}/resolve`, fields: {resolution: "accept"},
        })}>接受当前值</Button>,
        ...(row.can_restore ? [
          <Button danger key="restore" onClick={() => onAction({
            title: row.field === "discount" ? "将停用此 Shopify 折扣排入队列" : "将 Orfate 值排队写回 Shopify", path: `/shopify/drift/${row.id}/resolve`, fields: {resolution: "restore"},
          })}>按 Orfate 写回</Button>,
        ] : []),
      ] : []}>
        <List.Item.Meta title={`#${row.id} · ${row.field} · ${row.resource_gid}`}
          description={`Orfate ${renderValue(row.expected)} ｜ Shopify ${renderValue(row.observed)}${row.field.startsWith("checkout_inventory:") ? " ｜ 库存核对" : ""}`} />
      </List.Item>} />
    </Card>
  </Space>;
}
