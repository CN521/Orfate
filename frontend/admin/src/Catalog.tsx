import { useEffect, useState } from "react";
import { Alert, Button, Card, Checkbox, Descriptions, Drawer, Empty, Image, Input, InputNumber, List, Modal, Space, Table, Tag, Typography } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { catalogErrorText as errorText } from "./messages";

type Product = {
  id: number; version: number; product_code: string; title?: string; category?: string; image_url?: string;
  composition_status: string; display_attributes: string[]; attributeless: boolean; published: boolean;
  shopify_status?: string; has_drift: boolean; min_price?: number; max_price?: number;
  available?: number; currency?: string; computed_at?: string;
};
type Variant = {id: number; version: number; sku: string; title?: string; price_minor: number; currency: string;
  available_quantity?: number; shopify_available?: number};
type Detail = Product & {
  can_write: boolean; shopify_url?: string; description?: string; variants: Variant[];
  batches: {batch_no: string; quantity: number; variant_id: number; production_cost_minor?: number | null; currency?: string; stocked_at: string}[];
  drifts: {id: number; field: string; expected: unknown; observed: unknown; opened_at: string}[];
  history: {field_name: string; reason: string; occurred_at: string; old_value: unknown; new_value: unknown; operation_no: string}[];
  sync: {action: string; target: string; status: string; batch_status: string; failure?: string}[];
};
type Catalog = {items: Product[]; before: number | null; can_write: boolean};
type Draft = {variant: Variant; value: number | null};
type PriceReview = {id: number; sku: string; price_minor: number; new_price_minor: number; needs_confirmation: boolean;
  blocked: boolean; retry_sync: boolean; highest_cost_minor?: number | null; gross_margin?: number | string | null; minimum_margin_pct?: number | string};
const composition: Record<string, string> = {pending: "待录构成", recorded: "已录构成", stale: "过期引用", attributeless: "无属性"};
const productStatus: Record<string, string> = {DRAFT: "草稿", ACTIVE: "有效", UNLISTED: "仅直达链接", ARCHIVED: "已归档"};
const syncActions: Record<string, string> = {product_status: "商品状态", publication: "发布渠道", variant_price: "规格价格"};
const syncStatus: Record<string, string> = {pending: "等待同步", held: "等待确认批次", failed: "同步失败", blocked: "因批次错误暂停"};
const fieldNames: Record<string, string> = {published: "上架", attributeless: "无属性", composition_id: "产品构成",
  price_minor: "价格", price: "价格", status: "商品状态", publication: "发布渠道", inventory: "库存", resolution: "处理 Shopify 越界"};
const cash = (amount?: number | null, currency = "USD") => amount == null ? "—" :
  new Intl.NumberFormat("en-US", {style: "currency", currency}).format(amount / 100);
const visible = (value: unknown) => value == null ? "—" : typeof value === "boolean" ? (value ? "是" : "否") : String(value);
const imageUrl = (url?: string) => url?.startsWith("https://cdn.shopify.com/") ? url : undefined;

export function CatalogPanel({revision, onAction, onComposition, onOperation}: {
  revision: number; onAction: (action: GovernanceAction) => void; onComposition?: (productId: number) => void;
  onOperation: (operation: string) => void;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [productId, setProductId] = useState<number>();
  const [product, setProduct] = useState<Detail>();
  const [before, setBefore] = useState<number>();
  const [search, setSearch] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [editing, setEditing] = useState<Draft[]>();
  const [bulk, setBulk] = useState(false);
  const [review, setReview] = useState<PriceReview[]>();
  const [confirmed, setConfirmed] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let current = true;
    const query = new URLSearchParams({search, pending: String(pending)});
    if (before !== undefined) query.set("before", String(before));
    api<Catalog>(`/products?${query}`).then(data => {
      if (current) { setCatalog(data); setError(""); }
    }).catch(failure => { if (current) setError(errorText(failure)); });
    return () => { current = false; };
  }, [revision, before, search, pending]);

  useEffect(() => {
    let current = true;
    if (productId !== undefined) {
      api<Detail>(`/products/${productId}`).then(data => {
        if (current) { setProduct(data); setDetailError(""); }
      }).catch(failure => { if (current) setDetailError(errorText(failure)); });
    }
    return () => { current = false; };
  }, [productId, revision]);

  function openPrice(rows: Draft[], asBatch: boolean) {
    setEditing(rows.map(row => ({...row})));
    setBulk(asBatch);
    setReview(undefined);
    setConfirmed(false);
    setPreviewError("");
  }

  function changes(rows: Draft[]) {
    return rows.map(({variant, value}) => ({variant_id: variant.id, version: variant.version, price_minor: value}));
  }

  async function preview() {
    if (!editing?.length) return;
    setBusy(true);
    setPreviewError("");
    try {
      const result = await api<{items: PriceReview[]}>("/products/prices/preview", {changes: changes(editing), bulk});
      setReview(result.items);
      setConfirmed(false);
    } catch (failure) {
      setPreviewError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  function submitPrice() {
    if (!editing || !review) return;
    const submitted = new Set(editing.map(row => row.variant.id));
    onAction({
      title: bulk ? "提交批量改价" : "确认改价", path: "/products/prices", schedule: true,
      fields: {changes: changes(editing), bulk, confirm_missing_cost: confirmed},
      onSuccess: bulk ? () => setDrafts(items => items.filter(row => !submitted.has(row.variant.id))) : undefined,
      preview: <List size="small" dataSource={review} renderItem={row =>
        <List.Item>{row.sku} · {cash(row.price_minor)} → {cash(row.new_price_minor)}
          {row.needs_confirmation && " · 已确认成本缺失"}</List.Item>} />,
    });
    setEditing(undefined);
  }

  const needsConfirmation = review?.some(row => row.needs_confirmation);
  return <Space direction="vertical" size="middle" className="full-width">
    {error && <Alert type="error" message={error} />}
    <Space wrap>
      <Input.Search placeholder="作品编码或 Shopify 标题" allowClear onSearch={(value) => { setBefore(undefined); setSearch(value); }} />
      <Checkbox checked={pending} onChange={(event) => { setBefore(undefined); setPending(event.target.checked); }}>仅待录构成</Checkbox>
      {drafts.length > 0 && <Button onClick={() => openPrice(drafts, true)}>批量改价（{drafts.length}）</Button>}
    </Space>
    <Table rowKey="id" dataSource={catalog?.items ?? []} loading={!catalog && !error} pagination={false}
      scroll={{x: 970}} size="middle" columns={[
        {title: "作品", render: (_, row) => <Space>
          {imageUrl(row.image_url) && <Image width={48} height={48} style={{objectFit: "cover", borderRadius: 4}} src={imageUrl(row.image_url)} alt="" preview={false} />}
          <Button type="link" onClick={() => { setProduct(undefined); setDetailError(""); setProductId(row.id); }}>
            {row.title || row.product_code} {row.title && <Typography.Text type="secondary">{row.product_code}</Typography.Text>}
          </Button>
        </Space>},
        {title: "品类", render: (_, row) => row.category ?? "—"},
        {title: "构成", render: (_, row) => <Tag color={row.composition_status === "stale" ? "warning" : undefined}>{composition[row.composition_status]}</Tag>},
        {title: "展示属性", render: (_, row) => row.display_attributes.length ? row.display_attributes.map((name, i) =>
          i === 0 ? <Tag color="blue" key={name}>{name}</Tag> : <Tag key={name}>{name}</Tag>) : "—"},
        {title: "价格", render: (_, row) => row.min_price !== row.max_price ? `${cash(row.min_price, row.currency)} – ${cash(row.max_price, row.currency)}` : cash(row.min_price, row.currency)},
        {title: "可售数量", dataIndex: "available", render: visible},
        {title: "上架", render: (_, row) => <Tag color={row.published ? "success" : undefined}>{row.published ? "已上架" : "未上架"}</Tag>},
        {title: "越界", render: (_, row) => row.has_drift ? <Tag color="warning">待处理</Tag> : "—"},
      ]} />
    <Space>
      {before !== undefined && <Button onClick={() => setBefore(undefined)}>返回首页</Button>}
      {catalog?.before != null && <Button onClick={() => setBefore(catalog.before!)}>下一页</Button>}
    </Space>
    <Drawer open={productId !== undefined} onClose={() => setProductId(undefined)}
      title={product?.title || product?.product_code || "商品详情"} width={800} rootClassName="responsive-drawer">
      {detailError && <Alert type="error" message={detailError} />}
      {product && <Space direction="vertical" size="middle" className="full-width">
        {product.drifts.map(row => <Alert key={row.id} type="warning"
          message={`Shopify ${fieldNames[row.field.split(":")[0]] ?? row.field}越界`}
          description={`Orfate ${visible(row.expected)} ｜ Shopify ${visible(row.observed)}`}
          action={product.can_write && !row.field.startsWith("checkout_inventory:") && <Space direction="vertical">
            <Button size="small" onClick={() => onAction({title: "接受 Shopify 当前值", path: `/products/${product.id}/drift/${row.id}`, fields: {resolution: "accept"}})}>接受现值</Button>
            {row.expected != null && <Button size="small" onClick={() => onAction({title: "按 Orfate 值写回 Shopify", path: `/products/${product.id}/drift/${row.id}`, fields: {resolution: "restore"}})}>按 Orfate 写回</Button>}
          </Space>} />)}
        {product.sync.length > 0 && <Space wrap>{product.sync.map(row => (
          <Tag key={`${row.action}:${row.target}`} color={row.failure ? "error" : "processing"}>
            {syncActions[row.action]} · {syncStatus[row.batch_status === "held" ? "held" : row.status] ?? row.status}
            {row.failure === "shopify_price_cost_changed" && " · 成本已变更"}
          </Tag>
        ))}</Space>}
        <Card size="small" title="Shopify 内容" extra={product.shopify_url &&
          <a href={product.shopify_url} target="_blank" rel="noreferrer">在 Shopify 中编辑</a>}>
          {imageUrl(product.image_url) && <Image width={160} src={imageUrl(product.image_url)} alt={product.title ?? ""} />}
          <Descriptions size="small" column={2} items={[
            {key: "code", label: "作品编码", children: product.product_code},
            {key: "category", label: "品类", children: product.category ?? "—"},
            {key: "local", label: "Orfate 上架", children: product.published ? "已上架" : "未上架"},
            {key: "remote", label: "Shopify 商品状态", children: productStatus[product.shopify_status ?? ""] ?? "—"},
          ]} />
          {product.description && <Typography.Paragraph>{product.description}</Typography.Paragraph>}
          {product.can_write && <Button disabled={!product.published && product.composition_status === "pending"} onClick={() => onAction({
            title: product.published ? "下架商品" : "上架商品", path: `/products/${product.id}/publication`,
            fields: {version: product.version, published: !product.published}, schedule: true,
          })}>{product.published ? "下架" : "上架"}</Button>}
        </Card>
        <Card size="small" title="产品构成" extra={onComposition && !product.attributeless &&
          <Button type="link" onClick={() => onComposition(product.id)}>打开构成工作台</Button>}>
          <Space wrap>
            <Tag>{composition[product.composition_status]}</Tag>
            {product.display_attributes.map(name => <Tag key={name}>{name}</Tag>)}
            {product.computed_at && !product.attributeless && <LocalTime date={product.computed_at} />}
            {product.can_write && <Button onClick={() => onAction({
              title: product.attributeless ? "取消无属性标记" : "标记为无属性",
              path: `/products/${product.id}/attributeless`, fields: {version: product.version, attributeless: !product.attributeless},
            })}>{product.attributeless ? "取消无属性" : "标记无属性"}</Button>}
          </Space>
        </Card>
        <Card size="small" title="规格与价格">
          <List dataSource={product.variants} locale={{emptyText: "暂无规格。"}} renderItem={variant =>
            <List.Item actions={product.can_write ? [
              <Button key="price" onClick={() => openPrice([{variant, value: variant.price_minor}], false)}>改价</Button>,
              <Button key="bulk" disabled={drafts.length >= 100 || drafts.some(row => row.variant.id === variant.id)}
                onClick={() => setDrafts(rows => [...rows, {variant, value: variant.price_minor}])}>加入批量</Button>,
            ] : []}>
              <List.Item.Meta title={variant.title || variant.sku}
                description={`${variant.sku} · ${cash(variant.price_minor, variant.currency)} · Shopify 可售 ${visible(variant.shopify_available)} · Orfate 可售 ${visible(variant.available_quantity)}`} />
            </List.Item>} />
        </Card>
        <Card size="small" title="库存与成品批次">
          <List dataSource={product.batches} locale={{emptyText: "暂无成品批次。"}} renderItem={batch =>
            <List.Item><List.Item.Meta title={batch.batch_no}
              description={<Space wrap><LocalTime date={batch.stocked_at} />数量 {batch.quantity}
                {Object.hasOwn(batch, "production_cost_minor") && `成本 ${cash(batch.production_cost_minor, batch.currency)}`}</Space>} /></List.Item>} />
        </Card>
        <Card size="small" title="销售数据与促销"><Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="销售数据随订单镜像接入，促销随促销模块接入。" /></Card>
        <Card size="small" title="变更历史">
          <List dataSource={product.history} locale={{emptyText: "暂无变更记录。"}} renderItem={row => <List.Item>
            <List.Item.Meta title={<Space wrap>{fieldNames[row.field_name] ?? row.field_name}
              {product.can_write && <Button size="small" type="link" onClick={() => onOperation(row.operation_no)}>查看操作</Button>}</Space>}
              description={<Space wrap><LocalTime date={row.occurred_at} />{visible(row.old_value)} → {visible(row.new_value)}{row.reason}</Space>} />
          </List.Item>} />
        </Card>
        {drafts.length > 0 && <Button onClick={() => openPrice(drafts, true)}>查看批量改价（{drafts.length}）</Button>}
      </Space>}
    </Drawer>
    <Modal open={!!editing} onCancel={() => setEditing(undefined)} title={bulk ? "批量改价预览" : "改价预览"}
      footer={<Space>
        <Button onClick={() => setEditing(undefined)}>取消</Button>
        <Button type="primary" loading={busy}
          disabled={!editing?.length || editing.some(row => row.value == null || row.value <= 0) ||
            !!review?.some(row => row.blocked) || (!!needsConfirmation && !confirmed)}
          onClick={review ? submitPrice : preview}>{review ? "继续确认" : "检查毛利保护"}</Button>
      </Space>}>
      {previewError && <Alert type="error" message={previewError} />}
      <List size="small" dataSource={editing} renderItem={(row, index) => <List.Item actions={bulk ? [
        <Button key="remove" type="link" onClick={() => {
          setDrafts(items => items.filter(item => item.variant.id !== row.variant.id));
          setEditing(items => items?.filter(item => item.variant.id !== row.variant.id));
          setReview(undefined);
        }}>移除</Button>,
      ] : []}>
        <List.Item.Meta title={row.variant.sku} description={`当前 ${cash(row.variant.price_minor, row.variant.currency)}`} />
        <InputNumber aria-label={`${row.variant.sku} 新价格（USD）`} prefix="$" min={0.01} max={10**9}
          precision={2} value={row.value === null ? null : row.value / 100}
          onChange={(value) => {
            setEditing(items => items?.map((item, i) => i !== index ? item : {...item, value: value == null ? null : Math.round(value * 100)}));
            setReview(undefined);
          }} />
      </List.Item>} />
      {review && <List size="small" dataSource={review} renderItem={row => <List.Item>
        <Space wrap>
          {row.sku}
          {row.blocked ? <Tag color="error">低于毛利底线</Tag> : <Tag color="success">通过已知成本检查</Tag>}
          {row.needs_confirmation && <Tag color="warning">在库成本不完整</Tag>}
          {row.retry_sync && <Tag>重新同步</Tag>}
          {row.highest_cost_minor !== undefined && `最高成本 ${cash(row.highest_cost_minor)}`}
          {row.gross_margin != null && `毛利率 ${Number(row.gross_margin).toFixed(2)}%`}
        </Space>
      </List.Item>} />}
      {needsConfirmation && <Checkbox checked={confirmed} onChange={event => setConfirmed(event.target.checked)}>
        我已核对成本缺失情况，确认继续改价
      </Checkbox>}
    </Modal>
  </Space>;
}
