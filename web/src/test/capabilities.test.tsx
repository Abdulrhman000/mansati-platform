import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Capability, Entitlements } from "../api/oversight";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { as, ok, sessionOf } from "./samples";

const DRAFTS: Capability = { name: "excellence.draft", enabled: true, activation: "lean", activations: ["lean", "on_demand"], monthly_token_cap: 5000, cap_ceiling: 5000, threshold: null };
const DEEP: Capability = {
  name: "analysis.deep_gap", enabled: false, activation: "threshold", activations: ["on_demand", "threshold"], monthly_token_cap: 100, cap_ceiling: null,
  threshold: { metric: "gap.count", direction: "above", value: "5" },
};
const ent = (over: Partial<Entitlements> = {}): Entitlements => ({
  license_state: "active", problem: null, tier_name_ar: "باقة الهيئات", quotas: { users: null, monthly_tokens: 20000000 }, packs: ["excellence"],
  connectors: ["files"], deployment: ["on_premise"], capabilities: [DRAFTS, DEEP], outside_tier: ["framework.custom"], ...over,
});
const PATCH = "PATCH /admin/capabilities/excellence.draft";

describe("القدرات والباقات", () => {
  it("الباقة وحدودها، وضبط قدرة يرسل ما تغيّر وحده", async () => {
    const api = mockApi({
      ...sessionOf(as("system_admin")), "GET /admin/capabilities": [ok(ent()), ok(ent({ capabilities: [{ ...DRAFTS, enabled: false, monthly_token_cap: 400 }, DEEP] }))],
      [PATCH]: [{ status: 422, json: { detail: { code: "cap_above_tier", message: "السقف أعلى من سقف الرخصة والباقة" } } }, ok(ent())],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/capabilities");
    const tier = await screen.findByRole("region", { name: "الباقة وحدودها" });
    for (const text of ["باقة الهيئات", "سارية", "التميز المؤسسي", "المستخدمونبلا حد", "الرموز شهرياً20,000,000"]) expect(tier).toHaveTextContent(text);
    const [, drafts, deep] = within(screen.getByRole("table", { name: "قدرات الباقة" })).getAllByRole("row") as [HTMLElement, HTMLElement, HTMLElement];
    expect(drafts).toHaveTextContent("مسودات التميزمفعّلةالأساسي5,000");
    expect(deep).toHaveTextContent("موقوفةعند عتبة (gap.count > 5)100");
    expect(screen.getByText(/خارج باقتك/)).toHaveTextContent("أطر خاصة بالجهة");
    const form = within(drafts).getByRole("form", { hidden: true });
    expect(within(form).getByLabelText("السقف الشهري للرموز")).toHaveValue(null); // سقف الباقة نفسه
    expect(within(form).getByRole("button", { hidden: true })).toBeDisabled();
    await user.click(within(drafts).getByText("ضبط مسودات التميز"));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(form).getByRole("checkbox"));
    fireEvent.change(within(form).getByLabelText("السقف الشهري للرموز"), { target: { value: "400" } });
    await user.click(within(form).getByRole("button", { name: "حفظ" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("السقف أعلى من سقف الرخصة والباقة");
    await user.click(within(form).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(screen.getByRole("table")).toHaveTextContent("مسودات التميزموقوفةالأساسي400"));
    expect(api.find(PATCH)[1]?.body).toEqual({ enabled: false, monthly_token_cap: 400 });
  });

  it("المانع يُذكر، والقائمة الفارغة، وغير المدير لا يطلبها", async () => {
    mockApi({ ...sessionOf(as("system_admin")), "GET /admin/capabilities": ok(ent({ license_state: "invalid", problem: "license_invalid", tier_name_ar: null, packs: [], capabilities: [], outside_tier: [] })) });
    const first = renderAt("/capabilities");
    expect(await screen.findByText("الرخصة غير صالحة، فلا قدرة تعمل.")).toBeInTheDocument();
    expect(screen.getByText("لا قدرات متاحة الآن.")).toBeInTheDocument();
    expect(screen.getByText("غير محددة")).toBeInTheDocument();
    first.unmount();
    const api = mockApi({ ...sessionOf(as("reviewer")) });
    renderAt("/capabilities");
    expect(await screen.findByText("القدرات والباقة لمدير النظام.")).toBeInTheDocument();
    expect(api.find("GET /admin/capabilities")).toEqual([]);
  });
});
