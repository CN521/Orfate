import { useEffect, useState } from "react";
import { Alert, Card, Col, Input, Row, Select, Space, Spin, Statistic, Table, Tag, Typography } from "antd";
import { api } from "./api";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

type CurrencySummary = {
  currency: string;
  order_count: number;
  paid_order_count: number;
  cancelled_order_count: number;
  subtotal_minor: number;
  discount_minor: number;
  shipping_minor: number;
  tax_minor: number;
  total_minor: number;
  refunded_minor: number;
  net_collected_minor: number;
};

type SaleOrderRow = {
  order_no: string;
  group_no: string;
  type: string;
  status: string;
  currency: string;
  subtotal_minor: number;
  discount_minor: number;
  shipping_minor: number;
  tax_minor: number;
  total_minor: number;
  refunded_minor: number;
  item_count: number;
  shopify_order_id: string | null;
  created_at: string;
};

type SalesState = {
  summary: CurrencySummary[];
  orders: SaleOrderRow[];
};

function fmt(minor: number, currency: string) {
  return `${currency} ${(minor / 100).toFixed(2)}`;
}

export function SalesPanel({ revision }: { revision: number }) {
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [status, setStatus] = useState("all");
  const [state, setState] = useState<SalesState>();
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setError("");
    const params = new URLSearchParams({ status });
    if (fromDate) params.set("from_date", fromDate);
    if (toDate) params.set("to_date", toDate);
    void api<SalesState>(`/sales/orders?${params.toString()}`).then(
      (res) => { if (live) setState(res); },
      (err) => { if (live) setError(errorText(err)); },
    );
    return () => { live = false; };
  }, [fromDate, toDate, status, revision]);

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="首期经营数据（订单与销售列表）：按卷 0 §4.5 与卷 5 §4.17，本页仅从订单镜像展示售价、折扣、运费、税费与退款，不进行任何利润或毛利计算。"
      />
      {error && <Alert type="error" message={error} showIcon />}
      <Card size="small">
        <Space wrap>
          <Typography.Text>起始日期：</Typography.Text>
          <Input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} style={{ width: 160 }} />
          <Typography.Text>截止日期：</Typography.Text>
          <Input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} style={{ width: 160 }} />
          <Select
            aria-label="订单状态筛选"
            value={status}
            style={{ width: 150 }}
            onChange={setStatus}
            options={[
              { value: "all", label: "全部状态" },
              { value: "pending_payment", label: "待付款" },
              { value: "paid", label: "已付款" },
              { value: "shipped", label: "已发货" },
              { value: "in_transit", label: "运输中" },
              { value: "delivered", label: "已送达" },
              { value: "cancelled", label: "已取消" },
            ]}
          />
        </Space>
      </Card>

      {!state ? <Spin /> : (
        <>
          {state.summary.map((s) => (
            <Card key={s.currency} size="small" title={`销售汇总（${s.currency}）`}>
              <Row gutter={[16, 16]}>
                <Col xs={12} sm={6}><Statistic title="订单总数" value={s.order_count} /></Col>
                <Col xs={12} sm={6}><Statistic title="已付款订单" value={s.paid_order_count} /></Col>
                <Col xs={12} sm={6}><Statistic title="商品小计" value={fmt(s.subtotal_minor, s.currency)} /></Col>
                <Col xs={12} sm={6}><Statistic title="折扣合计" value={fmt(s.discount_minor, s.currency)} /></Col>
                <Col xs={12} sm={6}><Statistic title="运费合计" value={fmt(s.shipping_minor, s.currency)} /></Col>
                <Col xs={12} sm={6}><Statistic title="税费合计" value={fmt(s.tax_minor, s.currency)} /></Col>
                <Col xs={12} sm={6}><Statistic title="订单总额" value={fmt(s.total_minor, s.currency)} /></Col>
                <Col xs={12} sm={6}><Statistic title="已退 / 净收" value={`${fmt(s.refunded_minor, s.currency)} / ${fmt(s.net_collected_minor, s.currency)}`} /></Col>
              </Row>
            </Card>
          ))}

          <Table<SaleOrderRow>
            rowKey="order_no"
            size="small"
            dataSource={state.orders}
            pagination={{ pageSize: 20 }}
            columns={[
              { title: "订单号", dataIndex: "order_no", render: (v) => <code>{v}</code> },
              { title: "状态", dataIndex: "status", render: (v) => <Tag>{v}</Tag> },
              { title: "件数", dataIndex: "item_count" },
              { title: "商品小计", render: (_, r) => fmt(r.subtotal_minor, r.currency) },
              { title: "折扣", render: (_, r) => fmt(r.discount_minor, r.currency) },
              { title: "运费", render: (_, r) => fmt(r.shipping_minor, r.currency) },
              { title: "税费", render: (_, r) => fmt(r.tax_minor, r.currency) },
              { title: "订单总额", render: (_, r) => fmt(r.total_minor, r.currency) },
              { title: "已退金额", render: (_, r) => fmt(r.refunded_minor, r.currency) },
              { title: "下单时间", dataIndex: "created_at", render: (v) => <LocalTime date={v} /> },
            ]}
          />
        </>
      )}
    </Space>
  );
}
