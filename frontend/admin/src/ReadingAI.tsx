import { useEffect, useState } from "react";
import { Alert, Button, Card, Empty, Form, Input, List, Select, Space, Spin, Tag } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { errorText } from "./messages";

const path = "/system/reading-ai";
const variants = [
  ["default", "通用正文"], ["robust", "稳健模式"], ["uncertain", "稳健无结论"], ["no_current", "无当期需求"],
] as const;
const outcomes: Record<string,string> = {writing:"生成中", ready:"已生成", failed:"失败", timeout:"超时"};
type Copy = {
  provider: "fixture" | "fallback";
  model: string;
  prompt: string;
  fallback_copy: Record<typeof variants[number][0], string>;
};
type Version = Copy & {id:number; active:boolean; created_at:string};
type State = {
  versions: Version[];
  can_edit: boolean;
  failures: {reading_id:string; model:string; copy_version_id:number; generated_at:string; can_retry:boolean}[];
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
  return <Space direction="vertical" size="middle" style={{width:"100%"}}>
    {error && <Alert type="error" message={error} />}
    <Card title="AI 接口与提示词版本" size="small">
      <Space wrap>
        <Tag color="green">当前启用 v{active.id}</Tag>
        <Select aria-label="浏览文案版本" value={current.id} onChange={setSelected}
          options={state.versions.map(item => ({value:item.id, label:`v${item.id} · ${item.model}${item.active ? " · 启用" : ""}`}))} />
        {state.can_edit && !current.active &&
          <Button onClick={() => onAction({
            title:`启用文案 v${current.id}`, path:`${path}/versions/${current.id}/activate`,
            fields:{expected_active_id:active.id}, preview:`后续测算将用 v${current.id}。已保存的解读沿用原版本。`,
          })}>启用此版本</Button>}
      </Space>
      <Form form={form} layout="vertical" style={{marginTop:16}} disabled={!state.can_edit}
        onFinish={values => onAction({title:"保存新的提示词与预写文案版本", path:`${path}/versions`, fields:values,
          preview:"生成一个新版本。保存后可单独选择启用。"})}>
        <Form.Item label="服务商" name="provider" rules={[{required:true}]}>
          <Select options={[{value:"fixture", label:"本地生成样例"}, {value:"fallback", label:"仅使用预写文案"}]} />
        </Form.Item>
        <Form.Item label="模型标识" name="model" rules={[{required:true, pattern:/^[a-zA-Z0-9._-]{1,64}$/}]}>
          <Input maxLength={64} />
        </Form.Item>
        <Form.Item label="英文提示词" name="prompt" rules={[{required:true, whitespace:true}]}>
          <Input.TextArea maxLength={4000} autoSize={{minRows:2,maxRows:6}} />
        </Form.Item>
        {variants.map(([field, label]) =>
          <Form.Item key={field} label={`${label}（英文）`} name={["fallback_copy",field]} rules={[{required:true, whitespace:true}]}>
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
            preview:`使用原提示词 v${item.copy_version_id} 重试一次。`,
          })}>重试一次</Button>,
        ] : undefined}>
          <List.Item.Meta title={item.reading_id}
            description={<>{item.model} · v{item.copy_version_id} · <LocalTime date={item.generated_at} /></>} />
        </List.Item>} />
    </Card>
    <Card title="最近的 AI 调用" size="small">
      <List dataSource={state.calls} locale={{emptyText:"暂无调用记录"}} renderItem={item => <List.Item>
        <List.Item.Meta title={`${item.purpose} · ${item.provider} · ${item.model} · v${item.copy_version_id}`}
          description={<><LocalTime date={item.started_at} /> · {outcomes[item.outcome] ?? item.outcome}
            {item.elapsed_ms !== null && ` · ${item.elapsed_ms} ms`}<br />{item.input_fields.join(", ")}</>} />
      </List.Item>} />
    </Card>
  </Space>;
}
