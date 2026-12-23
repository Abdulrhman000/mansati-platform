import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { CONFLICT, EV, EV2, FW, KEY, LISTS, NODE, REQ, as, gap, gapRun, ok, pickFramework, sessionOf } from "./samples";

const at = `/gaps?framework=${FW}`;
const GAPS = `GET /frameworks/${FW}/gaps`;
const OWNER = { ...sessionOf(as("criterion_owner")), ...LISTS };
const SUGGESTION = {
  gap_id: gap(3).id, practice: "sop:SOP-7", node_code: "1.2", matched_terms: ["خدمة"],
  matched_links: ["mandate:M-1"], label_ar: "اقتراح لم يؤكده إنسان",
};
const suggested = gap(3, { type: "undocumented_practice", severity: "low", violation: false, obligation: null, subject: "sop:SOP-7", suggestion: { node_code: "1.2" } });

describe("الفجوات", () => {
  it("كل فجوة بشدتها وسببها وبندها، والإرشادي لا يُعرض مخالفة", async () => {
    mockApi({
      ...OWNER,
      [GAPS]: ok(gapRun({
        gaps: [
          gap(1, { evidence_item_ids: [EV, EV2], suspended_evidence_ids: [EV], sources: [{ kind: "evidence_item", ref: EV2 }] }),
          gap(2, { type: "incomplete_results_period", severity: "medium", violation: false, obligation: "advisory", period: "2024", reason: "no_results" }),
          suggested,
          gap(4, { type: "maturity_below_target", node_id: null, node_code: null, criterion_key: null, violation: false, obligation: null }),
        ],
      })),
    });
    const user = userEvent.setup();
    const { container } = renderAt(at);
    const missing = await screen.findByRole("article", { name: "دليل مطلوب لم يُقدَّم" });
    expect(missing).toHaveTextContent("الشدة: عالية");
    expect(missing).toHaveTextContent("مخالفة لبند إلزامي");
    expect(missing).toHaveTextContent("السبب: لا دليل على هذا المتطلب في سجل الأدلة.");
    await waitFor(() => expect(missing).toHaveTextContent("البند 1.2 · إدارة الخدمات"));
    expect(missing).toHaveTextContent("موقوف احتسابه حتى يُراجع، لا دليل مفقود");
    expect(within(missing).getAllByRole("link", { name: /^دليل/ })).toHaveLength(2);
    expect(within(missing).getByRole("link", { name: "طلب مسودة للبند" })).toHaveAttribute("href", `/reports?framework=${FW}&node=${NODE}`);
    // الرفع لمساهم الأدلة لا للمالك
    expect(within(missing).queryByRole("link", { name: "رفع دليل لهذا البند" })).toBeNull();

    const advisory = screen.getByRole("article", { name: "فترة نتائج ناقصة" });
    expect(advisory).toHaveTextContent("بند إرشادي، ليست مخالفة");
    expect(advisory).toHaveTextContent("ولا مؤشر معتمداً بقيم");
    const guess = screen.getByRole("article", { name: "ممارسة غير موثقة" });
    expect(guess).toHaveTextContent("بند مقترح لم يؤكده إنسان 1.2");
    expect(within(guess).queryByRole("link", { name: "طلب مسودة للبند" })).toBeNull();
    expect(screen.getByRole("article", { name: "نضج دون المستهدف" })).toHaveTextContent("على الإطار كله");
    // التغطية نسبة أدلة لا درجة
    expect(screen.getByText(/تغطية متطلبات الأدلة/)).toHaveTextContent("62.5%. نسبة أدلة محسوبة، وليست درجة في جائزة");
    expect(await axeViolations(container)).toEqual([]);

    await user.selectOptions(screen.getByLabelText("الشدة"), "متوسطة");
    expect(screen.getAllByRole("article")).toHaveLength(1);
    await user.selectOptions(screen.getByLabelText("نوع الفجوة"), "ممارسة غير موثقة");
    expect(screen.queryAllByRole("article")).toHaveLength(0);
  });

  it("الاقتراح لا يصير ربطاً إلا بتأكيد إنسان، والرفض بعد سؤال", async () => {
    const run = gapRun({ gaps: [suggested], practice_suggestions: [SUGGESTION] });
    const linked = gapRun({ gaps: [suggested], practice_links: [{ practice: "sop:SOP-7", node_code: "1.2" }] });
    const api = mockApi({
      ...OWNER,
      [GAPS]: [ok(run), ok(linked), ok(run)],
      [`PUT /frameworks/${FW}/practice-links`]: ok({}),
      [`DELETE /frameworks/${FW}/practice-links`]: { status: 204 },
      [`PUT /frameworks/${FW}/practice-rejections`]: ok({}),
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const user = userEvent.setup();
    renderAt(at);
    await user.click(await screen.findByRole("button", { name: "تأكيد ربط sop:SOP-7 بالبند 1.2" }));
    expect(await screen.findByText(/رُبطت الممارسة بالبند. يظهر أثره في الفجوات بعد إعادة الحساب/)).toBeInTheDocument();
    expect(api.find(`PUT /frameworks/${FW}/practice-links`)[0]?.path).toContain("practice=sop%3ASOP-7&node_code=1.2");
    expect(await screen.findByText("لا بند مقترحاً ينتظر القرار.")).toBeInTheDocument();
    // بعد التأكيد لم يعد البند تخميناً
    expect(screen.getByRole("article", { name: "ممارسة غير موثقة" })).not.toHaveTextContent("بند مقترح");
    await user.click(screen.getByText("ممارسات ربطها إنسان"));
    await user.click(screen.getByRole("button", { name: "فك ربط sop:SOP-7 بالبند 1.2" }));
    expect(await screen.findByText(/فُك الربط/)).toBeInTheDocument();
    const reject = await screen.findByRole("button", { name: "رفض ربط sop:SOP-7 بالبند 1.2" });
    await user.click(reject);
    expect(api.find(`PUT /frameworks/${FW}/practice-rejections`)).toHaveLength(0);
    await user.click(reject);
    expect(await screen.findByText(/رُفض الاقتراح/)).toBeInTheDocument();
    expect(confirm).toHaveBeenCalledTimes(2);
  });

  it("مالك معيار آخر يرى الاقتراح بلا أزرار، ولا يشغل الحساب", async () => {
    mockApi({
      ...LISTS, ...sessionOf(as("criterion_owner", "criterion", "DEMO:9")),
      [GAPS]: ok(gapRun({ gaps: [suggested], practice_suggestions: [SUGGESTION], partial: true })),
    });
    renderAt(at);
    expect(await screen.findByText("يؤكده مالك هذا المعيار أو يرفضه.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /تأكيد ربط/ })).toBeNull();
    // الكلمات مطبّعة بعقدها، فيُقال ذلك بدل أن تبدو خطأ إملائياً
    expect(screen.getByText(/كلمات مشتركة \(بعد توحيد كتابة/)).toHaveTextContent("خدمة");
    expect(screen.queryByRole("button", { name: "حساب الفجوات الآن" })).toBeNull();
    expect(screen.getByText(/المعروض معايير نطاقك وحدها/)).toBeInTheDocument();
  });

  it("لم يُشغَّل بعد: يُقال ويُشغَّل من الشاشة", async () => {
    const api = mockApi({
      ...OWNER,
      [GAPS]: [{ status: 404, json: { detail: "لم يُشغَّل محرك الفجوات لهذا الإطار بعد" } }, ok(gapRun({ gaps: [], coverage: { coverage: null } }))],
      [`POST /frameworks/${FW}/gaps`]: ok(gapRun()),
    });
    const user = userEvent.setup();
    renderAt("/gaps");
    await pickFramework(user);
    expect(await screen.findByText("لم يُشغَّل محرك الفجوات لهذا الإطار بعد")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    await user.click(screen.getByRole("button", { name: "حساب الفجوات الآن" }));
    expect(await screen.findByText("لا فجوات في هذا الحساب ضمن نطاقك.")).toBeInTheDocument();
    expect(screen.getByText("اكتمل حساب الفجوات.")).toBeInTheDocument();
    expect(screen.queryByText(/تغطية متطلبات الأدلة/)).toBeNull();
    expect(api.find(`POST /frameworks/${FW}/gaps`)).toHaveLength(1);
  });

  it("الحساب القديم والأدلة الموقوفة تُذكر أعلى الشاشة", async () => {
    mockApi({
      ...LISTS, ...sessionOf(as("evidence_contributor", "criterion", KEY)),
      [GAPS]: ok(gapRun({
        stale: true, stale_reasons: [{ code: "evidence", message_ar: "اعتُمد دليل بعد الحساب" }],
        stale_scope_ar: "الفحص يخص نطاقك",
        suspension: { message_ar: "أدلة موقوف احتسابها", hidden: 2, items: [{ evidence_id: EV, node_code: "1.2", reason: "kpi_conflict", conflict_ids: [CONFLICT] }] },
      })),
    });
    renderAt(at);
    expect(await screen.findByRole("alert")).toHaveTextContent("اعتُمد دليل بعد الحساب");
    expect(screen.getByText("الفحص يخص نطاقك")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "افتح التعارض" })).toHaveAttribute("href", `/evidence?conflict=${CONFLICT}`);
    expect(screen.getByText(/أدلة أخرى خارج نطاقك/)).toHaveTextContent("2");
    expect(screen.getByRole("link", { name: "رفع دليل لهذا البند" })).toHaveAttribute("href", `/evidence?framework=${FW}&node=${NODE}&requirement=${REQ}`);
  });

  it("دور لا يقرأ الفجوات، وصاحب معيار يختار إطاره من القائمة", async () => {
    mockApi({ ...LISTS, ...sessionOf(as("system_admin")) });
    const { unmount } = renderAt(at);
    expect(await screen.findByText(/دورك الحالي لا يشملها/)).toBeInTheDocument();
    unmount();
    mockApi({ ...LISTS, ...sessionOf(as("reviewer", "criterion", KEY)), [GAPS]: ok(gapRun()) });
    const user = userEvent.setup();
    renderAt("/gaps");
    await pickFramework(user);
    expect(await screen.findByText(/تغطية متطلبات الأدلة/)).toBeInTheDocument();
  });
});
