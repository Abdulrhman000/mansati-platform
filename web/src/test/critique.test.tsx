import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Critique, CritiqueNote } from "../api/excellence";
import { placeSuggestion } from "../screens/Critique";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, EV, KEY, LISTS, as, draft, ok, sessionOf } from "./samples";

const at = `/reports?draft=${DRAFT}`;
const TRACE = `GET /drafts/${DRAFT}/trace`;
const REVIEW = `POST /drafts/${DRAFT}/review`;
const OWNER = { ...sessionOf(as("criterion_owner")), ...LISTS };
const REVIEWER = { ...sessionOf(as("reviewer", "criterion", KEY)), ...LISTS };

const [heading, measured] = draft().draft.sentences ?? [];
const note = (over: Partial<CritiqueNote> = {}): CritiqueNote => ({
  field: "text_ar", offset: measured?.offset ?? 0, end_offset: measured?.end_offset ?? 0,
  quote_ar: "بلغ الرضا", quote_offset: measured?.offset ?? 0, kind: "rhythm", pack_rule_id: "B02",
  comment_ar: "ابدأ بالنتيجة", suggestion_ar: `وصل الرضا إلى 81% [[EV:${EV}]].`, suggestion_refused_ar: null, ...over,
});
const pass = (over: Partial<Critique> = {}): Critique => ({
  status: "completed", message_ar: "ملاحظات بمساعدة نموذج", notes: [note()], dropped_notes: 0, retry_at: null, ...over,
});
const waiting = pass({ status: "requested", message_ar: "الناقد لم ينته بعد", notes: [] });

afterEach(() => vi.useRealTimers());

describe("نقل الاقتراح", () => {
  const text = "😀 أولى. ثانية. ثانية.";
  const second = note({ offset: 8, end_offset: 14, suggestion_ar: "بديل." });
  it("المواضع بمحارف Unicode، والمكررة في نص لم يتغير تُعرف بموضعها", () => {
    expect(placeSuggestion(text, text, second)).toEqual({ text: "😀 أولى. بديل. ثانية.", start: 9, end: 14 });
  });
  it("بعد التحرير: الجملة الوحيدة تُستبدل أينما صارت، والغائبة أو المكررة لا", () => {
    expect(placeSuggestion("مقدمة. ثانية.", text, second)?.text).toBe("مقدمة. بديل.");
    expect(placeSuggestion(`${text} زيادة`, text, second)).toBeNull();
    expect(placeSuggestion("نص آخر", text, second)).toBeNull();
    expect(placeSuggestion(text, text, note({ suggestion_ar: null }))).toBeNull();
  });
});

describe("الناقد التحريري", () => {
  it("كل ملاحظة تحت جملتها موسومة بأنها من نموذج، وعدد ما أُسقط يُذكر", async () => {
    mockApi({
      ...REVIEWER,
      [TRACE]: ok(draft({}, {
        critique: pass({
          dropped_notes: 2,
          notes: [
            note(),
            note({ offset: heading?.offset ?? 0, kind: "clarity", comment_ar: "العنوان عام", suggestion_ar: null, suggestion_refused_ar: "غيّر الاقتراح رقماً فحُذف" }),
            note({ offset: 9999, comment_ar: "موضع لا جملة له", suggestion_ar: null }),
            note({ field: "summary_ar", offset: 0, comment_ar: "الخلاصة طويلة", suggestion_ar: null }),
          ],
        }),
      })),
    });
    const { container } = renderAt(at);
    const sentence = (await screen.findByText("بلغ الرضا 81%.")).closest("li") as HTMLElement;
    const own = within(sentence).getByRole("list", { name: "ملاحظات الناقد، بمساعدة نموذج" });
    expect(own).toHaveTextContent("إيقاع الجملة (ملاحظة نموذج، بند الأسلوب B02): «بلغ الرضا»");
    expect(own).toHaveTextContent("ابدأ بالنتيجة");
    expect(own).toHaveTextContent("البديل المقترح: وصل الرضا إلى 81%.");
    expect(screen.getByRole("heading", { level: 3 }).closest("li")).toHaveTextContent("غيّر الاقتراح رقماً فحُذف");
    expect(screen.getByText("موضع لا جملة له")).toBeInTheDocument();
    expect(screen.getByText("الخلاصة طويلة")).toBeInTheDocument();
    const state = screen.getByRole("region", { name: "الناقد التحريري (بمساعدة نموذج)" });
    expect(state).toHaveTextContent("لم تجتز الفحص فلم تُعرض: 2");
    // المراجع لا يحرر، فلا زر ينقل إلى محرر ليس عنده
    expect(screen.queryByRole("button", { name: "انقل الاقتراح إلى المحرر" })).toBeNull();
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("المالك ينقل الاقتراح إلى المحرر بوسم دليله دون حفظ، ومرة واحدة", async () => {
    const api = mockApi({
      ...OWNER,
      [TRACE]: ok(draft({}, { critique: pass({ notes: [note(), note({ field: "summary_ar", offset: 0, end_offset: 12, suggestion_ar: "خلاصة أقصر" })] }) })),
    });
    const user = userEvent.setup();
    renderAt(at);
    const [summary, sentence] = await screen.findAllByRole("button", { name: "انقل الاقتراح إلى المحرر" });
    await user.click(sentence as HTMLElement);
    const area = screen.getByLabelText<HTMLTextAreaElement>("النص");
    expect(area.value).toContain(`وصل الرضا إلى 81% [[EV:${EV}]].`);
    expect(area.value).not.toContain("بلغ الرضا");
    expect(area.value).toContain("جملة بلا سند.");
    expect(area).toHaveFocus();
    expect(area.value.slice(area.selectionStart, area.selectionEnd)).toBe(note().suggestion_ar);
    expect(screen.getByText(/ولم يُحفظ/)).toBeInTheDocument();
    await user.click(sentence as HTMLElement);
    expect(screen.getByText(/لم يُنقل الاقتراح/)).toBeInTheDocument();
    await user.click(summary as HTMLElement);
    expect(screen.getByLabelText("السطر الملخص")).toHaveValue("خلاصة أقصر");
    expect(api.find(`PATCH /drafts/${DRAFT}/text`)).toHaveLength(0);
  });

  it("الاعتماد ينتظر الناقد إلا بإقرار صريح، وطلب التعديل لا ينتظر", async () => {
    const api = mockApi({ ...REVIEWER, [TRACE]: ok(draft({}, { critique: { ...waiting, retry_at: "2026-12-02T08:00:00Z" } })), [REVIEW]: ok({}) });
    const user = userEvent.setup();
    renderAt(at);
    expect(await screen.findByText("الناقد لم ينته بعد")).toBeInTheDocument();
    expect(screen.getByText(/المحاولة التالية/)).toBeInTheDocument();
    const approve = screen.getByRole("button", { name: "اعتماد المسودة" });
    const without = screen.getByRole("checkbox", { name: /بلا انتظار ملاحظات الناقد/ });
    expect(without).not.toBeChecked();
    await user.click(screen.getByRole("checkbox", { name: /قرأت النص/ }));
    expect(approve).toBeDisabled();
    await user.click(without);
    await user.type(screen.getByLabelText("ملاحظات المراجعة"), "وضّح");
    await user.click(screen.getByRole("button", { name: "طلب تعديل" }));
    await waitFor(() => expect(api.find(REVIEW)).toHaveLength(1));
    expect(api.find(REVIEW)[0]?.body).toEqual({ decision: "request_changes", revision: 3, notes_ar: "وضّح" });
    await user.click(approve);
    await waitFor(() => expect(api.find(REVIEW)).toHaveLength(2));
    expect(api.find(REVIEW)[1]?.body).toEqual({ decision: "approve", revision: 3, notes_ar: "وضّح", without_critique: true });
  });

  it("تتحدث الصفحة حتى ينتهي ثم تكف، وفشل قراءة لا يمحو ما كُتب، والناقد المخفق لا يحجب", async () => {
    const api = mockApi({
      ...REVIEWER,
      [TRACE]: [
        ok(draft({}, { critique: waiting })),
        { status: 503, json: { detail: "تعذر" } },
        ok(draft({}, { critique: pass({ status: "failed", message_ar: "تعذرت تمريرة الناقد", notes: [] }) })),
      ],
    });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
    renderAt(at);
    await user.type(await screen.findByLabelText("ملاحظات المراجعة"), "قيد الكتابة");
    await user.click(screen.getByRole("checkbox", { name: /قرأت النص/ }));
    await act(() => vi.advanceTimersByTimeAsync(5100));
    await waitFor(() => expect(api.find(TRACE)).toHaveLength(2));
    expect(screen.getByText("الناقد لم ينته بعد")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(5100));
    expect(await screen.findByText("تعذرت تمريرة الناقد")).toBeInTheDocument();
    expect(screen.getByLabelText("ملاحظات المراجعة")).toHaveValue("قيد الكتابة");
    expect(screen.getByRole("button", { name: "اعتماد المسودة" })).toBeEnabled();
    expect(screen.queryByRole("checkbox", { name: /بلا انتظار/ })).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(20000));
    expect(api.find(TRACE)).toHaveLength(3);
  });
});
