import { useEffect, useRef, useState } from "react";
import {
  Alert, App, Button, Card, Checkbox, Descriptions, Divider, Drawer, Empty, Form,
  Image, Input, InputNumber, List, Modal, Select, Space, Switch, Table, Tag, Typography,
} from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { catalogErrorText as errorText } from "./messages";

type Product = {
  id: number; version: number; product_code: string; title?: string; category?: string; category_id?: number | null;
  image_url?: string; composition_status: string; display_attributes: string[]; attributeless: boolean; published: boolean;
  shopify_status?: string; shopify_product_id?: string | null; has_drift: boolean; min_price?: number; max_price?: number;
  available?: number; currency?: string; computed_at?: string; tags?: string[];
};
type Variant = {
  id: number; version: number; sku: string; title?: string; price_minor: number; currency: string;
  available_quantity?: number; shopify_available?: number;
};
type UploadedMedia = { id: number; url: string };
type Category = { id: number; name: string };
type Detail = Product & {
  can_write: boolean; shopify_url?: string; description?: string; variants: Variant[];
  local_media?: UploadedMedia[];
  batches: { batch_no: string; quantity: number; variant_id: number; production_cost_minor?: number | null; currency?: string; stocked_at: string }[];
  drifts: { id: number; field: string; expected: unknown; observed: unknown; opened_at: string }[];
  history: { field_name: string; reason: string; occurred_at: string; old_value: unknown; new_value: unknown; operation_no: string }[];
  sync: { action: string; target: string; status: string; batch_status: string; failure?: string }[];
};
type Catalog = { items: Product[]; before: number | null; can_write: boolean };
type Draft = { variant: Variant; value: number | null };
type PriceReview = {
  id: number; sku: string; price_minor: number; new_price_minor: number; needs_confirmation: boolean;
  blocked: boolean; retry_sync: boolean; highest_cost_minor?: number | null; gross_margin?: number | string | null; minimum_margin_pct?: number | string;
};

const composition: Record<string, string> = { pending: "待录构成", recorded: "已录构成", stale: "过期引用", attributeless: "无属性" };
const productStatus: Record<string, string> = { DRAFT: "草稿", ACTIVE: "上架中", UNLISTED: "仅直达链接", ARCHIVED: "已归档" };
const syncActions: Record<string, string> = {
  product_status: "商品状态", publication: "发布渠道", variant_price: "规格价格", product_upsert: "商品与图片同步",
};
const syncStatus: Record<string, string> = {
  pending: "正在同步到 Shopify", held: "等待批次确认", failed: "同步失败", blocked: "因批次错误暂停",
};
const fieldNames: Record<string, string> = {
  published: "上架状态", attributeless: "无属性标记", composition_id: "产品构成",
  price_minor: "价格", price: "价格", status: "商品状态", publication: "发布渠道", inventory: "库存", resolution: "同步差异处理",
};
const cash = (amount?: number | null, currency = "USD") =>
  amount == null ? "—" : new Intl.NumberFormat("en-US", { style: "currency", currency }).format(amount / 100);
const visible = (value: unknown) => {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  const text = String(value);
  return productStatus[text] ?? text;
};
const imageUrl = (url?: string) =>
  url && (url.startsWith("https://cdn.shopify.com/") || url.startsWith("/admin/v1/products/media/")) ? url : undefined;

function ProductEditorDrawer({
  existing,
  categories,
  close,
  onAction,
}: {
  existing?: Detail;
  categories: Category[];
  close: () => void;
  onAction: (action: GovernanceAction) => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const [media, setMedia] = useState<UploadedMedia[]>(() => existing?.local_media ?? []);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  async function uploadFiles(files: FileList | null) {
    if (!files?.length) return;
    const remaining = 6 - media.length;
    if (remaining <= 0) {
      void message.warning("每件商品最多上传 6 张图片。");
      return;
    }
    setUploading(true);
    try {
      const added: UploadedMedia[] = [];
      for (const file of Array.from(files).slice(0, remaining)) {
        if (file.size > 8 * 1024 * 1024) {
          void message.error(`${file.name} 超过 8 MB 上限，已跳过。`);
          continue;
        }
        const response = await fetch("/admin/v1/products/media", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": file.type || "application/octet-stream" },
          body: file,
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          void message.error(data.details?.message || data.message || `上传 ${file.name} 失败。`);
          continue;
        }
        added.push({ id: data.id, url: data.url });
      }
      if (added.length) {
        setMedia((prev) => [...prev, ...added]);
        void message.success(`已上传 ${added.length} 张图片。`);
      }
    } catch {
      void message.error("图片上传失败，请重试。");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const isEdit = !!existing;
  const defaultSku = () => `ORF-${Math.random().toString(36).slice(2, 8).toUpperCase()}`;

  return (
    <Drawer
      title={isEdit ? `编辑商品并同步 · ${existing.title || existing.product_code}` : "新建商品并推送到 Shopify"}
      width={660}
      open
      onClose={close}
      extra={
        <Button type="primary" loading={uploading} onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        {isEdit
          ? "修改商品标题、描述、标签或追加新图片后，开启下方开关将自动同步更新至 Shopify。"
          : "直接在此填写商品信息、上传图片与价格规格；保存后自动在 Shopify 建立草稿商品（后续配好五行构成即可一键上架），也随时支持在 Shopify 后台继续微调。"}
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={
          isEdit
            ? {
                title: existing.title ?? "",
                description: existing.description ?? "",
                category_id: existing.category_id ?? undefined,
                category_name: "",
                tags: existing.tags ?? [],
                push_to_shopify: true,
              }
            : {
                title: "",
                product_code: "",
                description: "",
                category_id: undefined,
                category_name: "",
                tags: [],
                attributeless: false,
                push_to_shopify: true,
                variants: [{ title: "标准款", sku: defaultSku(), price: 58, available_quantity: 1 }],
              }
        }
        onFinish={(values) => {
          const media_ids = media.map((m) => m.id);
          if (isEdit) {
            const payload = {
              version: existing.version,
              title: values.title.trim(),
              description: (values.description ?? "").trim(),
              category_id: values.category_id ?? null,
              category_name: (values.category_name ?? "").trim(),
              tags: values.tags ?? [],
              media_ids,
              push_to_shopify: !!values.push_to_shopify,
            };
            onAction({
              title: `确认更新商品「${payload.title}」`,
              path: `/products/${existing.id}`,
              fields: payload,
              onSuccess: close,
              preview: (
                <Descriptions
                  size="small"
                  column={1}
                  items={[
                    { key: "t", label: "商品标题", children: payload.title },
                    { key: "m", label: "关联本地图片", children: `${media_ids.length} 张` },
                    { key: "s", label: "同步 Shopify", children: payload.push_to_shopify ? "是（自动推送更新与新图片）" : "仅保存本地" },
                  ]}
                />
              ),
            });
          } else {
            const variants = (values.variants ?? []).map((v: { title: string; sku: string; price: number; available_quantity: number }) => ({
              title: v.title.trim(),
              sku: v.sku.trim(),
              price_minor: Math.round(Number(v.price) * 100),
              currency: "USD",
              available_quantity: Number(v.available_quantity ?? 0),
            }));
            const payload = {
              title: values.title.trim(),
              product_code: (values.product_code ?? "").trim(),
              description: (values.description ?? "").trim(),
              category_id: values.category_id ?? null,
              category_name: (values.category_name ?? "").trim(),
              tags: values.tags ?? [],
              media_ids,
              attributeless: !!values.attributeless,
              push_to_shopify: !!values.push_to_shopify,
              variants,
            };
            onAction({
              title: `确认新建商品「${payload.title}」`,
              path: "/products",
              fields: payload,
              onSuccess: close,
              preview: (
                <Space direction="vertical" className="full-width">
                  <Descriptions
                    size="small"
                    column={1}
                    items={[
                      { key: "t", label: "商品标题", children: payload.title },
                      { key: "c", label: "作品编码", children: payload.product_code || "系统自动生成" },
                      { key: "a", label: "五行构成", children: payload.attributeless ? "无属性商品" : "需后续在「产品构成工作台」配置" },
                      { key: "m", label: "商品图片", children: `${media_ids.length} 张` },
                      { key: "s", label: "推送 Shopify", children: payload.push_to_shopify ? "是（自动在 Shopify 建草稿并上传图片）" : "仅建本地商品" },
                    ]}
                  />
                  <List
                    size="small"
                    dataSource={variants}
                    renderItem={(v: { title: string; sku: string; price_minor: number; available_quantity: number }) => (
                      <List.Item>
                        {v.title} · SKU {v.sku} · {cash(v.price_minor, "USD")} · 初始库存 {v.available_quantity}
                      </List.Item>
                    )}
                  />
                </Space>
              ),
            });
          }
        }}
      >
        <Form.Item name="title" label="商品标题" rules={[{ required: true, message: "请输入商品标题" }]}>
          <Input placeholder="例如：白月光石与黑曜石天然手串" maxLength={200} />
        </Form.Item>

        {!isEdit && (
          <Form.Item
            name="product_code"
            label="作品编码（选填，留空自动生成）"
            extra="仅支持字母、数字、下划线、点或连字符，例如 ORF-MOON-001"
          >
            <Input placeholder="留空自动生成 OF-P..." maxLength={100} />
          </Form.Item>
        )}

        <Space wrap className="full-width">
          <Form.Item name="category_id" label="选择已有品类" style={{ minWidth: 220 }}>
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder="选择品类"
              options={categories.map((c) => ({ value: c.id, label: c.name }))}
            />
          </Form.Item>
          <Form.Item name="category_name" label="或直接新建品类（选填）" style={{ minWidth: 220 }}>
            <Input placeholder="如：天然石手串" maxLength={100} />
          </Form.Item>
        </Space>

        <Form.Item name="description" label="商品描述">
          <Input.TextArea rows={4} placeholder="填写天然石材质、佩戴感受、尺寸建议等商品文案" maxLength={5000} />
        </Form.Item>

        <Form.Item name="tags" label="商品标签（回车添加，可同步到 Shopify）">
          <Select mode="tags" tokenSeparators={[",", "，"]} placeholder="例如：natural-stone, moonstone, bracelet" />
        </Form.Item>

        <Divider orientation="left" plain>
          商品图片（支持 JPG / PNG / WebP，单张 ≤ 8MB，最多 6 张）
        </Divider>
        <div style={{ marginBottom: 16 }}>
          <input
            ref={fileRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            multiple
            style={{ display: "none" }}
            onChange={(event) => void uploadFiles(event.target.files)}
          />
          <Space wrap style={{ marginBottom: 10 }}>
            <Button loading={uploading} disabled={media.length >= 6} onClick={() => fileRef.current?.click()}>
              ＋ 选择并上传图片（{media.length}/6）
            </Button>
            {isEdit && existing.image_url && media.length === 0 && (
              <Typography.Text type="secondary">当前已在 Shopify 展示主图，此处上传会追加新图片。</Typography.Text>
            )}
          </Space>
          {media.length > 0 && (
            <Space wrap size={12}>
              {media.map((item, idx) => (
                <Card
                  key={item.id}
                  size="small"
                  style={{ width: 126 }}
                  cover={<Image src={item.url} height={96} style={{ objectFit: "cover" }} alt={`商品图 ${idx + 1}`} />}
                  actions={[
                    <Button
                      key="del"
                      type="link"
                      danger
                      size="small"
                      onClick={() => setMedia((prev) => prev.filter((m) => m.id !== item.id))}
                    >
                      移除
                    </Button>,
                  ]}
                >
                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                    图 #{item.id}
                  </Typography.Text>
                </Card>
              ))}
            </Space>
          )}
        </div>

        {!isEdit && (
          <>
            <Divider orientation="left" plain>
              规格与售价（USD）
            </Divider>
            <Form.List name="variants">
              {(fields, { add, remove }) => (
                <Space direction="vertical" className="full-width" style={{ marginBottom: 14 }}>
                  {fields.map((field, idx) => (
                    <Card
                      key={field.key}
                      size="small"
                      title={`规格 #${idx + 1}`}
                      extra={
                        fields.length > 1 && (
                          <Button type="link" danger size="small" onClick={() => remove(field.name)}>
                            移除
                          </Button>
                        )
                      }
                    >
                      <Space wrap>
                        <Form.Item name={[field.name, "title"]} label="规格名称" rules={[{ required: true }]} style={{ width: 140 }}>
                          <Input placeholder="标准款 / 16cm" />
                        </Form.Item>
                        <Form.Item
                          name={[field.name, "sku"]}
                          label="SKU"
                          rules={[{ required: true, pattern: /^[A-Za-z0-9_.-]+$/, message: "仅字母数字.-_" }]}
                          style={{ width: 165 }}
                        >
                          <Input placeholder="ORF-001" />
                        </Form.Item>
                        <Form.Item name={[field.name, "price"]} label="售价（USD 元）" rules={[{ required: true }]} style={{ width: 135 }}>
                          <InputNumber prefix="$" min={0.01} precision={2} style={{ width: "100%" }} />
                        </Form.Item>
                        <Form.Item name={[field.name, "available_quantity"]} label="初始库存" style={{ width: 100 }}>
                          <InputNumber min={0} precision={0} style={{ width: "100%" }} />
                        </Form.Item>
                      </Space>
                    </Card>
                  ))}
                  <Button type="dashed" onClick={() => add({ title: `规格 ${fields.length + 1}`, sku: defaultSku(), price: 58, available_quantity: 0 })}>
                    ＋ 添加多规格（如不同手围）
                  </Button>
                </Space>
              )}
            </Form.List>
            <Form.Item
              name="attributeless"
              label="是否为无属性商品（例如纯礼盒/消磁碗，不需要五行测算推荐）"
              valuePropName="checked"
            >
              <Switch checkedChildren="无属性" unCheckedChildren="需配置五行" />
            </Form.Item>
          </>
        )}

        <Form.Item
          name="push_to_shopify"
          label="保存后自动一键推送到 Shopify"
          valuePropName="checked"
          extra="开启后由后台队列自动同步商品内容、图片与规格到 Shopify，无需手动重复录入。"
        >
          <Switch checkedChildren="自动推送" unCheckedChildren="仅存本地" />
        </Form.Item>
      </Form>
    </Drawer>
  );
}

export function CatalogPanel({
  revision,
  onAction,
  onComposition,
  onOperation,
}: {
  revision: number;
  onAction: (action: GovernanceAction) => void;
  onComposition?: (productId: number) => void;
  onOperation: (operation: string) => void;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [categories, setCategories] = useState<Category[]>([]);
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
  const [productEditor, setProductEditor] = useState<{ open: boolean; existing?: Detail }>({ open: false });

  useEffect(() => {
    let current = true;
    const query = new URLSearchParams({ search, pending: String(pending) });
    if (before !== undefined) query.set("before", String(before));
    api<Catalog>(`/products?${query}`)
      .then((data) => {
        if (current) {
          setCatalog(data);
          setError("");
        }
      })
      .catch((failure) => {
        if (current) setError(errorText(failure));
      });
    api<Category[]>("/products/categories")
      .then((list) => {
        if (current) setCategories(list);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [revision, before, search, pending]);

  useEffect(() => {
    let current = true;
    if (productId !== undefined) {
      api<Detail>(`/products/${productId}`)
        .then((data) => {
          if (current) {
            setProduct(data);
            setDetailError("");
          }
        })
        .catch((failure) => {
          if (current) setDetailError(errorText(failure));
        });
    }
    return () => {
      current = false;
    };
  }, [productId, revision]);

  function openPrice(rows: Draft[], asBatch: boolean) {
    setEditing(rows.map((row) => ({ ...row })));
    setBulk(asBatch);
    setReview(undefined);
    setConfirmed(false);
    setPreviewError("");
  }

  function changes(rows: Draft[]) {
    return rows.map(({ variant, value }) => ({ variant_id: variant.id, version: variant.version, price_minor: value }));
  }

  async function preview() {
    if (!editing?.length) return;
    setBusy(true);
    setPreviewError("");
    try {
      const result = await api<{ items: PriceReview[] }>("/products/prices/preview", { changes: changes(editing), bulk });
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
    const submitted = new Set(editing.map((row) => row.variant.id));
    onAction({
      title: bulk ? "提交批量改价" : "确认改价",
      path: "/products/prices",
      schedule: true,
      fields: { changes: changes(editing), bulk, confirm_missing_cost: confirmed },
      onSuccess: bulk ? () => setDrafts((items) => items.filter((row) => !submitted.has(row.variant.id))) : undefined,
      preview: (
        <List
          size="small"
          dataSource={review}
          renderItem={(row) => (
            <List.Item>
              {row.sku} · {cash(row.price_minor)} → {cash(row.new_price_minor)}
              {row.needs_confirmation && " · 已确认成本缺失"}
            </List.Item>
          )}
        />
      ),
    });
    setEditing(undefined);
  }

  const needsConfirmation = review?.some((row) => row.needs_confirmation);
  return (
    <Space direction="vertical" size="middle" className="full-width">
      {error && <Alert type="error" showIcon message={error} />}
      <div className="toolbar-bar">
        <Space wrap>
          {catalog?.can_write && (
            <Button type="primary" onClick={() => setProductEditor({ open: true })}>
              ＋ 新建商品并推到 Shopify
            </Button>
          )}
          <Input.Search
            placeholder="搜索作品编码或商品标题"
            allowClear
            style={{ width: 240 }}
            onSearch={(value) => {
              setBefore(undefined);
              setSearch(value);
            }}
          />
          <Checkbox
            checked={pending}
            onChange={(event) => {
              setBefore(undefined);
              setPending(event.target.checked);
            }}
          >
            仅看待录构成
          </Checkbox>
          {drafts.length > 0 && <Button onClick={() => openPrice(drafts, true)}>批量改价（{drafts.length}）</Button>}
        </Space>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          共 {catalog?.items.length ?? 0} 件商品
        </Typography.Text>
      </div>

      <Table
        rowKey="id"
        dataSource={catalog?.items ?? []}
        loading={!catalog && !error}
        pagination={false}
        scroll={{ x: 970 }}
        size="middle"
        columns={[
          {
            title: "商品",
            render: (_, row) => (
              <Space>
                {imageUrl(row.image_url) && (
                  <Image
                    width={48}
                    height={48}
                    style={{ objectFit: "cover", borderRadius: 6 }}
                    src={imageUrl(row.image_url)}
                    alt=""
                    preview={false}
                  />
                )}
                <Button
                  type="link"
                  style={{ paddingInline: 0 }}
                  onClick={() => {
                    setProduct(undefined);
                    setDetailError("");
                    setProductId(row.id);
                  }}
                >
                  <strong>{row.title || row.product_code}</strong>{" "}
                  {row.title && <Typography.Text type="secondary">{row.product_code}</Typography.Text>}
                </Button>
              </Space>
            ),
          },
          { title: "品类", render: (_, row) => row.category ?? "—" },
          {
            title: "五行构成",
            render: (_, row) => (
              <Tag color={row.composition_status === "stale" ? "warning" : row.composition_status === "recorded" ? "success" : undefined}>
                {composition[row.composition_status]}
              </Tag>
            ),
          },
          {
            title: "展示属性",
            render: (_, row) =>
              row.display_attributes.length
                ? row.display_attributes.map((name, i) => (
                    <Tag color={i === 0 ? "default" : undefined} key={name}>
                      {name}
                    </Tag>
                  ))
                : "—",
          },
          {
            title: "价格",
            render: (_, row) =>
              row.min_price !== row.max_price
                ? `${cash(row.min_price, row.currency)} – ${cash(row.max_price, row.currency)}`
                : cash(row.min_price, row.currency),
          },
          { title: "可售数量", dataIndex: "available", render: visible },
          {
            title: "上架状态",
            render: (_, row) => <Tag color={row.published ? "success" : undefined}>{row.published ? "已上架" : "草稿/未上架"}</Tag>,
          },
          {
            title: "Shopify 同步",
            render: (_, row) =>
              row.has_drift ? (
                <Tag color="warning">状态不一致</Tag>
              ) : row.shopify_product_id ? (
                <Tag color="success">已同步</Tag>
              ) : (
                <Tag>待同步</Tag>
              ),
          },
        ]}
      />
      <Space>
        {before !== undefined && <Button onClick={() => setBefore(undefined)}>返回首页</Button>}
        {catalog?.before != null && <Button onClick={() => setBefore(catalog.before!)}>下一页</Button>}
      </Space>

      <Drawer
        open={productId !== undefined}
        onClose={() => setProductId(undefined)}
        title={product?.title || product?.product_code || "商品详情"}
        width={800}
        rootClassName="responsive-drawer"
        extra={
          product?.can_write && (
            <Button type="primary" onClick={() => setProductEditor({ open: true, existing: product })}>
              编辑商品 / 传图
            </Button>
          )
        }
      >
        {detailError && <Alert type="error" showIcon message={detailError} />}
        {product && (
          <Space direction="vertical" size="middle" className="full-width">
            {product.drifts.map((row) => (
              <Alert
                key={row.id}
                type="warning"
                showIcon
                message={`Shopify ${fieldNames[row.field.split(":")[0]] ?? row.field}与后台不一致`}
                description={`Orfate 后台记录：${visible(row.expected)} ｜ Shopify 当前值：${visible(row.observed)}`}
                action={
                  product.can_write &&
                  !row.field.startsWith("checkout_inventory:") && (
                    <Space direction="vertical">
                      <Button
                        size="small"
                        onClick={() =>
                          onAction({
                            title: "以 Shopify 当前值为准（对齐后台记录）",
                            path: `/products/${product.id}/drift/${row.id}`,
                            fields: { resolution: "accept" },
                          })
                        }
                      >
                        接受 Shopify 现值
                      </Button>
                      {row.expected != null && (
                        <Button
                          size="small"
                          onClick={() =>
                            onAction({
                              title: "以 Orfate 后台为准写回 Shopify",
                              path: `/products/${product.id}/drift/${row.id}`,
                              fields: { resolution: "restore" },
                            })
                          }
                        >
                          按 Orfate 写回
                        </Button>
                      )}
                    </Space>
                  )
                }
              />
            ))}
            {product.sync.length > 0 && (
              <Space wrap>
                {product.sync.map((row) => (
                  <Tag key={`${row.action}:${row.target}`} color={row.failure ? "error" : "processing"}>
                    {syncActions[row.action] ?? row.action} · {syncStatus[row.batch_status === "held" ? "held" : row.status] ?? row.status}
                    {row.failure === "shopify_price_cost_changed" && " · 成本已变更"}
                  </Tag>
                ))}
              </Space>
            )}
            <Card
              size="small"
              title="商品基础内容与 Shopify 状态"
              extra={
                <Space>
                  {product.shopify_url && (
                    <a href={product.shopify_url} target="_blank" rel="noreferrer">
                      在 Shopify 后台查看
                    </a>
                  )}
                </Space>
              }
            >
              {imageUrl(product.image_url) && (
                <Image width={160} style={{ borderRadius: 6, marginBottom: 12 }} src={imageUrl(product.image_url)} alt={product.title ?? ""} />
              )}
              <Descriptions
                size="small"
                column={2}
                items={[
                  { key: "code", label: "作品编码", children: product.product_code },
                  { key: "category", label: "品类", children: product.category ?? "—" },
                  { key: "local", label: "Orfate 上架状态", children: product.published ? "已上架" : "未上架" },
                  { key: "remote", label: "Shopify 商品状态", children: productStatus[product.shopify_status ?? ""] ?? (product.shopify_product_id ? "已同步" : "等待首次同步") },
                ]}
              />
              {product.description && <Typography.Paragraph style={{ marginTop: 10 }}>{product.description}</Typography.Paragraph>}
              {product.can_write && (
                <Space wrap style={{ marginTop: 8 }}>
                  <Button
                    type="primary"
                    disabled={!product.published && (product.composition_status === "pending" || !product.shopify_product_id)}
                    onClick={() =>
                      onAction({
                        title: product.published ? "下架商品" : "上架商品",
                        path: `/products/${product.id}/publication`,
                        fields: { version: product.version, published: !product.published },
                        schedule: true,
                      })
                    }
                  >
                    {product.published ? "下架商品" : "上架到店铺"}
                  </Button>
                  {!product.published && product.composition_status === "pending" && (
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      提示：请先在「产品构成工作台」完成五行构成，或标记为无属性后再上架。
                    </Typography.Text>
                  )}
                </Space>
              )}
            </Card>
            <Card
              size="small"
              title="五行产品构成"
              extra={
                onComposition &&
                !product.attributeless && (
                  <Button type="link" onClick={() => onComposition(product.id)}>
                    打开构成工作台 →
                  </Button>
                )
              }
            >
              <Space wrap>
                <Tag>{composition[product.composition_status]}</Tag>
                {product.display_attributes.map((name) => (
                  <Tag key={name}>{name}</Tag>
                ))}
                {product.computed_at && !product.attributeless && <LocalTime date={product.computed_at} />}
                {product.can_write && (
                  <Button
                    size="small"
                    onClick={() =>
                      onAction({
                        title: product.attributeless ? "取消无属性标记" : "标记为无属性",
                        path: `/products/${product.id}/attributeless`,
                        fields: { version: product.version, attributeless: !product.attributeless },
                      })
                    }
                  >
                    {product.attributeless ? "取消无属性（改为需配五行）" : "标记无属性"}
                  </Button>
                )}
              </Space>
            </Card>
            <Card size="small" title="规格与价格">
              <List
                dataSource={product.variants}
                locale={{ emptyText: "暂无规格。" }}
                renderItem={(variant) => (
                  <List.Item
                    actions={
                      product.can_write
                        ? [
                            <Button key="price" size="small" onClick={() => openPrice([{ variant, value: variant.price_minor }], false)}>
                              改价
                            </Button>,
                            <Button
                              key="bulk"
                              size="small"
                              disabled={drafts.length >= 100 || drafts.some((row) => row.variant.id === variant.id)}
                              onClick={() => setDrafts((rows) => [...rows, { variant, value: variant.price_minor }])}
                            >
                              加入批量
                            </Button>,
                          ]
                        : []
                    }
                  >
                    <List.Item.Meta
                      title={variant.title || variant.sku}
                      description={`SKU ${variant.sku} · 售价 ${cash(variant.price_minor, variant.currency)} · Shopify 可售 ${visible(variant.shopify_available)} · 后台可售 ${visible(variant.available_quantity)}`}
                    />
                  </List.Item>
                )}
              />
            </Card>
            <Card size="small" title="成品批次与成本">
              <List
                dataSource={product.batches}
                locale={{ emptyText: "暂无成品批次。" }}
                renderItem={(batch) => (
                  <List.Item>
                    <List.Item.Meta
                      title={batch.batch_no}
                      description={
                        <Space wrap>
                          <LocalTime date={batch.stocked_at} />
                          数量 {batch.quantity}
                          {Object.hasOwn(batch, "production_cost_minor") && `成本 ${cash(batch.production_cost_minor, batch.currency)}`}
                        </Space>
                      }
                    />
                  </List.Item>
                )}
              />
            </Card>
            <Card size="small" title="变更历史">
              <List
                dataSource={product.history}
                locale={{ emptyText: "暂无变更记录。" }}
                renderItem={(row) => (
                  <List.Item>
                    <List.Item.Meta
                      title={
                        <Space wrap>
                          {fieldNames[row.field_name] ?? row.field_name}
                          {product.can_write && (
                            <Button size="small" type="link" onClick={() => onOperation(row.operation_no)}>
                              查看操作
                            </Button>
                          )}
                        </Space>
                      }
                      description={
                        <Space wrap>
                          <LocalTime date={row.occurred_at} />
                          {visible(row.old_value)} → {visible(row.new_value)}
                          {row.reason}
                        </Space>
                      }
                    />
                  </List.Item>
                )}
              />
            </Card>
            {drafts.length > 0 && <Button onClick={() => openPrice(drafts, true)}>查看批量改价（{drafts.length}）</Button>}
          </Space>
        )}
      </Drawer>

      <Modal
        open={!!editing}
        onCancel={() => setEditing(undefined)}
        title={bulk ? "批量改价预览" : "改价预览"}
        footer={
          <Space>
            <Button onClick={() => setEditing(undefined)}>取消</Button>
            <Button
              type="primary"
              loading={busy}
              disabled={
                !editing?.length ||
                editing.some((row) => row.value == null || row.value <= 0) ||
                !!review?.some((row) => row.blocked) ||
                (!!needsConfirmation && !confirmed)
              }
              onClick={review ? submitPrice : preview}
            >
              {review ? "继续确认" : "检查毛利保护"}
            </Button>
          </Space>
        }
      >
        {previewError && <Alert type="error" message={previewError} />}
        <List
          size="small"
          dataSource={editing}
          renderItem={(row, index) => (
            <List.Item
              actions={
                bulk
                  ? [
                      <Button
                        key="remove"
                        type="link"
                        onClick={() => {
                          setDrafts((items) => items.filter((item) => item.variant.id !== row.variant.id));
                          setEditing((items) => items?.filter((item) => item.variant.id !== row.variant.id));
                          setReview(undefined);
                        }}
                      >
                        移除
                      </Button>,
                    ]
                  : []
              }
            >
              <List.Item.Meta title={row.variant.sku} description={`当前 ${cash(row.variant.price_minor, row.variant.currency)}`} />
              <InputNumber
                aria-label={`${row.variant.sku} 新价格（USD）`}
                prefix="$"
                min={0.01}
                max={10 ** 9}
                precision={2}
                value={row.value === null ? null : row.value / 100}
                onChange={(value) => {
                  setEditing((items) =>
                    items?.map((item, i) => (i !== index ? item : { ...item, value: value == null ? null : Math.round(value * 100) })),
                  );
                  setReview(undefined);
                }}
              />
            </List.Item>
          )}
        />
        {review && (
          <List
            size="small"
            dataSource={review}
            renderItem={(row) => (
              <List.Item>
                <Space wrap>
                  {row.sku}
                  {row.blocked ? <Tag color="error">低于毛利底线</Tag> : <Tag color="success">通过已知成本检查</Tag>}
                  {row.needs_confirmation && <Tag color="warning">在库成本不完整</Tag>}
                  {row.retry_sync && <Tag>重新同步</Tag>}
                  {row.highest_cost_minor !== undefined && `最高成本 ${cash(row.highest_cost_minor)}`}
                  {row.gross_margin != null && `毛利率 ${Number(row.gross_margin).toFixed(2)}%`}
                </Space>
              </List.Item>
            )}
          />
        )}
        {needsConfirmation && (
          <Checkbox checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)}>
            我已核对成本缺失情况，确认继续改价
          </Checkbox>
        )}
      </Modal>

      {productEditor.open && (
        <ProductEditorDrawer
          existing={productEditor.existing}
          categories={categories}
          close={() => setProductEditor({ open: false })}
          onAction={onAction}
        />
      )}
    </Space>
  );
}
