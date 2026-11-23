import { useEffect, useState } from "react";
import { Alert, Button, Card, Checkbox, Descriptions, Drawer, Empty, Image, Input, InputNumber, List, Modal, QRCode, Select, Space, Spin, Table, Tag, Typography } from "antd";
import { api } from "./api";
import type { GovernanceAction } from "./Governance";
import { LocalTime } from "./interactions";
import { catalogErrorText as errorText } from "./messages";

type Piece = {id: number; piece_no: string; product_code: string; batch_no: string; status: string; created_at: string};
type PieceDetail = Piece & {
  version: number; can_service_card: boolean;
  photos: {id: number; taken_at: string}[];
  history: {occurred_at: string; old_value: string | null; new_value: string; reason: string | null}[];
};
type Listing = {items: Piece[]; before: number | null; can_configure: boolean};
type Numbering = {version: number; prefix: string; by_product: boolean; start_at: number};
type ServiceAction = "reissue" | "return" | "exchange" | "repair";
type ServiceForm = {order_no:string; action:ServiceAction; reason:string; resellable:boolean};
type Replacement = {code:string; qr:string};
const serviceLabels = {reissue:"补发卡片",return:"退货作废卡片",exchange:"换货作废卡片",repair:"维修保留卡片"};
const statuses: Record<string, string> = {allocated: "已分配", card_bound: "已绑卡", sold: "已售出",
  held: "已登记持有", released: "已解除持有", retired: "已停用", returned:"已退回待检"};
const statusText = (status: string) => statuses[status] ?? status;

export function PiecesPanel({revision, onAction}: {revision: number; onAction: (action: GovernanceAction) => void}) {
  const [listing, setListing] = useState<Listing>();
  const [before, setBefore] = useState<number>();
  const [search, setSearch] = useState("");
  const [pieceId, setPieceId] = useState<number>();
  const [piece, setPiece] = useState<PieceDetail>();
  const [config, setConfig] = useState<Numbering>();
  const [error, setError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [service, setService] = useState<ServiceForm>();
  const [replacement, setReplacement] = useState<Replacement>();
  const [serviceError, setServiceError] = useState("");
  const [savingService, setSavingService] = useState(false);

  useEffect(() => {
    let current = true;
    const query = new URLSearchParams({search});
    if (before != null) query.set("before", String(before));
    api<Listing>(`/pieces?${query}`).then(rows => {
      if (current) { setListing(rows); setError(""); }
    }).catch(failure => { if (current) setError(errorText(failure)); });
    return () => { current = false; };
  }, [revision, refresh, search, before]);

  useEffect(() => {
    let current = true;
    if (pieceId != null) {
      api<PieceDetail>(`/pieces/${pieceId}`).then(row => {
        if (current) { setPiece(row); setDetailError(""); }
      }).catch(failure => { if (current) setDetailError(errorText(failure)); });
    }
    return () => { current = false; };
  }, [pieceId, revision, refresh]);

  async function editNumbering() {
    setLoading(true);
    try {
      setConfig(await api<Numbering>("/pieces/numbering"));
      setError("");
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setLoading(false);
    }
  }

  const valid = config && /^[A-Z][A-Z0-9]{0,15}$/.test(config.prefix) &&
    Number.isSafeInteger(config.start_at) && config.start_at > 0 && config.start_at < 10**15;
  const example = valid && `${config.prefix}${config.by_product ? "-款式ID" : ""}-${String(config.start_at).padStart(8, "0")}`;

  function saveNumbering() {
    if (!config || !valid) return;
    onAction({
      title: "修改作品编号规则", path: "/pieces/numbering", fields: config,
      preview: <Space direction="vertical">
        <Typography.Text>编号示例 {example}</Typography.Text>
        <Typography.Text>已发放的编号保留，起始号用于尚未开始的编号序列。</Typography.Text>
      </Space>,
    });
    setConfig(undefined);
  }

  async function applyService() {
    if (!piece || !service) return;
    setSavingService(true);
    setServiceError("");
    try {
      const result = await api<{issued:Replacement | null}>(`/pieces/${piece.id}/card-service`, {...service,version:piece.version});
      setReplacement(result.issued ?? undefined);
      setService(undefined);
      setRefresh(value => value+1);
    } catch (failure) {setServiceError(errorText(failure));}
    finally {setSavingService(false);}
  }

  return <Space direction="vertical" className="full-width" size="middle">
    {error && <Alert type="error" message={error} />}
    <Space wrap>
      <Input.Search placeholder="作品编号" allowClear onSearch={value => {setSearch(value); setBefore(undefined);}} />
      <Button onClick={() => setRefresh(value => value + 1)}>刷新</Button>
      {listing?.can_configure && <Button onClick={editNumbering} loading={loading}>编号设置</Button>}
    </Space>
    <Table rowKey="id" loading={!listing && !error} dataSource={listing?.items ?? []} pagination={false} scroll={{x: 620}}
      columns={[
        {title: "作品编号", render: (_, row) => <Button type="link" onClick={() => {
          setPiece(undefined); setDetailError(""); setPieceId(row.id);
        }}>{row.piece_no}</Button>},
        {title: "作品编码", dataIndex: "product_code"},
        {title: "成品批次", dataIndex: "batch_no"},
        {title: "状态", render: (_, row) => <Tag>{statusText(row.status)}</Tag>},
        {title: "分配时间", render: (_, row) => <LocalTime date={row.created_at} />},
      ]} />
    <Space>
      {before != null && <Button onClick={() => setBefore(undefined)}>返回首页</Button>}
      {listing?.before != null && <Button onClick={() => setBefore(listing.before!)}>下一页</Button>}
    </Space>
    <Drawer open={pieceId != null} title={piece?.piece_no ?? "作品详情"} onClose={() => setPieceId(undefined)}
      width={720} rootClassName="responsive-drawer"
      extra={<Button onClick={() => setRefresh(value => value + 1)}>刷新</Button>}>
      {detailError && <Alert type="error" message={detailError} />}
      {!piece && !detailError && <Spin />}
      {piece && <Space direction="vertical" className="full-width" size="middle">
        <Descriptions column={2} size="small" items={[
          {key: "product", label: "作品编码", children: piece.product_code},
          {key: "batch", label: "成品批次", children: piece.batch_no},
          {key: "status", label: "状态", children: <Tag>{statusText(piece.status)}</Tag>},
          {key: "time", label: "分配时间", children: <LocalTime date={piece.created_at} />},
        ]} />
        {piece.can_service_card && <Button onClick={() => {
          setServiceError(""); setService({order_no:"",action:"reissue",reason:"",resellable:false});
        }}>处理卡片</Button>}
        <Card size="small" title="单件实拍图">
          {piece.photos.length ? <Image.PreviewGroup><Space wrap align="start">
            {piece.photos.map(photo => <Space key={photo.id} direction="vertical">
              <Image width={152} height={126} style={{objectFit: "cover"}} alt={`${piece.piece_no} 单件实拍`}
                src={`/admin/v1/pieces/${piece.id}/photos/${photo.id}`} />
              <LocalTime date={photo.taken_at} />
            </Space>)}
          </Space></Image.PreviewGroup> : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无单件实拍图。" />}
        </Card>
        <Card size="small" title="状态时间线">
          <List dataSource={piece.history} locale={{emptyText: "暂无状态变更记录。"}} renderItem={row => <List.Item>
            <List.Item.Meta title={row.old_value ? `${statusText(row.old_value)} → ${statusText(row.new_value)}` : statusText(row.new_value)}
              description={<Space wrap><LocalTime date={row.occurred_at} />{row.reason}</Space>} />
          </List.Item>} />
        </Card>
      </Space>}
    </Drawer>
    <Modal title="处理卡片" open={!!service} onCancel={() => setService(undefined)}
      onOk={() => void applyService()} okText="确认处理" confirmLoading={savingService}
      okButtonProps={{disabled:!service?.reason.trim() || !/^OF-[A-F0-9]{32}$/.test(service?.order_no ?? "")}}>
      {service && <Space direction="vertical" className="full-width">
        {serviceError && <Alert type="error" message={serviceError} />}
        <label>已核实的子订单号 <Input value={service.order_no} maxLength={35}
          onChange={event => setService({...service,order_no:event.target.value.trim().toUpperCase()})} /></label>
        <label>处理方式 <Select className="full-width" value={service.action}
          onChange={(action:ServiceAction) => setService({...service,action,resellable:false})}
          options={Object.entries(serviceLabels).map(([value,label]) => ({value,label}))} /></label>
        {(service.action === "return" || service.action === "exchange") &&
          <Checkbox checked={service.resellable} onChange={event => setService({...service,resellable:event.target.checked})}>
            已检验可再售
          </Checkbox>}
        <label>处理原因 <Input value={service.reason} maxLength={240}
          onChange={event => setService({...service,reason:event.target.value})} /></label>
        <p>{service.action === "repair" ? "保留原卡片和持有登记。" : service.action === "reissue"
          ? "作废旧码。新卡仅在此次操作后显示。" : "作废旧卡并解除持有登记。"}</p>
      </Space>}
    </Modal>
    <Modal title="补发的新卡片" open={!!replacement} onCancel={() => setReplacement(undefined)} footer={null}>
      {replacement && <Space direction="vertical">
        <QRCode value={replacement.qr} />
        <Typography.Text copyable>{replacement.code}</Typography.Text>
      </Space>}
    </Modal>
    <Modal title="作品编号设置" open={!!config} onCancel={() => setConfig(undefined)}
      onOk={saveNumbering} okText="继续确认" okButtonProps={{disabled: !valid}}>
      {config && <Space direction="vertical" className="full-width">
        <label>前缀 <Input value={config.prefix} maxLength={16}
          onChange={event => setConfig({...config, prefix: event.target.value.toUpperCase()})} /></label>
        <label>起始号 <InputNumber value={config.start_at} min={1} max={10**15 - 1} precision={0}
          onChange={value => setConfig({...config, start_at: value ?? 0})} /></label>
        <Checkbox checked={config.by_product} onChange={event => setConfig({...config, by_product: event.target.checked})}>
          按款式分别编号
        </Checkbox>
        {example && <Typography.Text>新序列示例 {example}</Typography.Text>}
      </Space>}
    </Modal>
  </Space>;
}
