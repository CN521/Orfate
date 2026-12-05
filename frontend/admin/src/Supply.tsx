import { useEffect, useState } from "react";
import {
  Alert, App, Button, Card, Descriptions, Divider, Drawer, Empty, Form, Input,
  InputNumber, List, Modal, Progress, Select, Space, Switch, Tabs, Tag, Typography,
} from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { errorText } from "./messages";

type Row = Record<string, any>;
type LibraryProps = {
  revision: number;
  onAction: (action: GovernanceAction) => void;
  canIssueIntake?: boolean;
  onRequestIntakeToken?: () => void;
};
type ProcurementProps = { revision: number; onAction: (action: GovernanceAction) => void };

const library = "/library";
const procurement = "/procurement";
const elements = { wood: "木", fire: "火", earth: "土", metal: "金", water: "水" } as const;
type ElementKey = keyof typeof elements;
const elementColors: Record<ElementKey, string> = {
  wood: "#4A6741",
  fire: "#8B3A2A",
  earth: "#8B7355",
  metal: "#6B6D6E",
  water: "#1F2B35",
};
const dimLabels: Record<string, string> = {
  color: "颜色",
  material: "材质",
  craft: "工艺",
  shape: "造型",
  origin: "来源",
};
const tagDimOptions = [
  { value: "material", label: "材质（如月光石、黑曜石、纯银）" },
  { value: "craft", label: "工艺（如磨砂、抛光、雕刻）" },
  { value: "shape", label: "造型（如圆珠、桶珠、平安扣）" },
  { value: "origin", label: "来源（如天然矿石、植物木料）" },
];
const allDimOptions = [
  { value: "color", label: "颜色（引用色号库）" },
  { value: "material", label: "材质（引用材质标签）" },
  { value: "craft", label: "工艺（引用工艺标签）" },
  { value: "shape", label: "造型（引用造型标签）" },
  { value: "origin", label: "来源（引用来源标签）" },
];
const dimKeyFromLabel = (raw: string) =>
  Object.entries(dimLabels).find(([key, zh]) => key === raw || zh === raw)?.[0] ?? raw;
const dimDisplay = (raw: string) => dimLabels[dimKeyFromLabel(raw)] ?? raw;

const categories = {
  swatches: "色号库",
  tags: "标签库",
  components: "配件设计",
  materials: "配件库存",
  presets: "预设库",
};
const statuses: Record<string, string> = {
  draft: "草稿",
  ordered: "已下单",
  partial: "部分到货",
  received: "已到货",
  cancelled: "已取消",
};
const statusTagColors: Record<string, string> = {
  draft: "default",
  ordered: "processing",
  partial: "warning",
  received: "success",
  cancelled: "error",
};

const show = (value: unknown) =>
  value == null || value === ""
    ? "—"
    : typeof value === "object"
      ? Object.entries(value as Row)
          .map(([k, v]) => `${k === "size" ? "规格/尺寸" : k}: ${v}`)
          .join(" · ")
      : String(value);

const formatMoney = (minor?: number | null, currency = "USD") => {
  if (minor == null) return "—";
  return `${(minor / 100).toFixed(2)} ${currency}`;
};

const opts = (rows: Row[], label: (item: Row) => string) =>
  rows.map((item) => ({ value: item.id, label: label(item) }));

const independent = <T,>(
  promise: Promise<T>,
  assign: (value: T) => void,
  failed: (error: string) => void,
) => promise.then(assign).catch((failure) => failed(errorText(failure)));

function Vector({ values }: { values: Row }) {
  return (
    <div className="element-bars">
      {(Object.entries(elements) as [ElementKey, string][]).map(
        ([key, label]) =>
          values[key] != null && (
            <div key={key} className="element-bar-row">
              <span className={`element-dot ${key}`}>{label}</span>
              <Progress
                percent={Number(values[key])}
                size="small"
                showInfo={false}
                strokeColor={elementColors[key]}
                trailColor="#E9E4DA"
              />
              <span>{Number(values[key]).toFixed(1)}%</span>
            </div>
          ),
      )}
    </div>
  );
}

/* ==================== 配件库可视化表单抽屉 ==================== */

function TagDrawer({
  row,
  close,
  onAction,
}: {
  row?: Row;
  close: () => void;
  onAction: LibraryProps["onAction"];
}) {
  const [form] = Form.useForm();
  const comp = Form.useWatch("composition", form) as Record<ElementKey, number> | undefined;
  const total = comp
    ? (Object.keys(elements) as ElementKey[]).reduce((sum, key) => sum + Number(comp[key] || 0), 0)
    : 100;
  const validTotal = Math.abs(total - 100) <= 0.01;

  function applyQuick(target?: ElementKey) {
    if (!target) {
      form.setFieldValue("composition", { wood: 20, fire: 20, earth: 20, metal: 20, water: 20 });
      return;
    }
    form.setFieldValue("composition", {
      wood: target === "wood" ? 100 : 0,
      fire: target === "fire" ? 100 : 0,
      earth: target === "earth" ? 100 : 0,
      metal: target === "metal" ? 100 : 0,
      water: target === "water" ? 100 : 0,
    });
  }

  return (
    <Drawer
      title={row ? `编辑标签 · ${row.name}` : "新建属性标签"}
      width={540}
      open
      onClose={close}
      extra={
        <Button type="primary" disabled={!validTotal} onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        标签用来描述除「颜色」外的材质、工艺、造型或来源属性。五行占比相加需等于 100%。
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          dimension: row ? dimKeyFromLabel(row.dimension) : "material",
          name: row?.name ?? "",
          rationale: row?.rationale ?? "",
          composition: row?.composition
            ? Object.fromEntries(
                (Object.keys(elements) as ElementKey[]).map((k) => [k, Number(row.composition[k] ?? 0)]),
              )
            : { wood: 0, fire: 0, earth: 0, metal: 100, water: 0 },
        }}
        onFinish={(values) => {
          const payload: Row = {
            dimension: values.dimension,
            name: values.name.trim(),
            composition: Object.fromEntries(
              (Object.keys(elements) as ElementKey[]).map((k) => [k, Number(values.composition?.[k] ?? 0)]),
            ),
            rationale: (values.rationale ?? "").trim(),
            ...(row ? { version: row.version } : {}),
          };
          onAction({
            title: row ? `确认更新标签「${payload.name}」` : `确认新建标签「${payload.name}」`,
            path: library + "/tags" + (row ? "/" + row.id : ""),
            fields: payload,
            preview: (
              <Space direction="vertical" className="full-width">
                <Descriptions
                  size="small"
                  column={1}
                  items={[
                    { key: "dim", label: "维度", children: dimDisplay(payload.dimension) },
                    { key: "name", label: "名称", children: payload.name },
                    { key: "rationale", label: "依据说明", children: payload.rationale || "—" },
                  ]}
                />
                <Vector values={payload.composition} />
              </Space>
            ),
          });
        }}
      >
        <Form.Item name="dimension" label="属性维度" rules={[{ required: true, message: "请选择属性维度" }]}>
          <Select options={tagDimOptions} disabled={!!row} />
        </Form.Item>
        <Form.Item name="name" label="标签名称" rules={[{ required: true, message: "请输入标签名称" }]}>
          <Input placeholder="例如：天然白月光石、925纯银、磨砂工艺" maxLength={100} />
        </Form.Item>
        <Form.Item label="五行属性占比（合计必须为 100%）" required>
          <Space wrap style={{ marginBottom: 10 }}>
            {(Object.entries(elements) as [ElementKey, string][]).map(([k, label]) => (
              <Button key={k} size="small" onClick={() => applyQuick(k)}>
                纯{label} 100%
              </Button>
            ))}
            <Button size="small" onClick={() => applyQuick(undefined)}>
              五行均分
            </Button>
          </Space>
          <div className="element-grid">
            {(Object.entries(elements) as [ElementKey, string][]).map(([k, label]) => (
              <Form.Item
                key={k}
                name={["composition", k]}
                label={
                  <Space size={4}>
                    <span className={`element-dot ${k}`}>{label}</span>
                    <span>%</span>
                  </Space>
                }
                style={{ marginBottom: 6 }}
              >
                <InputNumber min={0} max={100} precision={2} style={{ width: "100%" }} />
              </Form.Item>
            ))}
          </div>
          <Alert
            style={{ marginTop: 8 }}
            type={validTotal ? "success" : "warning"}
            showIcon
            message={
              validTotal
                ? `当前合计：${total.toFixed(2)}%（符合要求）`
                : `当前合计：${total.toFixed(2)}%，请调整至恰好 100%`
            }
          />
        </Form.Item>
        <Form.Item name="rationale" label="五行归属说明（选填）">
          <Input.TextArea rows={3} placeholder="说明该材质或工艺为何归属上述五行比例，便于后续复核。" maxLength={1000} />
        </Form.Item>
      </Form>
    </Drawer>
  );
}

function ComponentDrawer({
  row,
  swatches,
  tags,
  close,
  onAction,
}: {
  row?: Row;
  swatches: Row[];
  tags: Row[];
  close: () => void;
  onAction: LibraryProps["onAction"];
}) {
  const [form] = Form.useForm();
  const initialRefs = row?.dimension_refs
    ? Object.entries(row.dimension_refs as Record<string, [string, number][]>).flatMap(([dim, entries]) =>
        entries.map(([ref, weight]) => ({ dimension: dimKeyFromLabel(dim), ref: String(ref), weight: Number(weight) })),
      )
    : [{ dimension: "material", ref: undefined as string | undefined, weight: 100 }];

  const refsWatch = (Form.useWatch("refs", form) as { dimension?: string; ref?: string; weight?: number }[]) ?? [];

  function optionsForDim(dim?: string) {
    if (!dim) return [];
    if (dim === "color") {
      return swatches.map((s) => ({ value: String(s.swatch_no), label: `色号 ${s.swatch_no}` }));
    }
    return tags
      .filter((t) => dimKeyFromLabel(t.dimension) === dim)
      .map((t) => ({ value: String(t.id), label: `${t.name}（#${t.id}）` }));
  }

  return (
    <Drawer
      title={row ? `编辑配件设计 · ${row.name}` : "新建配件设计"}
      width={600}
      open
      onClose={close}
      extra={
        <Button type="primary" onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        配件设计用于定义一颗珠子、隔片或吊坠的材质、颜色等属性引用。可按维度添加一条或多条属性并设定相对权重。
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          name: row?.name ?? "",
          description: row?.description ?? "",
          disabled: !!row?.disabled,
          photo_files: (row?.photo_files ?? []).map(String),
          refs: initialRefs,
        }}
        onFinish={(values) => {
          const grouped: Record<string, { ref: string; weight: number }[]> = {};
          for (const item of values.refs ?? []) {
            if (!item?.dimension || !item?.ref) continue;
            grouped[item.dimension] ??= [];
            grouped[item.dimension].push({ ref: String(item.ref), weight: Number(item.weight || 100) });
          }
          const payload: Row = {
            name: values.name.trim(),
            description: (values.description ?? "").trim(),
            dimension_refs: grouped,
            photo_files: (values.photo_files ?? []).map(Number).filter((n: number) => Number.isInteger(n) && n > 0),
            disabled: !!values.disabled,
            ...(row ? { version: row.version } : {}),
          };
          onAction({
            title: row ? `确认更新配件「${payload.name}」` : `确认新建配件「${payload.name}」`,
            path: library + "/components" + (row ? "/" + row.id : ""),
            fields: payload,
            preview: (
              <Descriptions
                size="small"
                column={1}
                items={[
                  { key: "name", label: "配件名称", children: payload.name },
                  { key: "desc", label: "说明", children: payload.description || "—" },
                  {
                    key: "refs",
                    label: "属性维度引用",
                    children: Object.entries(grouped)
                      .map(([dim, list]) => `${dimDisplay(dim)}：${list.map((x) => `${x.ref}（权重 ${x.weight}）`).join("、")}`)
                      .join("；"),
                  },
                  { key: "disabled", label: "状态", children: payload.disabled ? "已停用" : "启用中" },
                ]}
              />
            ),
          });
        }}
      >
        <Form.Item name="name" label="配件名称" rules={[{ required: true, message: "请输入配件名称" }]}>
          <Input placeholder="例如：白月光石圆珠 8mm、925纯银莲花隔珠" maxLength={120} />
        </Form.Item>
        <Form.Item name="description" label="配件说明（选填）">
          <Input.TextArea rows={2} placeholder="记录产地、外观特征或使用说明" maxLength={1200} />
        </Form.Item>
        <Divider orientation="left" plain>
          绑定五行属性维度（至少选 1 项）
        </Divider>
        <Form.List
          name="refs"
          rules={[
            {
              validator: async (_, list) => {
                if (!list || list.length < 1) throw new Error("请至少绑定一项属性维度。");
              },
            },
          ]}
        >
          {(fields, { add, remove }, { errors }) => (
            <Space direction="vertical" className="full-width">
              {fields.map((field, index) => {
                const currentDim = refsWatch[index]?.dimension;
                const refOpts = optionsForDim(currentDim);
                return (
                  <Card
                    key={field.key}
                    size="small"
                    title={`属性项 #${index + 1}`}
                    extra={fields.length > 1 && <Button type="link" danger size="small" onClick={() => remove(field.name)}>移除</Button>}
                  >
                    <Space wrap className="full-width" align="start">
                      <Form.Item
                        name={[field.name, "dimension"]}
                        label="维度"
                        rules={[{ required: true, message: "选维度" }]}
                        style={{ minWidth: 165, marginBottom: 4 }}
                      >
                        <Select
                          options={allDimOptions}
                          onChange={() => form.setFieldValue(["refs", field.name, "ref"], undefined)}
                        />
                      </Form.Item>
                      <Form.Item
                        name={[field.name, "ref"]}
                        label={currentDim === "color" ? "选择色号" : "选择标签"}
                        rules={[{ required: true, message: "请选择对应项" }]}
                        style={{ minWidth: 210, marginBottom: 4 }}
                      >
                        <Select
                          showSearch
                          optionFilterProp="label"
                          placeholder={
                            refOpts.length
                              ? "请选择"
                              : currentDim === "color"
                                ? "暂无色号（请先色卡测色）"
                                : "该维度暂无标签，请先去标签库新建"
                          }
                          options={refOpts}
                        />
                      </Form.Item>
                      <Form.Item
                        name={[field.name, "weight"]}
                        label="相对权重"
                        rules={[{ required: true, message: "填权重" }]}
                        style={{ width: 100, marginBottom: 4 }}
                      >
                        <InputNumber min={0.01} style={{ width: "100%" }} />
                      </Form.Item>
                    </Space>
                  </Card>
                );
              })}
              <Form.ErrorList errors={errors} />
              <Button type="dashed" onClick={() => add({ dimension: "material", ref: undefined, weight: 100 })}>
                ＋ 添加一条属性维度
              </Button>
            </Space>
          )}
        </Form.List>
        <Divider />
        <Form.Item name="photo_files" label="关联照片编号（选填，由本地录入工具生成）">
          <Select mode="tags" tokenSeparators={[",", " "]} placeholder="无则留空" />
        </Form.Item>
        {row && (
          <Form.Item name="disabled" label="停用此配件" valuePropName="checked">
            <Switch checkedChildren="已停用" unCheckedChildren="启用中" />
          </Form.Item>
        )}
      </Form>
    </Drawer>
  );
}

function MaterialDrawer({
  row,
  components,
  defaultComponentId,
  close,
  onAction,
}: {
  row?: Row;
  components: Row[];
  defaultComponentId?: number;
  close: () => void;
  onAction: LibraryProps["onAction"];
}) {
  const [form] = Form.useForm();
  const initialSpecPairs = row?.specification
    ? Object.entries(row.specification as Record<string, string>)
        .filter(([k]) => k !== "size")
        .map(([key, value]) => ({ key, value: String(value) }))
    : [];

  return (
    <Drawer
      title={row ? `编辑配件库存规格 · #${row.id}` : "新建配件库存规格"}
      width={520}
      open
      onClose={close}
      extra={
        <Button type="primary" onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        为某个「配件设计」建立具体尺寸/规格的库存档案（例如：8mm 圆珠、10mm 圆珠），用于后续采购收货与生产扣料。
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          component_id: row?.component_id ?? defaultComponentId,
          size: row?.specification?.size ?? "",
          unit: row?.unit ?? "颗",
          warning_quantity: row?.warning_quantity != null ? Number(row.warning_quantity) : null,
          extra_specs: initialSpecPairs,
        }}
        onFinish={(values) => {
          const spec: Record<string, string> = {};
          if (values.size?.trim()) spec.size = values.size.trim();
          for (const pair of values.extra_specs ?? []) {
            if (pair?.key?.trim() && pair?.value?.trim()) spec[pair.key.trim()] = pair.value.trim();
          }
          if (!Object.keys(spec).length) spec.size = "标准";
          const payload: Row = {
            component_id: Number(values.component_id),
            unit: values.unit.trim(),
            specification: spec,
            warning_quantity: values.warning_quantity ?? null,
            ...(row ? { version: row.version } : {}),
          };
          const compName = components.find((c) => c.id === payload.component_id)?.name ?? `#${payload.component_id}`;
          onAction({
            title: row ? `确认更新规格 #${row.id}` : `确认新建配件规格 · ${compName}`,
            path: library + "/materials" + (row ? "/" + row.id : ""),
            fields: payload,
            preview: (
              <Descriptions
                size="small"
                column={1}
                items={[
                  { key: "comp", label: "所属配件", children: compName },
                  { key: "spec", label: "规格参数", children: show(payload.specification) },
                  { key: "unit", label: "计量单位", children: payload.unit },
                  { key: "warn", label: "低库存预警线", children: payload.warning_quantity ?? "不设预警" },
                ]}
              />
            ),
          });
        }}
      >
        <Form.Item name="component_id" label="所属配件设计" rules={[{ required: true, message: "请选择所属配件" }]}>
          <Select
            showSearch
            optionFilterProp="label"
            disabled={!!row}
            placeholder={components.length ? "选择配件设计" : "请先去「配件设计」新建配件"}
            options={components.map((c) => ({ value: c.id, label: `${c.name}（${c.component_no}）` }))}
          />
        </Form.Item>
        <Form.Item name="size" label="主要尺寸 / 规格" rules={[{ required: true, message: "请填写尺寸或规格" }]}>
          <Input placeholder="例如：8mm、10mm、12x8mm 桶珠" maxLength={120} />
        </Form.Item>
        <Space wrap className="full-width">
          <Form.Item name="unit" label="计量单位" rules={[{ required: true, message: "请填写单位" }]} style={{ width: 160 }}>
            <Select
              options={[
                { value: "颗", label: "颗" },
                { value: "件", label: "件" },
                { value: "条", label: "条" },
                { value: "串", label: "串" },
                { value: "克", label: "克" },
              ]}
            />
          </Form.Item>
          <Form.Item name="warning_quantity" label="低库存预警线（选填）" style={{ width: 200 }}>
            <InputNumber min={0} style={{ width: "100%" }} placeholder="低于此数量触发提醒" />
          </Form.Item>
        </Space>
        <Form.List name="extra_specs">
          {(fields, { add, remove }) => (
            <Space direction="vertical" className="full-width">
              {fields.map((field) => (
                <Space key={field.key} align="baseline">
                  <Form.Item name={[field.name, "key"]} rules={[{ required: true, message: "属性名" }]}>
                    <Input placeholder="补充参数名（如 孔径）" />
                  </Form.Item>
                  <Form.Item name={[field.name, "value"]} rules={[{ required: true, message: "参数值" }]}>
                    <Input placeholder="参数值（如 1.0mm）" />
                  </Form.Item>
                  <Button type="link" danger onClick={() => remove(field.name)}>
                    删除
                  </Button>
                </Space>
              ))}
              <Button type="dashed" size="small" onClick={() => add({ key: "", value: "" })}>
                ＋ 添加补充规格项（选填）
              </Button>
            </Space>
          )}
        </Form.List>
      </Form>
    </Drawer>
  );
}

function PresetDrawer({
  row,
  close,
  onAction,
}: {
  row?: Row;
  close: () => void;
  onAction: LibraryProps["onAction"];
}) {
  const [form] = Form.useForm();
  const initialSlots = row?.slots
    ? (row.slots as Row[]).map((s) => ({
        slot: s.slot,
        share: Number(s.share),
        dims: Object.fromEntries(
          Object.entries((s.dims ?? {}) as Record<string, number>).map(([k, v]) => [dimKeyFromLabel(k), Number(v)]),
        ),
      }))
    : [{ slot: "主珠", share: 80, dims: { color: 60, material: 40 } }, { slot: "隔珠", share: 20, dims: { material: 100 } }];

  return (
    <Drawer
      title={row ? `编辑预设模板 · ${row.name}` : "新建预设模板"}
      width={600}
      open
      onClose={close}
      extra={
        <Button type="primary" onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        预设模板可一键套用到「产品构成工作台」，快速填充常用的部件位名称、部件占比和各维度权重（如经典单圈手串模板）。
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ name: row?.name ?? "", slots: initialSlots }}
        onFinish={(values) => {
          const slots = (values.slots ?? []).map((s: Row) => {
            const dims = Object.fromEntries(
              Object.entries((s.dims ?? {}) as Record<string, number | null | undefined>)
                .filter(([, v]) => v != null && Number(v) > 0)
                .map(([k, v]) => [k, Number(v)]),
            );
            return { slot: String(s.slot).trim(), share: Number(s.share), dims };
          });
          const payload: Row = {
            name: values.name.trim(),
            slots,
            ...(row ? { version: row.version } : {}),
          };
          onAction({
            title: row ? `确认更新预设「${payload.name}」` : `确认新建预设「${payload.name}」`,
            path: library + "/presets" + (row ? "/" + row.id : ""),
            fields: payload,
            preview: (
              <List
                size="small"
                dataSource={slots}
                renderItem={(s: Row) => (
                  <List.Item>
                    <strong>{s.slot}</strong> · 部件权重 {s.share} · 维度：
                    {Object.entries(s.dims as Record<string, number>)
                      .map(([k, v]) => `${dimDisplay(k)} ${v}`)
                      .join(" / ")}
                  </List.Item>
                )}
              />
            ),
          });
        }}
      >
        <Form.Item name="name" label="预设模板名称" rules={[{ required: true, message: "请输入模板名称" }]}>
          <Input placeholder="例如：经典单圈主珠+隔珠手串" maxLength={100} />
        </Form.Item>
        <Form.List name="slots">
          {(fields, { add, remove }) => (
            <Space direction="vertical" className="full-width">
              {fields.map((field, index) => (
                <Card
                  key={field.key}
                  size="small"
                  title={`部件位 #${index + 1}`}
                  extra={fields.length > 1 && <Button type="link" danger size="small" onClick={() => remove(field.name)}>移除</Button>}
                >
                  <Space wrap>
                    <Form.Item name={[field.name, "slot"]} label="部件位名称" rules={[{ required: true }]}>
                      <Input placeholder="主珠 / 隔珠 / 吊坠" style={{ width: 180 }} />
                    </Form.Item>
                    <Form.Item name={[field.name, "share"]} label="部件权重" rules={[{ required: true }]}>
                      <InputNumber min={0.01} style={{ width: 120 }} />
                    </Form.Item>
                  </Space>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    该部件位各维度相对权重（留空或填 0 表示不参与计算）：
                  </Typography.Text>
                  <div className="element-grid" style={{ marginTop: 6 }}>
                    {Object.entries(dimLabels).map(([k, zh]) => (
                      <Form.Item key={k} name={[field.name, "dims", k]} label={zh} style={{ marginBottom: 4 }}>
                        <InputNumber min={0} max={100} style={{ width: "100%" }} placeholder="0" />
                      </Form.Item>
                    ))}
                  </div>
                </Card>
              ))}
              <Button type="dashed" onClick={() => add({ slot: `部件 ${fields.length + 1}`, share: 10, dims: { material: 100 } })}>
                ＋ 添加部件位
              </Button>
            </Space>
          )}
        </Form.List>
      </Form>
    </Drawer>
  );
}

function SpotSettingsDrawer({
  current,
  close,
  onAction,
}: {
  current: { threshold: number; reminder_days: number | null };
  close: () => void;
  onAction: LibraryProps["onAction"];
}) {
  const [form] = Form.useForm();
  return (
    <Drawer
      title="抽检色差阈值设置"
      width={440}
      open
      onClose={close}
      extra={
        <Button type="primary" onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={current}
        onFinish={(values) => {
          const payload = {
            threshold: Number(values.threshold),
            reminder_days: values.reminder_days ? Number(values.reminder_days) : null,
          };
          onAction({
            title: "确认更新抽检设置",
            path: library + "/spot-check/settings",
            fields: payload,
            preview: (
              <Descriptions
                size="small"
                column={1}
                items={[
                  { key: "t", label: "CAM16-UCS 色差阈值", children: `${current.threshold} → ${payload.threshold}` },
                  {
                    key: "d",
                    label: "周期提醒（天）",
                    children: `${current.reminder_days ?? "关闭"} → ${payload.reminder_days ?? "关闭"}`,
                  },
                ]}
              />
            ),
          });
        }}
      >
        <Form.Item
          name="threshold"
          label="色差预警阈值（CAM16-UCS）"
          extra="超出该色差值时仅提示建议新建色号，不会阻断收货。"
          rules={[{ required: true }]}
        >
          <InputNumber min={0.1} max={1000} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="reminder_days" label="提醒抽检间隔（天，留空表示关闭）">
          <InputNumber min={1} max={365} precision={0} style={{ width: "100%" }} placeholder="例如：30" />
        </Form.Item>
      </Form>
    </Drawer>
  );
}

function SpotCheckDrawer({
  batch,
  close,
  onAction,
}: {
  batch: Row;
  close: () => void;
  onAction: LibraryProps["onAction"];
}) {
  const [form] = Form.useForm();
  return (
    <Drawer
      title={`批次 #${batch.id} 色差抽检`}
      width={480}
      open
      onClose={close}
      extra={
        <Button type="primary" onClick={() => form.submit()}>
          提交抽检
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        录入本次抽测样本的 CIE XYZ 三刺激值，系统将与原色号基准比对 CAM16-UCS 色差。
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ samples: [{ x: 0, y: 0, z: 0 }] }}
        onFinish={(values) => {
          const samples_xyz = (values.samples ?? []).map((s: Row) => [Number(s.x), Number(s.y), Number(s.z)]);
          onAction({
            title: `确认提交批次 #${batch.id} 抽检`,
            path: `${library}/batches/${batch.id}/spot-check`,
            fields: { version: batch.version, samples_xyz },
            preview: <span>共提交 {samples_xyz.length} 组抽测 XYZ 样本。</span>,
          });
        }}
      >
        <Form.List name="samples">
          {(fields, { add, remove }) => (
            <Space direction="vertical" className="full-width">
              {fields.map((field, index) => (
                <Space key={field.key} align="baseline">
                  <Typography.Text>样本 {index + 1}</Typography.Text>
                  <Form.Item name={[field.name, "x"]} rules={[{ required: true }]} style={{ width: 92 }}>
                    <InputNumber placeholder="X" style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name={[field.name, "y"]} rules={[{ required: true }]} style={{ width: 92 }}>
                    <InputNumber placeholder="Y" style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name={[field.name, "z"]} rules={[{ required: true }]} style={{ width: 92 }}>
                    <InputNumber placeholder="Z" style={{ width: "100%" }} />
                  </Form.Item>
                  {fields.length > 1 && <Button type="link" danger onClick={() => remove(field.name)}>删</Button>}
                </Space>
              ))}
              <Button type="dashed" onClick={() => add({ x: 0, y: 0, z: 0 })}>
                ＋ 添加抽测样本
              </Button>
            </Space>
          )}
        </Form.List>
      </Form>
    </Drawer>
  );
}

/* ==================== 配件库主面板 ==================== */

export function LibraryPanel({ revision, onAction, canIssueIntake, onRequestIntakeToken }: LibraryProps) {
  const { message } = App.useApp();
  const [tab, setTab] = useState<keyof typeof categories>("components");
  const [rows, setRows] = useState<Row[]>([]);
  const [allSwatches, setAllSwatches] = useState<Row[]>([]);
  const [allTags, setAllTags] = useState<Row[]>([]);
  const [allComponents, setAllComponents] = useState<Row[]>([]);
  const [capabilities, setCapabilities] = useState({ write: false, can_set_threshold: false });
  const [error, setError] = useState("");
  const [activeModal, setActiveModal] = useState<{ kind: string; row?: Row }>();
  const [details, setDetails] = useState<{ title: string; rows: Row[]; type: string }>();
  const [materialsFor, setMaterialsFor] = useState<number>();
  const [dimension, setDimension] = useState("");
  const [element, setElement] = useState("");
  const [stock, setStock] = useState("");
  const [disabled, setDisabled] = useState(false);
  const [low, setLow] = useState(false);
  const [before, setBefore] = useState<number>();
  const [spotSettings, setSpotSettings] = useState({ threshold: 5, reminder_days: null as number | null });

  useEffect(() => {
    let live = true;
    const fail = (err: string) => {
      if (live) setError(err);
    };
    setError("");
    void independent(api<typeof capabilities>(library + "/capabilities"), (data) => { if (live) setCapabilities(data); }, fail);
    void independent(api<typeof spotSettings>(library + "/spot-check/settings"), (data) => { if (live) setSpotSettings(data); }, fail);
    void independent(api<Row[]>(library + "/records/swatches"), (items) => { if (live) setAllSwatches(items); }, () => {});
    void independent(api<Row[]>(library + "/records/tags"), (items) => { if (live) setAllTags(items); }, () => {});
    void independent(api<Row[]>(library + "/components?include_disabled=true"), (items) => { if (live) setAllComponents(items); }, () => {});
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
    return () => {
      live = false;
    };
  }, [tab, revision, dimension, element, stock, disabled, low, before, materialsFor]);

  useEffect(() => {
    setActiveModal(undefined);
    setDetails(undefined);
  }, [revision]);

  const showDetail = (path: string, title: string, type: string) =>
    void independent(
      api<Row[]>(library + path),
      (items) => setDetails({ title, rows: items, type }),
      (err) => void message.error(err),
    );

  function versionActions(item: Row) {
    return [
      <Button key="history" size="small" onClick={() => showDetail(`/history/${tab}/${item.id}`, "版本历史", "revisions")}>
        版本历史
      </Button>,
      ...(tab === "tags"
        ? [
            <Button key="impact" size="small" onClick={() => showDetail(`/tags/${item.id}/impacts`, "受影响作品", "impacts")}>
              受影响作品
            </Button>,
          ]
        : []),
      ...(capabilities.write
        ? [
            <Button key="edit" size="small" onClick={() => setActiveModal({ kind: tab, row: item })}>
              编辑
            </Button>,
          ]
        : []),
    ];
  }

  return (
    <Space direction="vertical" size="middle" className="full-width">
      <Tabs
        activeKey={tab}
        items={Object.entries(categories).map(([key, label]) => ({ key, label }))}
        onChange={(value) => {
          setRows([]);
          setBefore(undefined);
          setMaterialsFor(undefined);
          setTab(value as keyof typeof categories);
        }}
      />
      {error && <Alert type="error" showIcon message={error} />}

      {tab === "swatches" && (
        <div className="swatch-guide">
          <div>
            <Typography.Title level={5} style={{ margin: 0 }}>
              色号仅支持通过色卡校准测色生成（不支持手填）
            </Typography.Title>
            <div className="swatch-guide-steps">
              <span>① 领取 1 小时有效的录入令牌</span>
              <span>② 在本机运行录入工具（python -m intake.local）</span>
              <span>③ 导入含色卡的 RAW 原片完成测色提交，色号将自动出现在下方</span>
            </div>
          </div>
          {canIssueIntake && onRequestIntakeToken ? (
            <Button type="primary" size="large" onClick={onRequestIntakeToken}>
              领取录入令牌 · 去测色建色号
            </Button>
          ) : (
            <Tag>需具备「录入提交」权限方可领取令牌</Tag>
          )}
        </div>
      )}

      {tab !== "swatches" && (
        <div className="toolbar-bar">
          <Space wrap>
            {capabilities.write && (
              <Button type="primary" onClick={() => setActiveModal({ kind: tab })}>
                ＋ 新建{categories[tab]}
              </Button>
            )}
            {tab === "components" && (
              <>
                <Select
                  allowClear
                  placeholder="按维度筛选"
                  value={dimension || undefined}
                  onChange={(value) => setDimension(value || "")}
                  options={Object.entries(dimLabels).map(([value, label]) => ({ value, label }))}
                  style={{ width: 132 }}
                />
                <Select
                  allowClear
                  placeholder="按主导行筛选"
                  value={element || undefined}
                  onChange={(value) => setElement(value || "")}
                  options={Object.entries(elements).map(([value, label]) => ({ value, label: `主导：${label}` }))}
                  style={{ width: 132 }}
                />
                <Select
                  allowClear
                  placeholder="库存状态"
                  value={stock || undefined}
                  onChange={(value) => setStock(value || "")}
                  options={[
                    { label: "生产有货", value: "true" },
                    { label: "生产无货", value: "false" },
                  ]}
                  style={{ width: 120 }}
                />
                {capabilities.write && (
                  <Space size={6}>
                    <Typography.Text type="secondary">含已停用</Typography.Text>
                    <Switch size="small" checked={disabled} onChange={setDisabled} />
                  </Space>
                )}
              </>
            )}
            {tab === "materials" && (
              <>
                <Space size={6}>
                  <Typography.Text type="secondary">仅看低于预警</Typography.Text>
                  <Switch size="small" checked={low} onChange={setLow} />
                </Space>
                {materialsFor && <Button onClick={() => setMaterialsFor(undefined)}>查看所有配件规格</Button>}
                {capabilities.can_set_threshold && (
                  <Button onClick={() => setActiveModal({ kind: "spot-settings" })}>
                    抽检设置（色差阈值 {spotSettings.threshold}）
                  </Button>
                )}
              </>
            )}
          </Space>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            共 {rows.length} 条记录
          </Typography.Text>
        </div>
      )}

      <List
        className="supply-card-list"
        dataSource={rows}
        pagination={rows.length > 12 ? { pageSize: 12 } : false}
        locale={{
          emptyText:
            tab === "swatches" ? (
              <Empty description="暂无已测色色号，请按上方步骤通过本地色卡录入工具提交。" />
            ) : (
              <Empty description={`暂无${categories[tab]}记录，点击上方「＋ 新建${categories[tab]}」开始添加。`} />
            ),
        }}
        renderItem={(item) => (
          <List.Item
            actions={
              tab === "tags" || tab === "presets"
                ? versionActions(item)
                : tab === "components"
                  ? [
                      <Button
                        key="composition"
                        size="small"
                        onClick={() =>
                          void independent(
                            api<Row>(`${library}/components/${item.id}/composition`),
                            (value) => setDetails({ title: `${item.name} · 五行构成`, rows: [value], type: "vectors" }),
                            (err) => void message.error(err),
                          )
                        }
                      >
                        查看五行
                      </Button>,
                      <Button
                        key="stocks"
                        size="small"
                        onClick={() => {
                          setRows([]);
                          setMaterialsFor(item.id);
                          setTab("materials");
                        }}
                      >
                        规格库存
                      </Button>,
                      <Button
                        key="impact"
                        size="small"
                        onClick={() => showDetail(`/components/${item.id}/impacts`, "受影响作品", "impacts")}
                      >
                        关联作品
                      </Button>,
                      ...(capabilities.write
                        ? [
                            <Button key="edit" size="small" onClick={() => setActiveModal({ kind: tab, row: item })}>
                              编辑
                            </Button>,
                          ]
                        : []),
                    ]
                  : tab === "materials"
                    ? [
                        <Button
                          key="batches"
                          size="small"
                          onClick={() => showDetail(`/materials/${item.id}/batches`, "物料批次明细", "batches")}
                        >
                          批次明细
                        </Button>,
                        ...(capabilities.write
                          ? [
                              <Button key="edit" size="small" onClick={() => setActiveModal({ kind: tab, row: item })}>
                                编辑
                              </Button>,
                            ]
                          : []),
                      ]
                    : []
            }
          >
            <List.Item.Meta
              title={
                <Space wrap>
                  <strong>{item.name ?? item.swatch_no ?? item.component}</strong>
                  {item.revision && <Tag>v{item.revision}</Tag>}
                  {tab === "tags" && <Tag color="default">{dimDisplay(item.dimension)}</Tag>}
                  {tab === "components" && (
                    <Tag color={item.disabled ? "error" : item.in_stock ? "success" : "default"}>
                      {item.disabled ? "已停用" : item.in_stock ? "生产有货" : "暂无库存"}
                    </Tag>
                  )}
                </Space>
              }
              description={
                <Space direction="vertical" size={6} className="full-width">
                  {tab === "components" && (
                    <>
                      <Typography.Text type="secondary">
                        编号 {item.component_no} · 内部 ID #{item.id}
                      </Typography.Text>
                      {item.description && <span>{item.description}</span>}
                      <span>
                        已绑定维度：
                        {Object.entries(item.dimension_refs as Record<string, [string, number][]>)
                          .map(([dim, refs]) => `${dimDisplay(dim)}（${refs.map(([r, w]) => `${r} 权重${w}`).join("、")}）`)
                          .join(" · ")}
                      </span>
                    </>
                  )}
                  {tab === "tags" && item.rationale && <Typography.Text type="secondary">{item.rationale}</Typography.Text>}
                  {item.composition && <Vector values={item.composition} />}
                  {tab === "materials" && (
                    <span>
                      规格：{show(item.specification)} · 生产库存 <strong>{item.production}</strong> {item.unit} · 样品{" "}
                      {item.sample} {item.unit} · 预警线 {show(item.warning_quantity)}
                    </span>
                  )}
                  {tab === "presets" && (
                    <span>
                      部件配置：
                      {item.slots.map((slot: Row) => `${slot.slot}（权重 ${slot.share}）`).join("、")}
                    </span>
                  )}
                </Space>
              }
            />
          </List.Item>
        )}
      />

      {before && <Button onClick={() => setBefore(undefined)}>返回最新</Button>}
      {rows.length === 100 && ["swatches", "tags", "presets"].includes(tab) && (
        <Button onClick={() => setBefore(rows.at(-1)?.id)}>加载更早记录</Button>
      )}

      <Drawer title={details?.title} open={!!details} onClose={() => setDetails(undefined)} width={560}>
        {details?.type === "vectors" ? (
          <Space direction="vertical" className="full-width">
            {Object.entries(details.rows[0] ?? {}).map(([name, values]) => (
              <Card size="small" title={`${dimDisplay(name)}维度五行`} key={name}>
                <Vector values={values} />
              </Card>
            ))}
          </Space>
        ) : (
          <List
            dataSource={details?.rows ?? []}
            locale={{ emptyText: "暂无记录。" }}
            renderItem={(item) => (
              <List.Item>
                {details?.type === "batches" ? (
                  <Space direction="vertical" className="full-width">
                    <strong>
                      批次 #{item.id} · 到货日 {show(item.received_on)}
                    </strong>
                    <span>
                      数量 {item.quantity} · 色号 {show(item.swatch_id)}
                    </span>
                    {"unit_cost_minor" in item && (
                      <span>进价：{formatMoney(item.unit_cost_minor, item.currency ?? "USD")}</span>
                    )}
                    {item.color_status === "measure" && <Tag color="warning">待录入工具测色</Tag>}
                    {item.spot_check && (
                      <Alert
                        type={item.spot_check.suggest_new_swatch ? "warning" : "success"}
                        message={item.spot_check.message}
                      />
                    )}
                    {capabilities.write && item.can_check && (
                      <Button size="small" onClick={() => setActiveModal({ kind: "spot-check", row: item })}>
                        登记抽检
                      </Button>
                    )}
                  </Space>
                ) : details?.type === "impacts" ? (
                  <Space>
                    <span>{item.product_code}</span>
                    <Tag color={item.stale ? "warning" : "default"}>{item.stale ? "过期引用" : "当前引用"}</Tag>
                  </Space>
                ) : (
                  <Space direction="vertical" className="full-width">
                    <strong>版本 v{item.revision}</strong>
                    {item.slots ? (
                      <span>{item.slots.map((s: Row) => `${s.slot}（权重 ${s.share}）`).join("、")}</span>
                    ) : (
                      <>
                        <Vector values={item} />
                        {item.rationale && <Typography.Text type="secondary">{item.rationale}</Typography.Text>}
                      </>
                    )}
                  </Space>
                )}
              </List.Item>
            )}
          />
        )}
      </Drawer>

      {activeModal?.kind === "tags" && (
        <TagDrawer row={activeModal.row} close={() => setActiveModal(undefined)} onAction={onAction} />
      )}
      {activeModal?.kind === "components" && (
        <ComponentDrawer
          row={activeModal.row}
          swatches={allSwatches}
          tags={allTags}
          close={() => setActiveModal(undefined)}
          onAction={onAction}
        />
      )}
      {activeModal?.kind === "materials" && (
        <MaterialDrawer
          row={activeModal.row}
          components={allComponents}
          defaultComponentId={materialsFor}
          close={() => setActiveModal(undefined)}
          onAction={onAction}
        />
      )}
      {activeModal?.kind === "presets" && (
        <PresetDrawer row={activeModal.row} close={() => setActiveModal(undefined)} onAction={onAction} />
      )}
      {activeModal?.kind === "spot-settings" && (
        <SpotSettingsDrawer current={spotSettings} close={() => setActiveModal(undefined)} onAction={onAction} />
      )}
      {activeModal?.kind === "spot-check" && activeModal.row && (
        <SpotCheckDrawer batch={activeModal.row} close={() => setActiveModal(undefined)} onAction={onAction} />
      )}
    </Space>
  );
}

/* ==================== 采购与供应商表单抽屉 ==================== */

function SupplierDrawer({
  row,
  close,
  onAction,
}: {
  row?: Row;
  close: () => void;
  onAction: ProcurementProps["onAction"];
}) {
  const [form] = Form.useForm();
  return (
    <Drawer
      title={row ? `编辑供应商 · ${row.name}` : "新增供应商"}
      width={500}
      open
      onClose={close}
      extra={
        <Button type="primary" onClick={() => form.submit()}>
          预览并保存
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        登记天然石、配件或包装供应商档案。联系方式会在服务器加密保存。
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          name: row?.name ?? "",
          location: row?.location ?? "",
          contact: row?.contact ?? "",
          lead_time_days: row?.lead_time_days ?? null,
          minimum_order_quantity: row?.minimum_order_quantity != null ? Number(row.minimum_order_quantity) : null,
          payment_method: row?.payment_method ?? "",
          quality_notes: row?.quality_notes ?? "",
        }}
        onFinish={(values) => {
          const payload: Row = {
            name: values.name.trim(),
            location: values.location?.trim() || null,
            contact: values.contact?.trim() || null,
            lead_time_days: values.lead_time_days ?? null,
            minimum_order_quantity: values.minimum_order_quantity ?? null,
            payment_method: values.payment_method?.trim() || null,
            quality_notes: values.quality_notes?.trim() || null,
            ...(row ? { version: row.version } : {}),
          };
          onAction({
            title: row ? `确认更新供应商「${payload.name}」` : `确认新增供应商「${payload.name}」`,
            path: procurement + "/suppliers" + (row ? "/" + row.id : ""),
            fields: payload,
            preview: (
              <Descriptions
                size="small"
                column={1}
                items={[
                  { key: "name", label: "供应商名称", children: payload.name },
                  { key: "loc", label: "所在地", children: show(payload.location) },
                  { key: "lead", label: "交货周期", children: payload.lead_time_days != null ? `${payload.lead_time_days} 天` : "—" },
                  { key: "moq", label: "起订量", children: show(payload.minimum_order_quantity) },
                  { key: "pay", label: "付款方式", children: show(payload.payment_method) },
                ]}
              />
            ),
          });
        }}
      >
        <Form.Item name="name" label="供应商名称" rules={[{ required: true, message: "请输入供应商名称" }]}>
          <Input placeholder="例如：东海天然水晶工坊" maxLength={120} />
        </Form.Item>
        <Form.Item name="location" label="所在地">
          <Input placeholder="例如：江苏连云港 / 广东广州" maxLength={120} />
        </Form.Item>
        <Form.Item name="contact" label="联系方式（加密存储）">
          <Input placeholder="联系人姓名、电话或微信" maxLength={500} />
        </Form.Item>
        <Space wrap className="full-width">
          <Form.Item name="lead_time_days" label="交货周期（天）" style={{ width: 180 }}>
            <InputNumber min={0} max={3650} precision={0} style={{ width: "100%" }} placeholder="如 7" />
          </Form.Item>
          <Form.Item name="minimum_order_quantity" label="起订量（MOQ）" style={{ width: 180 }}>
            <InputNumber min={0} style={{ width: "100%" }} placeholder="如 50" />
          </Form.Item>
        </Space>
        <Form.Item name="payment_method" label="常用付款方式">
          <Input placeholder="例如：对公转账 / 微信 / 货到付款" maxLength={120} />
        </Form.Item>
        <Form.Item name="quality_notes" label="质量与合作备注">
          <Input.TextArea rows={3} placeholder="记录品控稳定性、退换货约定等" maxLength={500} />
        </Form.Item>
      </Form>
    </Drawer>
  );
}

/* ==================== 采购与供应商主面板 ==================== */

export function ProcurementPanel({ revision, onAction }: ProcurementProps) {
  const [tab, setTab] = useState("orders");
  const [rows, setRows] = useState<Row[]>([]);
  const [suppliers, setSuppliers] = useState<Row[]>([]);
  const [supplier, setSupplier] = useState<Row>();
  const [options, setOptions] = useState<Row>({});
  const [order, setOrder] = useState<Row>();
  const [supplierDrawer, setSupplierDrawer] = useState<{ open: boolean; row?: Row }>({ open: false });
  const [orderDrawerOpen, setOrderDrawerOpen] = useState(false);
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
    void independent(
      api<Row>(procurement + "/options"),
      (data) => {
        setOptions(data);
        if (data.can_view_suppliers) void independent(api<Row[]>(procurement + "/suppliers"), setSuppliers, setError);
      },
      setError,
    );
    if (selected) void independent(api<Row>(`${procurement}/orders/${selected}`), setOrder, setError);
  };
  useEffect(load, [revision, selected, before]);
  useEffect(() => {
    setSupplierDrawer({ open: false });
    setOrderDrawerOpen(false);
    setLine(undefined);
  }, [revision]);

  function changeStatus(status: string) {
    if (!order) return;
    onAction({
      title: status === "ordered" ? "确认下单" : "取消采购单",
      path: `${procurement}/orders/${order.id}/status`,
      fields: { status, version: order.version },
      preview: (
        <span>
          {statuses[order.status]} → {statuses[status]}
        </span>
      ),
    });
  }

  function startReceipt(item: Row) {
    setReceiptKey(crypto.randomUUID());
    setLine(item);
    receiptForm.resetFields();
    receiptForm.setFieldsValue({ location: "production", color_status: "none" });
  }

  return (
    <Space direction="vertical" size="middle" className="full-width">
      <Tabs
        activeKey={tab}
        onChange={(value) => {
          setTab(value);
          setSelected(undefined);
          setOrder(undefined);
        }}
        items={[
          { key: "orders", label: "采购单" },
          ...(options.can_view_suppliers ? [{ key: "suppliers", label: "供应商名录" }] : []),
        ]}
      />
      {error && <Alert type="error" showIcon message={error} />}

      {tab === "suppliers" && (
        <>
          <div className="toolbar-bar">
            <Space>
              {options.can_write && (
                <Button type="primary" onClick={() => setSupplierDrawer({ open: true })}>
                  ＋ 新增供应商
                </Button>
              )}
            </Space>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              共 {suppliers.length} 家供应商
            </Typography.Text>
          </div>
          <List
            className="supply-card-list"
            dataSource={suppliers}
            locale={{ emptyText: <Empty description="暂无供应商，点击上方「＋ 新增供应商」登记。" /> }}
            renderItem={(item) => (
              <List.Item
                actions={[
                  <Button
                    key="view"
                    size="small"
                    onClick={() => void independent(api<Row>(`${procurement}/suppliers/${item.id}`), setSupplier, setError)}
                  >
                    查看详情
                  </Button>,
                  ...(options.can_write
                    ? [
                        <Button
                          key="edit"
                          size="small"
                          onClick={() =>
                            void independent(
                              api<Row>(`${procurement}/suppliers/${item.id}`),
                              (detail) => setSupplierDrawer({ open: true, row: detail }),
                              setError,
                            )
                          }
                        >
                          编辑
                        </Button>,
                      ]
                    : []),
                ]}
              >
                <List.Item.Meta
                  title={<strong>{item.name}</strong>}
                  description={
                    <Space direction="vertical" size={2}>
                      <span>
                        所在地：{show(item.location)} · 交货周期：{item.lead_time_days != null ? `${item.lead_time_days} 天` : "—"} ·
                        付款方式：{show(item.payment_method)}
                      </span>
                      {"minimum_order_quantity" in item && <span>起订量：{show(item.minimum_order_quantity)}</span>}
                      {item.quality_notes && <Typography.Text type="secondary">{item.quality_notes}</Typography.Text>}
                    </Space>
                  }
                />
              </List.Item>
            )}
          />
        </>
      )}

      {tab === "orders" && (
        <>
          <div className="toolbar-bar">
            <Space wrap>
              {options.can_create_order && (
                <Button
                  type="primary"
                  onClick={() => {
                    orderForm.resetFields();
                    orderForm.setFieldsValue({ lines: [{ currency: "USD" }] });
                    setOrderDrawerOpen(true);
                  }}
                >
                  ＋ 新建采购单
                </Button>
              )}
              {options.can_view_suppliers && options.can_write && (
                <Button onClick={() => setSupplierDrawer({ open: true })}>＋ 新增供应商</Button>
              )}
            </Space>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              共 {rows.length} 笔采购单
            </Typography.Text>
          </div>
          {!options.can_create_order && options.can_write && (
            <Alert
              type="info"
              showIcon
              message="当前账号缺少「供应商/成本字段」权限，因此仅可查看已有采购单；如需新建采购单请联系超级管理员授权。"
            />
          )}
          <List
            className="supply-card-list"
            dataSource={rows}
            pagination={rows.length > 10 ? { pageSize: 10 } : false}
            locale={{ emptyText: <Empty description="暂无采购单，点击上方「＋ 新建采购单」创建。" /> }}
            renderItem={(item) => (
              <List.Item
                actions={[
                  <Button key="view" size="small" onClick={() => setSelected(item.id)}>
                    查看明细与收货
                  </Button>,
                ]}
              >
                <List.Item.Meta
                  title={
                    <Space>
                      <strong>{item.purchase_order_no}</strong>
                      <Tag color={statusTagColors[item.status]}>{statuses[item.status]}</Tag>
                    </Space>
                  }
                  description={`预计到货日：${show(item.expected_on)}`}
                />
              </List.Item>
            )}
          />
          {before && <Button onClick={() => setBefore(undefined)}>返回最新</Button>}
          {rows.length === 100 && <Button onClick={() => setBefore(rows.at(-1)?.id)}>加载更早记录</Button>}
        </>
      )}

      <Drawer
        title="新建采购单"
        open={orderDrawerOpen}
        onClose={() => setOrderDrawerOpen(false)}
        width={620}
        extra={
          <Button type="primary" onClick={() => orderForm.submit()}>
            预览采购单
          </Button>
        }
      >
        {suppliers.length === 0 && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 14 }}
            message="还没有供应商记录"
            description="请先新增至少一家供应商，再创建采购单。"
            action={
              <Button size="small" onClick={() => { setOrderDrawerOpen(false); setSupplierDrawer({ open: true }); }}>
                去新增供应商
              </Button>
            }
          />
        )}
        <Form
          form={orderForm}
          layout="vertical"
          initialValues={{ lines: [{ currency: "USD" }] }}
          onFinish={(form) => {
            const lines = form.lines.map(({ target, unit_price, ...row }: Row) => {
              const [kind, id] = target.split(":");
              return {
                ...row,
                unit_price_minor: Math.round(Number(unit_price) * 100),
                [kind + "_id"]: Number(id),
              };
            });
            onAction({
              title: "确认建立采购单",
              path: procurement + "/orders",
              fields: {
                supplier_id: form.supplier_id,
                expected_on: form.expected_on ?? null,
                lines,
                attachments: (form.attachments ?? []).map(Number).filter((n: number) => Number.isInteger(n) && n > 0),
              },
              preview: (
                <List
                  size="small"
                  dataSource={lines}
                  renderItem={(item: Row) => (
                    <List.Item>
                      {item.material_id ? `物料 #${item.material_id}` : `成品规格 #${item.variant_id}`} · 数量{" "}
                      {item.quantity} · 单价 {formatMoney(item.unit_price_minor, item.currency)}
                    </List.Item>
                  )}
                />
              ),
            });
          }}
        >
          <Form.Item name="supplier_id" label="选择供应商" rules={[{ required: true, message: "请选择供应商" }]}>
            <Select showSearch optionFilterProp="label" placeholder="选择供应商" options={opts(suppliers, (item) => item.name)} />
          </Form.Item>
          <Form.Item name="expected_on" label="预计到货日期" getValueFromEvent={(event) => event.target.value || null}>
            <Input type="date" />
          </Form.Item>
          <Form.Item name="attachments" label="关联附件编号（选填）">
            <Select mode="tags" placeholder="无则留空" tokenSeparators={[",", " "]} />
          </Form.Item>
          <Divider orientation="left" plain>
            采购明细
          </Divider>
          <Form.List name="lines">
            {(fields, { add, remove }) => (
              <Space direction="vertical" className="full-width">
                {fields.map((field, idx) => (
                  <Card
                    key={field.key}
                    size="small"
                    title={`明细 #${idx + 1}`}
                    extra={fields.length > 1 && <Button type="link" danger size="small" onClick={() => remove(field.name)}>移除</Button>}
                  >
                    <Form.Item
                      name={[field.name, "target"]}
                      label="采购物料或成品规格"
                      rules={[{ required: true, message: "请选择物料或成品" }]}
                    >
                      <Select
                        showSearch
                        optionFilterProp="label"
                        placeholder="选择原料规格或成品 SKU"
                        options={[
                          {
                            label: "配件原料",
                            options: (options.materials ?? []).map((item: Row) => ({
                              value: `material:${item.id}`,
                              label: `${item.name} · ${show(item.specification)}`,
                            })),
                          },
                          {
                            label: "成品规格",
                            options: (options.variants ?? []).map((item: Row) => ({
                              value: `variant:${item.id}`,
                              label: `${item.sku} · ${item.product_code}`,
                            })),
                          },
                        ]}
                      />
                    </Form.Item>
                    <Space wrap>
                      <Form.Item name={[field.name, "quantity"]} label="采购数量" rules={[{ required: true }]}>
                        <InputNumber min={0.000001} style={{ width: 120 }} placeholder="数量" />
                      </Form.Item>
                      <Form.Item name={[field.name, "unit_price"]} label="单价（元）" rules={[{ required: true }]}>
                        <InputNumber min={0} precision={2} style={{ width: 130 }} placeholder="如 12.50" />
                      </Form.Item>
                      <Form.Item name={[field.name, "currency"]} label="币种" rules={[{ required: true }]}>
                        <Select
                          style={{ width: 95 }}
                          options={[
                            { value: "USD", label: "USD" },
                            { value: "CNY", label: "CNY" },
                          ]}
                        />
                      </Form.Item>
                      <Form.Item
                        name={[field.name, "expected_on"]}
                        label="预计到货"
                        getValueFromEvent={(event) => event.target.value || null}
                      >
                        <Input type="date" />
                      </Form.Item>
                    </Space>
                  </Card>
                ))}
                <Button type="dashed" onClick={() => add({ currency: "USD" })}>
                  ＋ 添加一条采购明细
                </Button>
              </Space>
            )}
          </Form.List>
        </Form>
      </Drawer>

      <Drawer
        open={!!selected}
        title={order?.purchase_order_no ?? "采购单明细"}
        onClose={() => {
          setOrder(undefined);
          setSelected(undefined);
        }}
        width={600}
      >
        {order && (
          <Space direction="vertical" className="full-width">
            <Space wrap>
              <Tag color={statusTagColors[order.status]}>{statuses[order.status]}</Tag>
              {options.can_write && order.status === "draft" && (
                <Button type="primary" size="small" onClick={() => changeStatus("ordered")}>
                  确认下单
                </Button>
              )}
              {options.can_write && ["draft", "ordered", "partial"].includes(order.status) && (
                <Button danger size="small" onClick={() => changeStatus("cancelled")}>
                  {order.status === "partial" ? "取消剩余采购" : "取消采购单"}
                </Button>
              )}
            </Space>
            {order.attachments?.length > 0 && (
              <Typography.Text type="secondary">
                附件记录：{order.attachments.map((id: number) => `#${id}`).join("、")}
              </Typography.Text>
            )}
            <List
              header="采购明细"
              dataSource={order.lines as Row[]}
              renderItem={(item) => (
                <List.Item
                  actions={
                    options.can_write &&
                    ["ordered", "partial"].includes(order.status) &&
                    Number(item.received_quantity) < Number(item.quantity)
                      ? [
                          <Button key="receive" type="primary" size="small" onClick={() => startReceipt(item)}>
                            登记收货
                          </Button>,
                        ]
                      : []
                  }
                >
                  <List.Item.Meta
                    title={item.component ?? item.sku}
                    description={
                      <Space direction="vertical" size={2}>
                        <span>
                          已收货 {item.received_quantity} / {item.quantity}
                        </span>
                        {"unit_price_minor" in item && (
                          <span>采购单价：{formatMoney(item.unit_price_minor, item.currency)}</span>
                        )}
                      </Space>
                    }
                  />
                </List.Item>
              )}
            />
            <List
              header="历史收货批次"
              dataSource={order.receipts as Row[]}
              locale={{ emptyText: "尚未收货。" }}
              renderItem={(item) => (
                <List.Item>
                  <List.Item.Meta
                    title={`批次 #${item.material_batch_id ?? item.product_batch_id} · 数量 ${item.quantity}`}
                    description={`${item.location === "sample" ? "样品仓" : "生产仓"} · 质检说明：${item.inspection}`}
                  />
                </List.Item>
              )}
            />
          </Space>
        )}
      </Drawer>

      <Drawer
        open={!!supplier}
        title={supplier?.name}
        onClose={() => setSupplier(undefined)}
        width={490}
        extra={
          options.can_write &&
          supplier && (
            <Button
              onClick={() => {
                const current = supplier;
                setSupplier(undefined);
                setSupplierDrawer({ open: true, row: current });
              }}
            >
              编辑资料
            </Button>
          )
        }
      >
        {supplier && (
          <Space direction="vertical" className="full-width">
            <Descriptions
              size="small"
              column={1}
              items={[
                { key: "loc", label: "所在地", children: show(supplier.location) },
                { key: "contact", label: "联系方式", children: show(supplier.contact) },
                { key: "lead", label: "交货周期", children: supplier.lead_time_days != null ? `${supplier.lead_time_days} 天` : "—" },
                { key: "moq", label: "起订量", children: show(supplier.minimum_order_quantity) },
                { key: "pay", label: "付款方式", children: show(supplier.payment_method) },
                { key: "notes", label: "质量备注", children: show(supplier.quality_notes) },
              ]}
            />
            <Divider orientation="left" plain>
              历史采购单
            </Divider>
            <List
              size="small"
              dataSource={(supplier.orders as Row[]) ?? []}
              locale={{ emptyText: "暂无历史采购单。" }}
              renderItem={(item) => (
                <List.Item>
                  <Space>
                    <span>{item.purchase_order_no}</span>
                    <Tag color={statusTagColors[item.status]}>{statuses[item.status]}</Tag>
                  </Space>
                </List.Item>
              )}
            />
          </Space>
        )}
      </Drawer>

      <Modal
        open={!!line}
        title={`登记收货 · ${line?.component ?? line?.sku ?? ""}`}
        onCancel={() => setLine(undefined)}
        onOk={() => receiptForm.submit()}
      >
        <Form
          form={receiptForm}
          layout="vertical"
          onFinish={(form) => {
            if (!order || !line) return;
            onAction({
              title: "确认登记收货入库",
              path: `${procurement}/orders/${order.id}/lines/${line.id}/receive`,
              fields: { ...form, receipt_key: receiptKey },
              preview: (
                <span>
                  本次入库数量 {form.quantity} · 进入{form.location === "sample" ? "样品仓" : "生产仓"}
                </span>
              ),
            });
          }}
        >
          <Form.Item name="quantity" label="本次实收数量" rules={[{ required: true }]}>
            <InputNumber min={0.000001} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="location" label="入库去向" rules={[{ required: true }]}>
            <Select
              options={[
                { value: "production", label: "生产仓（可用于生产/售卖）" },
                { value: "sample", label: "样品仓" },
              ]}
            />
          </Form.Item>
          <Form.Item name="inspection" label="收货质检结论" rules={[{ required: true, message: "请填写质检说明" }]}>
            <Input.TextArea rows={2} placeholder="例如：外观无裂纹，尺寸核对无误" maxLength={500} />
          </Form.Item>
          {line?.material_id && (
            <>
              <Form.Item name="color_status" label="本批次颜色关联">
                <Select
                  options={[
                    { value: "none", label: "不涉及颜色维度" },
                    { value: "linked", label: "沿用已有色号" },
                    { value: "measure", label: "新色差批次，稍后用录入工具测色" },
                  ]}
                />
              </Form.Item>
              {color === "linked" && (
                <Form.Item name="swatch_id" label="选择对应色号" rules={[{ required: true }]}>
                  <Select showSearch optionFilterProp="label" options={opts(options.swatches ?? [], (item) => item.swatch_no)} />
                </Form.Item>
              )}
            </>
          )}
        </Form>
      </Modal>

      {supplierDrawer.open && (
        <SupplierDrawer
          row={supplierDrawer.row}
          close={() => setSupplierDrawer({ open: false })}
          onAction={onAction}
        />
      )}
    </Space>
  );
}
