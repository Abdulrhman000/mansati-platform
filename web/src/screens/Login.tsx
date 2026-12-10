/** الدخول: كلمة المرور ثم MFA عند ``mfa_pending``، وبدء SSO إن حمل الرابط مزوداً (``?sso=<id>``). */
import { useState } from "react";
import type { FormEvent } from "react";
import { SSO_PROVIDER_KEY, identity } from "../api/identity";
import { MfaStep } from "../components/MfaStep";
import { ErrorAlert, Field, Status } from "../components/ui";
import { external, navigate } from "../nav";
import { useSession } from "../session";
import { ERRORS, errorMessage } from "../strings";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const NOTICES: Record<string, string> = {
  password_changed: "تغيّرت كلمة المرور وأُنهيت كل جلساتك. سجّل الدخول بكلمة المرور الجديدة.",
  logged_out: "سُجّل خروجك.",
};

export function Login() {
  const params = new URLSearchParams(window.location.search);
  const provider = params.get("sso") ?? "";
  const notice = NOTICES[params.get("notice") ?? ""];
  const { refresh } = useSession();
  const [tenant, setTenant] = useState(params.get("tenant") ?? "");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [step, setStep] = useState<"password" | "mfa">("password");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const finish = async () => {
    if (await refresh()) navigate("/", { replace: true });
    else setError(ERRORS.session);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await identity.login(tenant.trim(), email.trim(), password);
      setPassword("");
      if (out.state === "mfa_pending") setStep("mfa");
      else await finish();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const startSso = async () => {
    setError(null);
    try {
      const { authorization_url } = await identity.ssoStart(provider, tenant.trim());
      if (!authorization_url.startsWith("https://")) throw new Error("not https");
      // معرّف المزود ليس سراً؛ تحتاجه صفحة العودة لـ OIDC (``POST /auth/sso/{id}/callback``).
      window.sessionStorage.setItem(SSO_PROVIDER_KEY, provider);
      external.assign(authorization_url);
    } catch (err) {
      setError(err instanceof Error && err.message === "not https" ? ERRORS.ssoUnavailable : errorMessage(err, ERRORS.ssoUnavailable));
    }
  };

  return (
    <main id="main" className="auth">
      <h1>تسجيل الدخول</h1>
      {notice ? <Status>{notice}</Status> : null}
      {step === "mfa" ? (
        <MfaStep onDone={() => void finish()} />
      ) : (
        <>
          <form onSubmit={submit} noValidate aria-label="الدخول بكلمة المرور">
            <ErrorAlert message={error} />
            <Field
              label="معرّف الجهة"
              hint="المعرّف المختصر لجهتك كما زوّدك به مدير النظام."
              name="tenant"
              value={tenant}
              onChange={(e) => setTenant(e.target.value)}
              autoComplete="organization"
              required
              latin
            />
            <Field
              label="البريد الإلكتروني"
              name="email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
              required
              latin
            />
            <Field
              label="كلمة المرور"
              name="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
            <button type="submit" disabled={busy || !tenant.trim() || !email.trim() || !password}>
              دخول
            </button>
          </form>
          {UUID.test(provider) ? (
            <section aria-labelledby="sso-title" className="panel">
              <h2 id="sso-title">الدخول الموحّد</h2>
              <button type="button" onClick={() => void startSso()} disabled={!tenant.trim()}>
                الدخول عبر مزود الهوية المؤسسي
              </button>
            </section>
          ) : null}
        </>
      )}
    </main>
  );
}
