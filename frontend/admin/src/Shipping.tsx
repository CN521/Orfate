import { useEffect, useRef, useState, type FormEvent } from "react";
import { Alert, Button, Card, Empty, Form, Input, InputNumber, Modal, QRCode, Select, Space, Tag } from "antd";
import { api } from "./api";
import { errorText } from "./messages";
import { ShippingScan } from "./ShippingScan";

type Stub = {id: number; order_no: string; status: string; packing_started: boolean; no_price_slip: boolean};
type Item = {id: number; title: string; sku: string; is_gift: boolean; recipient: string | null;
  piece_no: string | null; card_bound: boolean; photo_ids: number[]};
type Shipping = Omit<Stub,"id"> & {
  group_no: string; items: Item[]; can_write: boolean; carrier: string | null; tracking: string | null;
  fulfillment_id: string | null; shipped_at: string | null; email?: string;
  dispatch_state?: "queued" | "sending" | "confirmed" | "review";
  shipping_address?: {recipient: string; line1: string; line2: string | null; city: string;
    state: string | null; postal_code: string; country: string; phone: string | null};
};
type CardStock = {code: string; qr: string};
type Dispatch = {carrier: string; tracking: string; evidence_ref?: string};
type ScanMode = "order" | "piece" | "card";
type Sheet = "picking" | "cards";
const states: Record<string, string> = {
  pending_payment: "待付款", paid: "已付款", shipped: "已发货", in_transit: "运输中",
  delivered: "已签收", cancelled: "已取消",
};
const normal = (value: string) => value.trim().toUpperCase().replace(/[‑–—−]/g, "-");

function printSheet() {
  const body = document.body;
  body.classList.add("shipping-printing");
  window.addEventListener("afterprint", () => body.classList.remove("shipping-printing"), {once:true});
  window.print();
}

export function ShippingPanel() {
  const [list, setList] = useState<Stub[]>([]);
  const [before, setBefore] = useState<number | null>(null);
  const [canWrite, setCanWrite] = useState(false);
  const [order, setOrder] = useState<Shipping>();
  const [number, setNumber] = useState("");
  const [piece, setPiece] = useState("");
  const [selected, setSelected] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [scan, setScan] = useState<ScanMode>();
  const [sheet, setSheet] = useState<Sheet>();
  const [quantity, setQuantity] = useState(8);
  const [cards, setCards] = useState<CardStock[]>([]);
  const [dispatch, setDispatch] = useState<Dispatch>();
  const [remove, setRemove] = useState<Item>();
  const running = useRef(false);
  const warehouse = order?.can_write && order.status === "paid";
  const awaitingCard = order?.items.filter(item => item.piece_no && !item.card_bound) ?? [];
  const ready = order && order.items.length > 0 && order.items.every(item => item.card_bound && item.photo_ids.length);

  async function run(work: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try { await work(); }
    catch (failure) { setError(errorText(failure)); }
    finally { running.current = false; setBusy(false); }
  }

  async function refresh(cursor?: number) {
    const result = await api<{orders: Stub[]; before: number | null; can_write: boolean}>(
      cursor ? `/shipping?before=${cursor}` : "/shipping",
    );
    setList(items => cursor ? [...items, ...result.orders] : result.orders);
    setBefore(result.before);
    setCanWrite(result.can_write);
  }

  useEffect(() => { void run(() => refresh()); }, []);

  function adopt(next: Shipping, preferred?: string) {
    setOrder(next);
    const pending = next.items.filter(item => item.piece_no && !item.card_bound);
    setSelected(pending.find(item => item.piece_no === preferred)?.piece_no ?? pending[0]?.piece_no ?? "");
  }

  function open(raw: string) {
    const next = normal(raw);
    setNumber(next);
    if (!/^OF-[A-F0-9]{32}$/.test(next)) {
      setError("请扫描或输入子订单号。");
      return;
    }
    void run(async () => {
      setOrder(undefined);
      setSelected("");
      setPiece("");
      setCode("");
      const result = await api<Shipping>(`/shipping/${next}`);
      adopt(result.can_write && result.status === "paid" && !result.packing_started
        ? await api<Shipping>(`/shipping/${next}/begin`, {}) : result);
    });
  }

  function pick(raw: string) {
    if (!order) return;
    const scanned = normal(raw);
    setPiece(scanned);
    if (!scanned) return;
    void run(async () => {
      const next = await api<Shipping>(`/shipping/${order.order_no}/pick`, {piece_no: scanned});
      adopt(next, scanned);
      setPiece("");
      setNotice("作品已核对。");
    });
  }

  function bind(raw: string) {
    if (!order || !selected || !raw.trim()) return;
    setCode("");
    void run(async () => {
      adopt(await api<Shipping>(`/shipping/${order.order_no}/bind`, {piece_no: selected, random_code: raw}));
      setNotice("卡片已绑定。");
    });
  }

  function useScan(raw: string) {
    setScan(undefined);
    if (scan === "order") open(raw);
    else if (scan === "piece") pick(raw);
    else if (scan === "card") bind(raw);
  }

  function submit(action: () => void) {
    return (event: FormEvent) => { event.preventDefault(); action(); };
  }

  return <div className="shipping-workspace">
    <Card size="small">
      <form className="shipping-scan-form" onSubmit={submit(() => open(number))}>
        <label htmlFor="ShippingOrder">子订单条码</label>
        <div className="shipping-controls">
          <Input id="ShippingOrder" value={number} onChange={event => setNumber(event.target.value)}
            maxLength={35} autoComplete="off" placeholder="扫描或输入子订单号" required />
          <Button type="primary" htmlType="submit" loading={busy}>打开订单</Button>
          <Button onClick={() => setScan("order")} disabled={busy}>相机</Button>
        </div>
      </form>
    </Card>
    {error && <Alert type="error" showIcon message={error} />}
    {notice && <div role="status"><Alert type="success" showIcon message={notice} /></div>}
    {order && <Card size="small" title={<span className="shipping-number">{order.order_no}</span>}>
      <Space wrap>
        <Tag>{states[order.status] ?? order.status}</Tag>
        {order.dispatch_state && order.dispatch_state !== "confirmed" && <>
          <Tag color={order.dispatch_state === "review" ? "warning" : "processing"}>
            {order.dispatch_state === "review" ? "Shopify 发货待核对" : "等待 Shopify 确认发货"}
          </Tag>
          <Button disabled={busy} onClick={() => open(order.order_no)}>刷新发货状态</Button>
        </>}
        {order.no_price_slip && <Tag color="gold">礼品包裹不附价格单</Tag>}
        <Button onClick={() => setSheet("picking")}>拣货单</Button>
      </Space>
      {order.shipping_address && <details className="shipping-contact">
        <summary>收货地址与联系方式</summary>
        <p>{order.shipping_address.recipient}</p>
        <p>{[order.shipping_address.line1, order.shipping_address.line2, order.shipping_address.city,
          order.shipping_address.state, order.shipping_address.postal_code, order.shipping_address.country].filter(Boolean).join("，")}</p>
        <p>{[order.shipping_address.phone, order.email].filter(Boolean).join(" · ")}</p>
      </details>}
      <ul className="shipping-items">
        {order.items.map(item => <li key={item.id}>
          <div><strong>{item.title}</strong> · {item.sku}
            {item.is_gift && <span> · {item.recipient ?? "礼品"}</span>}</div>
          <div>{item.piece_no || "待核对"}{item.card_bound ? " · 已绑卡" : ""}</div>
          <Space wrap>
            {item.photo_ids.map((photo, index) => <a key={photo} target="_blank" rel="noreferrer"
              href={`/admin/v1/shipping/${order.order_no}/photos/${photo}`}>实拍图 {index + 1}</a>)}
            {item.piece_no && !item.photo_ids.length && <Tag color="warning">待上传实拍图</Tag>}
            {warehouse && item.piece_no && <Button size="small" onClick={() => setRemove(item)} disabled={busy}>撤下作品</Button>}
          </Space>
        </li>)}
      </ul>
      {warehouse && order.packing_started && <div className="shipping-steps">
        <form className="shipping-scan-form" onSubmit={submit(() => pick(piece))}>
          <label htmlFor="ShippingPiece">核对作品编号</label>
          <div className="shipping-controls">
            <Input id="ShippingPiece" value={piece} onChange={event => setPiece(event.target.value)} maxLength={60}
              autoComplete="off" placeholder="扫描或输入作品编号" required />
            <Button type="primary" htmlType="submit" disabled={busy}>核对</Button>
            <Button onClick={() => setScan("piece")} disabled={busy}>相机</Button>
          </div>
        </form>
        {awaitingCard.length > 0 && <form className="shipping-scan-form" onSubmit={submit(() => bind(code))}>
          <label htmlFor="ShippingTarget">待绑卡作品</label>
          <Select id="ShippingTarget" value={selected} onChange={setSelected} options={awaitingCard.map(item =>
            ({value:item.piece_no!,label:item.piece_no!}))} />
          <label htmlFor="ShippingCard">随机码卡</label>
          <div className="shipping-controls">
            <Input.Password id="ShippingCard" visibilityToggle={false} value={code}
              onChange={event => setCode(event.target.value)} maxLength={400}
              autoComplete="off" placeholder="扫描随机码卡二维码" required />
            <Button type="primary" htmlType="submit" disabled={!selected || busy}>绑卡</Button>
            <Button onClick={() => setScan("card")} disabled={!selected || busy}>相机</Button>
          </div>
        </form>}
        {ready && <Form<Dispatch> layout="vertical" onFinish={setDispatch} requiredMark={false}>
          <Form.Item label="承运商" name="carrier" rules={[{required:true, whitespace:true}]}>
            <Input maxLength={80} />
          </Form.Item>
          <Form.Item label="运单号" name="tracking" rules={[{required:true, whitespace:true}]}>
            <Input maxLength={100} />
          </Form.Item>
          <Form.Item label="录像引用（可选）" name="evidence_ref">
            <Input maxLength={200} />
          </Form.Item>
          <Button type="primary" htmlType="submit" disabled={busy}>核对发货信息</Button>
        </Form>}
      </div>}
      {order.tracking && <p className="shipping-tracking">运单 {order.carrier} · {order.tracking}</p>}
      {order.fulfillment_id && <p className="shipping-number">{order.dispatch_state ? "Shopify 发货编号" : "本地发货编号"} {order.fulfillment_id}</p>}
    </Card>}
    <Card size="small" title="待发货与最近订单">
      {list.length ? <ul className="shipping-items">{list.map(item => <li key={item.id}>
        <Button type="link" className="shipping-reference" onClick={() => open(item.order_no)}
          disabled={busy}>{item.order_no}</Button>
        <span>{item.packing_started && item.status === "paid" ? "打包中" : states[item.status] ?? item.status}</span>
      </li>)}</ul> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无订单。" />}
      {before && <Button onClick={() => void run(() => refresh(before))} disabled={busy}>加载更多</Button>}
    </Card>
    {canWrite && <Card size="small" title="随机码卡打印">
      <Space wrap>
        <label htmlFor="CardQuantity">张数</label>
        <InputNumber id="CardQuantity" min={1} max={40} precision={0} value={quantity}
          onChange={next => setQuantity(next ?? 1)} />
        <Button onClick={() => void run(async () => {
          const result = await api<{cards:CardStock[]}>("/shipping/cards", {count:quantity});
          setCards(result.cards); setSheet("cards");
        })} disabled={busy}>生成并查看</Button>
      </Space>
    </Card>}
    {scan && <ShippingScan onClose={() => setScan(undefined)} onScan={useScan} />}
    <Modal open={!!dispatch} title="确认发货" onCancel={() => setDispatch(undefined)}
      okText="确认发货" confirmLoading={busy} onOk={() => {
        if (!order || !dispatch) return;
        void run(async () => {
          const data = {...dispatch, evidence_ref:dispatch.evidence_ref?.trim() || null};
          setDispatch(undefined);
          const result = await api<Shipping>(`/shipping/${order.order_no}/dispatch`, data);
          adopt(result);
          setNotice(result.dispatch_state === "review" ? "发货结果需要核对。" :
            result.dispatch_state === "queued" || result.dispatch_state === "sending" ? "已提交发货，等待 Shopify 确认。" : "发货已登记。");
          await refresh();
        });
      }}>
      {dispatch && <p>{dispatch.carrier} · {dispatch.tracking}</p>}
    </Modal>
    <Modal open={!!remove} title="撤下作品" onCancel={() => setRemove(undefined)}
      okText="撤下" confirmLoading={busy} onOk={() => {
        if (!order || !remove?.piece_no) return;
        void run(async () => {
          setRemove(undefined);
          adopt(await api<Shipping>(`/shipping/${order.order_no}/remove`, {piece_no:remove.piece_no}));
        });
      }}>
      {remove && <p>{remove.piece_no}{remove.card_bound ? " 的已绑卡片会作废，请从包裹取出。" : " 将从这个包裹中撤下。"}</p>}
    </Modal>
    <Modal open={!!sheet} title={sheet === "cards" ? "随机码卡" : "拣货单"}
      onCancel={() => {setSheet(undefined); setCards([]);}}
      footer={<Button type="primary" onClick={printSheet}>打印</Button>}>
      <div className="shipping-print-sheet">
        {sheet === "picking" && order && <>
          <h2>拣货单</h2>
          <QRCode value={order.order_no} size={130} />
          <p className="shipping-number">{order.order_no}</p>
          {order.no_price_slip && <strong>礼品包裹不附价格单</strong>}
          <ul>{order.items.map(item => <li key={item.id}>{[item.title,item.sku,item.piece_no].filter(Boolean).join(" · ")}</li>)}</ul>
        </>}
        {sheet === "cards" && <div className="shipping-card-print">
          {cards.map(card => <div key={card.code}>
            <QRCode value={card.qr} size={125} />
            <strong>{card.code}</strong>
          </div>)}
        </div>}
      </div>
    </Modal>
  </div>;
}
