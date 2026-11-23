import { useEffect, useRef, useState } from "react";
import { Alert, Modal } from "antd";

export function ShippingScan({onScan, onClose}: {onScan: (text: string) => void; onClose: () => void}) {
  const video = useRef<HTMLVideoElement>(null);
  const callbacks = useRef(onScan);
  callbacks.current = onScan;
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let closed = false;
    let stop: (() => void) | undefined;
    async function start() {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera unavailable");
        const { BrowserMultiFormatReader } = await import("@zxing/browser");
        if (closed || !video.current) return;
        const reader = new BrowserMultiFormatReader();
        const controls = await reader.decodeFromConstraints(
          {video: {facingMode: {ideal: "environment"}}, audio: false},
          video.current,
          (result, _error, controls) => {
            if (closed || !result) return;
            closed = true;
            controls.stop();
            callbacks.current(result.getText());
          },
        );
        stop = () => controls.stop();
        if (closed) stop();
      } catch {
        if (!closed) setFailed(true);
      }
    }
    void start();
    return () => {
      closed = true;
      stop?.();
    };
  }, []);

  return <Modal open title="相机扫码" onCancel={onClose} footer={null} width={460}>
    {failed ? <Alert type="warning" showIcon message="无法打开相机。可关闭窗口，使用扫码枪或手动输入。" /> :
      <video className="shipping-camera" ref={video} autoPlay muted playsInline aria-label="扫码相机画面" />}
  </Modal>;
}
