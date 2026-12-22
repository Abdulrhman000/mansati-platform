import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { CONFLICT, EV, LISTS, SERIES, UNIT, as, conflict, ok, sessionOf } from "./samples";

const at = `/evidence?conflict=${CONFLICT}`;
const base = { ...sessionOf(as("reviewer")), ...LISTS };
const path = `GET /evidence/conflicts/${CONFLICT}`;
const decision = `POST /evidence/conflicts/${CONFLICT}/decision`;

describe("تعارض الأرقام", () => {
  it("القائمة تصفَّى وتفتح التعارض، والفارغة تُقال", async () => {
    const api = mockApi({
      ...base,
      "GET /evidence/conflicts": [ok({ total: 1, limit: 50, offset: 0, items: [conflict()] }), ok({ total: 0, limit: 50, offset: 0, items: [] })],
      [path]: ok(conflict()),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/evidence?view=conflicts");
    expect(await screen.findByRole("link", { name: "رضا المتعاملين" })).toHaveAttribute("href", at);
    expect(await axeViolations(container)).toEqual([]);
    await user.selectOptions(screen.getByLabelText("المعروض"), "المحسوم");
    expect(await screen.findByText("لا تعارض بهذا الوصف في نطاقك.")).toBeInTheDocument();
    expect(api.find("GET /evidence/conflicts").at(-1)?.path).toContain("state=resolved");
  });

  it("المؤشر نفسه: تعتمد سلسلة بتعريفها ومالكها بعد ذكر ما يخرج من الاحتساب", async () => {
    const api = mockApi({ ...base, [path]: ok(conflict()), [decision]: ok({ conflict: conflict(), opened: ["x"] }) });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const user = userEvent.setup();
    const { container } = renderAt(at);
    const values = await screen.findByRole("table", { name: "القيم المختلف عليها" });
    expect(within(values).getAllByRole("row")).toHaveLength(4);
    expect(values).toHaveTextContent("(خط أساس)");
    expect(within(values).getByRole("row", { name: /88/ })).toHaveTextContent("المصدر 2: رضا المتعاملين");
    const differences = screen.getByRole("table", { name: "ما يختلف في تعريف القياس" });
    expect(differences).toHaveTextContent("سنوي");
    expect(differences).toHaveTextContent("غير مسجل");
    await user.click(screen.getByRole("radio", { name: /المؤشر نفسه/ }));
    // لا رقم مختاراً سلفاً
    expect(screen.getByLabelText("السلسلة المعتمدة")).toHaveValue("");
    // الاسمان متطابقان، فيميّز كلَّ خيار رقمُ مصدره في الجدول وقيمتُه
    expect(screen.getByRole("option", { name: "المصدر 1: رضا المتعاملين، 81.0 في 2025" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "المصدر 2: رضا المتعاملين، 88 في 2025" })).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "اعتماد هذه السلسلة" });
    await user.type(screen.getByLabelText("سبب القرار"), "طابق كشف الاستبيان");
    expect(save).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("السلسلة المعتمدة"), SERIES[0]);
    const note = screen.getByRole("note");
    expect(note).toHaveTextContent("تبقى السلاسل الأخرى في التاريخ ولا تُحتسب");
    expect(note).toHaveTextContent("2024، 2025");
    expect(save).toBeDisabled(); // المالك غير محدد
    await user.selectOptions(await screen.findByLabelText("الوحدة المالكة للمؤشر"), UNIT);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(save);
    expect(api.find(decision)).toHaveLength(0);
    await user.click(save);
    expect(await screen.findByText(/ظهر تعارض جديد/)).toBeInTheDocument();
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(api.find(decision)[0]?.body).toEqual({
      outcome: "merge",
      revision: 2,
      reason_ar: "طابق كشف الاستبيان",
      adopted_series_id: SERIES[0],
      values: [{ period: "2025", value: "81.0" }],
      definition: { formula_ar: "الراضون ÷ المستجيبون", source_ar: "استبيان سنوي", frequency: "annual", owner_unit_id: UNIT },
    });
  });

  it("تعريف ناقص يكمله الإنسان، والمالك المسجل خارج القائمة يبقى", async () => {
    const [first, second] = conflict().kpis;
    if (!first || !second) throw new Error("العينة بسلسلتين");
    mockApi({ ...base, [path]: ok(conflict({ kpis: [first, { ...second, owner_unit_id: CONFLICT }] })) });
    const user = userEvent.setup();
    renderAt(at);
    await user.click(await screen.findByRole("radio", { name: /المؤشر نفسه/ }));
    await user.selectOptions(screen.getByLabelText("السلسلة المعتمدة"), SERIES[1]);
    expect(screen.getByRole("option", { name: /المالك المسجل/ })).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "اعتماد هذه السلسلة" });
    await user.type(screen.getByLabelText("معادلة القياس"), "الراضون");
    await user.type(screen.getByLabelText("مصدر البيانات"), "سجل");
    await user.type(screen.getByLabelText("سبب القرار"), "السبب");
    expect(save).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("دورية القياس"), "سنوي");
    expect(save).toBeEnabled();
  });

  it("مؤشران مختلفان: يُرسل الاسم المتغير وحده، وقرار سبقه غيره يُقال", async () => {
    const api = mockApi({
      ...base,
      [path]: [ok(conflict()), ok(conflict())],
      [decision]: [{ status: 409, json: { detail: { code: "stale", message: "تغيّرت المصادر منذ فتحت الصفحة" } } }, ok({ conflict: conflict(), opened: [] })],
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderAt(at);
    await user.click(await screen.findByRole("radio", { name: /مؤشران مختلفان/ }));
    const save = screen.getByRole("button", { name: "اعتماد التسمية" });
    await user.type(screen.getByLabelText("سبب القرار"), "عينتان مختلفتان");
    expect(save).toBeDisabled();
    await user.type(screen.getAllByLabelText(/الاسم الجديد/)[1] as HTMLElement, "رضا الزوار");
    await user.click(save);
    expect(await screen.findByRole("alert")).toHaveTextContent("تغيّرت المصادر منذ فتحت الصفحة");
    await user.click(save);
    expect(await screen.findByText("حُفظ القرار.")).toBeInTheDocument();
    expect(api.find(decision)[1]?.body).toEqual({
      outcome: "rename", revision: 2, reason_ar: "عينتان مختلفتان",
      names: [{ series_id: SERIES[1], name_ar: "رضا الزوار" }],
    });
  });

  it("من لا يملك الحسم يُشرح له، والمحسوم يعرض قراره بقدر نطاق القارئ", async () => {
    mockApi({ ...base, [path]: ok(conflict({ decider: { can_decide: false }, hidden_sources: 1, differences_ar: [] })) });
    const { unmount } = renderAt(at);
    expect(await screen.findByText(/لا تملك حسم هذا التعارض/)).toBeInTheDocument();
    expect(screen.getByText(/مصادر خارج نطاقك/)).toHaveTextContent("1");
    expect(screen.queryByRole("radio")).toBeNull();
    unmount();
    const decided = { outcome: "merge" as const, decided_at: "2026-12-02T08:00:00Z" };
    mockApi({
      ...base,
      [path]: ok(conflict({
        state: "resolved",
        decision: { ...decided, complete: true, reason_ar: "سبب الحسم", adopted_evidence_id: EV, renames: [{ series_id: SERIES[0], old_name_ar: "قديم", new_name_ar: "جديد" }] },
      })),
    });
    const second = renderAt(at);
    expect(await screen.findByText("سبب الحسم")).toBeInTheDocument();
    expect(screen.getByText("جديد")).toBeInTheDocument();
    second.unmount();
    mockApi({ ...base, [path]: ok(conflict({ state: "resolved", decision: { ...decided, complete: false } })) });
    renderAt(at);
    await waitFor(() => expect(screen.getByText("نص القرار يظهر لمن يرى المصادر كلها.")).toBeInTheDocument());
  });
});
