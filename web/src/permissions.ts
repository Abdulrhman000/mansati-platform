/**
 * ما يُعرض للمستخدم من إجراءات بحسب أدواره في الجلسة. عرض لا حراسة: الخادم هو صاحب القرار، وقد يرفض
 * ما ظهر هنا (نطاق الإدارة، وفصل المهام). الجدول نسخة من ``permissions`` في حزمة السياسة لما تستعمله
 * الشاشات، ويطابقها ``parity.test.ts``.
 */
import type { SessionInfo } from "./api/identity";

export type Action =
  | "library.search"
  | "framework.read"
  | "org.read"
  | "evidence.read"
  | "evidence.submit"
  | "evidence.replace"
  | "evidence.link"
  | "evidence.approve"
  | "evidence.conflict.resolve"
  | "gap.read"
  | "gap.run"
  | "gap.link"
  | "draft.read"
  | "draft.request"
  | "draft.approve"
  | "draft.review";

const OWNER = "criterion_owner";
const CONTRIBUTOR = "evidence_contributor";
const REVIEWER = "reviewer";

export const ACTION_ROLES: Record<Action, readonly string[]> = {
  "library.search": ["system_admin", OWNER, REVIEWER],
  "framework.read": ["system_admin", OWNER, CONTRIBUTOR, REVIEWER],
  "org.read": ["system_admin", OWNER, CONTRIBUTOR, REVIEWER],
  "evidence.read": [OWNER, CONTRIBUTOR, REVIEWER],
  "evidence.submit": [CONTRIBUTOR],
  "evidence.replace": [OWNER],
  "evidence.link": [OWNER],
  "evidence.approve": [REVIEWER],
  "evidence.conflict.resolve": [REVIEWER],
  "gap.read": [OWNER, CONTRIBUTOR, REVIEWER],
  "gap.run": [OWNER, REVIEWER],
  "gap.link": [OWNER],
  "draft.read": [OWNER, REVIEWER],
  "draft.request": [OWNER],
  "draft.approve": [OWNER],
  "draft.review": [REVIEWER],
};

const holding = (info: SessionInfo, action: Action) =>
  info.roles.filter((g) => ACTION_ROLES[action].includes(g.role));

/** بنطاق الجهة كلها: لما مورده بلا معيار (البحث، وقائمة الأطر، وتشغيل الفجوات). */
export function canForTenant(info: SessionInfo, action: Action): boolean {
  return holding(info, action).some((g) => g.scope_kind === "tenant");
}

/** على معيار بعينه، أو على أي نطاق إن لم يُذكر. نطاق الإدارة لا يُحسم هنا فيُعرض الإجراء. */
export function can(info: SessionInfo, action: Action, criterionKey?: string): boolean {
  return holding(info, action).some(
    (g) => criterionKey === undefined || g.scope_kind !== "criterion" || g.scope_id === criterionKey,
  );
}

/** وحدات المستخدم من منح نطاق الإدارة (لرافع لا يقرأ الهيكل كله). */
export function ownUnits(info: SessionInfo): string[] {
  return [...new Set(info.roles.filter((g) => g.scope_kind === "department").map((g) => g.scope_id))];
}
