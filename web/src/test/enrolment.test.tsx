import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { UNAUTHORIZED, mockApi, renderAt } from "./helpers";

const TOKEN = "tok_0123456789abcdefABCDEF";
const ENROLL = {
  secret: "JBSWY3DPEHPK3PXPJBSWY3DP",
  provisioning_uri: "otpauth://totp/Mansati:omar%40example.gov?secret=JBSWY3DPEHPK3PXPJBSWY3DP&issuer=Mansati",
};

describe("قبول الدعوة /invite#<token>", () => {
  it("يمحو الرمز من العنوان، ويعرض السر نصاً، ويرسل كلمة المرور وأول رمز معاً", async () => {
    const api = mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "POST /auth/invitation/begin": { status: 200, json: ENROLL },
      "POST /auth/invitation/accept": { status: 200, json: { recovery_codes: ["r1-aaaa", "r2-bbbb"] } },
    });
    const user = userEvent.setup();
    renderAt(`/invite#${TOKEN}`);
    expect(window.location.hash).toBe("");
    expect(window.location.href).not.toContain(TOKEN);
    expect(await screen.findByTestId("totp-secret")).toHaveTextContent("JBSW Y3DP EHPK 3PXP JBSW Y3DP");
    expect(screen.getByText(ENROLL.provisioning_uri)).toBeInTheDocument();
    expect(api.find("POST /auth/invitation/begin")[0]?.body).toEqual({ token: TOKEN });

    await user.type(screen.getByLabelText("كلمة المرور الجديدة"), "a long passphrase");
    await user.type(screen.getByLabelText("تأكيد كلمة المرور"), "a different one");
    await user.type(screen.getByLabelText("أول رمز من تطبيق المصادقة"), "123456");
    await user.click(screen.getByRole("button", { name: "إكمال التسجيل" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("كلمتا المرور غير متطابقتين");
    expect(api.find("POST /auth/invitation/accept")).toHaveLength(0);

    await user.clear(screen.getByLabelText("تأكيد كلمة المرور"));
    await user.type(screen.getByLabelText("تأكيد كلمة المرور"), "a long passphrase");
    await user.click(screen.getByRole("button", { name: "إكمال التسجيل" }));
    expect(await screen.findByText("r1-aaaa")).toBeInTheDocument();
    expect(api.find("POST /auth/invitation/accept")[0]?.body).toEqual({
      token: TOKEN,
      password: "a long passphrase",
      code: "123456",
    });
    expect(screen.getByRole("link", { name: "الانتقال إلى تسجيل الدخول" })).toHaveAttribute("href", "/login");
    expect(api.find("POST /auth/invitation/begin")).toHaveLength(1);
  });

  it("رسالة سياسة كلمة المرور العربية من الخادم (422) تُعرض كما هي", async () => {
    mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "POST /auth/invitation/begin": { status: 200, json: ENROLL },
      "POST /auth/invitation/accept": { status: 422, json: { detail: "طول كلمة المرور يجب أن يكون بين 8 و 128 حرفاً" } },
    });
    const user = userEvent.setup();
    renderAt(`/invite#${TOKEN}`);
    await user.type(await screen.findByLabelText("كلمة المرور الجديدة"), "short");
    await user.type(screen.getByLabelText("تأكيد كلمة المرور"), "short");
    await user.type(screen.getByLabelText("أول رمز من تطبيق المصادقة"), "123456");
    await user.click(screen.getByRole("button", { name: "إكمال التسجيل" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("طول كلمة المرور يجب أن يكون بين 8 و 128 حرفاً");
  });

  it("رمز منتهٍ أو مستخدم ← رسالة عربية بلا نموذج", async () => {
    mockApi({ "GET /auth/session": UNAUTHORIZED, "POST /auth/invitation/begin": UNAUTHORIZED });
    renderAt(`/invite#${TOKEN}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("الرابط غير صالح أو انتهت مدته");
    expect(screen.queryByLabelText("كلمة المرور الجديدة")).toBeNull();
  });

  it("رابط بلا رمز ← لا طلب", async () => {
    const api = mockApi({ "GET /auth/session": UNAUTHORIZED });
    renderAt("/invite");
    expect(await screen.findByRole("alert")).toHaveTextContent("الرابط ناقص");
    await waitFor(() => expect(api.find("POST /auth/invitation/begin")).toHaveLength(0));
  });
});

describe("إعادة تسجيل MFA /mfa-reset#<token>", () => {
  it("نقاط reenroll بكلمة المرور الحالية وأول رمز، والرمز يُمحى من العنوان", async () => {
    const api = mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "POST /auth/mfa/reenroll/begin": { status: 200, json: ENROLL },
      "POST /auth/mfa/reenroll": [UNAUTHORIZED, { status: 200, json: { recovery_codes: ["z9-zzzz"] } }],
    });
    const user = userEvent.setup();
    renderAt(`/mfa-reset#${TOKEN}`);
    expect(window.location.hash).toBe("");
    expect(await screen.findByRole("heading", { name: "إعادة تسجيل التحقق بخطوتين" })).toBeInTheDocument();
    await user.type(await screen.findByLabelText("كلمة المرور الحالية"), "current pass");
    expect(screen.queryByLabelText("تأكيد كلمة المرور")).toBeNull();
    await user.type(screen.getByLabelText("أول رمز من تطبيق المصادقة"), "000111");
    await user.click(screen.getByRole("button", { name: "إكمال التسجيل" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("الرابط غير صالح");
    await user.type(screen.getByLabelText("كلمة المرور الحالية"), "current pass");
    await user.click(screen.getByRole("button", { name: "إكمال التسجيل" }));
    expect(await screen.findByText("z9-zzzz")).toBeInTheDocument();
    expect(api.find("POST /auth/mfa/reenroll/begin")[0]?.body).toEqual({ token: TOKEN });
    expect(api.find("POST /auth/mfa/reenroll")[1]?.body).toEqual({
      token: TOKEN,
      password: "current pass",
      code: "000111",
    });
    expect(api.find("POST /auth/invitation/begin")).toHaveLength(0);
  });
});
