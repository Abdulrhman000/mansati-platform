import { describe, expect, it, vi } from "vitest";
import { ApiError, request, setCsrfToken } from "../api/client";
import { errorMessage, formatDateTime } from "../strings";

describe("عميل الـ API", () => {
  it("CSRF في الطلبات التي تغيّر حالة فقط، من الذاكرة ثم من cookie", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const header = (i: number) =>
      (fetchMock.mock.calls[i] as unknown as [string, RequestInit])[1].headers as Record<string, string>;
    document.cookie = "__Host-mansati_csrf=from%20cookie; path=/; Secure";
    await request("POST", "/x", {});
    expect(header(0)["X-CSRF-Token"]).toBe("from cookie");
    setCsrfToken("from-memory");
    await request("PATCH", "/x", {});
    await request("GET", "/x");
    expect(header(1)["X-CSRF-Token"]).toBe("from-memory");
    expect(header(2)["X-CSRF-Token"]).toBeUndefined();
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect(init.credentials).toBe("same-origin");
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toBe("/api/x");
  });

  it("الأخطاء: الحالة والتفصيل النصي فقط", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("not json", { status: 500 })));
    await expect(request("GET", "/x")).rejects.toMatchObject({ status: 500, detail: null });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: [{ msg: "x" }] }), { status: 422 })));
    await expect(request("GET", "/x")).rejects.toMatchObject({ status: 422, detail: null });
  });

  it("تفصيل برمز ورسالة، وملف ببايتاته واسمه مرمَّزاً", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ detail: { code: "license_expired", message: "انتهت الرخصة" } }), { status: 403 }));
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["x"], "دليل 1.pdf");
    await expect(request("POST", "/evidence", file)).rejects.toMatchObject({ code: "license_expired", detail: "انتهت الرخصة" });
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect(init.body).toBe(file);
    expect(init.headers).toMatchObject({ "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent("دليل 1.pdf") });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: { message: 5 } }), { status: 409 })));
    await expect(request("GET", "/x")).rejects.toMatchObject({ code: null, detail: null });
  });

  it.each([
    [new ApiError(403, "غير مصرح"), "ليست لديك صلاحية لهذا الإجراء."],
    [new ApiError(403, "انتهت الرخصة", "license_expired"), "انتهت الرخصة"],
    [new ApiError(413, null), "الملف أكبر من الحد المسموح."],
    [new ApiError(503, "الخدمة متوقفة"), "الخدمة متوقفة"],
    [new ApiError(503, null), "حدث خطأ في الخادم. حاول لاحقاً."],
    [new ApiError(404, null), "العنصر المطلوب غير موجود."],
    [new ApiError(422, "value error"), "البيانات المدخلة غير صالحة. راجعها وحاول مجدداً."],
    [new ApiError(409, "conflict"), "البريد مستخدم من قبل في هذه الجهة."],
    [new ApiError(409, "لا يمكن سحب دور مدير النظام من آخر مدير نشط في الجهة أو تعطيله؛ امنح الدور لمستخدم آخر أولاً"), "لا يمكن سحب دور مدير النظام من آخر مدير نشط في الجهة أو تعطيله؛ امنح الدور لمستخدم آخر أولاً"],
    [new ApiError(429, null), "محاولات كثيرة. انتظر قليلاً ثم حاول مجدداً."],
    [new ApiError(418, null), "حدث خطأ غير متوقع."],
    [new Error("x"), "حدث خطأ غير متوقع."],
  ])("رسالة عربية لكل خطأ (%s)", (error, message) => {
    expect(errorMessage(error)).toBe(message);
  });

  it("التاريخ بالعربية وأرقام غربية", () => {
    expect(formatDateTime("2026-12-12T10:00:00Z")).toMatch(/2026/);
  });
});
