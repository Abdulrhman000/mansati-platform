/**
 * ما يُعرض للمستخدم من إجراءات بحسب أدواره في الجلسة. عرض لا حراسة: الخادم هو صاحب القرار، وقد يرفض
 * ما ظهر هنا (نطاق الإدارة، وفصل المهام). الجدول نسخة من ``permissions`` في حزمة السياسة لما تستعمله
 * الشاشات، ويطابقها ``parity.test.ts``.
 */
import type { SessionInfo } from "./api/identity";

export type Action =
  | "library.search"
  | "framework.read"
  | "framework.published.read"
  | "framework.manage"
  | "framework.publish"
  | "audit.read"
  | "capability.read"
  | "capability.manage"
  | "audit.personal.read"
  | "org.read"
  | "org.import"
  | "export.create"
  | "evidence.read"
  | "evidence.submit"
  | "evidence.replace"
  | "evidence.link"
  | "evidence.lock"
  | "evidence.unlock"
  | "evidence.approve"
  | "evidence.conflict.resolve"
  | "gap.read"
  | "gap.run"
  | "gap.link"
  | "draft.read"
  | "draft.request"
  | "draft.approve"
  | "draft.review"
  | "zb.procedure.read"
  | "zb.ruleset.manage"
  | "zb.ruleset.approve"
  | "advisor.proposal.read"
  | "rnd.study.read"
  | "rnd.study.assess"
  | "studio.read"
  | "studio.design"
  | "agent.register"
  | "agent.manage"
  | "zb.baseline.freeze"
  | "project.create"
  | "project.read"
  | "project.manage"
  | "task.create"
  | "task.manage";

const OWNER = "criterion_owner";
const CONTRIBUTOR = "evidence_contributor";
const REVIEWER = "reviewer";

export const ACTION_ROLES: Record<Action, readonly string[]> = {
  "library.search": ["system_admin", OWNER, REVIEWER],
  "framework.read": ["system_admin", OWNER, CONTRIBUTOR, REVIEWER],
  "framework.published.read": ["system_admin", OWNER, CONTRIBUTOR, REVIEWER],
  "framework.manage": ["system_admin"],
  "framework.publish": ["system_admin"],
  "capability.read": ["system_admin"],
  "capability.manage": ["system_admin"],
  "audit.read": ["system_admin", REVIEWER],
  "audit.personal.read": ["system_admin"],
  "org.read": ["system_admin", OWNER, CONTRIBUTOR, REVIEWER],
  "org.import": ["system_admin"],
  "export.create": [OWNER, REVIEWER],
  "evidence.read": [OWNER, CONTRIBUTOR, REVIEWER],
  "evidence.submit": [CONTRIBUTOR],
  "evidence.replace": [OWNER],
  "evidence.link": [OWNER],
  "evidence.lock": [OWNER],
  "evidence.unlock": [OWNER],
  "evidence.approve": [REVIEWER],
  "evidence.conflict.resolve": [REVIEWER],
  "gap.read": [OWNER, CONTRIBUTOR, REVIEWER],
  "gap.run": [OWNER, REVIEWER],
  "gap.link": [OWNER],
  "draft.read": [OWNER, REVIEWER],
  "draft.request": [OWNER],
  "draft.approve": [OWNER],
  "draft.review": [REVIEWER],
  "zb.procedure.read": ["system_admin", OWNER, CONTRIBUTOR, REVIEWER],
  "zb.ruleset.manage": ["system_admin", OWNER],
  "zb.ruleset.approve": [REVIEWER],
  "advisor.proposal.read": [OWNER, CONTRIBUTOR, REVIEWER],
  "rnd.study.read": [OWNER, REVIEWER],
  "rnd.study.assess": [OWNER],
  "studio.read": ["system_admin", OWNER, REVIEWER],
  "studio.design": ["system_admin", OWNER],
  "agent.register": ["system_admin"],
  "agent.manage": ["system_admin"],
  "zb.baseline.freeze": [REVIEWER],
  // دور المنصة وحده: ودور القارئ في المشروع يحسم الباقي، ويعيده الخادم في ``my_role``.
  "project.create": [OWNER],
  "project.read": [OWNER, CONTRIBUTOR, REVIEWER],
  "project.manage": [OWNER],
  "task.create": [OWNER, CONTRIBUTOR],
  "task.manage": [OWNER, CONTRIBUTOR],
};

const holding = (info: SessionInfo, action: Action) =>
  info.roles.filter((g) => ACTION_ROLES[action].includes(g.role));

/** بنطاق الجهة كلها: لما مورده بلا معيار (البحث، ونسخ الأطر وفروقها، وتشغيل الفجوات). */
export function canForTenant(info: SessionInfo, action: Action): boolean {
  return holding(info, action).some((g) => g.scope_kind === "tenant");
}

/** على معيار بعينه، أو على أي نطاق إن لم يُذكر. نطاق الإدارة لا يُحسم هنا فيُعرض الإجراء. */
export function can(info: SessionInfo, action: Action, criterionKey?: string): boolean {
  return holding(info, action).some(
    (g) => criterionKey === undefined || g.scope_kind !== "criterion" || g.scope_id === criterionKey,
  );
}

/** على المعيار كله: منحة الجهة أو المعيار نفسه، ولا تكفي منحة إدارة (القفل مورده بلا وحدة). */
export function onCriterion(info: SessionInfo, action: Action, criterionKey: string): boolean {
  return holding(info, action).some(
    (g) => g.scope_kind === "tenant" || (g.scope_kind === "criterion" && g.scope_id === criterionKey),
  );
}

/** هل كل منح الإجراء على إدارات؟ عندها يلزم المورد وحدة، وإلا رفضه الخادم. */
export function byUnitOnly(info: SessionInfo, action: Action): boolean {
  const grants = holding(info, action);
  return grants.length > 0 && grants.every((g) => g.scope_kind === "department");
}

/** وحدات المستخدم من منح نطاق الإدارة (لرافع لا يقرأ الهيكل كله). */
export function ownUnits(info: SessionInfo): string[] {
  return [...new Set(info.roles.filter((g) => g.scope_kind === "department").map((g) => g.scope_id))];
}
