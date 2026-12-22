import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { FW, LISTS, as, ok, pickFramework, sessionOf } from "./samples";

const REFERENCES = ok({
  references: [
    { reference_id: "guide-a", title_ar: "دليل تجريبي", edition: "2026", purposes: ["kpi_quality"] },
    { reference_id: "guide-b", title_ar: "دليل آخر", edition: "2", purposes: ["context"] },
  ],
});
const RESULT = {
  reference_id: "guide-a",
  title_ar: "دليل تجريبي",
  edition: "2024",
  edition_status: "old",
  page: 12,
  language: "en",
  passage: "A sample passage.",
  strength_ar: "إرشاد",
  applicability: { status: "applies", message_ar: null },
  warnings: [{ code: "old_edition", message_ar: "طبعة أقدم من السارية" }],
  note_ar: "وُجد بعنوان المعيار 1.2",
};
const base = { ...sessionOf(as("criterion_owner")), ...LISTS, "GET /references": REFERENCES };

async function ask(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("السؤال"), "رضا المتعاملين");
  await user.selectOptions(screen.getByLabelText("الغرض"), "جودة المؤشر");
  await user.click(screen.getByRole("button", { name: "بحث" }));
}

describe("مكتبة المراجع", () => {
  it("تبحث بغرض وإطار ومرجع، وتذكر الدليل وطبعته وصفحته بلا ملف ولا رابط", async () => {
    const api = mockApi({
      ...base,
      "POST /library/search": ok({ message_ar: null, guidance_ar: "إرشاد من مرجع", results: [RESULT] }),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/library");
    const reference = await screen.findByLabelText("المرجع (اختياري)");
    await within(reference).findByText("دليل تجريبي");
    await user.selectOptions(reference, "guide-a");
    // المرجع المسمّى يقصر الأغراض على أغراضه؛ والإطار غير المنشور لا يُعرض
    expect(within(screen.getByLabelText("الغرض")).getAllByRole("option")).toHaveLength(2);
    await pickFramework(user);
    expect(screen.queryByText("إطار لم يُنشر")).toBeNull();
    await ask(user);
    const card = await screen.findByRole("article", { name: "دليل تجريبي" });
    expect(api.find("POST /library/search")[0]?.body).toEqual({
      query: "رضا المتعاملين", purpose: "kpi_quality", framework_id: FW, reference_id: "guide-a",
    });
    expect(card).toHaveTextContent("الطبعة 2024 (سابقة) · الصفحة 12 · إرشاد");
    expect(card).toHaveTextContent("طبعة أقدم من السارية");
    expect(card).toHaveTextContent("وُجد بعنوان المعيار 1.2");
    expect(within(card).getByText("A sample passage.")).toHaveAttribute("dir", "ltr");
    expect(within(card).getByText("12")).toHaveAttribute("dir", "ltr");
    expect(within(card).queryByRole("link")).toBeNull();
    expect(container.textContent).not.toMatch(/صورة|مصوّر|بصري|OCR|تنزيل/);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("«لم أجد» جواب عادي لا خطأ، وخطأ الخادم رسالته بنصها", async () => {
    mockApi({
      ...base,
      "POST /library/search": [
        ok({ message_ar: "لم أجد", guidance_ar: "", results: [] }),
        { status: 422, json: { detail: { code: "query_too_general", message: "اكتب كلمة تصف ما تبحث عنه" } } },
      ],
    });
    const user = userEvent.setup();
    renderAt("/library");
    await ask(user);
    expect(await screen.findByText("لم أجد")).toHaveAttribute("role", "status");
    expect(screen.queryByRole("alert")).toBeNull();
    await user.click(screen.getByRole("button", { name: "بحث" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("اكتب كلمة تصف ما تبحث عنه");
    expect(screen.queryByText("لم أجد")).toBeNull();
  });

  it("من لا يملك البحث يُشرح له ولا يُطلب شيء باسمه", async () => {
    const api = mockApi({ ...base, ...sessionOf(as("evidence_contributor")) });
    renderAt("/library");
    expect(await screen.findByText(/البحث في المكتبة لمدير النظام/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "بحث" })).toBeNull();
    await waitFor(() => expect(api.find("GET /references")).toHaveLength(0));
  });

  it("تعذر القوائم لا يمنع البحث", async () => {
    mockApi({ ...base, "GET /references": { status: 500 }, "GET /frameworks": { status: 500 } });
    renderAt("/library");
    expect(await screen.findByText("تعذر تحميل قائمة المراجع.")).toBeInTheDocument();
    expect(await screen.findByText("تعذر تحميل قائمة الأطر.")).toBeInTheDocument();
  });
});
