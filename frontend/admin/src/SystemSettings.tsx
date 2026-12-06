import { useEffect, useState } from "react";
import { Alert, Button, Card, InputNumber, Space, Spin, Switch, Table, Tag } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

type SettingItem = {
  key: string;
  group: string;
  label: string;
  type: "int" | "bool";
  unit: string;
  min?: number;
  max?: number;
  initial_value: number | boolean;
  current_value: number | boolean;
  algorithm_sensitive: boolean;
  modified_at: string | null;
  modified_by: string | null;
};

type HistoryRow = {
  occurred_at: string;
  setting_key: string;
  old_value: unknown;
  new_value: unknown;
  reason: string | null;
  actor: string | null;
};

type State = {
  items: SettingItem[];
  history: HistoryRow[];
  can_edit: boolean;
  is_super_admin: boolean;
};

export function SystemSettings({
  onAction,
  revision,
}: {
  onAction: (action: GovernanceAction) => void;
  revision: number;
}) {
  const [state, setState] = useState<State>();
  const [drafts, setDrafts] = useState<Record<string, number | boolean>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setError("");
    void api<State>("/system/settings").then(
      (res) => {
        if (!live) return;
        setState(res);
        setDrafts(Object.fromEntries(res.items.map((item) => [item.key, item.current_value])));
      },
      (err) => { if (live) setError(errorText(err)); },
    );
    return () => { live = false; };
  }, [revision]);

  if (!state) return error ? <Alert type="error" message={error} /> : <Spin />;

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      {error && <Alert type="error" message={error} showIcon />}
      <Card size="small" title="受控系统参数（修改写变更历史，算法相关参数仅超级管理员可改）">
        <Table<SettingItem>
          rowKey="key"
          size="small"
          pagination={false}
          dataSource={state.items}
          columns={[
            { title: "分组", dataIndex: "group", width: 110 },
            {
              title: "参数项",
              render: (_, item) => (
                <Space direction="vertical" size={0}>
                  <span>
                    {item.label}
                    {item.algorithm_sensitive && <Tag color="gold" style={{ marginLeft: 6 }}>算法相关</Tag>}
                  </span>
                  <code style={{ fontSize: 12 }}>{item.key}</code>
                </Space>
              ),
            },
            {
              title: "初始值",
              render: (_, item) => `${String(item.initial_value)}${item.unit ? ` ${item.unit}` : ""}`,
            },
            {
              title: "当前值",
              render: (_, item) => {
                const editable = state.can_edit && (!item.algorithm_sensitive || state.is_super_admin);
                const val = drafts[item.key] ?? item.current_value;
                if (!editable) return `${String(item.current_value)}${item.unit ? ` ${item.unit}` : ""}`;
                return item.type === "bool" ? (
                  <Switch
                    checked={Boolean(val)}
                    onChange={(checked) => setDrafts((prev) => ({ ...prev, [item.key]: checked }))}
                  />
                ) : (
                  <Space>
                    <InputNumber
                      size="small"
                      min={item.min}
                      max={item.max}
                      precision={0}
                      value={typeof val === "number" ? val : Number(item.current_value)}
                      onChange={(next) => {
                        if (typeof next === "number") setDrafts((prev) => ({ ...prev, [item.key]: next }));
                      }}
                    />
                    {item.unit && <span>{item.unit}</span>}
                  </Space>
                );
              },
            },
            {
              title: "最近修改",
              render: (_, item) =>
                item.modified_at ? (
                  <Space direction="vertical" size={0}>
                    <LocalTime date={item.modified_at} />
                    <span>{item.modified_by ?? "—"}</span>
                  </Space>
                ) : "默认未改",
            },
            {
              title: "操作",
              render: (_, item) => {
                const editable = state.can_edit && (!item.algorithm_sensitive || state.is_super_admin);
                const nextVal = drafts[item.key] ?? item.current_value;
                const dirty = nextVal !== item.current_value;
                return editable ? (
                  <Button
                    size="small"
                    type="primary"
                    disabled={!dirty}
                    onClick={() =>
                      onAction({
                        title: `修改参数 ${item.label}（${String(item.current_value)} → ${String(nextVal)}）`,
                        path: `/system/settings/${item.key}`,
                        fields: { value: nextVal },
                      })
                    }
                  >
                    保存
                  </Button>
                ) : "只读";
              },
            },
          ]}
        />
      </Card>

      <Card size="small" title="最近参数修改历史">
        <Table<HistoryRow>
          rowKey={(r) => `${r.occurred_at}:${r.setting_key}`}
          size="small"
          pagination={{ pageSize: 10 }}
          dataSource={state.history}
          columns={[
            { title: "时间", dataIndex: "occurred_at", render: (v) => <LocalTime date={v} /> },
            { title: "参数键", dataIndex: "setting_key", render: (v) => <code>{v}</code> },
            { title: "旧值", dataIndex: "old_value", render: (v) => JSON.stringify(v) },
            { title: "新值", dataIndex: "new_value", render: (v) => JSON.stringify(v) },
            { title: "原因", dataIndex: "reason", render: (v) => v ?? "—" },
            { title: "操作人", dataIndex: "actor", render: (v) => v ?? "—" },
          ]}
        />
      </Card>
    </Space>
  );
}
