/** الخطوة الثانية: رمز TOTP أو رمز استرداد، كلاهما عبر ``POST /auth/mfa/verify``. */
import { useState } from "react";
import type { FormEvent } from "react";
import { identity } from "../api/identity";
import { errorMessage } from "../strings";
import { ErrorAlert, Field, RecoveryCodesPanel } from "./ui";

export function MfaStep({ onDone }: { onDone: () => void }) {
  const [recovery, setRecovery] = useState(false);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codes, setCodes] = useState<string[]>([]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await identity.verifyMfa(code.trim());
      if (out.recovery_codes.length > 0) setCodes(out.recovery_codes);
      else onDone();
    } catch (err) {
      setError(errorMessage(err));
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  if (codes.length > 0) {
    return (
      <>
        <RecoveryCodesPanel codes={codes} />
        <button type="button" onClick={onDone}>
          متابعة
        </button>
      </>
    );
  }

  return (
    <form onSubmit={submit} noValidate aria-labelledby="mfa-title">
      <h2 id="mfa-title">{recovery ? "الدخول برمز استرداد" : "التحقق بخطوتين"}</h2>
      <ErrorAlert message={error} />
      <Field
        label={recovery ? "رمز الاسترداد" : "رمز التحقق من تطبيق المصادقة"}
        name="code"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete={recovery ? "off" : "one-time-code"}
        inputMode={recovery ? "text" : "numeric"}
        required
        latin
      />
      <button type="submit" disabled={busy || code.trim() === ""}>
        تحقق
      </button>
      <button
        type="button"
        className="link-button"
        onClick={() => {
          setRecovery(!recovery);
          setCode("");
          setError(null);
        }}
      >
        {recovery ? "استخدم رمز تطبيق المصادقة" : "استخدم رمز استرداد بدلاً من ذلك"}
      </button>
    </form>
  );
}
