import { useState } from "react";
import { Alert, Button, Form, Input, Space, Typography } from "antd";
import { startAuthentication, startRegistration } from "@simplewebauthn/browser";
import { api, type Challenge } from "./api";
import { errorText } from "./messages";

export function Factor({ challenge, onSuccess, onBack }: {
  challenge: Challenge;
  onSuccess: (receipt?: string) => void;
  onBack: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function verify(code?: string) {
    setBusy(true);
    setError("");
    try {
      let proof: object = { code };
      if (challenge.method === "register_webauthn") {
        proof = await startRegistration({ optionsJSON: challenge.options });
      } else if (challenge.method === "webauthn") {
        proof = await startAuthentication({ optionsJSON: challenge.options });
      }
      const result = await api<{ reauthentication?: string }>("/auth/verify", {
        challenge: challenge.challenge, proof,
      });
      onSuccess(result.reauthentication);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return <Space direction="vertical" size="middle" className="full-width">
    {error && <Alert type="error" message={error} showIcon />}
    {challenge.method === "register_totp" && <Alert type="info" showIcon
      message="在验证器应用中添加 Orfate 账号，选择基于时间的六位验证码。"
      description={<Typography.Text code copyable>{challenge.setup_key}</Typography.Text>}
    />}
    {challenge.method === "totp" || challenge.method === "register_totp"
      ? <Form layout="vertical" onFinish={({ code }) => void verify(code)}>
        <Form.Item label="验证码" name="code" rules={[{ required: true, pattern: /^\d{6}$/, message: "请输入六位验证码。" }]}>
          <Input autoFocus maxLength={6} inputMode="numeric" autoComplete="one-time-code" />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={busy} block>验证</Button>
      </Form>
      : <Button type="primary" loading={busy} onClick={() => void verify()} block>
        {challenge.method === "register_webauthn" ? "登记通行密钥" : "使用通行密钥验证"}
      </Button>}
    <Button type="link" onClick={onBack} disabled={busy}>返回</Button>
  </Space>;
}
