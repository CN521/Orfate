import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Alert, App, Badge, Button, Card, ConfigProvider, Drawer, Empty, Form, Input,
  Layout, List, Menu, Modal, Select, Space, Spin, Tabs, Tag, Typography,
} from "antd";
import zhCN from "antd/locale/zh_CN";
import {
  ApiError, api, type Challenge, type SearchResult, type UndoPreview, type User, type Workspace,
} from "./api";
import { Factor } from "./Factor";
import type { GovernanceAction } from "./Governance";
import { BatchPreview, Changes, LocalTime } from "./interactions";
import { catalogErrorText, errorText, modules, severity } from "./messages";
import "antd/dist/reset.css";
import "./styles.css";

const { Title, Text } = Typography;
const Governance = lazy(() => import("./Governance").then(({ Governance }) => ({ default: Governance })));
const LibraryPanel = lazy(() => import("./Supply").then(({ LibraryPanel }) => ({default: LibraryPanel})));
const ProcurementPanel = lazy(() => import("./Supply").then(({ ProcurementPanel }) => ({default: ProcurementPanel})));
const CompositionPanel = lazy(() => import("./Composition").then(({ CompositionPanel }) => ({default: CompositionPanel})));
const CatalogPanel = lazy(() => import("./Catalog").then(({ CatalogPanel }) => ({default: CatalogPanel})));
const InventoryPanel = lazy(() => import("./Inventory").then(({ InventoryPanel }) => ({default: InventoryPanel})));
const PiecesPanel = lazy(() => import("./Pieces").then(({ PiecesPanel }) => ({default: PiecesPanel})));
const ShippingPanel = lazy(() => import("./Shipping").then(({ ShippingPanel }) => ({default: ShippingPanel})));
const AfterSalesPanel = lazy(() => import("./AfterSales").then(({ AfterSalesPanel }) => ({default: AfterSalesPanel})));
const CustomersPanel = lazy(() => import("./Customers").then(({ CustomersPanel }) => ({default: CustomersPanel})));
const SalesPanel = lazy(() => import("./Sales").then(({ SalesPanel }) => ({default: SalesPanel})));
const SystemSettings = lazy(() => import("./SystemSettings").then(({ SystemSettings }) => ({default: SystemSettings})));
const reversalNames: Record<string, string> = {
  variant_price: "规格价格", product_status: "商品状态", publication: "发布渠道", inventory_adjust: "可售量调整",
};
const reversalStatuses: Record<string, string> = {ACTIVE: "有效", DRAFT: "草稿", UNLISTED: "仅直达链接", ARCHIVED: "已归档"};
const reversalValue = (value: string | number | boolean) => typeof value === "boolean" ?
  (value ? "已发布" : "未发布") : typeof value === "number" && value > 0 ? `+${value}` :
    reversalStatuses[String(value)] ?? String(value);
const ShopifySync = lazy(() => import("./ShopifySync").then(({ ShopifySync }) => ({default: ShopifySync})));
const ReadingAI = lazy(() => import("./ReadingAI").then(({ ReadingAI }) => ({default: ReadingAI})));

function Login({ onSuccess, initialError }: { onSuccess: () => void; initialError: string }) {
  const [challenge, setChallenge] = useState<Challenge>();
  const [error, setError] = useState(initialError);
  const [busy, setBusy] = useState(false);

  async function login(values: object) {
    setBusy(true);
    setError("");
    try {
      setChallenge(await api<Challenge>("/auth/login", values));
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return <main className="login">
    <Card className="login-card">
      <Text className="wordmark">Orfate</Text>
      <Title level={2}>{challenge ? "两步验证" : "管理工具登录"}</Title>
      {error && <Alert type="error" showIcon message={error} className="form-alert" />}
      {challenge
        ? <Factor challenge={challenge} onSuccess={onSuccess} onBack={() => setChallenge(undefined)} />
        : <Form layout="vertical" requiredMark={false} onFinish={login} initialValues={{ preferred: "totp" }}>
          <Form.Item label="账号" name="account" rules={[{ required: true }]}>
            <Input autoComplete="username" autoFocus maxLength={254} />
          </Form.Item>
          <Form.Item label="密码" name="password" rules={[{ required: true }]}>
            <Input.Password autoComplete="current-password" maxLength={1024} />
          </Form.Item>
          <Form.Item label="首次登录验证方式" name="preferred" extra="超级管理员使用通行密钥。">
            <Select options={[{ value: "totp", label: "验证器应用" }, { value: "webauthn", label: "通行密钥" }]} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy} block>继续</Button>
        </Form>}
    </Card>
  </main>;
}

type Panel = "alerts" | "operations" | "search" | "backups";

const pendingSources = [
  ["orders", "订单与发货"],
  ["aftersales", "售后待审核"],
];

const moduleDescriptions: Record<string, string> = {
  library: "管理天然石色号、属性标签、配件设计、规格库存与预设模板。",
  composition: "组合天然石配件计算作品五行占比，并在上架前完成客群预检。",
  products: "查看与管理上架商品、价格毛利、渠道发布及 Shopify 同步状态。",
  procurement: "维护供应商资料、新建采购单并登记原料与成品收货批次。",
  inventory: "管理原料与成品库位、生产入库、盘点对账与批次成本。",
  pieces: "查看单件作品编号、绑定随机码卡与实拍图记录。",
  orders: "处理顾客订单拣货、绑卡、实拍核验与发货履约。",
  aftersales: "审核顾客提交的售后申请、附件证据与处理决定。",
  customers: "查询客户、档案、持有与同意记录；按字段组脱敏并对完整出生信息与删户执行重验留痕。",
  analytics: "查看订单与销售汇总列表（不含利润与毛利计算），用于与 Shopify 销售报表核对。",
  governance: "管理员工账号、模块与字段权限、权限模板及审批规则。",
  approvals: "处理待我审批、我发起的申请及冷静期预约事项。",
  system: "核对 Shopify 同步批次、越界漂移、AI 解读提示词版本及受控系统参数。",
};

const navGroups: { label: string; keys: string[] }[] = [
  { label: "商品与五行", keys: ["library", "composition", "products"] },
  { label: "采购与库存", keys: ["procurement", "inventory", "pieces"] },
  { label: "订单与客户", keys: ["orders", "aftersales", "customers", "analytics"] },
];

function WorkspacePage({ user, onLogout }: { user: User; onLogout: () => void }) {
  const { message } = App.useApp();
  const [data, setData] = useState<Workspace>();
  const [page, setPage] = useState("home");
  const [compositionPending, setCompositionPending] = useState(false);
  const [compositionProduct, setCompositionProduct] = useState<number>();
  const [collapsed, setCollapsed] = useState(false);
  const [menu, setMenu] = useState(false);
  const [panel, setPanel] = useState<Panel>();
  const [matches, setMatches] = useState<SearchResult[]>([]);
  const [term, setTerm] = useState("");
  const [operation, setOperation] = useState<{ number: string; preview: UndoPreview }>();
  const [action, setAction] = useState<GovernanceAction>();
  const [scheduledAt, setScheduledAt] = useState("");
  const [revision, setRevision] = useState(0);
  const [intakeToken, setIntakeToken] = useState("");
  const [reason, setReason] = useState("");
  const [challenge, setChallenge] = useState<Challenge>();
  const [busy, setBusy] = useState(false);
  const [workspaceError, setWorkspaceError] = useState("");
  const [actionError, setActionError] = useState("");

  function handleError(failure: unknown) {
    if (failure instanceof ApiError && failure.code === "login_required") {
      onLogout();
    } else {
      void message.error(errorText(failure));
    }
  }

  async function load(passive = false) {
    try {
      setData(await api<Workspace>(passive ? "/workspace?passive=true" : "/workspace"));
      setWorkspaceError("");
    } catch (failure) {
      setWorkspaceError(errorText(failure));
      if (failure instanceof ApiError && failure.code === "login_required") onLogout();
    }
  }

  useEffect(() => {
    void load();
    const refresh = () => {
      if (document.visibilityState === "visible") void load(true);
    };
    const timer = window.setInterval(refresh, 30_000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  async function logout() {
    try {
      await api("/auth/logout", {});
      onLogout();
    } catch (failure) {
      handleError(failure);
    }
  }

  async function search(query: string) {
    if (!query.trim()) return;
    try {
      setMatches(await api<SearchResult[]>("/search", { term: query.trim() }));
      setTerm("");
      setPanel("search");
    } catch (failure) {
      handleError(failure);
    }
  }

  async function preview(number: string) {
    try {
      const result = await api<UndoPreview>(`/operations/${encodeURIComponent(number)}`);
      setOperation({number, preview: {...result,
        shopify_reversal: result.shopify_reversal ?? [],
        shopify_sync: result.shopify_sync ?? [],
      }});
    } catch (failure) {
      handleError(failure);
    }
  }

  function openAction(next: GovernanceAction) {
    setReason("");
    setScheduledAt("");
    setChallenge(undefined);
    setActionError("");
    setAction(next);
  }

  async function beginAction() {
    if (!reason.trim() && action?.path !== "/auth/intake-token") {
      setActionError("请填写原因。");
      return;
    }
    setBusy(true);
    setActionError("");
    try {
      setChallenge(await api<Challenge>("/auth/reauth", {}));
    } catch (failure) {
      setActionError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function applyAction(reauthentication?: string) {
    if (!action || !reauthentication) return;
    setBusy(true);
    try {
      const result = await api<{ cache_synced?: boolean; approval_id?: number; status?: string; token?: string; sync_status?: string }>(action.path, {
        ...action.fields, reason: reason.trim(), reauthentication,
        ...(action.schedule ? {scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null} : {}),
      });
      setAction(undefined);
      action.onSuccess?.();
      if (result.token) setIntakeToken(result.token);
      setOperation(undefined);
      setRevision((value) => value + 1);
      await load();
      if (result.cache_synced === false) {
        void message.warning("紧急停止已生效，Redis 状态同步失败。");
      } else {
        void message.success(result.sync_status === "pending" || result.status === "executed" && action.path.startsWith("/products/") ? "已排入 Shopify 同步队列。" :
          result.status === "held" ? "申请已暂停，详情见审批中心。" :
          result.approval_id && result.status !== "executed" || result.status === "pending" ? "已提交审批。" : "操作已完成。");
      }
    } catch (failure) {
      setChallenge(undefined);
      setActionError(["/products/", "/inventory/", "/pieces/", "/operations/"].some(prefix => action.path.startsWith(prefix)) ? catalogErrorText(failure) : errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  const availableModules = new Set(data?.modules ?? []);
  const menuItems = [
    { key: "home", label: "工作台首页" },
    ...navGroups
      .map((group) => ({
        type: "group" as const,
        label: group.label,
        children: group.keys
          .filter((key) => availableModules.has(key))
          .map((key) => ({ key, label: modules[key] })),
      }))
      .filter((group) => group.children.length > 0),
    {
      type: "group" as const,
      label: "治理与系统",
      children: [
        ...(data?.can_manage_accounts ? [{ key: "governance", label: "账号与权限" }] : []),
        { key: "approvals", label: "审批中心" },
        ...(availableModules.has("system") ? [{ key: "system", label: "系统与同步" }] : []),
      ],
    },
  ];

  const navigation = <Menu mode="inline" selectedKeys={[page]} onClick={({ key }) => {
    if (key === "composition") { setCompositionPending(false); setCompositionProduct(undefined); }
    setPage(key);
    setMenu(false);
  }} items={menuItems} />;
  const panelTitles: Record<Panel, string> = {
    alerts: "通知中心", operations: "最近操作", search: "搜索结果", backups: "镜像与备份状态",
  };
  const maySeeSystem = availableModules.has("system");
  const workflowShortcuts = [
    { key: "library", step: "STEP 01", title: "配件库建档", desc: "色卡测色建色号，录入标签与天然石配件" },
    { key: "procurement", step: "STEP 02", title: "采购与收货", desc: "登记供应商、下单采购并入库原料批次" },
    { key: "composition", step: "STEP 03", title: "产品构成", desc: "搭配部件与权重，算出五行并做客群预检" },
    { key: "products", step: "STEP 04", title: "商品与定价", desc: "审核毛利调价、上下架并同步 Shopify" },
    { key: "orders", step: "STEP 05", title: "订单与履约", desc: "拣货、绑卡、实拍核验并安排发货" },
  ].filter((item) => availableModules.has(item.key));

  return <Layout className="workspace">
    <Layout.Header className="workspace-header">
      <Button className="mobile-menu" onClick={() => setMenu(true)}>菜单</Button>
      <Button className="desktop-menu" onClick={() => setCollapsed(!collapsed)} aria-expanded={!collapsed}>
        {collapsed ? "展开导航" : "收起导航"}
      </Button>
      <span className="workspace-brand">
        <Text className="wordmark">Orfate</Text>
        <span className="workspace-brand-sub">Studio Admin</span>
      </span>
      <Input.Search
        className="search" placeholder="搜索订单号、作品编号或 SKU" aria-label="全局搜索"
        value={term} maxLength={120} onChange={(event) => setTerm(event.target.value)} onSearch={(query) => void search(query)}
      />
      {(maySeeSystem || availableModules.has("library")) && <Badge count={(data?.alerts.length ?? 0) + (data?.low_stock.length ?? 0) + (data?.spot_check_due.length ?? 0)} offset={[-6, 0]}>
        <Button aria-label="通知中心" onClick={() => setPanel("alerts")}><span aria-hidden>♢</span> 通知</Button>
      </Badge>}
      <Button onClick={() => setPanel("operations")}>最近操作</Button>
      <Badge count={data?.approvals.length} offset={[-6, 0]}>
        <Button onClick={() => setPage("approvals")}>待我审批</Button>
      </Badge>
      {data?.can_stop && <Button danger type="primary" disabled={data.stopped}
        onClick={() => openAction({ title: "确认一键紧急停止", path: "/emergency-stop", danger: true })}>
        紧急停止
      </Button>}
      <Text ellipsis className="account">{user.account}</Text>
      {data?.can_issue_intake && <Button onClick={() => openAction({title: "验证后领取录入令牌", path: "/auth/intake-token"})}>录入令牌</Button>}
      <Button type="text" onClick={() => void logout()}>退出</Button>
    </Layout.Header>
    {data?.stopped && <Alert banner showIcon type="error" message="紧急停止中：促销、自动化、向 Shopify 写入均已暂停" />}
    <Layout>
      {!collapsed && <Layout.Sider width={228} theme="light" className="workspace-sider">{navigation}</Layout.Sider>}
      <Drawer title="管理模块" placement="left" open={menu} onClose={() => setMenu(false)} width={265}>
        {navigation}
      </Drawer>
      <Layout.Content className="workspace-content">
        {workspaceError && <Alert showIcon type="error" message={workspaceError}
          action={<Button size="small" onClick={() => void load()}>重新加载</Button>} />}
        {!data && !workspaceError && <Spin />}
        {data && page === "home" && <>
          <div className="home-hero">
            <Title level={2} className="home-hero-title">欢迎回来，{user.account}</Title>
            <p className="home-hero-desc">按从原料建档到发货履约的顺序快速进入对应模块；所有写操作均受两步验证与操作审计保护。</p>
            {workflowShortcuts.length > 0 && <div className="workflow-steps">
              {workflowShortcuts.map((item) => <button type="button" key={item.key} className="workflow-step" onClick={() => setPage(item.key)}>
                <span className="workflow-step-num">{item.step}</span>
                <span className="workflow-step-title">{item.title}</span>
                <span className="workflow-step-desc">{item.desc}</span>
              </button>)}
            </div>}
          </div>
          <div className="cards">
            <Summary title="待我审批" value={data.approvals.length} onClick={() => setPage("approvals")} />
            {maySeeSystem && <Summary title="系统告警" value={data.alerts.length} onClick={() => setPanel("alerts")} />}
            {availableModules.has("library") && <Summary title="低于预警线的原料" value={data.low_stock.length} onClick={() => setPanel("alerts")} />}
            {availableModules.has("composition") && <Summary title="待录构成的作品" value={data.composition_pending_count}
              onClick={() => {setCompositionProduct(undefined); setCompositionPending(true); setPage("composition");}} />}
            {pendingSources.filter(([key]) => availableModules.has(key)).map(([key, title]) =>
              <Summary key={key} title={title} value={key === "orders" ? "前往处理 →" : "前往审核 →"} onClick={() => setPage(key)} />)}
            {maySeeSystem && <Summary title="镜像与备份状态"
              value={Object.keys(data.backups).length ? "查看状态 →" : "暂无记录"} onClick={() => setPanel("backups")} />}
          </div>
        </>}
        {data && (page === "approvals" || (page === "governance" && data.can_manage_accounts)) && <>
          <div className="page-header">
            <div>
              <Title level={2}>{page === "approvals" ? "审批中心" : "账号与权限"}</Title>
              <p className="page-subtitle">{moduleDescriptions[page]}</p>
            </div>
          </div>
          <Suspense fallback={<Spin />}>
            <Governance key={page} user={user} accountAccess={data.can_manage_accounts} accountWrite={data.can_edit_accounts}
              revision={revision} onAction={openAction} initial={page === "approvals" ? "approvals" : "accounts"} />
          </Suspense>
        </>}
        {data && page !== "home" && availableModules.has(page) && <>
          <div className="page-header">
            <div>
              <Title level={2}>{page === "system" ? "系统与同步" : modules[page]}</Title>
              {moduleDescriptions[page] && <p className="page-subtitle">{moduleDescriptions[page]}</p>}
            </div>
          </div>
          {page === "library" || page === "procurement"
            ? <Suspense fallback={<Spin />}>
                {page === "library"
                  ? <LibraryPanel revision={revision} onAction={openAction}
                      canIssueIntake={!!data.can_issue_intake}
                      onRequestIntakeToken={() => openAction({title: "验证后领取录入令牌", path: "/auth/intake-token"})} />
                  : <ProcurementPanel revision={revision} onAction={openAction} />}
              </Suspense>
            : page === "composition"
            ? <Suspense fallback={<Spin />}>
                <CompositionPanel key={`${compositionPending}:${compositionProduct}`} revision={revision}
                  onAction={openAction} initialPending={compositionPending} initialProductId={compositionProduct}
                  onOpenLibrary={availableModules.has("library") ? () => setPage("library") : undefined} />
              </Suspense>
            : page === "products"
            ? <Suspense fallback={<Spin />}><CatalogPanel revision={revision} onAction={openAction} onOperation={preview}
                onComposition={availableModules.has("composition") ? (id) => {
                  setCompositionPending(false); setCompositionProduct(id); setPage("composition");
                } : undefined} /></Suspense>
            : page === "inventory"
            ? <Suspense fallback={<Spin />}><InventoryPanel revision={revision} onAction={openAction} onOperation={preview} /></Suspense>
            : page === "pieces"
            ? <Suspense fallback={<Spin />}><PiecesPanel revision={revision} onAction={openAction} /></Suspense>
            : page === "orders"
            ? <Suspense fallback={<Spin />}><ShippingPanel /></Suspense>
            : page === "aftersales"
            ? <Suspense fallback={<Spin />}><AfterSalesPanel /></Suspense>
            : page === "customers"
            ? <Suspense fallback={<Spin />}><CustomersPanel revision={revision} onAction={openAction} /></Suspense>
            : page === "analytics"
            ? <Suspense fallback={<Spin />}><SalesPanel revision={revision} /></Suspense>
            : page === "system"
            ? <><Space style={{marginBottom: 14}}>
                <Button onClick={() => setPanel("alerts")}>查看告警</Button>
                <Button onClick={() => setPanel("backups")}>查看备份</Button>
              </Space><Suspense fallback={<Spin />}><Tabs items={[
                {key:"shopify", label:"Shopify 对账", children:<ShopifySync onAction={openAction} revision={revision} />},
                {key:"reading-ai", label:"AI 接口与提示词版本", children:<ReadingAI onAction={openAction} revision={revision} />},
                {key:"settings", label:"参数配置", children:<SystemSettings onAction={openAction} revision={revision} />},
              ]} /></Suspense></>
            : <Empty description="该模块将在后续阶段开放。" />}
        </>}
      </Layout.Content>
    </Layout>
    <Drawer title={panel && panelTitles[panel]} open={!!panel} onClose={() => setPanel(undefined)} width={520} rootClassName="responsive-drawer">
      {panel === "alerts" && !!data?.low_stock.length && <List header="采购补货提醒" dataSource={data.low_stock}
        renderItem={(item) => <List.Item actions={[<Button key="stock" type="link" onClick={() => {
          setPanel(undefined); setPage("library");
        }}>配件库</Button>]}>
          <List.Item.Meta title={item.component}
            description={`物料 #${item.id} · 生产库存 ${item.production} ${item.unit} · 预警 ${item.warning_quantity}`} />
        </List.Item>} />}
      {panel === "alerts" && !!data?.spot_check_due.length && <List header="批次抽检提醒" dataSource={data.spot_check_due}
        renderItem={(item) => <List.Item>
          <List.Item.Meta title={item.component} description={`物料 #${item.material_id} · 批次 #${item.id}`} />
        </List.Item>} />}
      {panel === "alerts" && maySeeSystem && <List dataSource={data?.alerts ?? []} locale={{ emptyText: "没有待处理告警。" }}
        renderItem={(alert) => <List.Item actions={data?.can_resolve_alert ? [
          <Button key="resolve" type="link" onClick={() => openAction({ title: "处理告警", path: `/alerts/${alert.id}/resolve` })}>标为已处理</Button>,
        ] : undefined}>
          <List.Item.Meta title={<Space><Tag color={alert.severity === "urgent" ? "error" : alert.severity === "important" ? "warning" : "default"}>
            {severity[alert.severity] ?? alert.severity}
          </Tag>{alert.content}</Space>} description={<LocalTime date={alert.created_at} />} />
        </List.Item>} />}
      {panel === "operations" && <List dataSource={data?.operations ?? []} locale={{ emptyText: "过去 30 天没有操作记录。" }}
        renderItem={(item) => <List.Item actions={[
          <Button key="preview" type="link" onClick={() => void preview(item.operation_no)}>{item.reversible ? "撤销预览" : "查看"}</Button>,
        ]}>
          <List.Item.Meta title={item.type}
            description={<Space><LocalTime date={item.created_at} />{item.batch_no && <Tag>批次</Tag>}</Space>} />
        </List.Item>} />}
      {panel === "search" && <List dataSource={matches} locale={{ emptyText: "没有找到可查看的记录，请核对编号。" }}
        renderItem={(match) => <List.Item><List.Item.Meta
          title={"valid" in match ? (match.valid ? "随机码有效" : "随机码无效") : match.reference}
          description={modules[match.module]} /></List.Item>} />}
      {panel === "backups" && <List dataSource={Object.entries(data?.backups ?? {})}
        locale={{ emptyText: "尚未收到备份任务状态。" }}
        renderItem={([key, record]) => <List.Item>
          <List.Item.Meta title={key === "backup_status" ? "数据库备份" : "媒体镜像"}
            description={<Space wrap>
              <Tag color={record.status === "ok" ? "success" : "error"}>{record.status === "ok" ? "成功" : "失败"}</Tag>
              {record.last_success_at && <LocalTime date={record.last_success_at} />}
              {record.bytes != null && <span>{record.bytes.toLocaleString()} 字节</span>}
              {record.objects != null && <span>{record.objects} 个对象</span>}
            </Space>} />
        </List.Item>} />}
    </Drawer>
    <Modal title={operation?.preview.reversible ? "撤销预览" : "操作详情"} open={!!operation}
      onCancel={() => setOperation(undefined)} footer={operation ? [
        <Button key="refresh" onClick={() => void preview(operation.number)}>刷新</Button>,
        ...(operation.preview.reversible ? [<Button key="undo" danger onClick={() => openAction({
          title: operation.preview.batch_no ? "确认整批撤销" : "确认撤销",
          path: `/operations/${encodeURIComponent(operation.number)}/undo`, danger: true,
          preview: operation.preview.shopify_reversal.length ? "撤销会恢复本地记录，并将 Shopify 反向写入排入队列。" : undefined,
        })}>继续撤销</Button>] : []),
      ] : null}>
      {operation && <Space direction="vertical" className="full-width">
        {operation.preview.batch_no && <BatchPreview targets={Array.from(new Set(
          operation.preview.changes.map((change) => `${change.table_name} #${change.record_id}`),
        )).map((label) => ({ key: label, label }))}
          shopify={operation.preview.shopify_reversal.length ? "将排队写入反向变更。" : "详见下方影响清单。"} approval="需要重新验证身份" />}
        {operation.preview.conflicts.length > 0 && <Alert type="error" message="记录已变更，无法撤销。"
          description={operation.preview.conflicts.map((entry) => `${entry.table} #${entry.record_id}`).join("、")} />}
        {operation.preview.external_impacts.length > 0 && <Alert type="warning" message="无法撤回的外部影响"
          description={operation.preview.external_impacts.map((impact) => JSON.stringify(impact)).join("、")} />}
        {operation.preview.undo_blocked && <Alert type="warning" message={operation.preview.undo_blocked} />}
        {operation.preview.shopify_reversal.length > 0 && <List header="Shopify 将写入" size="small"
          dataSource={operation.preview.shopify_reversal} renderItem={step => <List.Item>
            <Space wrap><Text>{reversalNames[step.action] ?? step.action}</Text><Text type="secondary">{step.target}</Text>
              <Text strong>{reversalValue(step.value)}</Text></Space>
          </List.Item>} />}
        {operation.preview.shopify_sync.length > 0 && (() => {
          const rows = operation.preview.shopify_sync;
          const failure = rows.find(row => row.status === "failed" || row.status === "blocked");
          if (failure) return <Alert type="error" message="Shopify 撤销同步失败"
            description={failure.failure === "shopify_reversal_conflict" ? "Shopify 当前值已变化，请核对后处理。" :
              failure.failure === "shopify_reversal_local_conflict" ? "本地已发起新的变更，请核对后处理。" : failure.failure} />;
          if (rows.every(row => row.status === "written")) return <Alert type="success" message="Shopify 已完成反向写入" />;
          return <Alert type="info" message={rows.some(row => row.batch_status === "held") ?
            "Shopify 反向写入等待批次确认" : "Shopify 反向写入正在排队"} />;
        })()}
        <Changes changes={operation.preview.changes} undo={operation.preview.reversible} />
      </Space>}
    </Modal>
    <Modal title="录入令牌" open={!!intakeToken} footer={null} onCancel={() => setIntakeToken("")}>
      <Typography.Paragraph>令牌一小时有效，请复制到本地录入工具。关闭窗口后清除显示。</Typography.Paragraph>
      <Typography.Paragraph code copyable>{intakeToken}</Typography.Paragraph>
    </Modal>
    <Modal title={action?.title} open={!!action} onCancel={() => setAction(undefined)} destroyOnHidden zIndex={1600}
      closable={!busy} maskClosable={!busy} keyboard={!busy}
      footer={challenge ? null : <Button type="primary" danger={action?.danger} loading={busy}
        onClick={() => void beginAction()}>确认并验证身份</Button>}>
      {actionError && <Alert type="error" showIcon message={actionError} className="form-alert" />}
      {action?.preview && !challenge && <div className="form-alert">{action.preview}</div>}
      {action?.path === "/emergency-stop" && <Alert type="warning" showIcon className="form-alert"
        message="促销、自动化和向 Shopify 写入将暂停。" />}
      {challenge
        ? <Factor challenge={challenge} onSuccess={(receipt) => void applyAction(receipt)} onBack={() => setChallenge(undefined)} />
        : <Form layout="vertical">
          {action?.schedule && <Form.Item label="预约生效（本地时间）" extra="留空时在规则规定的冷静期结束后执行。">
            <Input type="datetime-local" value={scheduledAt} onChange={(event) => setScheduledAt(event.target.value)} />
          </Form.Item>}
          {action?.path !== "/auth/intake-token" && <Form.Item label="原因" required>
          <Input.TextArea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={1000} rows={3} />
        </Form.Item>}</Form>}
    </Modal>
  </Layout>;
}

function Summary({ title, value, onClick }: { title: string; value: number | string; onClick: () => void }) {
  return <Button className="summary-card" onClick={onClick}>
    <Text>{title}</Text>
    <Text className={typeof value === "number" ? "summary-count" : "summary-status"}>{value}</Text>
  </Button>;
}

function Admin() {
  const [user, setUser] = useState<User>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function session() {
    try {
      setUser(await api<User>("/auth/session"));
      setError("");
    } catch (failure) {
      if (!(failure instanceof ApiError && failure.code === "login_required")) setError(errorText(failure));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void session(); }, []);
  if (loading) return <main className="login"><Spin /></main>;
  return user
    ? <WorkspacePage user={user} onLogout={() => setUser(undefined)} />
    : <Login initialError={error} onSuccess={() => void session()} />;
}

createRoot(document.getElementById("root")!).render(
  <ConfigProvider locale={zhCN} theme={{ token: {
    colorPrimary: "#2C2925",
    colorSuccess: "#4A6741",
    colorWarning: "#8B7355",
    colorError: "#8B3A2A",
    colorInfo: "#1F2B35",
    colorBgBase: "#F5F2EC",
    colorBgContainer: "#FBF9F5",
    colorBgElevated: "#FBF9F5",
    colorBorder: "#E0DBD0",
    colorBorderSecondary: "#E9E4DA",
    colorText: "#1A1916",
    colorTextSecondary: "#5C5750",
    borderRadius: 6,
    fontSize: 14,
    fontFamily: '"DM Sans", "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
  }, components: { Layout: { headerBg: "#FBF9F5", bodyBg: "#F5F2EC", siderBg: "#FBF9F5" } } }}>
    <App><Admin /></App>
  </ConfigProvider>,
);
