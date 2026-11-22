import { useEffect, useState } from "react";
import { Alert, App, Button, Card, Descriptions, Drawer, Form, Input, InputNumber, List, Progress, Select, Space, Switch, Tabs, Tag, Typography } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { errorText } from "./messages";

type Row = Record<string, any>;
type Props = { revision: number; onAction: (action: GovernanceAction) => void };
const library = "/library";
const procurement = "/procurement";
const elements = {wood: "木", fire: "火", earth: "土", metal: "金", water: "水"};
const categories = {swatches: "色号库", tags: "标签库", components: "配件设计", materials: "配件库存", presets: "预设库"};
const statuses: Record<string, string> = {draft: "草稿", ordered: "已下单", partial: "部分到货", received: "已到货", cancelled: "已取消"};
const show = (value: unknown) => value == null ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);
const opts = (rows: Row[], label: (item: Row) => string) => rows.map((item) => ({value: item.id, label: label(item)}));
const independent = <T,>(promise: Promise<T>, assign: (value: T) => void, failed: (error: string) => void) =>
  promise.then(assign).catch((failure) => failed(errorText(failure)));

function Vector({ values }: {values: Row}) {
  return <Space direction="vertical" size={2} className="full-width">
    {Object.entries(elements).map(([key, label]) => values[key] != null && <div key={key} style={{display: "grid", gridTemplateColumns: "20px auto 60px", gap: 10}}>
      <span>{label}</span><Progress percent={Number(values[key])} size="small" showInfo={false} />
      <span>{Number(values[key]).toFixed(2)}%</span>
    </div>)}
  </Space>;
}

type Editor = {title: string; path: string; seed: Row; help?: string; before?: Row};

function JsonEditor({ editor, close, onAction }: {editor: Editor; close: () => void; onAction: Props["onAction"]}) {
  const [value, setValue] = useState(() => JSON.stringify(editor.seed, null, 2));
  const [error, setError] = useState("");
  function next() {
    try {
      const content = JSON.parse(value);
      if (!content || typeof content !== "object" || Array.isArray(content)) throw new Error();
      const names = new Set([...Object.keys(editor.seed), ...Object.keys(content)]);
      const changes = [...names].filter((field) => show(editor.before?.[field]) !== show(content[field]));
      onAction({title: editor.title, path: editor.path, fields: content,
        preview: <Descriptions size="small" column={1} items={changes.map((field) => ({
          key: field, label: field, children: `${show(editor.before?.[field])} → ${show(content[field])}`,
        }))} />,
      });
    } catch {
      setError("请输入有效的 JSON 对象。");
    }
  }
  return <Drawer title={editor.title} width={520} open onClose={close} extra={<Button type="primary" onClick={next}>预览并保存</Button>}>
    {editor.help && <Typography.Paragraph>{editor.help}</Typography.Paragraph>}
    {error && <Alert type="error" message={error} />}
    <Input.TextArea value={value} onChange={(event) => setValue(event.target.value)} rows={18} spellCheck={false} />
  </Drawer>;
}

export function LibraryPanel({ revision, onAction }: Props) {
  const { message } = App.useApp();
  const [tab, setTab] = useState<keyof typeof categories>("components");
  const [rows, setRows] = useState<Row[]>([]);
  const [capabilities, setCapabilities] = useState({write: false, can_set_threshold: false});
  const [error, setError] = useState("");
  const [editor, setEditor] = useState<Editor>();
  const [details, setDetails] = useState<{title: string; rows: Row[]; type: string}>();
  const [materialsFor, setMaterialsFor] = useState<number>();
  const [dimension, setDimension] = useState("");
  const [element, setElement] = useState("");
  const [stock, setStock] = useState("");
  const [disabled, setDisabled] = useState(false);
  const [low, setLow] = useState(false);
  const [before, setBefore] = useState<number>();
  const [spotSettings, setSpotSettings] = useState({threshold: 5, reminder_days: null as number | null});

  useEffect(() => {
    let live = true;
    const fail = (error: string) => { if (live) setError(error); };
    setError("");
    void independent(api<typeof capabilities>(library + "/capabilities"), (data) => { if (live) setCapabilities(data); }, fail);
    void independent(api<typeof spotSettings>(library + "/spot-check/settings"), (data) => { if (live) setSpotSettings(data); }, fail);
    const params = new URLSearchParams();
    if (before) params.set("before", String(before));
    if (tab === "components") {
      if (dimension) params.set("dimension", dimension);
      if (element) params.set("element", element);
      if (stock) params.set("in_stock", stock);
      if (disabled) params.set("include_disabled", "true");
    }
    if (tab === "materials") {
      if (materialsFor) params.set("component_id", String(materialsFor));
      if (low) params.set("below_warning", "true");
    }
    const path = ["swatches", "tags", "presets"].includes(tab) ? "/records/" + tab : "/" + tab;
    void independent(api<Row[]>(library + path + "?" + params.toString()), (items) => { if (live) setRows(items); }, fail);
    return () => { live = false; };
  }, [tab, revision, dimension, element, stock, disabled, low, before, materialsFor]);

  useEffect(() => {
    setEditor(undefined);
    setDetails(undefined);
  }, [revision]);

  const edit = (kind: string, row?: Row) => {
    const seed: Record<string, Row> = {
      tags: {dimension: "material", name: "", composition: {wood: 100, fire: 0, earth: 0, metal: 0, water: 0}, rationale: ""},
      presets: {name: "", slots: [{slot: "主件", share: 100, dims: {material: 100}}]},
      components: {name: "", description: "", dimension_refs: {material: [{ref: "", weight: 100}]}, photo_files: [], disabled: false},
      materials: {component_id: materialsFor ?? null, unit: "件", specification: {size: ""}, warning_quantity: null},
    };
    const data = {...seed[kind]};
    if (row) for (const key of Object.keys(data)) if (row[key] != null) data[key] = row[key];
    if (kind === "components" && row) {
      data.dimension_refs = Object.fromEntries(Object.entries(row.dimension_refs as Record<string, [string, number][]>)
        .map(([name, refs]) => [name, refs.map(([ref, weight]) => ({ref, weight}))]));
    }
    const help: Record<string, string> = {
      tags: "五行占比逐项填写，合计 100。标签用于颜色以外的维度。",
      presets: "share 是各部件位的相对权重，dims 是该部件位各维度的相对权重。可先按百分数或按比例填写。",
      components: "颜色维度引用色号编号。其他维度引用同一维度的标签编号，比例为正数。",
      materials: "填写所属配件编号、规格、单位和生产库存预警量。",
    };
    setEditor({title: row ? "编辑" + categories[kind as keyof typeof categories] : "新建" + categories[kind as keyof typeof categories],
      path: library + "/" + kind + (row ? "/" + row.id : ""), seed: row ? {...data, version: row.version} : data,
      before: row ? {...data, version: row.version} : undefined, help: help[kind],
    });
  };

  const showDetail = (path: string, title: string, type: string) =>
    void independent(api<Row[]>(library + path), (rows) => setDetails({title, rows, type}), (error) => void message.error(error));

  function versionActions(item: Row) {
    return [
      <Button key="history" onClick={() => showDetail(`/history/${tab}/${item.id}`, "版本历史", "revisions")}>版本历史</Button>,
      ...(tab === "tags" ? [
        <Button key="impact" onClick={() => showDetail(`/tags/${item.id}/impacts`, "受影响作品", "impacts")}>受影响作品</Button>,
      ] : []),
      ...(capabilities.write ? [<Button key="edit" onClick={() => edit(tab, item)}>编辑</Button>] : []),
    ];
  }

  return <Space direction="vertical" size="middle" className="full-width">
    <Tabs activeKey={tab} items={Object.entries(categories).map(([key, label]) => ({key, label}))} onChange={(value) => {
      setRows([]); setBefore(undefined); setMaterialsFor(undefined); setTab(value as keyof typeof categories);
    }} />
    {error && <Alert type="error" message={error} />}
    <Space wrap>
      {capabilities.write && tab !== "swatches" && <Button type="primary" onClick={() => edit(tab)}>新建{categories[tab]}</Button>}
      {tab === "components" && <>
        <Input allowClear placeholder="筛选维度" value={dimension} onChange={(event) => setDimension(event.target.value)} style={{width: 132}} />
        <Select allowClear placeholder="主导行" value={element || undefined} onChange={(value) => setElement(value || "")}
          options={Object.entries(elements).map(([value, label]) => ({value, label}))} style={{width: 116}} />
        <Select allowClear placeholder="生产库存" value={stock || undefined} onChange={(value) => setStock(value || "")}
          options={[{label: "有库存", value: "true"}, {label: "无库存", value: "false"}]} style={{width: 126}} />
        {capabilities.write && <Space>显示已停用 <Switch checked={disabled} onChange={setDisabled} /></Space>}
      </>}
      {tab === "materials" && <>
        <Space>仅低于预警 <Switch checked={low} onChange={setLow} /></Space>
        {materialsFor && <Button onClick={() => setMaterialsFor(undefined)}>查看所有配件</Button>}
        {capabilities.can_set_threshold && <Button onClick={() => setEditor({
          title: "设置抽检", path: library + "/spot-check/settings", seed: spotSettings, before: spotSettings,
          help: "阈值单位为 CAM16-UCS 色差。超阈值只提示。提醒间隔用天数填写，null 表示关闭。",
        })}>抽检设置 · 阈值 {spotSettings.threshold}</Button>}
      </>}
    </Space>
    <List dataSource={rows} pagination={rows.length > 12 ? {pageSize: 12} : false}
      locale={{emptyText: tab === "swatches" ? "暂无色号。请经本地录入工具建立。" : "当前没有符合条件的记录。"}}
      renderItem={(item) => <List.Item actions={
        tab === "tags" || tab === "presets" ? versionActions(item) :
        tab === "components" ? [
          <Button key="composition" onClick={() => void independent(api<Row>(`${library}/components/${item.id}/composition`),
            (value) => setDetails({title: item.name, rows: [value], type: "vectors"}), (error) => void message.error(error))}>查看构成</Button>,
          <Button key="stocks" onClick={() => {setRows([]); setMaterialsFor(item.id); setTab("materials");}}>各规格库存</Button>,
          <Button key="impact" onClick={() => showDetail(`/components/${item.id}/impacts`, "受影响作品", "impacts")}>受影响作品</Button>,
          ...(capabilities.write ? [<Button key="edit" onClick={() => edit(tab, item)}>编辑</Button>] : []),
        ] : tab === "materials" ? [
          <Button key="batches" onClick={() => showDetail(`/materials/${item.id}/batches`, "物料批次", "batches")}>批次明细</Button>,
          ...(capabilities.write ? [<Button key="edit" onClick={() => edit(tab, item)}>编辑</Button>] : []),
        ] : []
      }>
        <List.Item.Meta title={<Space wrap>{item.name ?? item.swatch_no ?? item.component}{item.revision && <Tag>版本 {item.revision}</Tag>}</Space>}
          description={<Space direction="vertical">
            {tab === "components" && <>
              <span>{item.component_no} · #{item.id} · {item.disabled ? "已停用" : item.in_stock ? "生产有货" : "生产无货"}</span>
              {item.description && <span>{item.description}</span>}
              {item.photo_files?.length > 0 && <span>照片记录 {item.photo_files.map((id: number) => `#${id}`).join("、")}</span>}
              <span>{Object.entries(item.dimension_refs as Record<string, [string, number][]>)
                .map(([name, refs]) => name + " " + refs.map(([ref, weight]) => `${ref} (${weight})`).join("、")).join(" · ")}</span>
            </>}
            {tab === "tags" && <span>{item.dimension} · 标签编号 {item.id} · {item.rationale}</span>}
            {item.composition && <Vector values={item.composition} />}
            {tab === "materials" && <span>{show(item.specification)} · 生产 {item.production} / 样品 {item.sample} {item.unit} · 预警 {show(item.warning_quantity)}</span>}
            {tab === "presets" && <span>{item.slots.map((slot: Row) => `${slot.slot} · 权重 ${slot.share}`).join("、")}</span>}
          </Space>} />
      </List.Item>}
    />
    {before && <Button onClick={() => setBefore(undefined)}>返回最新</Button>}
    {rows.length === 100 && ["swatches", "tags", "presets"].includes(tab) &&
      <Button onClick={() => setBefore(rows.at(-1)?.id)}>较早记录</Button>}
    <Drawer title={details?.title} open={!!details} onClose={() => setDetails(undefined)} width={580}>
      {details?.type === "vectors"
        ? Object.entries(details.rows[0] ?? {}).map(([name, values]) => <Card title={name} key={name}><Vector values={values} /></Card>)
        : <List dataSource={details?.rows ?? []} locale={{emptyText: "没有记录。"}} renderItem={(item) => <List.Item>
          {details?.type === "batches" ? <Space direction="vertical">
            <strong>批次 #{item.id} · {show(item.received_on)}</strong>
            <span>数量 {item.quantity} · 色号 {show(item.swatch_id)}</span>
            {"unit_cost_minor" in item && <span>进价 {show(item.unit_cost_minor)} {show(item.currency)}（最小货币单位）</span>}
            {item.color_status === "measure" && <Tag>待录入工具测色</Tag>}
            {item.spot_check && <Alert type={item.spot_check.suggest_new_swatch ? "warning" : "success"} message={item.spot_check.message} />}
            {capabilities.write && item.can_check && <Button onClick={() => setEditor({
              title: "批次抽检", path: `${library}/batches/${item.id}/spot-check`, seed: {version: item.version, samples_xyz: [[0, 0, 0]]},
              help: "粘贴抽测样本的 XYZ 数组，每个样本填写三个数值。基准使用入库时记录的原色号样本。",
            })}>抽检</Button>}
          </Space> : details?.type === "impacts" ? <Space>{item.product_code}<Tag color={item.stale ? "warning" : "default"}>
            {item.stale ? "过期引用" : "当前引用"}
          </Tag></Space> : <Space direction="vertical">
            <strong>版本 {item.revision}</strong>
            {item.slots ? <Typography.Text code>{show(item.slots)}</Typography.Text> :
              <><Vector values={item} /><span>{item.rationale}</span></>}
          </Space>}
        </List.Item>}
      />}
    </Drawer>
    {editor && <JsonEditor key={editor.path} editor={editor} close={() => setEditor(undefined)} onAction={onAction} />}
  </Space>;
}

export function ProcurementPanel({ revision, onAction }: Props) {
  const { message } = App.useApp();
  const [tab, setTab] = useState("orders");
  const [rows, setRows] = useState<Row[]>([]);
  const [suppliers, setSuppliers] = useState<Row[]>([]);
  const [supplier, setSupplier] = useState<Row>();
  const [options, setOptions] = useState<Row>({});
  const [order, setOrder] = useState<Row>();
  const [editor, setEditor] = useState<Editor>();
  const [line, setLine] = useState<Row>();
  const [receiptKey, setReceiptKey] = useState("");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<number>();
  const [before, setBefore] = useState<number>();
  const [orderForm] = Form.useForm();
  const [receiptForm] = Form.useForm();
  const color = Form.useWatch("color_status", receiptForm);
  const load = () => {
    void independent(api<Row[]>(`${procurement}/orders${before ? "?before=" + before : ""}`), setRows, setError);
    void independent(api<Row>(procurement + "/options"), (data) => {
      setOptions(data);
      if (data.can_view_suppliers) void independent(api<Row[]>(procurement + "/suppliers"), setSuppliers, setError);
    }, setError);
    if (selected) void independent(api<Row>(`${procurement}/orders/${selected}`), setOrder, setError);
  };
  useEffect(load, [revision, selected, before]);
  useEffect(() => { setEditor(undefined); setLine(undefined); }, [revision]);

  function changeStatus(status: string) {
    if (!order) return;
    onAction({title: status === "ordered" ? "确认下单" : "取消采购单", path: `${procurement}/orders/${order.id}/status`,
      fields: {status, version: order.version}, preview: <span>{statuses[order.status]} → {statuses[status]}</span>});
  }

  function startReceipt(item: Row) {
    setReceiptKey(crypto.randomUUID());
    setLine(item);
    receiptForm.resetFields();
    receiptForm.setFieldsValue({location: "production", color_status: "none"});
  }

  return <Space direction="vertical" size="middle" className="full-width">
    <Tabs activeKey={tab} onChange={(value) => {setTab(value); setSelected(undefined); setOrder(undefined);}}
      items={[{key: "orders", label: "采购单"}, ...(options.can_view_suppliers ? [{key: "suppliers", label: "供应商"}] : [])]} />
    {error && <Alert type="error" message={error} />}
    {tab === "suppliers" && <>
      {options.can_write && <Button type="primary" onClick={() => setEditor({
        title: "登记供应商", path: procurement + "/suppliers",
        seed: {name: "", location: "", contact: "", lead_time_days: null, minimum_order_quantity: null, payment_method: "", quality_notes: ""},
        help: "联系方式加密保存。可填写所在地、交货周期、起订量、付款方式与质量备注。",
      })}>登记供应商</Button>}
      <List dataSource={suppliers} renderItem={(item) => <List.Item actions={[
        <Button key="view" onClick={() => void independent(api<Row>(`${procurement}/suppliers/${item.id}`), setSupplier, setError)}>查看资料</Button>,
      ]}>
        <List.Item.Meta title={item.name} description={<Space direction="vertical">
          <span>所在地 {show(item.location)} · 交货周期 {show(item.lead_time_days)} 天 · 付款方式 {show(item.payment_method)}</span>
          {"minimum_order_quantity" in item && <span>起订量 {show(item.minimum_order_quantity)}</span>}
          {item.quality_notes && <span>{item.quality_notes}</span>}
        </Space>} />
      </List.Item>} />
    </>}
    {tab === "orders" && <>
      <List dataSource={rows} pagination={{pageSize: 10}} locale={{emptyText: "暂无采购单。"}}
        renderItem={(item) => <List.Item actions={[<Button key="view" onClick={() => setSelected(item.id)}>查看明细</Button>]}>
          <List.Item.Meta title={item.purchase_order_no} description={<Space>
            <Tag>{statuses[item.status]}</Tag><span>预计 {show(item.expected_on)}</span>
          </Space>} />
        </List.Item>} />
      {before && <Button onClick={() => setBefore(undefined)}>返回最新</Button>}
      {rows.length === 100 && <Button onClick={() => setBefore(rows.at(-1)?.id)}>较早记录</Button>}
      {options.can_create_order && <Card title="新建采购单">
        <Form form={orderForm} layout="vertical" initialValues={{lines: [{currency: "USD"}]}} onFinish={(form) => {
          const lines = form.lines.map(({target, ...row}: Row) => {
            const [kind, id] = target.split(":");
            return {...row, [kind + "_id"]: Number(id)};
          });
          onAction({title: "确认建立采购单", path: procurement + "/orders", fields: {...form, lines,
            attachments: (form.attachments ?? []).map(Number)},
            preview: <List size="small" dataSource={lines} renderItem={(item: Row) => <List.Item>
              {item.material_id ? `物料 #${item.material_id}` : `成品规格 #${item.variant_id}`} · {item.quantity} · 采购单价 {item.unit_price_minor} {item.currency}
            </List.Item>} />,
          });
        }}>
          <Form.Item name="supplier_id" label="供应商" rules={[{required: true}]}><Select showSearch optionFilterProp="label" options={opts(suppliers, (item) => item.name)} /></Form.Item>
          <Form.Item name="expected_on" label="预计到货日期" getValueFromEvent={(event) => event.target.value || null}><Input type="date" /></Form.Item>
          <Form.Item name="attachments" label="附件记录编号"><Select mode="tags" placeholder="粘贴已登记的附件编号" tokenSeparators={[",", " "]} /></Form.Item>
          <Form.List name="lines">{(fields, {add, remove}) => <>
            {fields.map((field) => <Card key={field.key} size="small" style={{marginBottom: 8}}>
              <Form.Item name={[field.name, "target"]} label="物料或成品规格" rules={[{required: true}]}>
                <Select showSearch optionFilterProp="label" options={[
                  {label: "物料", options: (options.materials ?? []).map((item: Row) => ({value: `material:${item.id}`, label: `${item.name} · ${show(item.specification)}`}))},
                  {label: "成品", options: (options.variants ?? []).map((item: Row) => ({value: `variant:${item.id}`, label: `${item.sku} · ${item.product_code}`}))},
                ]} />
              </Form.Item>
              <Space wrap>
                <Form.Item name={[field.name, "quantity"]} label="数量" rules={[{required: true}]}><InputNumber min={0.000001} /></Form.Item>
                <Form.Item name={[field.name, "unit_price_minor"]} label="单价（最小货币单位）" rules={[{required: true}]}><InputNumber min={0} precision={0} /></Form.Item>
                <Form.Item name={[field.name, "currency"]} label="货币" rules={[{required: true, pattern: /^[A-Z]{3}$/}]}><Input maxLength={3} /></Form.Item>
                <Form.Item name={[field.name, "expected_on"]} label="明细预计到货" getValueFromEvent={(event) => event.target.value || null}><Input type="date" /></Form.Item>
              </Space>
              {fields.length > 1 && <Button onClick={() => remove(field.name)}>移除</Button>}
            </Card>)}
            <Space><Button type="dashed" onClick={() => add({currency: "USD"})}>添加明细</Button>
              <Button htmlType="submit" type="primary">预览采购单</Button></Space>
          </>}</Form.List>
        </Form>
      </Card>}
    </>}
    <Drawer open={!!selected} title={order?.purchase_order_no ?? "采购明细"} onClose={() => {setOrder(undefined); setSelected(undefined);}} width={600}>
      {order && <Space direction="vertical" className="full-width">
        <Tag>{statuses[order.status]}</Tag>
        {order.attachments?.length > 0 && <Typography.Text>附件记录 {order.attachments.map((id: number) => `#${id}`).join("、")}</Typography.Text>}
        {options.can_write && <Space>
          {order.status === "draft" && <Button type="primary" onClick={() => changeStatus("ordered")}>下单</Button>}
          {["draft", "ordered", "partial"].includes(order.status) && <Button danger onClick={() => changeStatus("cancelled")}>
            {order.status === "partial" ? "取消剩余采购" : "取消采购单"}
          </Button>}
        </Space>}
        <List header="采购明细" dataSource={order.lines as Row[]} renderItem={(item) => <List.Item actions={
          options.can_write && ["ordered", "partial"].includes(order.status) && Number(item.received_quantity) < Number(item.quantity)
            ? [<Button key="receive" onClick={() => startReceipt(item)}>收货</Button>] : []
        }>
          <List.Item.Meta title={item.component ?? item.sku} description={<Space direction="vertical">
            <span>已收 {item.received_quantity} / {item.quantity}</span>
            {"unit_price_minor" in item && <span>单价 {item.unit_price_minor} {item.currency}（最小货币单位）</span>}
          </Space>} />
        </List.Item>} />
        <List header="收货记录" dataSource={order.receipts as Row[]} renderItem={(item) => <List.Item>
          <List.Item.Meta title={`批次 #${item.material_batch_id ?? item.product_batch_id} · ${item.quantity}`}
            description={`${item.location === "sample" ? "样品" : "生产"} · ${item.inspection}`} />
        </List.Item>} />
      </Space>}
    </Drawer>
    <Drawer open={!!supplier} title={supplier?.name} onClose={() => setSupplier(undefined)} width={490}>
      {supplier && <Space direction="vertical" className="full-width">
        <Typography.Text>联系方式　{show(supplier.contact)}</Typography.Text>
        <Typography.Text>历史采购单</Typography.Text>
        <List dataSource={supplier.orders as Row[]} renderItem={(item) => <List.Item>
          <List.Item.Meta title={item.purchase_order_no} description={statuses[item.status]} />
        </List.Item>} />
        {options.can_write && <Button onClick={() => {
          const {id, orders: history, ...fields} = supplier;
          setEditor({title: "编辑供应商", path: `${procurement}/suppliers/${id}`,
            seed: {...fields, contact: fields.contact ?? ""}, before: fields});
        }}>编辑资料</Button>}
      </Space>}
    </Drawer>
    <Drawer open={!!line} title="确认收货并入库" onClose={() => setLine(undefined)} width={490}>
      {line && <Form form={receiptForm} layout="vertical" initialValues={{location: "production", color_status: "none"}} onFinish={(fields) =>
        onAction({title: "确认入库", path: `${procurement}/orders/${order?.id}/lines/${line.id}/receive`,
          fields: {...fields, swatch_id: fields.color_status === "linked" ? fields.swatch_id : null, receipt_key: receiptKey},
          preview: <span>实收 {fields.quantity} · {fields.location === "sample" ? "样品" : "生产"} · {fields.inspection}</span>,
        })}>
        <Form.Item name="quantity" label={`实收数量（剩余 ${Number(line.quantity) - Number(line.received_quantity)}）`} rules={[{required: true}]}>
          <InputNumber min={line.variant_id ? 1 : 0.000001} max={Number(line.quantity) - Number(line.received_quantity)} precision={line.variant_id ? 0 : 6} />
        </Form.Item>
        <Form.Item name="location" label="存放位置"><Select options={[
          {value: "production", label: "生产"}, ...(!line.variant_id ? [{value: "sample", label: "样品"}] : []),
        ]} /></Form.Item>
        <Form.Item name="inspection" label="检验结果" rules={[{required: true}]}><Input.TextArea maxLength={500} /></Form.Item>
        {!line.variant_id && <>
          <Form.Item name="color_status" label="测色"><Select options={[
            {value: "none", label: "无需关联"}, {value: "linked", label: "关联已有色号"}, {value: "measure", label: "待录入工具测色"},
          ]} /></Form.Item>
          {color === "linked" && <Form.Item name="swatch_id" label="已有色号" rules={[{required: true}]}>
            <Select showSearch optionFilterProp="label" options={opts(options.swatches ?? [], (item) => item.swatch_no)} />
          </Form.Item>}
        </>}
        <Button type="primary" htmlType="submit">预览收货</Button>
      </Form>}
    </Drawer>
    {editor && <JsonEditor key={editor.path} editor={editor} close={() => setEditor(undefined)} onAction={onAction} />}
  </Space>;
}
