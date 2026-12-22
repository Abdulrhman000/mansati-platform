import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { newestPerNode } from "../screens/Exports";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, FW, LISTS, OTHER, UNIT, as, draftEntry, gapRun, ok, sessionOf } from "./samples";

describe("التصدير", () => {
  const FILE = `POST /frameworks/${FW}/exports`;
  let names: string[];
  beforeEach(() => {
    names = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
  });
  afterEach(() => vi.restoreAllMocks());

  it("أحدث معتمدة لكل بند مختارة سلفاً، ومن الإطار المختار وحده، والرفض يسمي البند", async () => {
    const entry = (id: string, over = {}) => draftEntry({ id, status: "approved", reviewed_at: "2026-12-02T08:00:00Z", ...over });
    const older = entry(OTHER);
    expect(newestPerNode([entry(FW, { invalidated: true }), entry(DRAFT), older])).toEqual([DRAFT]);
    const page = (items: unknown[], offset: number) => ok({ total: 3, limit: 2, offset, items });
    const api = mockApi({
      ...sessionOf(as("reviewer")), ...LISTS,
      "GET /drafts": [page([entry(DRAFT)], 0), page([entry(DRAFT), entry(UNIT, { invalidated: true })], 0), page([older], 2)],
      [`${FILE}/drafts`]: [
        { status: 409, json: { detail: { code: "drafts_not_exportable", message: "لا يُصدَّر الملف", items: [{ node_code: "1.2", message_ar: "تغيّر دليل" }] } } },
        ok({}),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/reports");
    const region = await screen.findByRole("region", { name: "تصدير المسودات المعتمدة" });
    await user.selectOptions(await within(region).findByLabelText("الإطار"), await within(region).findByRole("option", { name: "إطار تجريبي" }));
    const [first, spoiled, second] = await within(region).findAllByRole("checkbox");
    expect(first).toBeChecked();
    expect(second).not.toBeChecked();
    expect(spoiled).toBeDisabled();
    expect(api.find("GET /drafts").slice(-2).map((c) => c.path)).toEqual(
      ["0", "2"].map((n) => `/drafts?status=approved&offset=${n}&framework_id=${FW}&limit=100`),
    );
    expect(await axeViolations(container)).toEqual([]);
    const send = within(region).getByRole("button", { name: "تنزيل المختار (Word)" });
    await user.click(send);
    expect(await within(region).findByRole("alert")).toHaveTextContent("البند 1.2: تغيّر دليل");
    expect(names).toEqual([]);
    await user.click(first as HTMLElement);
    expect(send).toBeDisabled();
    await user.click(second as HTMLElement);
    await user.click(send);
    expect(await within(region).findByText("نُزّل الملف drafts.docx.")).toBeInTheDocument();
    expect(api.find(`${FILE}/drafts`).map((c) => c.body)).toEqual([{ draft_ids: [DRAFT] }, { draft_ids: [OTHER] }]);
    expect(names).toEqual(["drafts.docx"]);
  });

  it("جدول الفجوات باسمه من الخادم، ومن لا يصدّر لا يرى الزر", async () => {
    const gaps = { [`GET /frameworks/${FW}/gaps`]: ok(gapRun()) };
    const { fetchMock } = mockApi({ ...sessionOf(as("criterion_owner")), ...LISTS, ...gaps });
    const plain = fetchMock.getMockImplementation();
    fetchMock.mockImplementation((input, init) =>
      String(input).endsWith("/exports/gaps")
        ? Promise.resolve(new Response("x", { headers: { "Content-Disposition": 'attachment; filename="mansati-gaps-demo-v2.xlsx"' } }))
        : (plain as NonNullable<typeof plain>)(input, init),
    );
    const user = userEvent.setup();
    const { unmount } = renderAt(`/gaps?framework=${FW}`);
    await user.click(await screen.findByRole("button", { name: "تنزيل الفجوات والأدلة (Excel)" }));
    expect(await screen.findByText("نُزّل الملف mansati-gaps-demo-v2.xlsx.")).toBeInTheDocument();
    expect(names).toEqual(["mansati-gaps-demo-v2.xlsx"]);
    unmount();
    mockApi({ ...sessionOf(as("evidence_contributor")), ...LISTS, ...gaps });
    renderAt(`/gaps?framework=${FW}`);
    expect(await screen.findByRole("heading", { name: "قائمة الفجوات" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /تنزيل/ })).toBeNull();
  });
});
