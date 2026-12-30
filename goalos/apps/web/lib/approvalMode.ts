export const APPROVAL_MODES = [
  {
    id: "ask",
    short: "每次询问",
    detail: "执行命令、修改工作区外文件或访问网络前，始终询问",
  },
  {
    id: "auto",
    short: "自动审批",
    detail: "仅在检测到潜在风险时询问",
  },
  {
    id: "full",
    short: "完全访问",
    detail: "不再询问，可自由访问你的文件、终端和网络",
  },
] as const;

export type ApprovalModeId = (typeof APPROVAL_MODES)[number]["id"];

export function isApprovalMode(value: string | null | undefined): value is ApprovalModeId {
  return value === "ask" || value === "auto" || value === "full";
}
