import { useEffect, useRef, useState } from "react";
import { Alert, App, Button, Card, Checkbox, Descriptions, Drawer, Empty, Input, InputNumber, List, Progress, Select, Space, Tabs, Tag, Typography } from "antd";
import { api, ApiError } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

const root = "/composition";
const element = {wood: "木", fire: "火", earth: "土", metal: "金", water: "水"};
const elementColors: Record<keyof typeof element, string> = {
  wood: "#4A6741",
  fire: "#8B3A2A",
  earth: "#8B7355",
  metal: "#6B6D6E",
  water: "#1F2B35",
};
const dimensionNames: Record<string, string> = {color: "颜色", material: "材质", origin: "来源", craft: "工艺", shape: "造型"};
const elem = Object.entries(element).map(([value, label]) => ({value, label}));
const label = (key: string) => dimensionNames[key] ?? key;
type Element = keyof typeof element;
type Vector = Record<Element, number>;
type Part = {
  slot: string; component: string; share: number; include: boolean; dims: Record<string, number>;
  color_keep?: Element[]; material?: number; quantity?: number; shape?: "round" | "flat";
  diameter_mm?: number; length_mm?: number; width_mm?: number;
};
type Source = {id: number; revision_id: number; revision: number};
type Design = {parts: Part[]; keep?: Element[]; direction?: [Element, number]; share_basis: "manual" | "area" | "count"; preset?: Source};
type Product = {
  id: number; version: number; product_code: string; shopify_title?: string; published: boolean;
  attributeless: boolean; composition_id: number | null;
};
type Detail = Product & {structure: Design | null; composition: Vector | null; editable: boolean};
type Options = {
  components: {component_no: string; name: string; dimensions: string[]; disabled: boolean}[];
  materials: {id: number; component_no: string; specification: object; unit: string}[];
  presets: (Source & {name: string; slots: {slot: string; dims: Record<string, number>}[]})[];
};
type Stats = {customers: number; excluded: number | null; zero_fit: number | null; unseen: number | null; cause: Partial<Record<Element, number>>};
type Calculated = {
  composition: Vector; untruncated: Vector; preview_digest: string;
  record: {untruncated_composition: Vector};
  info: {direction_validation?: string; notice?: string; minimum_direction_share?: number};
  materials: {items: {component: string; material: string | null; quantity: number | null}[]; issues: {part: string; message: string}[]};
  precheck?: {population: {name: string; reference_date: string; size: number};
    natal: Stats; current: Stats; untruncated?: {natal: Stats; current: Stats}; threshold: number};
  precheck_error?: string;
};
type Stale = {id: number; product_code: string; references: {kind: string; reference: string; stored: number; current: number | null}[]};
type Batch = {preview_digest: string; items: {id: number; product_code: string; before: Vector; after: Vector}[]};
type History = {id: number; computed_at: string; share_basis: string; code_version: string; composition: Vector; current: boolean};

const fresh: Design = {parts: [], share_basis: "manual"};
const pct = (value: number | null) => value == null ? "—" : `${value.toFixed(2)}%`;

function failureText(error: unknown) {
  if (error instanceof ApiError && typeof error.details?.message === "string") return error.details.message;
  return errorText(error);
}

function Bars({ value }: {value: Vector | null}) {
  if (!value) return <Typography.Text type="secondary">尚未录入构成</Typography.Text>;
  return <div className="element-bars">
    {elem.map(({value: key, label}) => <div key={key} className="element-bar-row">
      <span className={`element-dot ${key}`}>{label}</span>
      <Progress percent={Number(value[key as Element])} showInfo={false} size="small" strokeColor={elementColors[key as Element]} trailColor="#E9E4DA" />
      <span>{pct(Number(value[key as Element]))}</span>
    </div>)}
  </div>;
}

function Precheck({ result }: {result: NonNullable<Calculated["precheck"]>}) {
  return <Card size="small" title="设计预检 · 模拟客群">
    <Typography.Paragraph type="secondary">
      {result.population.size.toLocaleString()} 人 · 参考日 {result.population.reference_date} · {result.population.name}
    </Typography.Paragraph>
    {([
      ["本命", result.natal], ["当期", result.current],
      ...(result.untruncated ? [["截断前 · 本命", result.untruncated.natal], ["截断前 · 当期", result.untruncated.current]] : []),
    ] as [string, Stats][]).map(([title, stats]) => <Descriptions title={title} key={title} size="small" column={2} items={[
      {key: "unseen", label: "看不到", children: pct(stats.unseen)},
      {key: "excluded", label: "被排除", children: pct(stats.excluded)},
      {key: "zero", label: "零符合", children: pct(stats.zero_fit)},
      {key: "cause", label: "排除主因行", children: Object.entries(stats.cause).map(([key, value]) =>
        `${element[key as Element]} ${pct(value)}`).join("、") || "—"},
    ]} />)}
  </Card>;
}

export function CompositionPanel({ revision, onAction, initialPending = false, initialProductId, onOpenLibrary }: {
  revision: number; onAction: (value: GovernanceAction) => void; initialPending?: boolean; initialProductId?: number;
  onOpenLibrary?: () => void;
}) {
  const { message } = App.useApp();
  const [tab, setTab] = useState("design");
  const [catalog, setCatalog] = useState<Product[]>([]);
  const [before, setBefore] = useState<number>();
  const [pending, setPending] = useState(initialPending);
  const [selection, setSelection] = useState<number | undefined>(initialProductId);
  const selectedRef = useRef(selection);
  selectedRef.current = selection;
  const [active, setActive] = useState<Detail>();
  const [options, setOptions] = useState<Options>({components: [], materials: [], presets: []});
  const [design, setDesign] = useState<Design>(fresh);
  const [calculated, setCalculated] = useState<Calculated>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [calcError, setCalcError] = useState("");
  const [history, setHistory] = useState<History[]>();
  const [fixed, setFixed] = useState<number[]>([]);
  const [presetId, setPresetId] = useState<number>();
  const [assign, setAssign] = useState<Record<string, string>>({});
  const [stale, setStale] = useState<{items: Stale[]; next_before: number | null}>({items: [], next_before: null});
  const [staleBefore, setStaleBefore] = useState<number>();
  const [staleSelected, setStaleSelected] = useState<number[]>([]);
  const [batch, setBatch] = useState<Batch>();
  const [moduleWrite, setModuleWrite] = useState(false);
  const pickedPreset = options.presets.find((entry) => entry.id === presetId);

  useEffect(() => {
    let live = true;
    const fail = (failure: unknown) => { if (live) setError(failureText(failure)); };
    void api<Product[]>(`${root}/products?pending=${pending}${before ? "&before=" + before : ""}`).then((data) => { if (live) setCatalog(data); }).catch(fail);
    void api<Options & {can_edit: boolean}>(root + "/library").then((data) => {
      if (live) { setOptions(data); setModuleWrite(data.can_edit); }
    }).catch(fail);
    return () => { live = false; };
  }, [before, pending, revision]);

  useEffect(() => {
    let live = true;
    setActive(undefined);
    setFixed([]);
    setPresetId(undefined);
    setAssign({});
    setError("");
    setCalculated(undefined);
    if (selection) void api<Detail>(`${root}/products/${selection}`).then((data) => {
      if (live) {
        setDesign(data.structure ? {
          ...data.structure,
          parts: data.structure.parts.map((part, i) => ({...part, slot: part.slot || `部件 ${i + 1}`, include: part.include ?? true})),
        } : fresh);
        setActive(data);
      }
    }).catch((failure) => {if (live) setError(failureText(failure));});
    return () => { live = false; };
  }, [selection, revision]);

  useEffect(() => {
    let live = true;
    setCalculated(undefined);
    setCalcError("");
    if (!active || active.attributeless || !design.parts.length || design.parts.some((part) => !part.component)) {
      setLoading(false);
      return;
    }
    setLoading(true);
    const timer = window.setTimeout(() => {
      api<Calculated>(`${root}/products/${active.id}/preview`, {...design, version: active.version})
        .then((result) => { if (live) setCalculated(result); })
        .catch((failure) => { if (live) setCalcError(failureText(failure)); })
        .finally(() => { if (live) setLoading(false); });
    }, 450);
    return () => { live = false; window.clearTimeout(timer); };
  }, [active, design]);

  useEffect(() => {
    if (tab !== "stale") return;
    let live = true;
    setBatch(undefined);
    setStaleSelected([]);
    void api<typeof stale>(`${root}/stale${staleBefore ? "?before=" + staleBefore : ""}`)
      .then((rows) => { if (live) setStale(rows); })
      .catch((failure) => { if (live) setError(failureText(failure)); });
    return () => { live = false; };
  }, [tab, staleBefore, revision]);

  function updatePart(index: number, values: Partial<Part>) {
    setDesign((value) => ({...value, share_basis: values.share === undefined ? value.share_basis : "manual",
      parts: value.parts.map((part, i) => i === index ? {...part, ...values} : part)}));
  }

  function addPart() {
    const names = new Set(design.parts.map((item) => item.slot));
    let next = design.parts.length + 1;
    while (names.has(`部件 ${next}`)) next += 1;
    const defaultShare = design.parts.length === 0 ? 100 : 0;
    setDesign({...design, parts: [...design.parts, {slot: `部件 ${next}`, component: "", share: defaultShare, include: true, dims: {}}]});
  }

  function defaultDimsForComponent(componentNo: string) {
    const found = options.components.find((item) => item.component_no === componentNo);
    const dims = found?.dimensions ?? [];
    if (!dims.length) return {};
    const even = Math.floor(100 / dims.length);
    const remainder = 100 - even * dims.length;
    return Object.fromEntries(dims.map((dim, idx) => [dim, even + (idx === 0 ? remainder : 0)]));
  }

  function removePart(index: number) {
    setDesign({...design, parts: design.parts.filter((_, i) => i !== index)});
    setFixed([]);
  }

  async function prefill(basis: "area" | "count") {
    try {
      const draft = design;
      const result = await api<{shares: Record<string, number>; needs_manual: string[]}>(root + "/prefill", {
        parts: draft.parts, basis, fixed: Object.fromEntries(fixed.map((i) => [draft.parts[i].slot, draft.parts[i].share])),
      });
      if (result.needs_manual.length) {
        void message.warning(`缺少尺寸，请先手填 ${result.needs_manual.join("、")}`);
        return;
      }
      setDesign((current) => current === draft ? {...current, share_basis: basis,
        parts: current.parts.map((part) => ({...part, share: result.shares[part.slot]}))} : current);
    } catch (error) { void message.error(failureText(error)); }
  }

  async function applyPreset() {
    if (!pickedPreset) return;
    try {
      const id = selection;
      const draft = design;
      const result = await api<{parts: Part[]; preset: Source}>(`${root}/presets/${pickedPreset.id}/apply`, {
        preset_version: pickedPreset.revision_id, components: assign,
      });
      if (selectedRef.current === id) {
        setDesign((current) => current === draft ? {...current, parts: result.parts, preset: result.preset, share_basis: "manual"} : current);
        setFixed([]);
        setPresetId(undefined);
      }
    } catch (error) { void message.error(failureText(error)); }
  }

  function saveDesign() {
    if (!calculated || !active) return;
    onAction({
      title: "确认保存产品构成", path: `${root}/products/${active.id}/save`,
      fields: {design, version: active.version, preview_digest: calculated.preview_digest},
      preview: <div className="composition-compare">
        <Card size="small" title="保存前"><Bars value={active.composition} /></Card>
        <Card size="small" title="保存后"><Bars value={calculated.composition} /></Card>
      </div>,
    });
  }

  async function refreshBatch() {
    try { setBatch(await api<Batch>(root + "/batch/preview", {product_ids: staleSelected})); }
    catch (failure) { void message.error(failureText(failure)); }
  }

  function confirmBatch() {
    if (!batch) return;
    onAction({title: `确认重算 ${batch.items.length} 件作品`, path: root + "/batch/commit",
      fields: {product_ids: batch.items.map((item) => item.id), preview_digest: batch.preview_digest},
      preview: <Typography.Paragraph>将更新所选作品的 Orfate 构成。这次操作可从「最近操作」整批撤销。</Typography.Paragraph>,
    });
  }

  const readOnly = !active?.editable || !!active?.attributeless;
  return <Space direction="vertical" className="full-width" size="middle">
    <Tabs activeKey={tab} items={[{key: "design", label: "编辑构成"}, {key: "stale", label: "过期引用"}]} onChange={setTab} />
    {error && <Alert type="error" message={error} showIcon />}
    {tab === "design" && <>
      <Space wrap>
        <Select<number> style={{minWidth: 270}} showSearch optionFilterProp="label" placeholder="选择作品" value={selection}
          options={catalog.map((item) => ({value: item.id, label: [item.product_code, item.shopify_title].filter(Boolean).join(" · ")}))}
          onChange={setSelection} />
        <Checkbox checked={pending} onChange={(event) => {setPending(event.target.checked); setBefore(undefined);}}>只看待录构成</Checkbox>
        {before && <Button onClick={() => setBefore(undefined)}>返回最新</Button>}
        {catalog.length === 100 && <Button onClick={() => setBefore(catalog.at(-1)?.id)}>较早记录</Button>}
      </Space>
      {options.components.length === 0 && <Alert type="info" showIcon
        message="配件库里暂无可选的配件设计"
        description="请先在「配件库」中建立属性标签（或通过色卡测色建立色号）并新增配件设计，再回到本工作台为作品组合部件与计算五行。"
        action={onOpenLibrary && <Button size="small" type="primary" onClick={onOpenLibrary}>前往配件库</Button>} />}
      {!active && <Empty description={catalog.length ? "请先在上方下拉框中选择一件作品，开始配置产品构成。" : "暂无可配置作品。"} />}
      {active && <>
        <Space wrap><Typography.Title level={4}>{active.shopify_title ?? active.product_code}</Typography.Title>
          <Tag>{active.attributeless ? "无属性" : active.composition_id ? "已录构成" : "待录构成"}</Tag>
          <Tag>{active.published ? "已上架" : "未上架"}</Tag>
          <Button onClick={() => void api<History[]>(`${root}/products/${active.id}/history`).then(setHistory).catch((error) => message.error(failureText(error)))}>构成历史</Button>
        </Space>
        {active.attributeless ? <Alert message="该作品已标记为无属性。" /> : <div className="composition-workspace">
          <Space direction="vertical" className="full-width">
            <Card size="small" title="部件与截断">
              {!readOnly && <Space wrap>
                <Button type="primary" onClick={addPart} disabled={design.parts.length >= 50}>添加部件</Button>
                <Select placeholder="选择预设规格" value={presetId} allowClear style={{width: 180}} options={options.presets.map((item) => ({
                  value: item.id, label: `${item.name} · v${item.revision}`,
                }))} onChange={(value) => {setPresetId(value); setAssign({});}} />
                <Button disabled={!design.parts.length} onClick={() => void prefill("area")}>按面积预填</Button>
                <Button disabled={!design.parts.length} onClick={() => void prefill("count")}>按颗数预填</Button>
              </Space>}
              {pickedPreset && <Card size="small" style={{marginTop: 8}} title="为预设部件位选择兼容配件">
                {pickedPreset.slots.map((slot) => <label className="composition-field" key={slot.slot}>
                  {slot.slot}<Select showSearch optionFilterProp="label" value={assign[slot.slot]}
                    options={options.components.filter((component) => !component.disabled &&
                      Object.entries(slot.dims).every(([key, share]) => !share || component.dimensions.includes(label(key))))
                      .map((item) => ({value: item.component_no, label: item.name}))}
                    onChange={(value) => setAssign({...assign, [slot.slot]: value})} />
                </label>)}
                <Button disabled={pickedPreset.slots.some((slot) => !assign[slot.slot])} onClick={() => void applyPreset()}>复制到当前设计</Button>
              </Card>}
              {design.preset && <p>来源预设 #{design.preset.id} · 版本 {design.preset.revision}</p>}
              {design.parts.map((part, i) => {
                const component = options.components.find((entry) => entry.component_no === part.component);
                return <Card key={i} size="small" style={{marginTop: 12}}>
                  <Space wrap>
                    <label className="composition-field">部件位<Input disabled={readOnly} value={part.slot} onChange={(event) => updatePart(i, {slot: event.target.value})} /></label>
                    <label className="composition-field">配件<Select showSearch optionFilterProp="label" disabled={readOnly} value={part.component || undefined}
                      placeholder="请选择天然石配件" style={{minWidth: 230}}
                      options={options.components.filter((item) => !item.disabled || item.component_no === part.component).map((item) => ({
                        value: item.component_no,
                        label: `${item.name} · ${item.component_no.slice(-6)}（${item.dimensions.join("/")}）` + (item.disabled ? "（已停用）" : ""),
                      }))} onChange={(value) => updatePart(i, {component: value, dims: defaultDimsForComponent(value), material: undefined})} /></label>
                    <label className="composition-field">占比<InputNumber disabled={readOnly} min={0} max={100} value={part.share} onChange={(value) => updatePart(i, {share: value ?? 0})} /></label>
                    <Checkbox disabled={readOnly} checked={part.include} onChange={(event) => updatePart(i, {include: event.target.checked})}>计入</Checkbox>
                    {!readOnly && <Checkbox checked={fixed.includes(i)} onChange={(event) => setFixed(event.target.checked ? [...fixed, i] : fixed.filter((index) => index !== i))}>预填保留</Checkbox>}
                    {!readOnly && <Button type="link" danger onClick={() => removePart(i)}>移除</Button>}
                  </Space>
                  <Space wrap style={{marginTop: 8}}>
                    {component?.dimensions.map((key) => {
                      const currentKey = Object.keys(part.dims).find((value) => label(value) === key) ?? key;
                      return <label key={key} className="composition-field">{key}比例<InputNumber min={0} disabled={readOnly}
                        value={part.dims[currentKey] ?? 0} onChange={(value) => updatePart(i, {dims: {...part.dims, [currentKey]: value ?? 0}})} /></label>;
                    })}
                    {component?.dimensions.includes("颜色") && <label className="composition-field">颜色保留<Select<Element[]>
                      mode="multiple" allowClear disabled={readOnly} placeholder="默认规则" value={part.color_keep} options={elem}
                      onChange={(value) => updatePart(i, {color_keep: value.length ? value : undefined})} /></label>}
                  </Space>
                  <Space wrap style={{marginTop: 8}}>
                    <label className="composition-field">物料<Select<number> allowClear disabled={readOnly} value={part.material}
                      placeholder="选择库存规格（选填）"
                      notFoundContent="该配件暂无库存规格，请先去「配件库 → 配件库存」新建"
                      options={options.materials.filter((item) => item.component_no === part.component).map((item) => ({
                        value: item.id, label: `#${item.id} · ${Object.values(item.specification).join(" / ")}`,
                      }))} onChange={(value) => updatePart(i, {material: value})} /></label>
                    <label className="composition-field">数量<InputNumber min={1} precision={0} disabled={readOnly} value={part.quantity}
                      onChange={(value) => updatePart(i, {quantity: value ?? undefined})} /></label>
                    <label className="composition-field">面积依据<Select allowClear disabled={readOnly} value={part.shape} placeholder="沿用物料规格"
                      options={[{value: "round", label: "珠形"}, {value: "flat", label: "非珠形"}]}
                      onChange={(value) => updatePart(i, {shape: value})} /></label>
                    {(part.shape === "flat" ? [["length_mm", "长"], ["width_mm", "宽"]] : [["diameter_mm", "直径"]]).map(([key, name]) =>
                      <label className="composition-field" key={key}>{name}（毫米）<InputNumber min={0.001} disabled={readOnly}
                        value={part[key as "length_mm"]} onChange={(value) => updatePart(i, {[key]: value ?? undefined})} /></label>)}
                  </Space>
                </Card>;
              })}
            </Card>
            <Card size="small" title="产品层设置">
              <Space wrap>
                <label className="composition-field">方向行<Select<Element> allowClear disabled={readOnly} value={design.direction?.[0]}
                  options={elem} onChange={(value) => setDesign({...design, direction: value ? [value, design.direction?.[1] ?? 0] : undefined})} /></label>
                {design.direction && <label className="composition-field">方向占比<InputNumber min={0} max={100} disabled={readOnly} value={design.direction[1]}
                  onChange={(value) => setDesign({...design, direction: [design.direction![0], value ?? 0]})} /></label>}
                <label className="composition-field">产品层保留<Select<Element[]> mode="multiple" allowClear disabled={readOnly}
                  value={design.keep} options={elem} placeholder="不截断"
                  onChange={(value) => setDesign({...design, keep: value.length ? value : undefined})} /></label>
              </Space>
            </Card>
          </Space>
          <Space direction="vertical" className="full-width">
            <Card size="small" title="产品构成">
              {loading && <Typography.Text type="secondary">服务器正在计算…</Typography.Text>}
              {calcError && <Alert type="warning" message={calcError} />}
              <Bars value={calculated?.composition ?? active.composition} />
              {calculated?.info.direction_validation && <p>{calculated.info.direction_validation}</p>}
              {calculated?.info.notice && <Alert type="warning" message={calculated.info.notice} />}
              {calculated && design.keep && <><p>截断前</p><Bars value={calculated.record.untruncated_composition} /></>}
              {!readOnly && <>
                <Button style={{marginTop: 12}} type="primary" disabled={!calculated || loading} onClick={saveDesign}>预览保存改动</Button>
                {!loading && !calculated && <Typography.Text type="secondary" style={{display: "block", marginTop: 6, fontSize: 12}}>
                  {!design.parts.length ? "请先点击左侧「添加部件」至少添加一个天然石部件。" :
                    design.parts.some((p) => !p.component) ? "请为所有部件选择对应的「配件」后即可自动重算并保存。" :
                    "请检查左侧各部件维度比例是否有效。"}
                </Typography.Text>}
              </>}
            </Card>
            {calculated && <>
              {calculated.precheck && <Precheck result={calculated.precheck} />}
              {calculated.precheck_error && <Alert type="warning" message="模拟客群预检暂不可用。" />}
              <Card size="small" title="用料清单">
                <List size="small" dataSource={calculated.materials.items} renderItem={(item) => <List.Item>
                  {options.components.find((row) => row.component_no === item.component)?.name ?? item.component} · 物料 {item.material ?? "未填"} · 数量 {item.quantity ?? "未填"}
                </List.Item>} />
                {!!calculated.materials.issues.length && <Alert type="warning" message={calculated.materials.issues.map((item) => item.message).join("；")} />}
              </Card>
            </>}
          </Space>
        </div>}
      </>}
    </>}
    {tab === "stale" && <>
      <List dataSource={stale.items} locale={{emptyText: "本页没有过期引用。"}} renderItem={(item) => <List.Item actions={[
        <Button key="edit" onClick={() => {setSelection(item.id); setTab("design");}}>打开作品</Button>,
      ]}>
        <List.Item.Meta avatar={moduleWrite && <Checkbox checked={staleSelected.includes(item.id)} onChange={(event) => {
          setBatch(undefined);
          setStaleSelected(event.target.checked ? [...staleSelected, item.id] : staleSelected.filter((id) => id !== item.id));
        }} disabled={staleSelected.length >= 20 && !staleSelected.includes(item.id)} />}
          title={item.product_code} description={item.references.map((ref) => `${ref.reference} · ${ref.stored} → ${ref.current ?? "已移除"}`).join("、")} />
      </List.Item>} />
      <Space wrap>
        {moduleWrite && <Button disabled={!staleSelected.length} onClick={() => void refreshBatch()}>预览重算（{staleSelected.length} 件）</Button>}
        {staleBefore && <Button onClick={() => setStaleBefore(undefined)}>返回最新</Button>}
        {stale.next_before && <Button onClick={() => setStaleBefore(stale.next_before!)}>较早记录</Button>}
      </Space>
      {batch && <Card title={`批量重算预览 · ${batch.items.length} 件`} extra={<Button type="primary" onClick={confirmBatch}>确认并重算</Button>}>
        <p>更新 Orfate 构成。当前批次没有 Shopify 写入。</p>
        {batch.items.map((item) => <Card size="small" title={item.product_code} key={item.id}>
          <div className="composition-compare"><div><p>当前构成</p><Bars value={item.before} /></div><div><p>重算结果</p><Bars value={item.after} /></div></div>
        </Card>)}
      </Card>}
    </>}
    <Drawer title="构成历史" open={!!history} onClose={() => setHistory(undefined)} width={480}>
      <List dataSource={history ?? []} renderItem={(row) => <List.Item><Space direction="vertical" className="full-width">
        <Space><LocalTime date={row.computed_at} /><Tag>{row.code_version}</Tag>{row.current && <Tag>当前</Tag>}</Space>
        <Bars value={row.composition} />
      </Space></List.Item>} />
    </Drawer>
  </Space>;
}
