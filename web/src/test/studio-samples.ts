/** مسودات مخترعة لاختبارات الاستوديو والبحث والتطوير. */
import type { Build, StudioReference } from "../api/studio";
import { ok } from "./samples";

export const BUILD = "b4444444-4444-4444-8444-444444444444";
export const BOSS = "c5555555-5555-4555-8555-555555555555";
export const PLACE = { id: "a7777777-7777-4777-8777-777777777777", code: "U1", name_ar: "وحدة الخدمات" };
export const SUPERVISORS = "GET /studio/supervisors";
export const PEOPLE = { [SUPERVISORS]: ok({ items: [{ id: BOSS, name_ar: "منى سالم" }] }) };

export const build = (more: Partial<Build> = {}): Build => ({
  id: BUILD, source: "goal", status: "draft", revision: 1, seal: null, updated_at: "2026-12-20T08:00:00+00:00",
  charter: {
    goal_ar: "متابعة أدلة التميز", domain: "excellence", domain_name_ar: "التميز المؤسسي", persona_ar: "محلل أدلة", steps_ar: ["اقرأ", "اعرض"],
    constraints_ar: [], failure_criteria_ar: ["نص بلا مصدر"], subtasks: [{ id: "gaps", title_ar: "حصر الفجوات" }],
    dimensions: [{ id: "d", title_ar: "المصدر", rule_ar: "لا نص بلا مصدر" }], questions: [], llm_assisted: false,
  },
  members: [{
    key: "m1", name_ar: "محلل الفجوات", goal_ar: "يحصر الفجوات", skills: ["gap-analyst"], unit: PLACE,
    invocation_reason: { text_ar: "فجوات مفتوحة" }, autonomy: { level: "L1", label_ar: "محاكاة" }, supervisor_user_id: BOSS,
  }],
  deferred: [], proposal: null, approvals: [],
  stages: [{ id: "goal", name_ar: "الهدف", state: "done" }, { id: "review", name_ar: "المراجعة", state: "current" }],
  dry_run: null, ...more,
});

export const REFERENCE_DATA: StudioReference = {
  domains: [{ id: "excellence", name_ar: "التميز المؤسسي", has_team: true, skills: ["gap-analyst"], subtasks: [{ id: "gaps", title_ar: "حصر الفجوات" }, { id: "plan", title_ar: "خطة الأدلة" }], specialists: [] }],
  case_decisions: [{ id: "review", rule_ar: "أحِلها إلى إنسان", recommended: true }, { id: "stop", rule_ar: "توقف عندها", recommended: false }],
};
export const refusal = (code: string, message: string, status = 409) => ({ status, json: { detail: { code, message } } });
