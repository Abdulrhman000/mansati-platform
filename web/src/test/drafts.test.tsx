import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sentenceText } from "../screens/DraftItem";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, EV, FW, KEY, LISTS, NODE, OTHER, as, draft, draftEntry, gapRun, ok, pickFramework, sessionOf } from "./samples";

const at = `/reports?draft=${DRAFT}`;
const TRACE = `GET /drafts/${DRAFT}/trace`;
const REVIEW = `POST /drafts/${DRAFT}/review`;
const OWNER = { ...sessionOf(as("criterion_owner")), ...LISTS };
const listOf = (items: unknown[], total = items.length) => ok({ total, limit: 20, offset: 0, items });
const FRESH = { [`GET /frameworks/${FW}/gaps`]: ok(gapRun()) };

afterEach(() => vi.useRealTimers());

describe("طلب مسودة", () => {
  it("من رابط الفجوة: البند مختار، والحساب القديم يُنبَّه إليه ولا يمنع", async () => {
    const api = mockApi({
      ...OWNER,
      [`GET /frameworks/${FW}/gaps`]: ok(gapRun({ stale: true, stale_reasons: [{ code: "x", message_ar: "نُشرت نسخة إطار أحدث" }] })),
      "POST /drafts": ok({ ...draft({ status: "requested" }), excluded_evidence: [] }),
      [TRACE]: ok(draft()),
    });
    const user = userEvent.setup();
    const { container } = renderAt(`/reports?framework=${FW}&node=${NODE}`);
    expect(await screen.findByRole("note")).toHaveTextContent("نُشرت نسخة إطار أحدث");
    expect(await screen.findByLabelText("البند")).toHaveValue(NODE);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "طلب المسودة" }));
    expect(await screen.findByText("تنتظر مراجعة إنسان")).toBeInTheDocument();
    expect(api.find("POST /drafts")[0]?.body).toEqual({ subcriterion_id: NODE, document_type: "award_submission" });
    expect(window.location.search).toBe(`?draft=${DRAFT}`);
  });

  it("كل نوع يطلب ما ينقصه وحده، والأدلة المستبعدة تُذكر قبل الفتح", async () => {
    const api = mockApi({
      ...OWNER, ...FRESH,
      "POST /drafts": ok({ ...draft(), excluded_evidence: [{ reason: "kpi_conflict", message_ar: "استُبعد دليل رقمه محل تعارض" }] }),
    });
    const user = userEvent.setup();
    renderAt("/reports");
    await pickFramework(user);
    await user.selectOptions(await screen.findByLabelText("البند"), NODE);
    const send = screen.getByRole("button", { name: "طلب المسودة" });
    await user.selectOptions(screen.getByLabelText("نوع المستند"), "تقرير القيادة الشهري");
    expect(screen.queryByLabelText("القارئ")).toBeNull();
    expect(send).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("الموقف"), "إنجاز");
    expect(send).toBeEnabled();
    await user.selectOptions(screen.getByLabelText("نوع المستند"), "تقرير الإنذار المبكر");
    await user.selectOptions(screen.getByLabelText("القارئ"), "مدير إدارة");
    await user.click(send);
    expect(await screen.findByText("استُبعد دليل رقمه محل تعارض")).toBeInTheDocument();
    expect(api.find("POST /drafts")[0]?.body).toEqual({
      subcriterion_id: NODE, document_type: "early_warning_report", audience_level: "department_head",
    });
    expect(screen.getByRole("link", { name: "افتح المسودة" })).toHaveAttribute("href", at);
  });

  it("المراجع يفتح من قائمته ولا يطلب، والدور بلا مسودات يُشرح له", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, "GET /drafts": listOf([draftEntry()]), [TRACE]: ok(draft()) });
    const user = userEvent.setup();
    const { unmount } = renderAt("/reports");
    const link = await screen.findByRole("link", { name: "1.2 · إدارة الخدمات" });
    expect(screen.queryByRole("form", { name: "طلب مسودة" })).toBeNull();
    await user.click(link);
    expect(await screen.findByText("تنتظر مراجعة إنسان")).toBeInTheDocument();
    unmount();
    mockApi({ ...sessionOf(as("evidence_contributor")), ...LISTS });
    const second = renderAt("/reports");
    expect(await screen.findByText(/دورك الحالي لا يشملها/)).toBeInTheDocument();
    second.unmount();
    mockApi({ ...sessionOf(as("criterion_owner", "criterion", "DEMO:9")), ...LISTS, ...FRESH });
    renderAt(`/reports?framework=${FW}`);
    expect(await screen.findByText("لا بند في نطاقك تُطلب له مسودة في هذا الإطار.")).toBeInTheDocument();
  });
});

describe("قائمة المسودات", () => {
  it("تعرض البند والحالة، وتصفّي وتقلّب، وتميّز ما كتبه القارئ وما أُبطل", async () => {
    const api = mockApi({
      ...OWNER,
      "GET /drafts": listOf([draftEntry({ authored_by_me: true, invalidated: true }), draftEntry({ id: OTHER, status: "approved", document_type: "جديد" })], 21),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/reports");
    const [, first, second] = await screen.findAllByRole("row");
    expect(first).toHaveTextContent("ملف الترشح");
    expect(first).toHaveTextContent("تنتظر مراجعة إنسان، وأبطلها تغيير السوق، ويراجعها غيرك");
    expect(second).toHaveTextContent("اعتمدها إنسان");
    expect(second).not.toHaveTextContent("ويراجعها غيرك");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "التالي" }));
    await waitFor(() => expect(api.find("GET /drafts").at(-1)?.path).toBe("/drafts?offset=20"));
    await user.selectOptions(await screen.findByLabelText("الحالة"), "اعتمدها إنسان");
    await waitFor(() => expect(api.find("GET /drafts").at(-1)?.path).toBe("/drafts?status=approved&offset=0"));
  });

  it("بلا مسودات في النطاق", async () => {
    mockApi({ ...sessionOf(as("reviewer", "department", OTHER)), ...LISTS });
    renderAt("/reports");
    expect(await screen.findByText("لا مسودات بهذا الوصف في نطاقك.")).toBeInTheDocument();
  });
});

describe("المسودة", () => {
  it("مواضع الجمل بمحارف Unicode، ووسم الدليل يخرج من النص", () => {
    const text = `😀 أ [[EV:${EV}]]. ب`;
    expect(sentenceText(text, 0, Array.from(text).length - 2)).toBe("😀 أ.");
    expect(sentenceText(text, Array.from(text).length - 1, Array.from(text).length)).toBe("ب");
  });

  it("كل جملة بأدلتها وادعائها بأجزائه السبعة ودرجة إثباته، والشرح بمستوياته", async () => {
    mockApi({ ...OWNER, [TRACE]: ok(draft({ gate_findings: [{ rule_id: "r", severity: "warn", message_ar: "عبارة عامة", alternative_ar: "بديل أدق" }] })) });
    const { container } = renderAt(at);
    expect(await screen.findByRole("heading", { level: 3, name: "العنوان 😀" })).toBeInTheDocument();
    expect(screen.getByText("صياغة بمساعدة نموذج لغوي، ولا تصير نهائية إلا باعتماد إنسان")).toBeInTheDocument();
    const sentence = screen.getByText("بلغ الرضا 81%.").closest("li") as HTMLElement;
    expect(within(sentence).getAllByRole("link", { name: "استبيان الرضا" })[0]).toHaveAttribute("href", `/evidence?item=${EV}`);
    expect(sentence).toHaveTextContent("الادعاء ودرجة إثباته: مطبق");
    for (const part of ["المتطلب", "الادعاء", "الدليل", "كفاية الدليل", "حدود الاستنتاج", "التقييم", "التوصية"])
      expect(within(sentence).getByText(part)).toBeInTheDocument();
    expect(screen.getByText("جملة بلا سند.").closest("li")).toHaveTextContent("لا دليل ولا ادعاء مسجلاً لهذه الجملة");
    expect(screen.getAllByText("ملخص المسودة")[0]?.tagName).toBe("BDI");
    expect(screen.getByText("قيس الرضا باستبيان")).toBeInTheDocument();
    expect(screen.getByText("claim.proof 1.1.0")).toHaveAttribute("dir", "ltr");
    expect(screen.getByText("بديل أدق")).toBeInTheDocument();
    for (const row of screen.getAllByRole("listitem")) expect(row).not.toHaveTextContent("[[EV:");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("الاعتماد بعد إقرار القراءة وعلى النسخة نفسها، وطلب التعديل بملاحظة", async () => {
    const api = mockApi({
      ...sessionOf(as("reviewer", "criterion", KEY)), ...LISTS,
      [TRACE]: [ok(draft()), ok(draft({ status: "changes_requested", review: { decision: "request_changes", notes_ar: "أضف الفترة", decided_at: "2026-12-02T08:00:00Z" } }))],
      [REVIEW]: [{ status: 409, json: { detail: "من حرر المسودة لا يعتمدها" } }, ok({})],
    });
    const user = userEvent.setup();
    renderAt(at);
    const approve = await screen.findByRole("button", { name: "اعتماد المسودة" });
    const changes = screen.getByRole("button", { name: "طلب تعديل" });
    expect(approve).toBeDisabled();
    expect(changes).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(approve);
    expect(await screen.findByRole("alert")).toHaveTextContent("من حرر المسودة لا يعتمدها");
    expect(api.find(REVIEW)[0]?.body).toEqual({ decision: "approve", revision: 3 });
    await user.type(screen.getByLabelText("ملاحظات المراجعة"), "أضف الفترة");
    await user.click(changes);
    expect(await screen.findByText("أُعيدت المسودة لطلب تعديل.")).toBeInTheDocument();
    expect(api.find(REVIEW)[1]?.body).toEqual({ decision: "request_changes", revision: 3, notes_ar: "أضف الفترة" });
    expect(await screen.findByRole("heading", { name: "آخر قرار بشري" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "اعتماد المسودة" })).toBeNull();
    // المراجع لا يحرر
    expect(screen.queryByText("تحرير النص")).toBeNull();
  });

  it("طالبها ومن حررها لا يعتمدانها ويُقال لهما لماذا، ومن بلا منحة يُقال له", async () => {
    const info = as("criterion_owner");
    const mine = (requested: boolean) => ({
      authors: [
        { user_id: OTHER, name: null, requested: !requested, edited: false },
        { user_id: info.user_id, name: info.display_name, requested, edited: true },
      ],
      decision: { can_decide: false, reason: "author" as const },
    });
    for (const [requested, text] of [[true, /طلبت هذه المسودة، فيعتمدها غيرك/], [false, /حررت هذه المسودة، فيعتمدها غيرك/]] as const) {
      mockApi({ ...LISTS, ...sessionOf(info), [TRACE]: ok(draft({}, mine(requested))) });
      const { unmount } = renderAt(at);
      expect(await screen.findByText(text)).toBeInTheDocument();
      expect(screen.getByText("من كتبها").nextElementSibling).toHaveTextContent(
        requested ? "سارة الأحمد: طلبها وحررها" : "مستخدم غير معروف: طلبها",
      );
      expect(screen.queryByRole("button", { name: "اعتماد المسودة" })).toBeNull();
      unmount();
    }
    mockApi({
      ...LISTS, ...sessionOf(as("reviewer", "criterion", "DEMO:9")),
      [TRACE]: ok(draft({}, { decision: { can_decide: false, reason: "no_grant" } })),
    });
    renderAt(at);
    expect(await screen.findByText("يعتمدها مالك المعيار أو المراجع في نطاق هذا المعيار.")).toBeInTheDocument();
  });

  it("تغيّر الدليل يعطل الاعتماد والتحرير ويذكر السبب", async () => {
    mockApi({
      ...OWNER,
      [TRACE]: ok(draft(
        { flags: ["evidence_changed"], invalidated: { at: "2026-12-02T08:00:00Z" } },
        { flag_reasons: [{ evidence_item_id: EV, reason: "replaced", message_ar: "حل محله بديل" }] },
      )),
    });
    const user = userEvent.setup();
    renderAt(at);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("تغيّر دليل استندت إليه المسودة");
    expect(alert).toHaveTextContent("حل محله بديل");
    expect(alert).toHaveTextContent("أبطل تغيير سوق الجهة");
    await user.click(screen.getByRole("checkbox"));
    expect(screen.getByRole("button", { name: "اعتماد المسودة" })).toBeDisabled();
    expect(screen.queryByText("تحرير النص")).toBeNull();
  });

  it("ما أوقفته البوابة يُعرض ببديله، ويحرره المالك فيُعاد فحصه", async () => {
    const PATCH = `PATCH /drafts/${DRAFT}/text`;
    const api = mockApi({
      ...OWNER,
      [TRACE]: ok(draft({ status: "gate_failed", gate_findings: [{ rule_id: "r", severity: "block", message_ar: "رقم بلا دليل", alternative_ar: null }] })),
      [PATCH]: ok(draft()),
    });
    const user = userEvent.setup();
    renderAt(at);
    expect(await screen.findByRole("region", { name: "ما يمنع عرضها للاعتماد" })).toHaveTextContent("رقم بلا دليل");
    expect(screen.queryByRole("button", { name: "اعتماد المسودة" })).toBeNull();
    await user.click(screen.getByText("تحرير النص"));
    const text = screen.getByLabelText("النص");
    // المحرر يرى وسم الدليل، فحذفه يحجب النص
    expect((text as HTMLTextAreaElement).value).toContain(`[[EV:${EV}]]`);
    await user.clear(text);
    await user.type(text, "نص جديد");
    await user.click(screen.getByRole("button", { name: "حفظ وإعادة الفحص" }));
    expect(await screen.findByText("حُفظ التحرير وأُعيد الفحص: تنتظر مراجعة إنسان.")).toBeInTheDocument();
    expect(api.find(PATCH)[0]?.body).toEqual({ text_ar: "نص جديد", summary_ar: "ملخص المسودة", revision: 3 });
  });

  it("مسودة لم يُكتب نصها تقول لماذا، ولا تنسبها إلى بوابة النص", async () => {
    const reason = "تعذرت صياغة هذه المسودة وتوقفت مهمتها. اطلب مسودة جديدة.";
    mockApi({
      ...OWNER,
      [TRACE]: ok(draft({
        status: "gate_failed", text_ar: null, summary_ar: null, sentences: [], reasoning_steps: [],
        gate_findings: [{ rule_id: "TG-041", severity: "block", message_ar: reason, alternative_ar: null }],
      })),
    });
    renderAt(at);
    expect(await screen.findByRole("region", { name: "لماذا لم تُكتب" })).toHaveTextContent(reason);
    expect(screen.getByText("لم يُكتب نصها")).toBeInTheDocument();
    expect(screen.queryByText("أوقفتها بوابة النص")).toBeNull();
    expect(screen.queryByText(/الصياغة جارية/)).toBeNull();
  });

  it("الصياغة الجارية تتحدث وحدها، وتعذر النموذج يُقال بموعد المحاولة", async () => {
    const working = draft({ status: "generating", text_ar: null, summary_ar: null, sentences: [], reasoning_steps: [] });
    const api = mockApi({
      ...OWNER,
      [TRACE]: [
        ok(working),
        ok({ ...working, pending: { message: "النموذج غير متاح الآن.", retry_at: "2026-12-02T08:00:00Z" } }),
        ok(draft()),
      ],
    });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderAt(at);
    expect(await screen.findByText(/الصياغة جارية/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(5100));
    expect(await screen.findByRole("alert")).toHaveTextContent("النموذج غير متاح الآن.");
    await act(() => vi.advanceTimersByTimeAsync(5100));
    expect((await screen.findAllByText("ملخص المسودة"))[0]).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(20000));
    await waitFor(() => expect(api.find(TRACE)).toHaveLength(3));
  });
});
