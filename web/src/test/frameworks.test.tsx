import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { FrameworkNode, VersionView } from "../api/frameworks";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, FW, KEY, NODE, OTHER, UNIT, as, ok, sessionOf } from "./samples";

const PUB = { version_no: 1, status: "published", name_ar: "إطار تجريبي", origin: "xlsx", published_at: "2026-10-01T08:00:00+00:00" };
const WORK = { version_no: 2, status: "draft", name_ar: "إطار تجريبي منقح", origin: "copy", published_at: null };
const LIST = [{ id: FW, code: "DEMO", framework_type: "award", versions: [PUB, WORK] }];

const node = (over: Partial<FrameworkNode>): FrameworkNode => ({
  id: NODE, code: "1", title_ar: "القيادة", title_en: null, kind: "criterion", parent_id: null, parent_code: null, ordinal: 1,
  weight: null, weight_source: null, results_periods_required: [], evidence_requirements: [], clause_ref: null,
  intent_ar: null, obligation: null, llm_assisted: false, review_status: "not_required", ...over,
});
const LEAF = node({
  id: UNIT, code: "1.1", title_ar: "التوجه", title_en: "Direction", kind: "subcriterion", parent_id: NODE, parent_code: "1", weight: "40",
  weight_source: { reference_id: "demo-guide", edition: "2026", page: 12 }, results_periods_required: ["2024", "2025"], intent_ar: "أن يكون للجهة توجه",
  evidence_requirements: [{ id: DRAFT, description_ar: "خطة معتمدة", type: "document" }], obligation: "mandatory",
});
const GUESS = node({ id: OTHER, code: "2", title_ar: "الشراكات", weight: "60", clause_ref: "5.2", llm_assisted: true, review_status: "pending" });
const view = (over: Partial<VersionView> = {}): VersionView => ({
  framework: { id: FW, code: "DEMO", framework_type: "award" }, version: { id: DRAFT, ...WORK }, nodes: [node({}), LEAF, GUESS],
  references: [
    { reference_id: "demo-guide", edition: "2026", title_ar: "دليل تجريبي", applicability_ar: "يسري على الجهة", warnings: [{ message_ar: "استحقت مراجعته" }] },
    { reference_id: "lost", edition: null, warnings: [] },
  ],
  review_pending: 1, publish_issues: [], preparation_estimate: null, publishing: { allowed: false, reason: "no_grant" }, ...over,
});
const V = (no: number) => `GET /frameworks/${FW}/versions/${no}`;
const DIFF = `GET /frameworks/${FW}/diff`;
const at = `/frameworks?framework=${FW}`;

describe("الأطر", () => {
  it("على الجهة: النسخ وحالها، وآخرها بنصها ومصدر وزنه ومراجعه، بلا تحرير لمن لا يملكه", async () => {
    mockApi({ ...sessionOf(as("reviewer")), "GET /frameworks": ok(LIST), [V(2)]: ok(view()), [V(1)]: ok(view({ version: { id: DRAFT, ...PUB }, nodes: [], references: [] })) });
    const user = userEvent.setup();
    const { container } = renderAt("/frameworks");
    await user.selectOptions(await screen.findByLabelText("الإطار"), FW);
    const versions = screen.getByRole("table", { name: "نسخ الإطار" });
    expect(within(versions).getAllByRole("row")[2]).toHaveTextContent("النسخة 2مسودة لم تُنشرنسخة من سابقتها—");
    expect(within(versions).getByRole("link", { name: "النسخة 2" })).toHaveAttribute("aria-current", "page");
    const leaf = (await screen.findByText("التوجه")).closest("li") as HTMLElement;
    expect(leaf.parentElement?.closest("li")).toHaveTextContent("القيادة");
    for (const text of ["Direction", "أن يكون للجهة توجه", "40، من المرجع demo-guide طبعة 2026 صفحة 12", "2024, 2025", "خطة معتمدة (وثيقة)", "إلزامي"])
      expect(leaf).toHaveTextContent(text);
    expect(screen.getByText("الشراكات").closest("li")).toHaveTextContent(/ينتظر المراجعة.*5\.2.*60، بلا مصدر مسجل/);
    expect(screen.getByText("دليل تجريبي").closest("li")).toHaveTextContent("استحقت مراجعته");
    expect(screen.getByText("lost")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(versions).getByRole("link", { name: "النسخة 1" }));
    expect(await screen.findByText("لا بنود في هذه النسخة بعد.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "النسخة 1" })).toBeInTheDocument();
  });

  it("الفرق بين نسختين: المضاف والمحذوف والمتغير بنصيه والاسم والمسطرة", async () => {
    const api = mockApi({
      ...sessionOf(as("criterion_owner")), "GET /frameworks": ok(LIST), [V(2)]: ok(view()),
      [DIFF]: [
        ok({ added: [GUESS], removed: [{ code: "3", title_ar: "بند قديم" }], rubric_changed: true, renamed: { name_ar: { from: "الأول", to: "الثاني" }, name_en: { from: null, to: "Second" } },
          changed: [{ code: "1.1", fields: ["title_ar", "evidence"], from: { title_ar: "التوجه", evidence: [] }, to: { title_ar: "التوجه الجديد", evidence: [{ description_ar: "خطة معتمدة" }] } }] }),
        ok({ added: [], removed: [], changed: [], rubric_changed: false, renamed: {} }),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt(at);
    const change = await screen.findByRole("table", { name: "ما تغيّر في البند 1.1" });
    expect(change).toHaveTextContent("العنوانالتوجهالتوجه الجديد");
    expect(change).toHaveTextContent("متطلبات الأدلةلا شيءخطة معتمدة");
    const box = screen.getByText("الفرق بين نسختين").closest("details") as HTMLElement;
    for (const text of ["بنود أُضيفت2 الشراكات", "بنود حُذفت3 بند قديم", "من «الأول» إلى «الثاني»", "بالإنجليزية: من «بلا اسم» إلى «Second»", "تغيّرت مسطرة التقييم العامة"])
      expect(box).toHaveTextContent(text);
    expect(await axeViolations(container)).toEqual([]);
    await user.selectOptions(within(box).getByLabelText("إلى"), "1");
    expect(within(box).getByText("اختر نسختين مختلفتين.")).toBeInTheDocument();
    await user.selectOptions(within(box).getByLabelText("من"), "2");
    expect(await within(box).findByText("لا فرق بين النسختين.")).toBeInTheDocument();
    expect(api.find(DIFF).map((c) => c.path.split("?")[1])).toEqual(["from=1&to=2", "from=2&to=1"]);
  });

  it("من نطاقه معيار: معياره من المنشور وحده، ولو كتب رقم المسودة في العنوان", async () => {
    const mine = `GET /frameworks/${FW}/versions/1/criteria/1`;
    const api = mockApi({
      ...sessionOf(as("criterion_owner", "criterion", KEY)), "GET /frameworks": ok([{ ...LIST[0], framework_type: "iso_standard", versions: [{ version_no: 1, status: "published", name_ar: "إطار تجريبي" }] }]),
      [mine]: ok({ nodes: [node({ intent_ar: "إرشاد" }), LEAF] }),
    });
    const { container } = renderAt(`${at}&version=2`);
    expect(await screen.findByRole("heading", { name: "معاييرك في النسخة 1" })).toBeInTheDocument();
    expect(await screen.findByText("القيادة")).toBeInTheDocument();
    expect(screen.getAllByText("إرشاد المنصة")).toHaveLength(2);
    expect(screen.queryByText("الفرق بين نسختين")).toBeNull();
    expect(api.calls.filter((c) => c.path.startsWith("/frameworks/")).map((c) => c.path)).toEqual([`/frameworks/${FW}/versions/1/criteria/1`]);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("من نطاقه إدارة أو معيار في إطار آخر يُشرح له، ومن لا إطار له يُقال له", async () => {
    const published = [{ ...LIST[0], versions: [PUB] }];
    mockApi({ ...sessionOf(as("reviewer", "criterion", "DEMO-2:1")), "GET /frameworks": ok(published) });
    const first = renderAt(at);
    expect(await screen.findByText(/لا معيار لك في هذا الإطار/)).toBeInTheDocument();
    first.unmount();
    mockApi({ ...sessionOf(as("reviewer", "department", UNIT)), "GET /frameworks": ok([]) });
    const second = renderAt("/frameworks");
    expect(await screen.findByText("لا إطار منشوراً في هذه الجهة بعد.")).toBeInTheDocument();
    second.unmount();
    mockApi({ ...sessionOf(as("reviewer")), "GET /frameworks": ok([]) });
    renderAt("/frameworks");
    expect(await screen.findByText("لا أطر في هذه الجهة بعد.")).toBeInTheDocument();
  });
});
