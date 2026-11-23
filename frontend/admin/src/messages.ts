import { ApiError } from "./api";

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
  hardware_required: "加急须使用已登记并通过设备认证的硬件安全密钥。",
  service_paused: "当前服务暂不可用。",
  not_found: "未找到这条记录。",
  packing_order_unavailable: "这个子订单目前无法打包或发货，请刷新查看状态。",
  packing_piece_mismatch: "这件作品与子订单的待拣规格不符，或尚未核对。",
  packing_piece_unavailable: "这件作品已被占用或无法打包，请换一件核对。",
  packing_photo_required: "请先用录入工具上传这件作品的实拍图。",
  packing_card_invalid: "随机码卡未通过校验，请重新扫描。",
  packing_card_unissued: "该随机码卡未登记，请换用本系统生成的卡片。",
  packing_card_used: "该卡片已用过，请换一张。",
  packing_incomplete: "请完成每件作品核对、实拍图和绑卡后再发货。",
};

export const governanceText: Record<string, string> = {
  accounts: "账号", organization: "组织", templates: "权限模板", rules: "审批规则",
  approvals: "审批中心", audit: "操作日志", review: "待我审批", mine: "我发起的", all: "全部记录",
  pending: "待审批", approved: "已批准", cooling_off: "冷静期", scheduled: "预约等待",
  executed: "已执行", held: "已挂起", void: "已作废", cancelled: "已取消",
  target_changed: "对象已变更，须重新提交", overdue: "已逾期，须确认", approval_authority_changed: "审批权限已变更",
  catalog_conditions_changed: "商品状态或改价条件已变化，须重新预览并提交",
  emergency_stop: "紧急停止中", approve: "批准", cancel: "取消申请", reschedule: "修改预约并重新提交",
  expedite: "加急", confirm: "确认执行挂起事项",
  none: "免审核", supervisor: "上级审核", role: "指定角色审核", two_person: "双人审核", two_super_admins: "两位超级管理员",
  "staff.freeze": "冻结超级管理员", "staff.unfreeze": "解冻超级管理员",
  "emergency_stop.release": "解除紧急停止", "approval_rule.update": "修改审批规则", "permission_rule.update": "修改权限模板",
  "grant.field_birth": "授予出生信息权限", "grant.sensitive_action": "授予敏感操作权限",
  "permission.field.grant": "授予字段组权限",
  "price.update": "改价", "price.bulk_update": "批量改价", "product.publish": "商品上下架",
};

export function errorText(error: unknown) {
  return error instanceof Error ? errors[error.message] ?? "请求失败，请重试。" : "请求失败，请重试。";
}

export function catalogErrorText(error: unknown) {
  if (error instanceof ApiError && typeof error.details?.message === "string") return error.details.message;
  return errorText(error);
}
