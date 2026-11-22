export const modules: Record<string, string> = {
  procurement: "采购与供应商",
  library: "配件库",
  composition: "产品构成工作台",
  products: "商品",
  inventory: "库存与生产",
  custom_design: "定制设计工作台",
  custom_orders: "定制工单",
  orders: "订单",
  pieces: "作品编号与持有",
  aftersales: "售后",
  customers: "客户与档案",
  merch_rules: "推荐规则",
  promotions: "促销与自动化",
  outreach: "营销触达",
  membership: "会员与积分",
  support: "客服",
  analytics: "经营数据",
  system: "系统",
};

export const severity: Record<string, string> = { urgent: "紧急", important: "重要", info: "提示" };

export const errors: Record<string, string> = {
  login_required: "验证失败或会话已过期，请检查后重试。",
  forbidden: "当前账号无权执行此操作。",
  validation_failed: "请检查填写的内容。",
  operation_conflict: "记录状态或版本已改变，请刷新后重新查看。",
  reason_required: "请填写原因。",
  reauthentication_required: "请重新进行两步验证。",
  service_paused: "当前服务暂不可用。",
  not_found: "未找到这条记录。",
};

export function errorText(error: unknown) {
  return error instanceof Error ? errors[error.message] ?? "请求失败，请重试。" : "请求失败，请重试。";
}
