import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ranges } from "../screens/Preparation";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, FW, as, ok, sessionOf } from "./samples";

const LABEL = "تقدير للإعداد، ليس وزناً رسمياً";
const VERSION = { version_no: 1, status: "published", name_ar: "نظام النجوم", origin: "pack", published_at: "2026-10-01T08:00:00+00:00" };
const WEBSITE = { id: "website", title_ar: "المواقع الإلكترونية" };
const V = `GET /frameworks/${FW}/versions/1`;
const view = (preparation_estimate: unknown) => ({
  framework: { id: FW, code: "GSR-2022", framework_type: "star_rating" }, version: { id: DRAFT, ...VERSION }, nodes: [], references: [],
  review_pending: 0, publish_issues: [], publishing: { allowed: false, reason: "published" }, preparation_estimate,
});
const row = (code: string, title_ar: string, page: number, n: number, of: number, share: string) => ({
  code, title_ar, page, questions_applicable: n, questions_total: of, estimated_share_percent: share,
});
const ESTIMATE = {
  label_ar: LABEL, channel_type: WEBSITE,
  basis: { rule_ar: "الحصة هي عدد الأسئلة", questions_applicable: 4, questions_total: 6, legend_page: 11, formula_page: 8 },
  reference: { reference_id: "gsr-2022-ed2", edition: "2022", title_ar: "نظام النجوم العالمي" },
  axes: [{ ...row("1", "الربط الاستراتيجي", 11, 4, 6, "100.00"), sub_axes: [
    { ...row("1.1", "مشاركة القيادة", 12, 4, 5, "100.00"), questions: [1, 2, 3, 5], pages: [12, 13] },
    { ...row("1.2", "الربط بالأهداف", 16, 0, 1, "0.00"), questions: [], pages: [] },
  ] }],
};
const base = { ...sessionOf(as("reviewer")), "GET /frameworks": ok([{ id: FW, code: "GSR-2022", framework_type: "star_rating", versions: [VERSION] }]) };

describe("تقدير الإعداد لنظام النجوم", () => {
  it("يختار نوع القناة فتظهر الحصص بوسمها ونوع قناتها وأساسها", async () => {
    const api = mockApi({ ...base, [V]: ok(view({ label_ar: LABEL, channel_types: [WEBSITE], unavailable_ar: null })), [`${V}/preparation-estimate`]: ok(ESTIMATE) });
    const user = userEvent.setup();
    const { container } = renderAt(`/frameworks?framework=${FW}`);
    const panel = await screen.findByRole("region", { name: "تقدير الإعداد حسب نوع القناة" });
    expect(panel).toHaveTextContent(LABEL);
    expect(within(panel).queryByRole("table")).toBeNull();
    expect(api.find("preparation-estimate")).toHaveLength(0); // لا نوع مفترض
    await user.selectOptions(within(panel).getByLabelText("نوع القناة"), "website");
    const table = await within(panel).findByRole("table", { name: `${LABEL}: المواقع الإلكترونية` });
    expect(within(table).getByRole("row", { name: /^1\.1 / })).toHaveTextContent("1.1 مشاركة القيادة4 من 5100.00%1-3, 512-13");
    expect(within(table).getByRole("row", { name: /^1\.2 / })).toHaveTextContent("0 من 10.00%——");
    for (const text of ["الحصة هي عدد الأسئلة", "4 من 6 سؤالاً تنطبق على المواقع الإلكترونية", "طبعة 2022", "الصفحة 11", "الصفحة 8"])
      expect(panel).toHaveTextContent(text);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("محاور تغيّرت: السبب مكان الاختيار، وإطار آخر بلا قسم أصلاً", async () => {
    mockApi({ ...base, [V]: ok(view({ label_ar: LABEL, channel_types: [], unavailable_ar: "محاور هذه النسخة تختلف" })) });
    renderAt(`/frameworks?framework=${FW}`);
    const panel = await screen.findByRole("region", { name: "تقدير الإعداد حسب نوع القناة" });
    expect(panel).toHaveTextContent("محاور هذه النسخة تختلف");
    expect(within(panel).queryByLabelText("نوع القناة")).toBeNull();
  });

  it("يختصر الأرقام المتتالية", () => {
    expect(ranges([])).toBe("");
    expect(ranges([7])).toBe("7");
    expect(ranges([1, 2, 4, 6, 7, 8])).toBe("1-2, 4, 6-8");
  });
});
