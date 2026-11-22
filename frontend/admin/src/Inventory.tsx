import { useEffect, useState } from "react";
import { Alert, Button, Card, Checkbox, Descriptions, Drawer, Input, InputNumber, List, Modal, Segmented, Select, Space, Spin, Table, Tag, Typography } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { catalogErrorText as errorText } from "./messages";

type Rights = {can_write: boolean; can_view_cost: boolean};
type Paged<T> = Rights & {items: T[]; before: number | null};
type Product = {id: number; sku: string; product_code: string; title?: string; currency: string;
  available_quantity: number | null; shopify_available: number | null; fetched_at: string | null};
type Material = {id: number; name: string; component_no: string; unit: string; disabled: boolean;
  production: number; sample: number; reserved: number; available: number; warning_quantity: number | null};
type Movement = {id: number; created_at: string; location?: string; quantity_delta: number; reason: string;
  reference_type: string; sync_status?: string; failure?: string; operation_no?: string};
type FinishedBatch = {id: number; version: number; batch_no: string; quantity: number; stocked_at: string;
  production_cost_minor?: number | null; currency?: string; first_piece?: string; last_piece?: string; piece_count: number};
type MaterialBatch = {id: number; production: number; sample: number; received_on?: string};
type CountBaseline = {expected: number; observed_at: string};
type Count = {id: number; created_at: string; reason: string; result: {expected: number; counted: number}; status: string; failure?: string};
type ProductDetail = Product & Rights & {batches: FinishedBatch[]; movements: Movement[]; counts: Count[]};
type MaterialDetail = Material & Rights & {batches: MaterialBatch[]; movements: Movement[]};
type PlannedMaterial = {material_id: number; name: string; unit: string; quantity: string; available: number};
type Plan = {items: PlannedMaterial[]; missing: string[]; preview_digest: string};
type Use = {material_id: number; name: string; unit: string; quantity: string | null; available: number};
type Editor =
  | {kind: "production"}
  | {kind: "count"; baseline: CountBaseline}
  | {kind: "finished_adjust" | "cost"; batch: FinishedBatch}
  | {kind: "material_adjust" | "transfer"; batch: MaterialBatch};

const locations: Record<string, string> = {production: "生产", sample: "样品"};
const movementNames: Record<string, string> = {production: "生产入库", material_transfer: "库位调拨", sample_loss: "样品损耗（设计费用）",
  material_adjust: "配件调整", finished_adjust: "成品调整", purchase_receipt: "采购收货", inventory_count: "盘点", shopify_accept: "采纳 Shopify 库存",
  undo: "撤销冲销"};
const syncNames: Record<string, string> = {pending: "待同步", written: "已同步", failed: "同步失败", blocked: "批次已暂停"};
const editorNames: Record<Editor["kind"], string> = {production: "生产入库", count: "盘点可售库存", finished_adjust: "调整成品批次",
  material_adjust: "调整配件批次", transfer: "调拨配件", cost: "录入成品成本"};
const show = (value: number | null | undefined) => value == null ? "—" : String(value);
const signed = (value: number) => value > 0 ? `+${value}` : String(value);
const amountMinor = (value: string) => Math.round(Number(value) * 100);

function MovementList({rows, onOperation}: {rows: Movement[]; onOperation?: (operation: string) => void}) {
  return <List dataSource={rows} locale={{emptyText: "暂无库存流水。"}} renderItem={row => <List.Item>
    <List.Item.Meta title={<Space wrap>
      {movementNames[row.reference_type] ?? row.reference_type}
      <Tag color={row.quantity_delta < 0 ? "orange" : "green"}>{signed(row.quantity_delta)}</Tag>
      {row.location && <Tag>{locations[row.location] ?? "成品仓"}</Tag>}
      {row.sync_status && <Tag color={row.failure ? "error" : undefined}>{syncNames[row.sync_status] ?? row.sync_status}</Tag>}
      {onOperation && row.operation_no && <Button size="small" type="link" onClick={() => onOperation(row.operation_no!)}>查看操作</Button>}
    </Space>} description={<Space wrap><LocalTime date={row.created_at} />{row.reason}</Space>} />
  </List.Item>} />;
}

export function InventoryPanel({revision, onAction, onOperation}: {revision: number; onAction: (action: GovernanceAction) => void;
  onOperation: (operation: string) => void}) {
  const [tab, setTab] = useState<"products" | "materials">("products");
  const [search, setSearch] = useState("");
  const [before, setBefore] = useState<number>();
  const [products, setProducts] = useState<Paged<Product>>();
  const [materials, setMaterials] = useState<Paged<Material>>();
  const [target, setTarget] = useState<{kind: "product" | "material"; id: number}>();
  const [product, setProduct] = useState<ProductDetail>();
  const [material, setMaterial] = useState<MaterialDetail>();
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [editor, setEditor] = useState<Editor>();
  const [editError, setEditError] = useState("");
  const [amount, setAmount] = useState<string | null>(null);
  const [cost, setCost] = useState<string | null>(null);
  const [location, setLocation] = useState<"production" | "sample">("production");
  const [sampleLoss, setSampleLoss] = useState(false);
  const [plan, setPlan] = useState<Plan>();
  const [actual, setActual] = useState<Use[]>([]);
  const [acknowledged, setAcknowledged] = useState(false);
  const [lookup, setLookup] = useState("");
  const [choices, setChoices] = useState<Material[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let live = true;
    const query = new URLSearchParams({search});
    if (before != null) query.set("before", String(before));
    const path = `/inventory/${tab}?${query}`;
    const update = tab === "products" ? api<Paged<Product>>(path).then(data => { if (live) setProducts(data); }) :
      api<Paged<Material>>(path).then(data => { if (live) setMaterials(data); });
    update.then(() => { if (live) setError(""); }).catch(failure => { if (live) setError(errorText(failure)); });
    return () => { live = false; };
  }, [tab, search, before, revision, refresh]);

  useEffect(() => {
    let live = true;
    if (target) {
      const promise = target.kind === "product" ? api<ProductDetail>(`/inventory/variants/${target.id}`).then(data => {
        if (live) setProduct(data);
      }) : api<MaterialDetail>(`/inventory/materials/${target.id}`).then(data => {
        if (live) setMaterial(data);
      });
      promise.then(() => { if (live) setDetailError(""); }).catch(failure => { if (live) setDetailError(errorText(failure)); });
    }
    return () => { live = false; };
  }, [target, revision, refresh]);

  const producing = editor?.kind === "production";
  useEffect(() => {
    if (!producing || !plan) return;
    let live = true;
    const timer = window.setTimeout(() => {
      api<Paged<Material>>(`/inventory/materials?${new URLSearchParams({search: lookup})}`).then(data => {
        if (live) setChoices(data.items.filter(row => !row.disabled));
      }).catch(failure => { if (live) setEditError(errorText(failure)); });
    }, 180);
    return () => { live = false; window.clearTimeout(timer); };
  }, [producing, plan, lookup]);

  function openTarget(kind: "product" | "material", id: number) {
    setProduct(undefined); setMaterial(undefined); setDetailError(""); setTarget({kind, id});
  }

  function openEditor(next: Editor, initial: string | null = null) {
    setEditor(next); setAmount(initial); setLocation("production"); setEditError("");
    setPlan(undefined); setActual([]); setCost(null); setAcknowledged(false); setLookup(""); setSampleLoss(false);
  }

  async function openCount() {
    if (!product) return;
    setLoading(true);
    try {
      const baseline = await api<CountBaseline>(`/inventory/variants/${product.id}/count`);
      openEditor({kind: "count", baseline});
    } catch (failure) {
      setDetailError(errorText(failure));
    } finally {
      setLoading(false);
    }
  }

  async function previewProduction() {
    if (!product || !amount) return;
    setLoading(true); setEditError("");
    try {
      const data = await api<Plan>("/inventory/production/preview", {variant_id: product.id, quantity: Number(amount)});
      setPlan(data); setActual(data.items); setAcknowledged(false);
    } catch (failure) {
      setEditError(errorText(failure));
    } finally {
      setLoading(false);
    }
  }

  function finishEditor() {
    if (!editor || amount == null) return;
    const request_key = crypto.randomUUID();
    const base = {title: editorNames[editor.kind]};
    let action: GovernanceAction;
    if (editor.kind === "production" && plan && product) {
      action = {...base, path: "/inventory/production", fields: {
        request_key, variant_id: product.id, quantity: Number(amount), preview_digest: plan.preview_digest,
        actual: actual.map(row => ({material_id: row.material_id, quantity: row.quantity})),
        acknowledge_incomplete: acknowledged, production_cost_minor: cost == null ? null : amountMinor(cost),
      }, preview: <Space direction="vertical"><Typography.Text>{product.sku} +{amount} 件</Typography.Text>
        {actual.map(row => <Typography.Text key={row.material_id}>{row.name} · {row.quantity} {row.unit}</Typography.Text>)}</Space>};
    } else if (editor.kind === "count" && product) {
      action = {...base, path: "/inventory/count", fields: {
        request_key, variant_id: product.id, ...editor.baseline, quantity: Number(amount),
      }, preview: <Typography.Text>{product.sku} · Shopify 基准 {editor.baseline.expected} → 实盘 {amount}</Typography.Text>};
    } else if (editor.kind === "finished_adjust" && product) {
      action = {...base, path: "/inventory/finished/adjust", fields: {
        request_key, variant_id: product.id, batch_id: editor.batch.id, delta: Number(amount),
      }, preview: <Typography.Text>{editor.batch.batch_no} · {signed(Number(amount))} 件</Typography.Text>};
    } else if (editor.kind === "cost") {
      action = {...base, path: `/inventory/batches/${editor.batch.id}/cost`, fields: {
        version: editor.batch.version, production_cost_minor: amountMinor(amount),
      }};
    } else if (editor.kind === "material_adjust" || editor.kind === "transfer") {
      const transfer = editor.kind === "transfer";
      action = {...base, path: transfer ? "/inventory/materials/transfer" : "/inventory/materials/adjust",
        fields: {request_key, batch_id: editor.batch.id, ...(transfer ? {source: location, quantity: amount} :
          {location, delta: amount, sample_loss: location === "sample" && Number(amount) < 0 && sampleLoss})},
        preview: <Typography.Text>批次 #{editor.batch.id} · {locations[location]}
          {transfer && ` → ${locations[location === "production" ? "sample" : "production"]}`} · {amount} {material?.unit}</Typography.Text>};
    } else {
      return;
    }
    onAction(action); setEditor(undefined);
  }

  const list = tab === "products" ? products : materials;
  const entered = amount == null ? NaN : Number(amount);
  const allowable = Number.isFinite(entered) && (editor?.kind === "count" || editor?.kind === "cost" ? entered >= 0 :
    editor?.kind === "finished_adjust" || editor?.kind === "material_adjust" ? entered !== 0 : entered > 0);
  const invalidUse = !!plan && (!actual.length || actual.some(row => !row.quantity ||
    Number(row.quantity) <= 0 || Number(row.quantity) > row.available) || (!!plan.missing.length && !acknowledged));
  return <Space direction="vertical" size="middle" className="full-width">
    <Space wrap>
      <Segmented<"products" | "materials"> value={tab} options={[{label: "产品库存", value: "products"}, {label: "配件库存", value: "materials"}]}
        onChange={value => { setTab(value); setBefore(undefined); setSearch(""); }} />
      <Input.Search key={tab} placeholder={tab === "products" ? "作品编码、SKU 或标题" : "配件编号或名称"} allowClear
        onSearch={value => { setSearch(value); setBefore(undefined); }} />
      <Button onClick={() => setRefresh(value => value + 1)}>刷新</Button>
    </Space>
    {error && <Alert type="error" message={error} />}
    {tab === "products" ? <Table rowKey="id" size="middle" pagination={false} scroll={{x: 650}}
      dataSource={products?.items ?? []} loading={!products && !error} columns={[
        {title: "作品 / 规格", render: (_, row) => <Button type="link" onClick={() => openTarget("product", row.id)}>
          {row.title ?? row.product_code} · {row.sku}</Button>},
        {title: "Orfate 可售", render: (_, row) => show(row.available_quantity)},
        {title: "Shopify 可售", render: (_, row) => show(row.shopify_available)},
        {title: "差异", render: (_, row) => row.available_quantity == null || row.shopify_available == null ? "—" :
          row.available_quantity === row.shopify_available ? <Tag color="success">一致</Tag> :
            <Tag color="warning">{signed(row.available_quantity - row.shopify_available)}</Tag>},
        {title: "Shopify 更新时间", render: (_, row) => row.fetched_at ? <LocalTime date={row.fetched_at} /> : "—"},
      ]} /> : <Table rowKey="id" size="middle" pagination={false} scroll={{x: 600}}
      dataSource={materials?.items ?? []} loading={!materials && !error} columns={[
        {title: "配件 / 物料", render: (_, row) => <Space>
          <Button type="link" onClick={() => openTarget("material", row.id)}>{row.name} · {row.component_no} #{row.id}</Button>
          {row.disabled && <Tag>已停用</Tag>}</Space>},
        {title: "单位", dataIndex: "unit"}, {title: "生产", dataIndex: "production"}, {title: "样品", dataIndex: "sample"},
        {title: "生产预留", dataIndex: "reserved"},
        {title: "生产可用", render: (_, row) => row.warning_quantity != null && row.available < row.warning_quantity ?
          <Tag color="warning">{row.available} · 低于预警线</Tag> : row.available},
      ]} />}
    <Space>
      {before != null && <Button onClick={() => setBefore(undefined)}>返回首页</Button>}
      {list?.before != null && <Button onClick={() => setBefore(list.before!)}>下一页</Button>}
    </Space>
    <Drawer open={!!target} onClose={() => setTarget(undefined)} width={760} rootClassName="responsive-drawer"
      title={product ? `产品库存 · ${product.sku}` : material ? `配件库存 · ${material.name}` : "库存详情"}
      extra={<Button onClick={() => setRefresh(value => value + 1)}>刷新</Button>}>
      {detailError && <Alert type="error" message={detailError} />}
      {!product && !material && !detailError && <Spin />}
      {product && <Space direction="vertical" className="full-width">
        <Descriptions size="small" column={2} items={[
          {key: "code", label: "作品编码", children: product.product_code},
          {key: "sku", label: "SKU", children: product.sku},
          {key: "local", label: "Orfate 可售", children: show(product.available_quantity)},
          {key: "shopify", label: "Shopify 可售", children: show(product.shopify_available)},
        ]} />
        {product.can_write && <Space wrap>
          <Button type="primary" onClick={() => openEditor({kind: "production"}, "1")}>生产入库</Button>
          <Button loading={loading} onClick={openCount}>开始盘点</Button>
        </Space>}
        {product.counts[0]?.failure === "inventory_count_stale" && <Alert showIcon type="warning"
          message="上次盘点未写入"
          description="盘点期间 Shopify 库存发生变化。请以最新基准重新清点后提交。" />}
        <Card size="small" title="成品批次"><List dataSource={product.batches} locale={{emptyText: "暂无成品批次。"}}
          renderItem={batch => <List.Item actions={product.can_write ? [
            <Button key="adjust" onClick={() => openEditor({kind: "finished_adjust", batch})}>调整</Button>,
            ...(product.can_view_cost ? [<Button key="cost" onClick={() => openEditor({kind: "cost", batch},
              batch.production_cost_minor == null ? null : (batch.production_cost_minor / 100).toFixed(2))}>
              {batch.production_cost_minor == null ? "补填成本" : "修改成本"}</Button>] : []),
          ] : []}><List.Item.Meta title={batch.batch_no} description={<Space wrap>
            <LocalTime date={batch.stocked_at} />数量 {batch.quantity}
            {batch.piece_count > 0 && `作品编号 ${batch.first_piece}${batch.piece_count === 1 ? "" : ` 至 ${batch.last_piece}`}`}
            {product.can_view_cost && (batch.production_cost_minor == null ? "成本待填" :
              `单件成本 ${(batch.production_cost_minor / 100).toFixed(2)} ${batch.currency}`)}
          </Space>} /></List.Item>} /></Card>
        <Card size="small" title="盘点记录"><List dataSource={product.counts} locale={{emptyText: "暂无盘点。"}} renderItem={row =>
          <List.Item><List.Item.Meta title={<Space>基准 {row.result.expected} → 实盘 {row.result.counted}
            <Tag color={row.failure ? "error" : undefined}>{row.failure === "inventory_count_stale" ? "需重新盘点" : syncNames[row.status] ?? row.status}</Tag>
          </Space>} description={<Space wrap><LocalTime date={row.created_at} />{row.reason}</Space>} /></List.Item>} /></Card>
        <Card size="small" title="库存流水"><MovementList rows={product.movements} onOperation={product.can_write ? onOperation : undefined} /></Card>
      </Space>}
      {material && <Space direction="vertical" className="full-width">
        <Descriptions size="small" column={2} items={[
          {key: "production", label: "生产库存", children: `${material.production} ${material.unit}`},
          {key: "sample", label: "样品库存", children: `${material.sample} ${material.unit}`},
          {key: "reserved", label: "生产预留", children: `${material.reserved} ${material.unit}`},
          {key: "free", label: "生产可用", children: `${material.available} ${material.unit}`},
        ]} />
        <Card size="small" title="物料批次"><List dataSource={material.batches} locale={{emptyText: "暂无物料批次。"}}
          renderItem={batch => <List.Item actions={material.can_write ? [
            <Button key="adjust" onClick={() => openEditor({kind: "material_adjust", batch})}>调整</Button>,
            <Button key="transfer" onClick={() => openEditor({kind: "transfer", batch})}>调拨</Button>,
          ] : []}><List.Item.Meta title={`批次 #${batch.id}`} description={
            `生产 ${batch.production} · 样品 ${batch.sample} · 收货日期 ${batch.received_on ?? "—"}`} /></List.Item>} /></Card>
        <Card size="small" title="库存流水"><MovementList rows={material.movements} /></Card>
      </Space>}
    </Drawer>
    <Modal open={!!editor} title={editor && editorNames[editor.kind]} onCancel={() => setEditor(undefined)}
      onOk={producing && !plan ? previewProduction : finishEditor}
      okText={producing && !plan ? "读取用料清单" : "继续确认"}
      okButtonProps={{disabled: !allowable || invalidUse}} confirmLoading={loading}>
      <Space direction="vertical" className="full-width">
        {editError && <Alert type="error" message={editError} />}
        {editor?.kind === "count" && <Alert type="info" showIcon message={`Shopify 基准数量 ${editor.baseline.expected}`}
          description={<LocalTime date={editor.baseline.observed_at} />} />}
        {(editor?.kind === "material_adjust" || editor?.kind === "transfer") && <Select aria-label="库位" value={location} onChange={setLocation}
          options={Object.entries(locations).map(([value, label]) => ({value, label}))} />}
        <label>{editor?.kind === "cost" ? `单件成本（${product?.currency ?? "USD"}）` :
          editor?.kind === "count" ? "实际可售数量" : editor?.kind === "production" ? "本次生产件数" :
            editor?.kind === "transfer" ? "调拨数量" : "数量变化（增加填正数，减少填负数）"}</label>
        <InputNumber stringMode value={amount} aria-label="本次数量或成本"
          precision={editor?.kind === "cost" ? 2 : editor?.kind === "material_adjust" || editor?.kind === "transfer" ? 6 : 0}
          min={editor?.kind === "count" || editor?.kind === "cost" ? "0" : editor?.kind === "production" ? "1" : undefined}
          max={editor?.kind === "production" ? "500" : undefined}
          onChange={value => { setAmount(value); if (producing) setPlan(undefined); }} />
        {editor?.kind === "material_adjust" && location === "sample" && entered < 0 &&
          <Checkbox checked={sampleLoss} onChange={event => setSampleLoss(event.target.checked)}>样品损耗，记入设计费用</Checkbox>}
        {producing && plan && <>
          {!!plan.missing.length && <Alert type="warning" showIcon message="用料清单不完整" description={plan.missing.join("、")} />}
          <List dataSource={actual} locale={{emptyText: "请添加实际用料。"}} renderItem={row => <List.Item
            actions={[<Button key="remove" type="link" onClick={() => setActual(items => items.filter(item => item.material_id !== row.material_id))}>移除</Button>]}>
            <List.Item.Meta title={row.name} description={`生产可用 ${row.available} ${row.unit}`} />
            <InputNumber stringMode min="0.000001" precision={6} aria-label={`${row.name} 实际用量`} value={row.quantity}
              onChange={value => setActual(items => items.map(item => item.material_id !== row.material_id ? item : {...item, quantity: value}))} />
          </List.Item>} />
          <Select showSearch value={null} filterOption={false} onSearch={setLookup} placeholder="搜索并添加实际用料"
            style={{width: "100%"}} options={choices.filter(row => !actual.some(item => item.material_id === row.id))
              .map(row => ({value: row.id, label: `${row.name} · ${row.component_no} #${row.id}`}))}
            onChange={id => {
              const row = choices.find(item => item.id === id);
              if (row) setActual(items => [...items, {material_id: row.id, name: row.name, unit: row.unit, quantity: null, available: row.available}]);
            }} />
          {!!plan.missing.length && <Checkbox checked={acknowledged} onChange={event => setAcknowledged(event.target.checked)}>
            我已核对缺失项并填写实际用料
          </Checkbox>}
          {product?.can_view_cost && <Space>单件成本（可稍后补填）<InputNumber stringMode min="0" precision={2}
            value={cost} onChange={setCost} aria-label="生产单件成本" /></Space>}
        </>}
      </Space>
    </Modal>
  </Space>;
}
