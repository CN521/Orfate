import {useEffect, useState} from "react";
import {Alert, Button, Card, Checkbox, Descriptions, Empty, Form, Input, InputNumber,
  List, Modal, Select, Space, Spin, Tag, Timeline} from "antd";
import {api, ApiError} from "./api";

const types: Record<string, string> = {return:"退货", exchange:"换货", repair:"维修",
  shipping_issue:"运输问题", custom:"定制售后"};
const statuses: Record<string, string> = {submitted:"待审核", approved:"已批准", rejected:"已拒绝",
  awaiting_return:"待退回", received:"已收货", inspected:"已检验", disposed:"已处置",
  replacement_pending:"待寄出替换件", refund_pending:"退款处理中", refund_review:"退款待核对", complete:"已结案"};
const dispositions = {resellable:"完好可再售", repaired_resellable:"修复后可再售",
  dismantle:"拆解回收", writeoff:"报损"};
const actions: Record<string, string> = {approve:"批准", reject:"拒绝", label:"登记退货运单",
  receive:"确认收货", inspect:"录入检验结果", dispose:"登记处置", complete:"结案",
  resolve_shipping:"处理运输问题"};
const errors: Record<string, string> = {
  service_paused:"本地售后模块未启用或服务暂停。", forbidden:"当前账号无此操作权限。",
  operation_conflict:"申请已更新，请刷新后重试。", aftersale_transition_invalid:"当前阶段无法执行此操作。",
  aftersale_second_review:"本次退款需要另一位有售后写入权限的人员确认。",
  aftersale_disposition_invalid:"请检查检验结果和处置明细。", aftersale_material_unavailable:"所选物料批次不可用。",
  aftersale_replacement_pending:"请先在订单与发货模块寄出替换件。",
  aftersale_unavailable:"当前订单或作品状态不支持这项操作。", out_of_stock:"当前无可分配的同款替换件。",
  reason_required:"请填写原因或说明。", validation_failed:"请检查填写的内容。",
};
const problem = (err: unknown) => err instanceof ApiError
  ? errors[err.code] ?? "操作失败，请重试。" : "连接中断，请重试。";

type Summary = {
  aftersale_no: string; order_no: string; title: string; piece_no: string | null; version: number;
  type: string; status: string; review_flag: boolean; created_at: string; refund_minor: number; currency: string;
};
type Case = Summary & {
  can_write: boolean; reason: string; decision_note?: string; customer_cases: number;
  return_carrier: string | null; return_tracking: string | null; outbound_carrier: string | null;
  outbound_tracking: string | null; inspection: {note: string; repaired: boolean} | null;
  disposition: keyof typeof dispositions | null; replacement_order_no: string | null; replacement_status: string | null;
  events: {status: string; at: string}[]; evidence: {mime: string; ticket: string}[];
};
type Batch = {id: number; component_no: string; unit: string};

function choices(item: Case) {
  switch (item.status) {
    case "submitted": return ["approve", "reject"];
    case "approved": return item.type === "shipping_issue" ? ["resolve_shipping", "label"] : ["label"];
    case "awaiting_return": return ["receive"];
    case "received": return ["inspect"];
    case "inspected": return item.type === "repair" ? ["complete"] : ["dispose"];
    case "disposed":
    case "replacement_pending": return ["complete"];
    default: return [];
  }
}

function title(item: Case, action: string) {
  if (action !== "complete") return actions[action];
  if (item.type === "repair") return "寄回原作品";
  if (item.type === "exchange") return item.status === "disposed" ? "生成换货订单" : "确认换货已寄出";
  return "确认本地退款";
}

function DecisionModal({item, action, close, saved}: {
  item: Case; action: string; close: () => void; saved: (value: Case) => void;
}) {
  const [form] = Form.useForm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [batches, setBatches] = useState<Batch[]>([]);
  const disposition = Form.useWatch("disposition", form);
  const tracking = action === "complete" && item.type === "repair";
  const note = ["reject", "inspect", "resolve_shipping"].includes(action);
  const needsNote = [{required:true, whitespace:true, message:"请输入说明。"}];
  const loadBatches = async (query: string) => {
    try {
      const result = await api<{items: Batch[]}>("/aftersales/materials?q=" + encodeURIComponent(query.trim()));
      setBatches(result.items);
    } catch (err) {setError(problem(err));}
  };
  useEffect(() => {
    if (disposition === "dismantle") void loadBatches("");
  }, [disposition]);
  async function save(values: Record<string, unknown>) {
    setBusy(true);
    setError("");
    try {
      const payload = {...values, version:item.version, action};
      if (disposition !== "dismantle" && "recovered" in payload) delete payload.recovered;
      saved(await api<Case>("/aftersales/" + item.aftersale_no + "/decisions", payload));
    } catch (err) {setError(problem(err));}
    finally {setBusy(false);}
  }
  return <Modal title={title(item, action)} open onCancel={close} onOk={() => form.submit()}
    confirmLoading={busy} closable={!busy} cancelButtonProps={{disabled:busy}} maskClosable={false}>
    {error && <Alert type="error" message={error} showIcon />}
    <Form form={form} layout="vertical" onFinish={save} disabled={busy} preserve={false}>
      {note && <Form.Item label={action === "inspect" ? "检验说明" : "给顾客的说明"} name="note" rules={needsNote}>
        <Input.TextArea maxLength={1200} rows={3} />
      </Form.Item>}
      {action === "inspect" && <Form.Item name="repaired" valuePropName="checked" initialValue={false}>
        <Checkbox>已完成修复</Checkbox>
      </Form.Item>}
      {(action === "label" || tracking) && <>
        {action === "label" && <p>承运商和单号都留空时生成本地测试运单。</p>}
        <Form.Item label="承运商" name="carrier" rules={tracking ? needsNote : []}><Input maxLength={80} /></Form.Item>
        <Form.Item label="运单号" name="tracking" rules={tracking ? needsNote : []}><Input maxLength={100} /></Form.Item>
      </>}
      {action === "resolve_shipping" && <Form.Item label="处理结果" name="shipping_resolution" rules={[{required:true}]}>
        <Select options={[{value:"resolved", label:"已处理"}, {value:"refund", label:"遗失或损坏，模拟退款并报损"}]} />
      </Form.Item>}
      {action === "dispose" && <>
        <Form.Item label="处置结果" name="disposition" rules={[{required:true}]}>
          <Select options={Object.entries(dispositions).map(([value, label]) => ({
            value, label, disabled:value === "repaired_resellable" && !item.inspection?.repaired,
          }))} />
        </Form.Item>
        {disposition === "dismantle" && <Form.List name="recovered">
          {(fields, {add, remove}) => <>
            {fields.map(field => <Space key={field.key} align="start" wrap>
              <Form.Item label="回收批次" name={[field.name, "batch_id"]} rules={[{required:true}]}>
                <Select showSearch filterOption={false} onSearch={query => void loadBatches(query)}
                  style={{minWidth:180}} options={batches.map(batch => ({
                    value:batch.id, label:batch.component_no + " · #" + batch.id + " · " + batch.unit,
                  }))} />
              </Form.Item>
              <Form.Item label="回收数量" name={[field.name, "quantity"]} rules={[{required:true}]}>
                <InputNumber stringMode min="0.000001" max="10000" />
              </Form.Item>
              <Button onClick={() => remove(field.name)}>移除</Button>
            </Space>)}
            <Button disabled={fields.length >= 20} onClick={() => add()}>添加回收物料</Button>
          </>}
        </Form.List>}
      </>}
      {action === "complete" && !tracking && <p>确认执行「{title(item, action)}」？</p>}
    </Form>
  </Modal>;
}

export function AfterSalesPanel() {
  const [result, setResult] = useState<{items: Summary[]; before: number | null}>();
  const [selected, setSelected] = useState<Case>();
  const [filter, setFilter] = useState("");
  const [cursor, setCursor] = useState<number>();
  const [action, setAction] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    const query = new URLSearchParams();
    if (filter) query.set("status", filter);
    if (cursor) query.set("before", String(cursor));
    api<{items: Summary[]; before: number | null}>("/aftersales?" + query)
      .then(value => {if (active) setResult(value);})
      .catch(err => {if (active) setError(problem(err));});
    return () => {active = false;};
  }, [filter, cursor, revision]);
  async function open(no: string) {
    setLoading(true);
    setError("");
    try {setSelected(await api<Case>("/aftersales/" + no));}
    catch (err) {setError(problem(err));}
    finally {setLoading(false);}
  }

  return <>
    {error && <Alert type="error" message={error} showIcon />}
    <Card className="aftersales-panel" title="售后申请">
      {!selected ? <>
        <Space wrap>
          <Select aria-label="筛选售后状态" value={filter} style={{width:160}}
            onChange={value => {setFilter(value); setCursor(undefined); setResult(undefined); setError("");}}
            options={[{value:"", label:"全部状态"}, ...Object.entries(statuses).map(([value,label]) => ({value,label}))]} />
          <Button onClick={() => {setError(""); setRevision(value => value + 1);}}>刷新</Button>
        </Space>
        {result ? <List dataSource={result.items} locale={{emptyText:<Empty description="暂无售后申请" />}}
          renderItem={item => <List.Item actions={[
            <Button key="open" disabled={loading} onClick={() => void open(item.aftersale_no)}>查看</Button>,
          ]}>
            <List.Item.Meta title={item.aftersale_no} description={item.title + " · " + item.order_no} />
            <Space wrap>
              <Tag>{types[item.type]}</Tag><Tag>{statuses[item.status]}</Tag>
              {item.review_flag && <Tag color="orange">频次提醒</Tag>}
            </Space>
          </List.Item>} /> : !error && <Spin />}
        <Space>
          {cursor && <Button onClick={() => setCursor(undefined)}>最新申请</Button>}
          {result?.before && <Button onClick={() => setCursor(result.before ?? undefined)}>下一页</Button>}
        </Space>
      </> : <>
        <Space wrap>
          <Button onClick={() => setSelected(undefined)}>返回列表</Button>
          <Button disabled={loading} onClick={() => void open(selected.aftersale_no)}>刷新申请</Button>
          {selected.can_write && choices(selected).map(step => <Button key={step} type="primary"
            onClick={() => setAction(step)}>{title(selected, step)}</Button>)}
        </Space>
        <Descriptions title={selected.aftersale_no} column={1} size="small" items={[
          {key:"order", label:"订单", children:selected.order_no},
          {key:"item", label:"作品", children:[selected.title, selected.piece_no].filter(Boolean).join(" · ")},
          {key:"state", label:"类型和状态", children:types[selected.type] + " · " + statuses[selected.status]},
          {key:"reason", label:"申请原因", children:selected.reason},
          {key:"reviews", label:"近 90 天申请", children:selected.review_flag
            ? <Tag color="orange">{selected.customer_cases} 次，请人工核查</Tag> : selected.customer_cases},
          ...(selected.decision_note ? [{key:"note", label:"给顾客的说明", children:selected.decision_note}] : []),
          ...(selected.return_tracking ? [{key:"label", label:"退货运单", children:selected.return_carrier + " · " + selected.return_tracking}] : []),
          ...(selected.inspection ? [{key:"inspection", label:"检验", children:selected.inspection.note}] : []),
          ...(selected.disposition ? [{key:"disposition", label:"处置", children:dispositions[selected.disposition]}] : []),
          ...(selected.replacement_order_no ? [{key:"replacement", label:"换货订单", children:selected.replacement_order_no}] : []),
          ...(selected.outbound_tracking ? [{key:"outbound", label:"寄出运单", children:selected.outbound_carrier + " · " + selected.outbound_tracking}] : []),
          ...(selected.refund_minor ? [{key:"refund", label:"模拟退款", children:new Intl.NumberFormat("zh", {
            style:"currency", currency:selected.currency,
          }).format(selected.refund_minor / 100)}] : []),
          ...(selected.evidence.length ? [{key:"evidence", label:"附件", children:<Space wrap>
            {selected.evidence.map((item,index) => <a key={item.ticket} target="_blank" rel="noreferrer"
              href={"/admin/v1/aftersales/evidence?ticket=" + encodeURIComponent(item.ticket)}>
              {item.mime === "video/mp4" ? "视频" : "照片"} {index + 1}</a>)}
          </Space>}] : []),
        ]} />
        <Timeline items={selected.events.map(event => ({
          children:statuses[event.status] + " · " + new Date(event.at).toLocaleString(),
        }))} />
      </>}
    </Card>
    {selected && action && <DecisionModal item={selected} action={action} close={() => setAction("")}
      saved={value => {setSelected(value); setAction(""); setRevision(current => current + 1);}} />}
  </>;
}
