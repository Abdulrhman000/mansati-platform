import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import indexHtml from "../../index.html?raw";
import styles from "../styles.css?raw";
import { SESSION, UNAUTHORIZED, USER, axeViolations, mockApi, renderAt } from "./helpers";

describe("RTL و BiDi", () => {
  it("الوثيقة عربية RTL، والأرقام والرموز اللاتينية معزولة اتجاهياً", async () => {
    expect(indexHtml).toMatch(/<html lang="ar" dir="rtl">/);
    expect(styles).toMatch(/bdi\.latin,\s*code\s*\{\s*unicode-bidi: isolate;/);
    mockApi({
      "GET /auth/session": { status: 200, json: SESSION },
      "GET /users": { status: 200, json: [USER] },
    });
    renderAt("/users");
    const email = await screen.findByText("omar@example.gov");
    expect(email.tagName).toBe("BDI");
    expect(email).toHaveAttribute("dir", "ltr");
    const tenant = screen.getByText("وزارة التجربة");
    expect(tenant.tagName).toBe("BDI");
    // حقل البريد لاتيني يُكتب من اليسار داخل صفحة RTL؛ والحقول العربية تتبع اتجاه المحتوى.
    expect(screen.getByLabelText("البريد الإلكتروني")).toHaveAttribute("dir", "ltr");
    expect(screen.getByLabelText("الاسم")).toHaveAttribute("dir", "auto");
  });
});

describe("إمكانية الوصول (axe، WCAG 2.1 A و AA)", () => {
  it("صفحة الدخول وخطوة MFA", async () => {
    mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "POST /auth/login": { status: 200, json: { state: "mfa_pending", csrf_token: "c", recovery_codes: [] } },
    });
    const user = userEvent.setup();
    const { container } = renderAt("/login?sso=44444444-4444-4444-8444-444444444444");
    await user.type(await screen.findByLabelText("معرّف الجهة"), "moe");
    expect(await axeViolations(container)).toEqual([]);
    await user.type(screen.getByLabelText("البريد الإلكتروني"), "a@b.c");
    await user.type(screen.getByLabelText("كلمة المرور"), "x");
    await user.click(screen.getByRole("button", { name: "دخول" }));
    await screen.findByLabelText("رمز التحقق من تطبيق المصادقة");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("قبول الدعوة", async () => {
    mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "POST /auth/invitation/begin": { status: 200, json: { secret: "ABCDEFGH", provisioning_uri: "otpauth://totp/x" } },
    });
    const { container } = renderAt("/invite#token-0123456789abcdef");
    await screen.findByLabelText("كلمة المرور الجديدة");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("القشرة وإدارة المستخدمين مع رابط لمرة واحدة", async () => {
    mockApi({
      "GET /auth/session": { status: 200, json: SESSION },
      "GET /users": { status: 200, json: [USER] },
      [`POST /users/${USER.id}/mfa/reset`]: {
        status: 200,
        json: { token: "t", path: "/mfa-reset#x", expires_at: "2026-12-11T10:00:00Z", purpose: "mfa_reset" },
      },
    });
    window.confirm = () => true;
    const user = userEvent.setup();
    const { container } = renderAt("/users");
    await screen.findByRole("table");
    await user.click(screen.getByRole("button", { name: `إعادة تعيين التحقق بخطوتين لـ ${USER.display_name}` }));
    await screen.findByRole("region", { name: "رابط إعادة تسجيل التحقق" });
    expect(await axeViolations(container)).toEqual([]);
  });

  it("صفحة فشل SSO", async () => {
    mockApi({ "GET /auth/session": UNAUTHORIZED });
    const { container } = renderAt("/sso/callback?saml=failed");
    await screen.findByRole("alert");
    expect(await axeViolations(container)).toEqual([]);
  });
});
