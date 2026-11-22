import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Alert, Button, Card, Descriptions, Form, Input, InputNumber, List, Select, Space, Switch, Table, Tabs, Tag, Tree, Typography } from "antd";
import type { DataNode } from "antd/es/tree";
import { api, type User } from "./api";
import { LocalTime } from "./interactions";
import { errorText, governanceText as t, modules } from "./messages";

export type GovernanceAction = {
  title: string;
  path: string;
  fields?: Record<string, unknown>;
  schedule?: boolean;
  danger?: boolean;
  preview?: ReactNode;
  onSuccess?: () => void;
};

type Account = {
  id: number; account: string; level: string; status: string; department: string;
  supervisor_id: number | null; template_id: number | null; template: string | null;
  factor: string | null; last_login: string | null; devices: number;
};
type Template = {id: number; name: string; version: number; permissions: string[]; accounts: string[]};
type Grants = {manageable: string[]; grants: {permission_key: string; template_id: number; granted_by: string; approved_by: string; effective_at: string}[]};
type Rule = {id: number; version: number; operation_key: string; approval_method: string; reviewer_role?: string;
  priority: number; cooldown_minutes: number; conditions: Record<string, unknown>; requirements: Record<string, boolean>};
type Rules = {cooldown: number; locked: string[]; rules: Rule[]};
type Approval = {
  id: number; operation_key: string; status: string; target_type: string; target_id: number | null; reason: string;
  rule: {mode: string; cooldown_minutes: number}; rule_id: number | null; applicant: string; reviewer: string | null;
  execute_after: string | null; scheduled_for: string | null; held_reason: string | null;
  actions: string[]; impacts: unknown; proposal: unknown; expedited_by: number | null;
};

const base = "/governance";
const modes = ["none", "supervisor", "role", "two_person", "two_super_admins"];
const moduleKeys = Object.keys(modules).flatMap((key) => [`module.${key}:read`, `module.${key}:write`]);
const templateKeys = [...moduleKeys, "system.accounts:read", "system.accounts:write", "system.emergency_stop", "intake.submit",
  "field.cost", "field.supplier", "field.margin", "field.contact", "field.birth",
  "action.birth.full", "action.customer.export", "action.customer.delete"];
const options = (values: string[]) => values.map((value) => ({ value, label: t[value] ?? value }));
const localDate = (date: string | null) => date ? <LocalTime date={date} /> : "—";

function organizationTree(accounts: Account[]) {
  const byManager = new Map<number | null, Account[]>();
  const ids = new Set(accounts.map((account) => account.id));
  for (const account of accounts) {
    const manager = account.supervisor_id && ids.has(account.supervisor_id) ? account.supervisor_id : null;
    byManager.set(manager, [...(byManager.get(manager) ?? []), account]);
  }
  const included = new Set<number>();
  function include(entries: Account[]): DataNode[] {
    return entries.flatMap((account) => {
      if (included.has(account.id)) return [];
      included.add(account.id);
      return [{
        key: account.id, title: `${account.account} · ${account.department ?? "未设置部门"}`,
        children: include(byManager.get(account.id) ?? []),
      }];
    });
  }
  return [...include(byManager.get(null) ?? []), ...include(accounts)];
}

function Countdown({ date }: {date: string}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, []);
  const seconds = Math.max(0, Math.ceil((Date.parse(date) - now) / 1000));
  if (!seconds) return <Tag>等待系统执行</Tag>;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds % 3600 / 60);
  return <Tag>剩余 {hours} 时 {minutes} 分 {seconds % 60} 秒</Tag>;
}

export function Governance({ user, accountAccess, accountWrite, onAction, revision, initial }: {
  user: User; accountAccess: boolean; accountWrite: boolean; onAction: (action: GovernanceAction) => void;
  revision: number; initial: string;
}) {
  const superAdmin = user.level === "super_admin";
  const [tab, setTab] = useState(initial);
  const [scope, setScope] = useState("review");
  const [auditKind, setAuditKind] = useState("operations");
  const [before, setBefore] = useState<number>();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [rules, setRules] = useState<Rules>();
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [audit, setAudit] = useState<Record<string, unknown>[]>([]);
  const [staff, setStaff] = useState<number>();
  const [grants, setGrants] = useState<Grants>();
  const [key, setKey] = useState<string>();
  const [error, setError] = useState("");
  const [ruleForm] = Form.useForm();
  const [templateForm] = Form.useForm();
  const selected = accounts.find((item) => item.id === staff);
  const self = accounts.find((item) => item.account === user.account);

  useEffect(() => {
    let live = true;
    setError("");
    const read = async (passive = false) => {
      const query = before ? `&before=${before}` : "";
      try {
        if (tab === "approvals") {
          const rows = await api<Approval[]>(`${base}/approvals?scope=${scope}${query}&passive=${passive}`);
          if (live) setApprovals(rows);
        } else if (tab === "audit") {
          const rows = await api<Record<string, unknown>[]>(`${base}/audit?kind=${auditKind}${query}`);
          if (live) setAudit(rows);
        } else if (tab === "rules") {
          const rows = await api<Rules>(`${base}/rules`);
          if (live) setRules(rows);
        } else {
          const [staffRows, templateRows] = await Promise.all([
            api<Account[]>(`${base}/accounts`), api<Template[]>(`${base}/templates`),
          ]);
          if (live) { setAccounts(staffRows); setTemplates(templateRows); }
        }
      } catch (failure) { if (live) setError(errorText(failure)); }
    };
    void read();
    const timer = tab === "approvals" ? window.setInterval(() => {
      if (document.visibilityState === "visible") void read(true);
    }, 15_000) : undefined;
    return () => { live = false; window.clearInterval(timer); };
  }, [tab, scope, auditKind, before, revision]);

  useEffect(() => {
    setGrants(undefined);
    setKey(undefined);
    if (!staff || tab !== "accounts") return;
    let live = true;
    api<Grants>(`${base}/accounts/${staff}/permissions`)
      .then((data) => { if (live) setGrants(data); })
      .catch((failure) => { if (live) setError(errorText(failure)); });
    return () => { live = false; };
  }, [staff, tab, revision]);

  const path = (suffix: string) => base + suffix;
  const propose = (action: string, fields: Record<string, unknown> = {}, schedule = true) =>
    onAction({title: t[action] ?? action, path: path("/approvals"), fields: {action, ...fields}, schedule});
  const choice = (value: number) => accounts.find((account) => account.id === value)?.account ?? "—";
  const pagination = (rows: {id: unknown}[]) => <Space>
    {before && <Button onClick={() => setBefore(undefined)}>返回最新记录</Button>}
    {rows.length === 100 && <Button onClick={() => setBefore(Number(rows.at(-1)?.id))}>较早记录</Button>}
  </Space>;

  return <Space direction="vertical" size="middle" className="full-width">
    <Tabs activeKey={tab} onChange={(value) => { setBefore(undefined); setTab(value); }} items={[
      ...(accountAccess ? ["accounts", "organization", "templates"] : []), "approvals",
      ...(superAdmin ? ["rules", "audit"] : []),
    ].map((value) => ({key: value, label: t[value]}))} />
    {error && <Alert type="error" message={error} showIcon />}
    {tab === "accounts" && <>
      <List dataSource={accounts} pagination={{pageSize: 10}} renderItem={(item) => <List.Item
        actions={[<Button key="detail" onClick={() => setStaff(item.id)}>账号与权限</Button>]}>
        <List.Item.Meta title={item.account} description={`${item.department ?? "未设置部门"} · ${item.level} · ${item.status}`} />
      </List.Item>} />
      {selected && <Card title={selected.account}>
        <Descriptions size="small" column={2} items={[
          {key: "supervisor", label: "直属主管", children: selected.supervisor_id ? choice(selected.supervisor_id) : "—"},
          {key: "template", label: "权限模板", children: selected.template ?? "—"},
          {key: "factor", label: "两步验证", children: selected.factor ?? "待登记"},
          {key: "device", label: "设备数", children: selected.devices},
          {key: "login", label: "最近登录", children: localDate(selected.last_login)},
        ]} />
        <Space wrap>
          {superAdmin && selected.level === "super_admin" && selected.account !== user.account &&
            <Button danger onClick={() => propose(selected.status === "frozen" ? "staff.unfreeze" : "staff.freeze", {target_id: selected.id}, false)}>
              {selected.status === "frozen" ? "发起解冻" : "发起冻结"}
            </Button>}
          {accountWrite && selected.level !== "super_admin" && selected.id !== self?.id && (superAdmin || selected.supervisor_id === self?.id) &&
            <Button danger={selected.status === "active"} onClick={() => onAction({
              title: selected.status === "active" ? "停用账号" : "恢复账号", path: path(`/accounts/${selected.id}/status`),
              fields: {status: selected.status === "active" ? "disabled" : "active"},
            })}>{selected.status === "active" ? "停用" : "恢复"}</Button>}
        </Space>
        <List size="small" dataSource={grants?.grants ?? []} locale={{emptyText: "暂无单独授权。"}}
          renderItem={(grant) => <List.Item actions={accountWrite && selected.id !== self?.id && (superAdmin || selected.supervisor_id === self?.id) ? [
            <Button key="revoke" type="link" danger onClick={() => onAction({
              title: `收回 ${grant.permission_key}`, path: path(`/accounts/${selected.id}/permissions`),
              fields: {key: grant.permission_key, revoke: true},
            })}>收回</Button>,
          ] : []}>
            <List.Item.Meta title={grant.permission_key} description={<Space wrap>
              <span>{`来源 ${grant.template_id ? "模板" : "单独授予"} · 授予人 ${grant.granted_by ?? "—"} · 批准人 ${grant.approved_by ?? "—"}`}</span>
              <LocalTime date={grant.effective_at} />
            </Space>} />
          </List.Item>} />
        {accountWrite && !!grants?.manageable.length && <Space wrap>
          <Select showSearch options={options(grants.manageable)} value={key} onChange={setKey} placeholder="选择要授予的权限" style={{minWidth: 260}} />
          <Button disabled={!key} onClick={() => onAction({
            title: `授予 ${key}`, path: path(`/accounts/${selected.id}/permissions`), fields: {key},
          })}>提交授权</Button>
        </Space>}
      </Card>}
      {accountWrite && <Card title="新建账号">
        <Form layout="vertical" initialValues={{level: "employee"}} onFinish={(fields) => onAction({
          title: "创建账号", path: path("/accounts"), fields: {...fields, supervisor_id: fields.supervisor_id ?? self?.id},
        })}>
          <Form.Item name="account" label="账号" rules={[{required: true}]}><Input maxLength={80} /></Form.Item>
          <Form.Item name="department" label="部门" rules={[{required: true}]}><Input maxLength={80} /></Form.Item>
          {superAdmin && <>
            <Form.Item name="level" label="级别"><Select options={[{value: "employee", label: "普通账户"}, {value: "admin", label: "管理员"}]} /></Form.Item>
            <Form.Item name="supervisor_id" label="直属主管"><Select options={accounts.filter((item) => item.status === "active").map((item) => ({value: item.id, label: item.account}))} placeholder="默认选择当前账号" /></Form.Item>
          </>}
          <Form.Item name="template_id" label="权限模板"><Select allowClear options={templates.map((item) => ({value: item.id, label: item.name}))} /></Form.Item>
          <Button htmlType="submit">继续</Button>
        </Form>
      </Card>}
    </>}
    {tab === "organization" && accounts.length > 0 &&
      <Tree selectable={false} defaultExpandAll showLine treeData={organizationTree(accounts)} />}
    {tab === "templates" && <>
      <List dataSource={templates} renderItem={(item) => <List.Item>
        <Space direction="vertical" className="full-width">
          <Typography.Text strong>{item.name}</Typography.Text>
          <Space wrap>{item.permissions.map((permission) => <Tag key={permission}>{permission}</Tag>)}</Space>
          <span>已套用账号　{item.accounts.join("、") || "无"}</span>
          {superAdmin && <Space wrap>
            <Button onClick={() => templateForm.setFieldsValue({target_id: item.id, target_version: item.version, name: item.name, permissions: item.permissions})}>编辑模板</Button>
            <Select placeholder="选择要单独同步的账号" value={null} style={{width: 220}}
              options={accounts.filter((entry) => entry.level !== "super_admin").map((entry) => ({value: entry.id, label: entry.account}))}
              onChange={(id: number) => onAction({title: `同步 ${item.name} 至 ${choice(id)}`, path: path(`/accounts/${id}/template`),
                fields: {template_id: item.id, version: item.version}})} />
          </Space>}
        </Space>
      </List.Item>} />
      {superAdmin && <Card title="提交权限模板变更">
        <Form form={templateForm} layout="vertical" onFinish={(fields) => propose("permission_rule.update", fields)}>
          <Form.Item hidden name="target_id"><Input /></Form.Item>
          <Form.Item hidden name="target_version"><Input /></Form.Item>
          <Form.Item name="name" label="模板名称" rules={[{required: true}]}><Input maxLength={80} /></Form.Item>
          <Form.Item name="permissions" label="默认权限" extra="字段组和敏感操作只作为建议，须在账号上单独申请审批。">
            <Select mode="multiple" options={options(templateKeys)} />
          </Form.Item>
          <Space><Button htmlType="submit">提交审批</Button><Button onClick={() => templateForm.resetFields()}>清空</Button></Space>
        </Form>
      </Card>}
    </>}
    {tab === "rules" && rules && <>
      <Card title={`锁定清单 · 冷静期 ${rules.cooldown} 分钟`}>
        <Space wrap>{rules.locked.map((action) => <Tag key={action}>{t[action] ?? action}</Tag>)}</Space>
        <Form layout="inline" onFinish={(fields) => propose("approval_rule.update", fields)} style={{marginTop: 16}}>
          <Form.Item name="locked_cooldown_minutes" rules={[{required: true}]}>
            <InputNumber min={rules.cooldown} precision={0} placeholder="分钟" />
          </Form.Item>
          <Button htmlType="submit">申请延长</Button>
        </Form>
      </Card>
      <List dataSource={rules.rules} renderItem={(item) => <List.Item actions={[
        <Button key="edit" onClick={() => ruleForm.setFieldsValue({
          target_id: item.id, target_version: item.version, action: item.operation_key, mode: item.approval_method,
          priority: item.priority, cooldown_minutes: item.cooldown_minutes, approver_role: item.reviewer_role,
          ...item.conditions, departments: (item.conditions.departments as string[] | undefined)?.join(","),
          reason_required: item.requirements?.reason_required ?? true, reauth_required: item.requirements?.reauth_required ?? true,
        })}>编辑</Button>,
      ]}><List.Item.Meta title={item.operation_key} description={`${t[item.approval_method]} · 冷静期 ${item.cooldown_minutes} 分钟 · 优先级 ${item.priority}`} /></List.Item>} />
      <Card title="提交审批规则变更">
        <Form form={ruleForm} layout="vertical" initialValues={{mode: "supervisor", reason_required: true, reauth_required: true}}
          onFinish={({target_id, target_version, departments, ...rule}) => propose("approval_rule.update", {
            target_id, target_version, rule: {...rule, departments: departments?.split(",").map((value: string) => value.trim()).filter(Boolean)},
          })}>
          <Form.Item hidden name="target_id"><Input /></Form.Item>
          <Form.Item hidden name="target_version"><Input /></Form.Item>
          <Form.Item name="action" label="操作键" rules={[{required: true}]}><Input placeholder="price.update" /></Form.Item>
          <Form.Item name="mode" label="审批方式"><Select options={options(modes)} /></Form.Item>
          <Form.Item name="approver_role" label="指定审核角色"><Select allowClear options={options(["employee", "admin", "super_admin"])} /></Form.Item>
          <Form.Item name="min_count" label="数量阈值"><InputNumber min={1} precision={0} /></Form.Item>
          <Form.Item name="min_change_pct" label="幅度阈值（%）"><InputNumber min={0} max={100} /></Form.Item>
          <Form.Item name="above_change_pct" label="幅度必须超过（%）"><InputNumber min={0} max={100} /></Form.Item>
          <Form.Item name="departments" label="适用部门"><Input placeholder="多个部门用逗号分隔" /></Form.Item>
          <Form.Item name="cooldown_minutes" label="冷静期（分钟）"><InputNumber min={0} precision={0} /></Form.Item>
          <Form.Item name="priority" label="优先级"><InputNumber min={0} precision={0} /></Form.Item>
          <Form.Item name="reason_required" label="必须填原因" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item name="reauth_required" label="要求重新验证" valuePropName="checked"><Switch /></Form.Item>
          <Space><Button htmlType="submit">提交审批</Button><Button onClick={() => ruleForm.resetFields()}>清空</Button></Space>
        </Form>
      </Card>
    </>}
    {tab === "approvals" && <>
      <Space wrap>
        <Select value={scope} options={options(superAdmin ? ["review", "mine", "all"] : ["review", "mine"])}
          onChange={(value) => { setScope(value); setBefore(undefined); }} />
        {superAdmin && <Button onClick={() => propose("emergency_stop.release")}>申请解除紧急停止</Button>}
      </Space>
      <List dataSource={approvals} locale={{emptyText: "暂无审批记录。"}} renderItem={(item) => <List.Item>
        <Space direction="vertical" className="full-width">
          <Space wrap><Typography.Text strong>#{item.id} · {t[item.operation_key] ?? item.operation_key}</Typography.Text>
            <Tag>{t[item.status] ?? item.status}</Tag>{item.expedited_by && <Tag>已加急</Tag>}
            {item.execute_after && ["approved", "cooling_off", "scheduled"].includes(item.status) && <Countdown date={item.execute_after} />}
          </Space>
          <Descriptions size="small" column={2} items={[
            {key: "object", label: "对象", children: item.target_id ? `${item.target_type} #${item.target_id}` : "系统"},
            {key: "rule", label: "规则来源", children: item.rule_id ? `规则 #${item.rule_id}` : t[item.rule.mode] ?? "系统规则"},
            {key: "applicant", label: "发起人", children: item.applicant},
            {key: "reviewer", label: "批准人", children: item.reviewer ?? "—"},
            {key: "reason", label: "原因", children: item.reason},
            {key: "when", label: "申请生效时间", children: localDate(item.scheduled_for)},
            {key: "due", label: "实际可执行时间", children: localDate(item.execute_after)},
            {key: "hold", label: "挂起原因", children: item.held_reason ? t[item.held_reason] : "—"},
          ]} />
          {item.proposal != null && <Typography.Paragraph code>{JSON.stringify(item.proposal)}</Typography.Paragraph>}
          {item.impacts != null && <Typography.Paragraph>影响清单　{JSON.stringify(item.impacts)}</Typography.Paragraph>}
          <Space wrap>{item.actions.map((action) => <Button key={action} danger={action === "expedite"} onClick={() => onAction({
            title: t[action], path: path(`/approvals/${item.id}/${action}`), schedule: action === "reschedule",
          })}>{t[action]}</Button>)}</Space>
        </Space>
      </List.Item>} />
      {pagination(approvals)}
    </>}
    {tab === "audit" && <>
      <Select value={auditKind} onChange={(value) => { setAuditKind(value); setBefore(undefined); }} options={[
        {value: "operations", label: "操作记录"}, {value: "access", label: "访问记录"}, {value: "history", label: "变更历史"},
      ]} />
      <Table rowKey={(item) => String(item.id)} size="small" dataSource={audit} pagination={{pageSize: 20}} scroll={{x: 560}}
        columns={[
          {key: "id", title: "编号", render: (_, item) => String(item.id)},
          {key: "time", title: "时间", render: (_, item) => localDate(String(item.created_at ?? item.accessed_at ?? item.occurred_at))},
          {key: "operator", title: "操作人编号", render: (_, item) => String(item.actor_id ?? item.staff_id ?? "—")},
          {key: "action", title: "操作", render: (_, item) => String(item.type ?? item.action ?? item.field_name)},
        ]}
        expandable={{expandedRowRender: (item) => <Descriptions size="small" column={1}
          items={Object.entries(item).map(([name, value]) => ({key: name, label: name, children: String(value ?? "—")}))} />}}
      />
      {pagination(audit as {id: number}[])}
    </>}
  </Space>;
}
