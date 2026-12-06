import { useEffect, useState } from "react";
import { Alert, Button, Card, Empty, Form, Input, List, Select, Space, Spin, Tag, Typography } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

const path = "/system/reading-ai";
const variants = [
  ["default", "通用正文"], ["robust", "稳健模式"], ["uncertain", "稳健无结论"], ["no_current", "无当期需求"],
] as const;
const providers: Record<string, string> = {
  openai: "OpenAI 兼容接口（DeepSeek / OpenAI / OpenRouter）",
  fixture: "本地生成样例",
  fallback: "仅使用预写文案",
};
const outcomes: Record<string,string> = {writing:"生成中", ready:"已生成", failed:"失败", timeout:"超时"};
const outcomeColors: Record<string, string> = {writing:"processing", ready:"green", failed:"red", timeout:"orange"};
type Copy = {
  provider: "openai" | "fixture" | "fallback";
  model: string;
  prompt: string;
  fallback_copy: Record<typeof variants[number][0], string>;
};
type Version = Copy & {id:number; active:boolean; created_at:string};
type State = {
  versions: Version[];
  can_edit: boolean;
  failures: {reading_id:string; lang?: "en" | "zh"; model:string; copy_version_id:number; generated_at:string; can_retry:boolean}[];
  calls: {purpose:string; provider:string; model:string; copy_version_id:number; input_fields:string[];
    started_at:string; elapsed_ms:number | null; outcome:string}[];
};

export function ReadingAI({onAction, revision}: {onAction:(action:GovernanceAction) => void; revision:number}) {
  const [state, setState] = useState<State>();
  const [selected, setSelected] = useState<number>();
  const [error, setError] = useState("");
  const [form] = Form.useForm<Copy>();
  useEffect(() => {
    let live = true;
    setError("");
    void api<State>(path).then(value => { if (live) setState(value); },
      reason => { if (live) setError(errorText(reason)); });
    return () => { live = false; };
  }, [revision]);

  const active = state?.versions.find(version => version.active);
  const current = state?.versions.find(version => version.id === selected) ?? active;
  useEffect(() => {
    if (current) form.setFieldsValue({
      provider:current.provider, model:current.model, prompt:current.prompt, fallback_copy:current.fallback_copy,
    });
  }, [form, current]);

  if (!state) return error ? <Alert type="error" message={error} /> : <Spin />;
  if (!current || !active) return <Empty description="没有可用的文案版本。" />;

  const finished = state.calls.filter(c => c.outcome === "ready" || c.outcome === "failed" || c.outcome === "timeout");
  const fallbackCount = finished.filter(c => c.outcome !== "ready").length;
  const fallbackRate = finished.length ? `${Math.round((fallbackCount / finished.length) * 100)}%` : "—";

  return <Space direction="vertical" size="middle" style={{width:"100%"}}>
    {error && <Alert type="error" message={error} />}
    <Card title="AI 接口与提示词版本" size="small">
      <Space wrap>
        <Tag color="green">当前启用 v{active.id} · {active.model}</Tag>
        <Select aria-label="浏览文案版本" value={current.id} onChange={setSelected}
          options={state.versions.map(item => ({value:item.id, label:`v${item.id} · ${item.provider} / ${item.model}${item.active ? " · 启用" : ""}`}))} />
        {state.can_edit && !current.active &&
          <Button onClick={() => onAction({
            title:`启用文案 v${current.id}`, path:`${path}/versions/${current.id}/activate`,
            fields:{expected_active_id:active.id}, preview:`后续测算将用 v${current.id}（${current.provider} / ${current.model}）。已保存的解读沿用原版本。`,
          })}>启用此版本</Button>}
      </Space>
      <Form form={form} layout="vertical" style={{marginTop:16}} disabled={!state.can_edit}
        onFinish={values => onAction({title:"保存新的提示词与预写文案版本", path:`${path}/versions`, fields:values,
          preview:"生成一个新版本。保存后可单独选择启用。"})}>
        <Form.Item label="服务商" name="provider" rules={[{required:true}]}>
          <Select options={[
            {value:"openai", label:providers.openai},
            {value:"fixture", label:providers.fixture},
            {value:"fallback", label:providers.fallback},
          ]} />
        </Form.Item>
        <Form.Item label="模型标识" name="model"
          extra="例如 DeepSeek 填 deepseek-chat，OpenAI 填 gpt-4o-mini，OpenRouter 填 openai/gpt-4o-mini。"
          rules={[{required:true, pattern:/^[a-zA-Z0-9._:/-]{1,128}$/}]}>
          <Input maxLength={128} />
        </Form.Item>
        <Form.Item label="基础提示词（System Prompt）" name="prompt"
          extra="中文前台 /zh 下系统会自动附加简体中文输出约束，且仅向模型传入脱敏后的五行结构化字段。"
          rules={[{required:true, whitespace:true}]}>
          <Input.TextArea maxLength={4000} autoSize={{minRows:2,maxRows:6}} />
        </Form.Item>
        {variants.map(([field, label]) =>
          <Form.Item key={field} label={`${label}（英文兜底文案）`} name={["fallback_copy",field]} rules={[{required:true, whitespace:true}]}>
            <Input.TextArea maxLength={4000} autoSize={{minRows:2,maxRows:6}} />
          </Form.Item>)}
        {state.can_edit && <Button type="primary" htmlType="submit">保存为新版</Button>}
      </Form>
    </Card>
    <Card title="回落预写文案的解读" size="small">
      <List dataSource={state.failures} locale={{emptyText:"暂无失败或超时记录"}}
        renderItem={item => <List.Item actions={state.can_edit && item.can_retry ? [
          <Button key="retry" size="small" onClick={() => onAction({
            title:"重试生成此解读", path:`${path}/readings/${item.reading_id}/retry`,
            fields:{lang: item.lang ?? "en"},
            preview:`使用原提示词 v${item.copy_version_id} 重试一次（语言：${item.lang === "zh" ? "简体中文" : "English"}）。`,
          })}>重试一次</Button>,
        ] : undefined}>
          <List.Item.Meta title={<Space>{item.reading_id}<Tag>{item.lang === "zh" ? "中文" : "EN"}</Tag></Space>}
            description={<>{item.model} · v{item.copy_version_id} · <LocalTime date={item.generated_at} /></>} />
        </List.Item>} />
    </Card>
    <Card title="最近的 AI 调用" size="small" extra={
      <Space>
        <Typography.Text type="secondary">近期完成 {finished.length} 次 · 回落率 {fallbackRate}</Typography.Text>
      </Space>
    }>
      <List dataSource={state.calls} locale={{emptyText:"暂无调用记录"}} renderItem={item => <List.Item>
        <List.Item.Meta
          title={<Space><span>{item.purpose} · {providers[item.provider] ?? item.provider} · {item.model} · v{item.copy_version_id}</span><Tag color={outcomeColors[item.outcome]}>{outcomes[item.outcome] ?? item.outcome}</Tag></Space>}
          description={<><LocalTime date={item.started_at} />
            {item.elapsed_ms !== null && ` · ${item.elapsed_ms} ms`}<br />传参字段：{item.input_fields.join(", ")}</>} />
      </List.Item>} />
    </Card>
  </Space>;
}
