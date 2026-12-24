import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import manifest from "../../../config/reports/manifest.json?raw";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, EV, FW, LISTS, OTHER, as, ok, sessionOf } from "./samples";

const HERE = "/premium-reports";
const TYPES: Record<string, string> = {
  "return-certificate": "return_certificate",
  "quarterly-saving-summary": "quarterly_saving_summary",
  "zb-portfolio": "zb_portfolio_report",
  "monthly-leadership": "leadership_report",
  "early-warning": "early_warning_report",
};
const { templates } = JSON.parse(manifest) as { templates: { id: string; version: number; sha256: string }[] };
const TEMPLATES = templates.map((t) => ({ ...t, title_ar: `قالب ${t.id}`, document_type: TYPES[t.id] ?? "award_submission" }));
const LISTED = { "GET /reports/templates": ok({ items: TEMPLATES }) };
const RECORD = "99999999-9999-4999-8999-999999999999";
const HASH = "c".repeat(64);

const figure = (ref: string, value: string, over = {}) => ({
  ref, key: "direct", claim_ar: `ادعاء ${ref}`, basis_ar: "مقيس", value, unit_ar: "XTS", engines: ["roi.direct_saving 1.0.0"],
  decision_records: [{ id: RECORD, path: "output.amount" }], evidence_item_ids: [EV], ...over,
});
const proof = (over = {}) => ({
  template: TEMPLATES[0], summary_ar: "ملخص التقرير", summary_figures: ["F-2"], figures: [figure("F-1", "5"), figure("F-2", "100.50")],
  missing: [{ code: "not_computed", about_ar: "الصافي", reason_ar: "لم يُحسب الصافي بعد" }], recommendations_ar: ["طلب حساب الصافي"],
  drafts: [], cards: [], llm_assisted: false, ...over,
});

describe("التقارير المميزة", () => {
  let names: string[];
  beforeEach(() => {
    names = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
  });
  afterEach(() => vi.restoreAllMocks());

  const pick = (user: ReturnType<typeof userEvent.setup>, label: string, value: string) =>
    user.selectOptions(screen.getByLabelText(label), value);
  const show = () => screen.getByRole("button", { name: "عرض الجاهزية ودرج الإثبات" });

  it("كل قالب في البيان يُطلب بمدخلاته وحدها", async () => {
    const expected: Record<string, Record<string, string>> = {
      "return-certificate": { entry_id: OTHER, audience_level: "executive_staff" },
      "quarterly-saving-summary": { period: "2026-Q1", audience_level: "executive_staff" },
      "zb-portfolio": { audience_level: "executive_staff" },
      "monthly-leadership": { period: "2026-02", situation: "achievement" },
      "early-warning": { audience_level: "executive_staff" },
      "submission-file": { framework_id: FW },
      "excellence-evidence-pack": { framework_id: FW, from_month: "2026-01", to_month: "2026-06" },
    };
    expect(Object.keys(expected)).toEqual(TEMPLATES.map((t) => t.id));
    const entry = { id: OTHER, kind_ar: "وفر مباشر", label_ar: "مقيس", from: "2026-02-01", to: "2026-02-28", counts: true, amount: "100.50" };
    const user = userEvent.setup();
    for (const [id, body] of Object.entries(expected)) {
      const api = mockApi({
        ...sessionOf(as("criterion_owner")), ...LISTS, ...LISTED, [`POST /reports/${id}/proof`]: ok(proof()),
        "GET /measurement/entries": [ok({ total: 2, items: [{ ...entry, id: DRAFT, counts: false }] }), ok({ total: 2, items: [entry] })],
      });
      const { unmount } = renderAt(`${HERE}?template=${id}`);
      await screen.findByRole("heading", { name: `قالب ${id}` });
      expect(screen.queryAllByRole("button", { name: "إصدار التقرير (Word)" })).toEqual([]);
      if (body.entry_id) {
        const entries = await screen.findByLabelText("القيد");
        expect(within(entries).getAllByRole("option")).toHaveLength(2); // غير المحتسب لا يظهر
        expect(entries).not.toHaveTextContent("100.50");
        await user.selectOptions(entries, body.entry_id);
      }
      if (body.framework_id) {
        await screen.findByRole("option", { name: "إطار تجريبي" });
        await pick(user, "الإطار", FW);
      }
      const typed = { "الربع": id.startsWith("quarterly") && body.period, "الشهر": id.startsWith("monthly") && body.period, "من شهر": body.from_month, "إلى شهر": body.to_month };
      for (const [label, value] of Object.entries(typed)) if (value) await user.type(screen.getByLabelText(label), value);
      if (body.audience_level) await pick(user, "المتلقي", body.audience_level);
      if (body.situation) await pick(user, "الموقف", body.situation);
      await user.click(show());
      await screen.findByText("ملخص التقرير");
      expect([id, api.find(`POST /reports/${id}/proof`).map((c) => c.body)]).toEqual([id, [body]]);
      unmount();
    }
  }, 30_000);

  it("كل رقم كما أرسله الخادم ويفتح محركه وسجله ودليله، والناقص بسببه", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, ...LISTED, "POST /reports/early-warning/proof": ok(proof()) });
    const user = userEvent.setup();
    const { container } = renderAt(HERE);
    await user.selectOptions(await screen.findByLabelText("القالب"), "early-warning");
    expect(show()).toBeDisabled();
    await pick(user, "المتلقي", "top_leadership");
    expect(within(screen.getByLabelText("المتلقي")).queryByRole("option", { name: "متعامل" })).toBeNull();
    await user.click(show());
    const drawer = await screen.findByRole("region", { name: "الجاهزية ودرج الإثبات" });
    const numbers = await within(drawer).findAllByText(/ادعاء F-/);
    expect(numbers.map((n) => n.textContent)).toEqual(["ادعاء F-2", "ادعاء F-1"]); // أبرزها أولاً
    for (const n of numbers) {
      const box = n.closest("details") as HTMLDetailsElement;
      expect(box.open).toBe(false);
      await user.click(n);
      expect(box.open).toBe(true);
      expect(box).toHaveTextContent("roi.direct_saving 1.0.0");
      expect(box).toHaveTextContent(`${RECORD} output.amount`);
      expect(within(box).getByRole("link")).toHaveAttribute("href", `/evidence?item=${EV}`);
    }
    expect(within(drawer).getByText("100.50")).toBeInTheDocument();
    expect(within(drawer).getByText("الصافي").closest("li")).toHaveTextContent("الصافي: لم يُحسب الصافي بعد");
    expect(within(drawer).getByText("طلب حساب الصافي")).toBeInTheDocument();
    expect(drawer).not.toHaveTextContent("105.50"); // لا جمع في المتصفح
    expect(await axeViolations(container)).toEqual([]);
  });

  it("بلا رقم يُقال ذلك ولا يظهر صفر، والبطاقة ببصمتها أو بسبب غيابها، والنص بمسودته", async () => {
    const card = {
      proposal_ar: "تبسيط الخطوة", why_ar: `المدة 90 دقيقة [[EV:${EV}]].`, serves_you_ar: "وقت أقل للمتعامل",
      missing: [{ code: "saving_not_measured", message_ar: "لا يُذكر وفر متوقع" }], sources: { decision_record_id: RECORD, evidence_item_ids: [EV] },
    };
    const cards = [
      { kind: "zb-decision", id: OTHER, title_ar: "الخطوة الأولى", embedded: true, sha256: HASH, card, reason_ar: null },
      { kind: "zb-decision", id: DRAFT, title_ar: "الخطوة الثانية", embedded: false, sha256: null, card: null, reason_ar: "لم يعتمده إنسان بعد" },
    ];
    const empty = proof({ figures: [], summary_figures: [], missing: [], cards, llm_assisted: true, drafts: [{ draft_id: DRAFT, node_code: "1.2", approved_on: "2026-12-01" }] });
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, ...LISTED, "POST /reports/zb-portfolio/proof": ok(empty) });
    const user = userEvent.setup();
    const { container } = renderAt(`${HERE}?template=zb-portfolio`);
    await user.selectOptions(await screen.findByLabelText("المتلقي"), "department_head");
    await user.click(show());
    const drawer = await screen.findByRole("region", { name: "الجاهزية ودرج الإثبات" });
    expect(await within(drawer).findByText("لا رقم محسوباً بدليل معتمد في هذا التقرير.")).toBeInTheDocument();
    expect(within(drawer).getByText("لا نقص مسجلاً.")).toBeInTheDocument();
    const shown = within(drawer).getByText("الخطوة الأولى").closest("details") as HTMLElement;
    expect(shown).toHaveTextContent("المدة 90 دقيقة.");
    expect(shown).toHaveTextContent(HASH);
    expect(within(shown).getByRole("link")).toHaveAttribute("href", `/evidence?item=${EV}`);
    expect(within(drawer).getByText("الخطوة الثانية").closest("li")).toHaveTextContent("لم يعتمده إنسان بعد");
    expect(within(drawer).getByRole("link", { name: "البند 1.2" })).toHaveAttribute("href", `/reports?draft=${DRAFT}`);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("الملف بالمدخلات التي عُرض بها الدرج، والرفض يسمي سببه", async () => {
    const refused = { status: 409, json: { detail: { code: "file_check_failed", message: "رقم لا يصح إسناده", items: [{ message_ar: "الرقم لا يطابق سجل قراره" }] } } };
    const api = mockApi({
      ...sessionOf(as("criterion_owner")), ...LISTS, ...LISTED,
      "POST /reports/quarterly-saving-summary/proof": [{ status: 409, json: { detail: { code: "period_open", message: "لم تنتهِ المدة" } } }, ok(proof())],
      "POST /reports/quarterly-saving-summary": [refused, ok({})],
    });
    const user = userEvent.setup();
    renderAt(`${HERE}?template=quarterly-saving-summary`);
    await user.type(await screen.findByLabelText("الربع"), "2026-Q1");
    await pick(user, "المتلقي", "executive_staff");
    await user.click(show());
    expect(await screen.findByRole("alert")).toHaveTextContent("لم تنتهِ المدة");
    await user.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    const send = await screen.findByRole("button", { name: "إصدار التقرير (Word)" });
    await user.click(send);
    expect(await screen.findByRole("alert")).toHaveTextContent("الرقم لا يطابق سجل قراره");
    expect(names).toEqual([]);
    await user.click(send);
    expect(await screen.findByText(/نُزّل الملف quarterly-saving-summary.docx/)).toBeInTheDocument();
    const body = { period: "2026-Q1", audience_level: "executive_staff" };
    expect(api.find("POST /reports/quarterly-saving-summary").map((c) => c.body)).toEqual([body, body]);
    await pick(user, "المتلقي", "top_leadership");
    expect(screen.queryByRole("button", { name: "إصدار التقرير (Word)" })).toBeNull();
  });

  it("بلا قيد محتسب لا شهادة، ومن لا يصدّر للجهة كلها يرى السبب ولا يُطلب شيء", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, ...LISTED, "GET /measurement/entries": ok({ total: 1, items: [] }) });
    const first = renderAt(`${HERE}?template=return-certificate`);
    expect(await screen.findByText(/لا قيد معتمداً يُحتسب الآن/)).toBeInTheDocument();
    first.unmount();
    for (const info of [as("evidence_contributor"), as("system_admin"), as("criterion_owner", "criterion", "F:1")]) {
      const api = mockApi({ ...sessionOf(info), ...LISTS, ...LISTED });
      const { unmount } = renderAt(HERE);
      expect(await screen.findByText(/بنطاق الجهة كلها/)).toBeInTheDocument();
      expect(api.find("GET /reports/templates")).toEqual([]);
      unmount();
    }
  });
});
