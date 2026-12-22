import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { AuditEvent } from "../api/oversight";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { FW, KEY, NODE, as, ok, sessionOf } from "./samples";

const event = (seq: number, over: Partial<AuditEvent> = {}): AuditEvent => ({
  seq, id: `e${seq}`, occurred_at: "2026-12-01T08:00:00+00:00", actor: { type: "user", id: "***", ip: null }, action: "framework.published",
  resource: { type: "framework", id: FW }, outcome: "success", details: { version_no: 2, code: "DEMO" }, ...over,
});

describe("سجل التدقيق", () => {
  it("المراجع: الصفحات بالمؤشر، والفاعل محجوب ويُشرح، والمرشحات تُطبق بالزر", async () => {
    const api = mockApi({
      ...sessionOf(as("reviewer")),
      "GET /audit": [
        ok({ items: [event(9), event(8, { actor: { type: "system", id: "***" }, resource: { type: "job" }, outcome: "denied", details: {} })], next_cursor: 8, masked: true }),
        ok({ items: [event(7)], next_cursor: null, masked: true }),
        ok({ items: [event(9)], next_cursor: null, masked: true }),
        ok({ items: [], next_cursor: null, masked: true }),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/audit");
    const table = await screen.findByRole("table", { name: "الأحداث، من الأحدث" });
    const [, first, second] = within(table).getAllByRole("row");
    for (const text of ["مستخدم: ***", "framework.published", "framework 00000001", "نجاح", "version_no: 2", "code: DEMO"]) expect(first).toHaveTextContent(text);
    expect(second).toHaveTextContent(/النظام: \*\*\*.*job.*مُنع—/);
    expect(screen.getByText(/محجوبان عن دورك/)).toBeInTheDocument();
    expect(screen.queryByText(/تُسجل هذه القراءة/)).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
    expect(screen.getByRole("button", { name: "الأحدث" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "الأقدم" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "الأقدم" })).toBeDisabled());
    await user.click(screen.getByRole("button", { name: "الأحدث" }));
    await waitFor(() => expect(api.find("GET /audit")).toHaveLength(3));
    await user.type(screen.getByLabelText("رمز الإجراء"), " user.created ");
    await user.selectOptions(screen.getByLabelText("نوع الفاعل"), "وكيل");
    fireEvent.change(screen.getByLabelText("من يوم"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("إلى يوم"), { target: { value: "2026-12-02" } });
    expect(api.find("GET /audit")).toHaveLength(3);
    await user.click(screen.getByRole("button", { name: "تطبيق" }));
    expect(await screen.findByText("لا أحداث بهذا الوصف.")).toBeInTheDocument();
    const paths = api.find("GET /audit").map((c) => new URLSearchParams(c.path.split("?")[1]));
    expect(paths.map((q) => q.get("cursor"))).toEqual([null, "8", null, null]);
    const last = paths[3] as URLSearchParams;
    expect([last.get("action"), last.get("actor_type")]).toEqual(["user.created", "agent"]);
    const [since, until] = [last.get("since"), last.get("until")].map((v) => new Date(v ?? "").getTime());
    expect((until ?? 0) - (since ?? 0)).toBe(2 * 86_400_000); // اليوم الأخير مشمول
  });

  it("مدير النظام يُقال له إن قراءته تُسجل، ومن نطاقه معيار لا يطلب السجل", async () => {
    mockApi({ ...sessionOf(as("system_admin")), "GET /audit": ok({ items: [event(1, { actor: { type: "user", id: NODE, ip: "10.0.0.9" } })], next_cursor: null, masked: false }) });
    const first = renderAt("/audit");
    expect(await screen.findByText(NODE)).toBeInTheDocument();
    expect(screen.getByText("10.0.0.9")).toBeInTheDocument();
    expect(screen.getByText(/تُسجل هذه القراءة/)).toBeInTheDocument();
    first.unmount();
    const api = mockApi({ ...sessionOf(as("reviewer", "criterion", KEY)) });
    renderAt("/audit");
    expect(await screen.findByText(/لمراجع على الجهة كلها/)).toBeInTheDocument();
    expect(api.find("GET /audit")).toEqual([]);
  });
});
