/** 前端展示用中文标签 */

export const STATUS_LABEL: Record<string, string> = {
  DRAFT: "待启动",
  ACTIVE: "执行中",
  PAUSED: "已暂停",
  WAITING_USER: "等待用户",
  WAITING_APPROVAL: "等待审批",
  BLOCKED: "已阻塞",
  VERIFYING: "验证中",
  COMPLETED: "已完成",
  FAILED: "失败",
  CANCELLED: "已取消",
  EXPIRED: "已过期",
  PENDING: "待处理",
  READY: "就绪",
  RUNNING: "执行中",
  SUCCEEDED: "已成功",
  SKIPPED: "已跳过（无效）",
  APPROVED: "已批准",
  REJECTED: "已拒绝",
  EDITED_AND_APPROVED: "改参并批准",
};

export const RISK_LABEL: Record<string, string> = {
  low: "低风险",
  medium: "中风险",
  high: "高风险",
  critical: "严重风险",
};

export function statusLabel(status: string): string {
  return STATUS_LABEL[status] || status;
}

export function riskLabel(risk: string): string {
  return RISK_LABEL[risk.toLowerCase()] || risk;
}
