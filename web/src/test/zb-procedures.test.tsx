import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ProcedureDoc, ProcedureStep, TaggedFigure } from "../api/zb";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { LISTS, as, ok, sessionOf } from "./samples";
import { BUILD, PEOPLE, REFERENCE_DATA, build, refusal } from "./studio-samples";

const ID = "d9999999-9999-4999-8999-999999999999";
const SHA = "ab".repeat(32);
const ONE = `GET /zb/procedures/${ID}`;
const FREEZE = `POST /zb/procedures/${ID}/freeze`;
const TRIAGE = `GET /zb/procedures/${ID}/triage`;
const RULES = {
  "GET /zb/rulesets/review": ok({ latest: null, in_force: null, platform_version: 1, changes: [], from_platform: [], import: null }),
  "GET /zb/rulesets/platform": ok({ platform_version: 1, in_force: null, newer: false, draft_version: null, base_sha256: null, differences: [] }),
};
const measured: TaggedFigure = { value: 12, unit_ar: "دقيقة لكل تنفيذ", basis: "measured", label_ar: "مقيس", source_ar: "سجل النظام" };
const guessed: TaggedFigure = { value: 60, unit_ar: "دقيقة لكل تنفيذ", basis: "estimated", label_ar: "تقدير بالوكالة، ثقة منخفضة", source_ar: "مقابلة", method_ar: "تقدير من يعرف العمل" };
const missing: TaggedFigure = { value: null, unit_ar: "مرة لكل معاملة", basis: "missing", label_ar: "ناقص" };
const step: ProcedureStep = {
  step_no: 1, title_ar: "استلام الطلب", step_type_ar: "طلب مستند", performer_ar: "الموظف",
  documents: [{ name_ar: "خطاب", holder_ar: "وزارة" }], approvals: [], data_fields: null,
  processing_minutes: measured, waiting_minutes: guessed, repetitions: missing,
};
const mark = (version: number, status: "draft" | "frozen") => ({ version, status, frozen_at: status === "frozen" ? "2026-12-22T08:00:00+00:00" : null });
const doc = (more: Partial<ProcedureDoc> = {}): ProcedureDoc => ({
  id: ID, version: 1, status: "draft", annual_volume: { ...missing, unit_ar: "معاملة في السنة" }, steps: [step], sop_changed: false,
  content_sha256: SHA, frozen_at: null, versions: [mark(1, "draft")], ...more,
});
const frozen = doc({ status: "frozen", frozen_at: "2026-12-22T08:00:00+00:00", versions: [mark(1, "frozen")] });
const page = (d: ProcedureDoc) => ok({ total: 1, limit: 20, offset: 0, items: [{ id: ID, code: "PR-1", title_ar: "إصدار خطاب", versions: d.versions }] });
const decided = (path: string, status: string) => ({ baseline_version: 1, steps: [{ step_no: 1, decision: { id: "z1", path, status } }] });
const REVIEWER = { ...sessionOf(as("reviewer")), ...LISTS, ...RULES };
const open = async (user: ReturnType<typeof userEvent.setup>) =>
  user.click(await screen.findByRole("button", { name: "خط أساس إصدار خطاب" }));

describe("تجميد خط أساس إجراء", () => {
  it("يُعرض كل ما سيُجمَّد بوسمه ومصدره، ثم يُجمَّد ما قُرئ بعينه", async () => {
    const api = mockApi({
      ...REVIEWER, "GET /zb/procedures": [page(doc()), page(frozen)], [ONE]: [ok(doc()), ok(frozen)],
      [FREEZE]: [refusal("draft_changed", "تغيرت المسودة بعد عرضها عليك"), ok(frozen)], [TRIAGE]: { status: 404, json: { detail: "غير موجود" } },
    });
    const user = userEvent.setup();
    const { container } = renderAt("/zero-bureaucracy");
    await open(user);
    const panel = within(await screen.findByRole("region", { name: "خط أساس الإجراء" }));
    const row = within(await panel.findByRole("row", { name: /استلام الطلب/ }));
    for (const text of ["مقيس", "تقدير بالوكالة، ثقة منخفضة", "ناقص", "لم تُحصر", "لا شيء", "خطاب (لدى وزارة)"]) expect(row.getByText(text)).toBeInTheDocument();
    const go = panel.getByRole("button", { name: "جمّد النسخة رقم 1" });
    expect(go).toBeDisabled();
    await user.click(panel.getByLabelText(/قرأت النسخة رقم 1 كاملة/));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(go);
    expect(await panel.findByText(/اقرأ المسودة الحالية قبل تجميدها/)).toBeInTheDocument();
    await user.click(go);
    expect(await screen.findByText(/جُمّدت النسخة رقم 1/)).toBeInTheDocument();
    expect(await screen.findByText("لم يُفرز هذا الإجراء بعد.")).toBeInTheDocument();
    expect(api.find(FREEZE)[1]?.body).toEqual({ version: 1, content_sha256: SHA });
  });

  it("دليل تغيّر بعد الحفظ لا يُجمَّد، ومن ليس مراجعاً لا يرى الزر", async () => {
    mockApi({ ...REVIEWER, "GET /zb/procedures": page(doc()), [ONE]: ok(doc({ sop_changed: true })) });
    const user = userEvent.setup();
    const first = renderAt("/zero-bureaucracy");
    await open(user);
    expect(await screen.findByText(/تغيّر دليل الإجراء بعد حفظ هذه المسودة/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /جمّد/ })).toBeNull();
    first.unmount();
    mockApi({ ...REVIEWER, ...sessionOf(as("criterion_owner")), "GET /zb/procedures": page(doc()), [ONE]: ok(doc()) });
    renderAt("/zero-bureaucracy");
    await open(user);
    expect(await screen.findByText("يجمّدها مراجع لم يحررها.")).toBeInTheDocument();
  });

  it("خطوة اعتُمد تحويلها تبدأ منها مسودة وكيل، والمقترحة لا", async () => {
    const owner = { ...REVIEWER, ...sessionOf(as("criterion_owner")), ...PEOPLE, "GET /studio/reference": ok(REFERENCE_DATA), "GET /zb/procedures": page(frozen), [ONE]: ok(frozen) };
    const api = mockApi({
      ...owner, [TRIAGE]: ok(decided("agentic_handoff", "approved")), "POST /studio/builds": { status: 201, json: build() },
      "GET /studio/builds": ok([build()]), [`GET /studio/builds/${BUILD}`]: ok(build()),
    });
    const user = userEvent.setup();
    const first = renderAt("/zero-bureaucracy");
    await open(user);
    expect(within(await screen.findByRole("region", { name: "مسارات الخطوات" })).getByText("استلام الطلب")).toBeInTheDocument();
    await user.selectOptions(await screen.findByLabelText("مجال الوكيل"), "excellence");
    await user.click(screen.getByRole("button", { name: "ابدأ مسودة وكيل لهذه الخطوة" }));
    expect(await screen.findByRole("region", { name: "مسودة البناء" })).toBeInTheDocument();
    expect(api.find("POST /studio/builds")[0]?.body).toEqual({ source: "agent_spec", decision_id: "z1", domain: "excellence" });
    first.unmount();
    mockApi({ ...owner, [TRIAGE]: ok(decided("agentic_handoff", "pending")) });
    renderAt("/zero-bureaucracy");
    await open(user);
    expect(await screen.findByText(/المسارات المقترحة يبتّ فيها مراجع/)).toBeInTheDocument();
    expect(screen.queryByLabelText("مجال الوكيل")).toBeNull();
  });
});
