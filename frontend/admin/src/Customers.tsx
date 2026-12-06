import { useEffect, useState } from "react";
import {
  Alert, Button, Card, Descriptions, Drawer, Empty, Input, Modal, Select, Space, Spin, Table, Tag, Typography,
} from "antd";
import { api, type Challenge } from "./api";
import { Factor } from "./Factor";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

type CustomerRow = {
  id: number;
  orfate_customer_id: string;
  display_name: string | null;
  handle: string | null;
  lang: string;
  status: string;
  onboarded_at: string | null;
  last_login_at: string | null;
  created_at: string;
  deleted_at: string | null;
  profile_count: number;
  order_count: number;
};

type ListState = {
  items: CustomerRow[];
  has_birth_field: boolean;
  has_contact_field: boolean;
  can_view_full_birth: boolean;
  can_delete: boolean;
};

type ProfileRow = {
  id: number;
  profile_no: string;
  is_self: boolean;
  remark: string | null;
  relation_tag: string | null;
  source: string;
  deleted_at: string | null;
  has_birth: boolean;
  birth_masked?: string | null;
  engine_version: string | null;
  mode: string | null;
  valid_until: string | null;
};

type DetailState = {
  customer: CustomerRow;
  profiles: ProfileRow[];
  orders: { order_no: string; status: string; total_minor: number; currency: string; created_at: string }[];
  holdings: { id: number; piece_no: string; source: string; started_at: string; ended_at: string | null }[];
  consents: { channel: string | null; type: string; granted: boolean; recorded_at: string; source: string | null }[];
  has_birth_field: boolean;
  has_contact_field: boolean;
  can_view_full_birth: boolean;
  can_delete: boolean;
};

type FullBirthResult = {
  orfate_customer_id: string;
  profile_no: string;
  birth: Record<string, unknown> | null;
};

function money(minor: number, currency: string) {
  return `${currency} ${(minor / 100).toFixed(2)}`;
}

export function CustomersPanel({
  revision,
  onAction,
}: {
  revision: number;
  onAction: (action: GovernanceAction) => void;
}) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<"active" | "deleted" | "all">("active");
  const [state, setState] = useState<ListState>();
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState<number>();
  const [detail, setDetail] = useState<DetailState>();
  const [detailLoading, setDetailLoading] = useState(false);

  const [birthTarget, setBirthTarget] = useState<{ customerId: number; profileId: number; profileNo: string }>();
  const [birthReason, setBirthReason] = useState("");
  const [birthChallenge, setBirthChallenge] = useState<Challenge>();
  const [birthError, setBirthError] = useState("");
  const [birthResult, setBirthResult] = useState<FullBirthResult>();
  const [birthBusy, setBirthBusy] = useState(false);

  useEffect(() => {
    let live = true;
    setError("");
    const params = new URLSearchParams({ status });
    if (query.trim()) params.set("q", query.trim());
    void api<ListState>(`/customers?${params.toString()}`).then(
      (res) => { if (live) setState(res); },
      (err) => { if (live) setError(errorText(err)); },
    );
    return () => { live = false; };
  }, [query, status, revision]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(undefined);
      return;
    }
    let live = true;
    setDetailLoading(true);
    void api<DetailState>(`/customers/${selectedId}`).then(
      (res) => { if (live) { setDetail(res); setDetailLoading(false); } },
      (err) => { if (live) { setError(errorText(err)); setDetailLoading(false); } },
    );
    return () => { live = false; };
  }, [selectedId, revision]);

  async function startBirthReauth() {
    if (!birthReason.trim()) {
      setBirthError("请填写查看原因。");
      return;
    }
    setBirthBusy(true);
    setBirthError("");
    try {
      setBirthChallenge(await api<Challenge>("/auth/reauth", {}));
    } catch (err) {
      setBirthError(errorText(err));
    } finally {
      setBirthBusy(false);
    }
  }

  async function revealBirth(reauthentication?: string) {
    if (!birthTarget || !reauthentication) return;
    setBirthBusy(true);
    setBirthError("");
    try {
      const res = await api<FullBirthResult>(
        `/customers/${birthTarget.customerId}/profiles/${birthTarget.profileId}/birth-full`,
        { reason: birthReason.trim(), reauthentication },
      );
      setBirthResult(res);
      setBirthTarget(undefined);
      setBirthChallenge(undefined);
    } catch (err) {
      setBirthChallenge(undefined);
      setBirthError(errorText(err));
    } finally {
      setBirthBusy(false);
    }
  }

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      {error && <Alert type="error" message={error} showIcon />}
      <Card size="small">
        <Space wrap>
          <Input.Search
            placeholder="搜索客户编号 / 自定义 ID / 称呼"
            allowClear
            style={{ width: 280 }}
            onSearch={(val) => setQuery(val)}
          />
          <Select
            aria-label="客户状态筛选"
            value={status}
            style={{ width: 140 }}
            onChange={(val) => setStatus(val)}
            options={[
              { value: "active", label: "正常客户" },
              { value: "deleted", label: "已删除（匿名化）" },
              { value: "all", label: "全部状态" },
            ]}
          />
          {state && (
            <Typography.Text type="secondary">
              当前权限：{state.has_birth_field ? "含出生信息（遮挡）" : "无出生信息字段组"}
              {state.can_view_full_birth ? " · 可重验看完整出生信息" : ""}
              {state.can_delete ? " · 可执行删户" : ""}
            </Typography.Text>
          )}
        </Space>
      </Card>

      {!state ? <Spin /> : (
        <Table<CustomerRow>
          rowKey="id"
          size="small"
          dataSource={state.items}
          pagination={{ pageSize: 20 }}
          columns={[
            { title: "客户编号", dataIndex: "orfate_customer_id", render: (v) => <code>{v}</code> },
            { title: "称呼", dataIndex: "display_name", render: (v) => v ?? "—" },
            { title: "自定义 ID", dataIndex: "handle", render: (v) => v ? `@${v}` : "—" },
            {
              title: "状态",
              dataIndex: "status",
              render: (v) => <Tag color={v === "active" ? "green" : "default"}>{v === "active" ? "正常" : "已删除"}</Tag>,
            },
            { title: "档案数", dataIndex: "profile_count" },
            { title: "订单数", dataIndex: "order_count" },
            { title: "最近登录", dataIndex: "last_login_at", render: (v) => v ? <LocalTime date={v} /> : "—" },
            {
              title: "操作",
              render: (_, row) => <Button type="link" size="small" onClick={() => setSelectedId(row.id)}>查看详情</Button>,
            },
          ]}
        />
      )}

      <Drawer
        title={detail ? `客户详情 · ${detail.customer.orfate_customer_id}` : "客户详情"}
        open={selectedId !== undefined}
        onClose={() => setSelectedId(undefined)}
        width={680}
        extra={
          detail && detail.can_delete && detail.customer.status === "active" && (
            <Button
              danger
              size="small"
              onClick={() =>
                onAction({
                  title: `删除客户数据 ${detail.customer.orfate_customer_id}（不可撤销；税务订单匿名保留）`,
                  path: `/customers/${detail.customer.id}/delete`,
                  onSuccess: () => setSelectedId(undefined),
                })
              }
            >
              删除客户数据
            </Button>
          )
        }
      >
        {detailLoading || !detail ? <Spin /> : (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="客户编号"><code>{detail.customer.orfate_customer_id}</code></Descriptions.Item>
              <Descriptions.Item label="状态">{detail.customer.status}</Descriptions.Item>
              <Descriptions.Item label="称呼">{detail.customer.display_name ?? "—"}</Descriptions.Item>
              <Descriptions.Item label="自定义 ID">{detail.customer.handle ?? "—"}</Descriptions.Item>
              <Descriptions.Item label="语言">{detail.customer.lang}</Descriptions.Item>
              <Descriptions.Item label="创建时间"><LocalTime date={detail.customer.created_at} /></Descriptions.Item>
            </Descriptions>

            <Card title={`档案列表（${detail.profiles.length}）`} size="small">
              {!detail.profiles.length ? <Empty description="暂无档案" /> : (
                <Table<ProfileRow>
                  rowKey="id"
                  size="small"
                  pagination={false}
                  dataSource={detail.profiles}
                  columns={[
                    { title: "档案号", dataIndex: "profile_no", render: (v) => <code>{v}</code> },
                    { title: "类型", dataIndex: "is_self", render: (v) => v ? "本人" : "亲友" },
                    { title: "备注/关系", render: (_, r) => [r.remark, r.relation_tag].filter(Boolean).join(" · ") || "—" },
                    { title: "引擎/模式", render: (_, r) => r.engine_version ? `${r.engine_version} / ${r.mode ?? ""}` : "—" },
                    ...(detail.has_birth_field ? [{
                      title: "出生信息（遮挡）",
                      dataIndex: "birth_masked",
                      render: (v: string | null | undefined) => v ?? "—",
                    }] : []),
                    ...(detail.can_view_full_birth ? [{
                      title: "敏感查看",
                      render: (_: unknown, r: ProfileRow) =>
                        r.has_birth && !r.deleted_at ? (
                          <Button
                            size="small"
                            onClick={() => {
                              setBirthTarget({ customerId: detail.customer.id, profileId: r.id, profileNo: r.profile_no });
                              setBirthReason("");
                              setBirthChallenge(undefined);
                              setBirthError("");
                            }}
                          >
                            重验查看完整
                          </Button>
                        ) : "—",
                    }] : []),
                  ]}
                />
              )}
            </Card>

            <Card title={`关联订单（${detail.orders.length}）`} size="small">
              {!detail.orders.length ? <Empty description="暂无订单" /> : (
                <Table
                  rowKey="order_no"
                  size="small"
                  pagination={false}
                  dataSource={detail.orders}
                  columns={[
                    { title: "订单号", dataIndex: "order_no", render: (v) => <code>{v}</code> },
                    { title: "状态", dataIndex: "status" },
                    { title: "总额", render: (_, r) => money(r.total_minor, r.currency) },
                    { title: "下单时间", dataIndex: "created_at", render: (v) => <LocalTime date={v} /> },
                  ]}
                />
              )}
            </Card>

            <Card title={`持有记录（${detail.holdings.length}）`} size="small">
              {!detail.holdings.length ? <Empty description="暂无持有" /> : (
                <Table
                  rowKey="id"
                  size="small"
                  pagination={false}
                  dataSource={detail.holdings}
                  columns={[
                    { title: "作品编号", dataIndex: "piece_no", render: (v) => <code>{v}</code> },
                    { title: "来源", dataIndex: "source" },
                    { title: "状态", render: (_, r) => r.ended_at ? "已解除" : "有效持有" },
                  ]}
                />
              )}
            </Card>
          </Space>
        )}
      </Drawer>

      <Modal
        title={birthTarget ? `重验查看完整出生信息 · ${birthTarget.profileNo}` : "查看完整出生信息"}
        open={!!birthTarget}
        onCancel={() => { setBirthTarget(undefined); setBirthChallenge(undefined); }}
        footer={null}
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert
            type="warning"
            showIcon
            message="此操作将写入访问审计日志（access_log）并即时通知超级管理员。"
          />
          {birthError && <Alert type="error" message={birthError} showIcon />}
          {birthChallenge ? (
            <Factor
              challenge={birthChallenge}
              onSuccess={(token) => void revealBirth(token)}
              onBack={() => setBirthChallenge(undefined)}
            />
          ) : (
            <>
              <Input.TextArea
                rows={3}
                placeholder="请填写查看完整出生信息的业务原因（必填）"
                value={birthReason}
                onChange={(e) => setBirthReason(e.target.value)}
              />
              <Button type="primary" loading={birthBusy} onClick={() => void startBirthReauth()}>
                下一步：两步验证
              </Button>
            </>
          )}
        </Space>
      </Modal>

      <Modal
        title={birthResult ? `完整出生信息 · ${birthResult.profile_no}` : "完整出生信息"}
        open={!!birthResult}
        onCancel={() => setBirthResult(undefined)}
        footer={<Button onClick={() => setBirthResult(undefined)}>关闭并清除视图</Button>}
      >
        {birthResult && (
          <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>
            {JSON.stringify(birthResult.birth, null, 2)}
          </pre>
        )}
      </Modal>
    </Space>
  );
}
