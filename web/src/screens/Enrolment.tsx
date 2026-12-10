/**
 * قبول الدعوة (``/invite#<token>``) وإعادة تسجيل MFA (``/mfa-reset#<token>``، Q-37).
 * الرمز يُقرأ من الـ fragment ثم يُمحى من العنوان بـ ``history.replaceState``، ويبقى في الذاكرة فقط.
 * رابط الإعداد يُعرض نصاً (بلا مكتبة QR): السر يُدخل يدوياً في تطبيق المصادقة.
 */
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { identity } from "../api/identity";
import type { Enrollment } from "../api/identity";
import { ErrorAlert, Field, Latin, Link, RecoveryCodesPanel, Status } from "../components/ui";
import { clearUrlSecrets, readFragment } from "../nav";
import { ERRORS, errorMessage } from "../strings";

type Kind = "invitation" | "mfa_reset";

const TEXT: Record<Kind, { title: string; intro: string; password: string }> = {
  invitation: {
    title: "قبول الدعوة",
    intro: "اختر كلمة مرور، وسجّل تطبيق المصادقة، ثم أدخل أول رمز منه.",
    password: "كلمة المرور الجديدة",
  },
  mfa_reset: {
    title: "إعادة تسجيل التحقق بخطوتين",
    intro: "سجّل تطبيق المصادقة من جديد، ثم أدخل كلمة مرورك الحالية وأول رمز منه.",
    password: "كلمة المرور الحالية",
  },
};

function groups(secret: string): string {
  return secret.replace(/(.{4})/g, "$1 ").trim();
}

export function Enrolment({ kind }: { kind: Kind }) {
  const [token] = useState(readFragment);
  const started = useRef(false);
  const [enrollment, setEnrollment] = useState<Enrollment | null>(null);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(token ? null : ERRORS.linkMissing);
  const [codes, setCodes] = useState<string[] | null>(null);
  const text = TEXT[kind];

  useEffect(() => {
    clearUrlSecrets();
    if (!token || started.current) return;
    started.current = true;
    const begin = kind === "invitation" ? identity.invitationBegin : identity.reenrollBegin;
    begin(token).then(setEnrollment, (err: unknown) => setError(errorMessage(err, ERRORS.linkInvalid)));
  }, [kind, token]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (kind === "invitation" && password !== confirm) {
      setError(ERRORS.passwordsDiffer);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const finish = kind === "invitation" ? identity.invitationAccept : identity.reenroll;
      const out = await finish(token, password, code.trim());
      setPassword("");
      setConfirm("");
      setCodes(out.recovery_codes);
    } catch (err) {
      setPassword("");
      setConfirm("");
      setError(errorMessage(err, ERRORS.linkInvalid));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main id="main" className="auth">
      <h1>{text.title}</h1>
      {codes ? (
        <>
          <Status>اكتمل التسجيل. يمكنك الآن تسجيل الدخول.</Status>
          <RecoveryCodesPanel codes={codes} />
          <Link to="/login">الانتقال إلى تسجيل الدخول</Link>
        </>
      ) : (
        <>
          <ErrorAlert message={error} />
          {enrollment ? (
            <form onSubmit={submit} noValidate aria-label={text.title}>
              <p>{text.intro}</p>
              <section aria-labelledby="totp-title" className="panel">
                <h2 id="totp-title">تطبيق المصادقة</h2>
                <p>
                  أضف حساباً جديداً في تطبيق المصادقة وأدخل هذا المفتاح يدوياً:{" "}
                  <Latin>
                    <code data-testid="totp-secret">{groups(enrollment.secret)}</code>
                  </Latin>
                </p>
                <details>
                  <summary>رابط الإعداد الكامل</summary>
                  <p className="break">
                    <Latin>{enrollment.provisioning_uri}</Latin>
                  </p>
                </details>
              </section>
              <Field
                label={text.password}
                name="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={kind === "invitation" ? "new-password" : "current-password"}
                required
              />
              {kind === "invitation" ? (
                <Field
                  label="تأكيد كلمة المرور"
                  name="confirm"
                  type="password"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  autoComplete="new-password"
                  required
                />
              ) : null}
              <Field
                label="أول رمز من تطبيق المصادقة"
                name="code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                autoComplete="one-time-code"
                inputMode="numeric"
                required
                latin
              />
              <button type="submit" disabled={busy || !password || !code.trim()}>
                إكمال التسجيل
              </button>
            </form>
          ) : error ? (
            <Link to="/login">العودة إلى تسجيل الدخول</Link>
          ) : (
            <Status>جارٍ التحقق من الرابط…</Status>
          )}
        </>
      )}
    </main>
  );
}
