import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ReadinessNode } from "../api/excellence";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { EV, EV2, FW, KEY, LISTS, NODE, NODES, REQ, UNIT, as, evidence, ok, pickFramework, sessionOf } from "./samples";

const OWNER = as("criterion_owner");
const [first] = NODES as [ReadinessNode];
const node = (over: Partial<ReadinessNode>): ReadinessNode => ({ ...first, ...over });
const nodes = (...periods: (string | null)[]) =>
  ok({
    nodes: [
      node({ node_id: "n1", code: "1", title_ar: "القيادة", locked_periods: periods }),
      node({ locked_periods: periods }),
      node({ node_id: "n3", code: "2.1", criterion_key: "DEMO:2" }),
    ],
  });
const locks = `/evidence?view=locks&framework=${FW}`;

describe("أقفال الفترات", () => {
  it("مالك المعيار يقفل فترة بعد تأكيده، وتظهر في القائمة", async () => {
    const api = mockApi({
      ...sessionOf(OWNER), ...LISTS,
      "GET /evidence/readiness": [nodes(), nodes("2025-Q2"), nodes("2025-Q2")],
      "POST /evidence/locks": [ok({ created: true }), ok({ created: false })],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/evidence?view=locks");
    expect(await screen.findByRole("link", { name: "أقفال الفترات" })).toHaveAttribute("aria-current", "page");
    await pickFramework(user);
    expect(await screen.findByText("لا فترة مقفلة في معايير نطاقك.")).toBeInTheDocument();
    const form = within(screen.getByRole("form", { name: "قفل فترة" }));
    expect(form.getByRole("button", { name: "قفل" })).toBeDisabled();
    await user.selectOptions(form.getByLabelText("المعيار"), "1 · القيادة");
    await user.type(form.getByLabelText("الفترة (اختياري)"), "2025-Q2");
    const asked = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    await user.click(form.getByRole("button", { name: "قفل" }));
    expect(asked).toHaveBeenCalledWith(expect.stringContaining("المعيار 1 في الفترة 2025-Q2"));
    expect(api.find("POST /evidence/locks")).toHaveLength(0);
    await user.click(form.getByRole("button", { name: "قفل" }));
    expect(await screen.findByText("أُقفلت الفترة.")).toBeInTheDocument();
    expect(api.find("POST /evidence/locks")[0]?.body).toEqual({ framework_id: FW, criterion: "1", period: "2025-Q2" });
    const table = await screen.findByRole("table", { name: "الفترات المقفلة" });
    expect(within(table).getByRole("row", { name: /1 · القيادة 2025-Q2/ })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);

    // بلا فترة: المعيار كله، والمقفل من قبل يُقال
    const again = within(screen.getByRole("form", { name: "قفل فترة" }));
    await user.selectOptions(again.getByLabelText("المعيار"), "2");
    await user.click(again.getByRole("button", { name: "قفل" }));
    expect(asked).toHaveBeenLastCalledWith(expect.stringContaining("كل الفترات"));
    expect(await screen.findByText("الفترة مقفلة من قبل.")).toBeInTheDocument();
    expect(api.find("POST /evidence/locks")[1]?.body).toEqual({ framework_id: FW, criterion: "2", period: null });
  });

  it("فك القفل بسبب إلزامي، ورفض الخادم يُعرض", async () => {
    const api = mockApi({
      ...sessionOf(as("criterion_owner", "criterion", KEY)), ...LISTS,
      "GET /evidence/readiness": [nodes(null), nodes()],
      "POST /evidence/locks/release": [
        { status: 409, json: { detail: { code: "not_locked", message: "لا قفل قائم لهذا المعيار في هذه الفترة" } } },
        ok({}),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt(locks);
    const open = { name: "فك القفل: 1، كل الفترات" };
    await user.click(await screen.findByRole("button", open));
    await user.click(screen.getByRole("button", { name: "إلغاء" }));
    await user.click(screen.getByRole("button", open));
    const form = within(screen.getByRole("form", open));
    const confirm = form.getByRole("button", { name: "تأكيد فك القفل" });
    expect(confirm).toBeDisabled();
    await user.type(form.getByLabelText("سبب فك القفل"), " دليل متأخر ");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(confirm);
    expect(await form.findByRole("alert")).toHaveTextContent("لا قفل قائم");
    await user.click(confirm);
    expect(await screen.findByText(/فُك القفل، ودُوّن سببه/)).toBeInTheDocument();
    expect(api.find("POST /evidence/locks/release")[1]?.body).toEqual({
      framework_id: FW, criterion: "1", period: null, reason_ar: "دليل متأخر",
    });
    // مالك معيار واحد لا يُعرض له قفل غيره
    const own = within(await screen.findByRole("form", { name: "قفل فترة" }));
    expect(own.getByLabelText("المعيار")).toHaveValue("1");
    expect(own.queryByRole("option", { name: "2" })).toBeNull();
  });

  it("المراجع يرى الأقفال ولا يغيرها، ومن نطاقه وحدة يُقال له السبب", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, "GET /evidence/readiness": nodes("2025", null) });
    const view = renderAt(locks);
    expect(await screen.findAllByText("يفكه مالك المعيار")).toHaveLength(2);
    expect(screen.getByText("يقفل الفترات مالك المعيار.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "قفل فترة" })).toBeNull();
    view.unmount();
    mockApi({
      ...sessionOf(as("criterion_owner", "department", UNIT)), ...LISTS,
      "GET /evidence/readiness": ok({ nodes: [node({ scope: "units" })] }),
    });
    renderAt(locks);
    expect(await screen.findByText(/القفل على المعيار كله، ونطاقك وحدات بعينها/)).toBeInTheDocument();
  });
});

describe("ربط دليل ببند آخر", () => {
  it("مالك البند يربط الملف نفسه بمتطلبه بلا رفع", async () => {
    const api = mockApi({
      ...sessionOf(as("criterion_owner", "department", UNIT)), ...LISTS,
      [`GET /evidence/${EV}`]: ok(evidence({ linked_from_id: EV2 })),
      [`POST /evidence/${EV}/link`]: [
        { status: 409, json: { detail: { code: "already_linked", message: "الدليل مربوط بهذا البند ومتطلبه" } } },
        ok({ id: EV2 }),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt(`/evidence?item=${EV}`);
    const form = within(await screen.findByRole("form", { name: "استعمال هذا الدليل لبند آخر" }));
    const save = form.getByRole("button", { name: "ربط بالبند" });
    expect(save).toBeDisabled();
    await user.selectOptions(await form.findByLabelText("الإطار"), await form.findByRole("option", { name: "إطار تجريبي" }));
    await user.selectOptions(await form.findByLabelText("البند"), NODE);
    await user.selectOptions(form.getByLabelText("متطلب الدليل"), REQ);
    expect(form.getByRole("option", { name: "وحدة الدليل الأصل" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(save);
    expect(await form.findByRole("alert")).toHaveTextContent("الدليل مربوط بهذا البند ومتطلبه");
    await user.click(save);
    expect(await form.findByText(/دليل جديد مسودة/)).toBeInTheDocument();
    expect(form.getByRole("link", { name: /افتح الدليل المربوط/ })).toHaveAttribute("href", `/evidence?item=${EV2}`);
    expect(api.find(`POST /evidence/${EV}/link`)[1]?.body).toEqual({ subcriterion_id: NODE, requirement_id: REQ });
  });

  it("لا يُعرض لغير مالك معيار، ولا لدليل غير معتمد", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, [`GET /evidence/${EV}`]: ok(evidence()) });
    const view = renderAt(`/evidence?item=${EV}`);
    await screen.findByRole("heading", { level: 1, name: "سياسة الخدمات" });
    expect(screen.queryByRole("form", { name: /لبند آخر/ })).toBeNull();
    view.unmount();
    mockApi({ ...sessionOf(OWNER), ...LISTS, [`GET /evidence/${EV}`]: ok(evidence({ counted: false }, { status: "submitted" })) });
    renderAt(`/evidence?item=${EV}`);
    await screen.findByRole("heading", { level: 1, name: "سياسة الخدمات" });
    expect(screen.queryByRole("form", { name: /لبند آخر/ })).toBeNull();
  });
});
