/**
 * صفحة العودة من مزود الهوية (Q-43، Q-51):
 * - OIDC: ``?code=…&state=…`` ← ``POST /auth/sso/{id}/callback``؛
 * - SAML: ``?saml=active|mfa_pending|failed`` بعد ``POST /auth/saml/acs`` (cookies الجلسة مضبوطة).
 * المعاملات تُمحى من العنوان فوراً. ``mfa_pending`` تكمله ``/auth/mfa/verify``.
 */
import { useEffect, useRef, useState } from "react";
import { setCsrfToken } from "../api/client";
import { SSO_PROVIDER_KEY, identity } from "../api/identity";
import { MfaStep } from "../components/MfaStep";
import { ErrorAlert, Link, Status } from "../components/ui";
import { clearUrlSecrets, navigate } from "../nav";
import { useSession } from "../session";
import { ERRORS } from "../strings";

type Phase = "working" | "mfa" | "failed";

interface Plan {
  phase: Phase;
  saml: string | null;
  oidc: { provider: string; state: string; code: string } | null;
}

/** قراءة نقية للعنوان: ماذا تفعل الصفحة. */
function plan(): Plan {
  const params = new URLSearchParams(window.location.search);
  const saml = params.get("saml");
  if (saml !== null) {
    const phase = saml === "active" ? "working" : saml === "mfa_pending" ? "mfa" : "failed";
    return { phase, saml, oidc: null };
  }
  const provider = window.sessionStorage.getItem(SSO_PROVIDER_KEY) ?? params.get("provider");
  const state = params.get("state");
  const code = params.get("code");
  if (!provider || !state || !code || params.has("error")) {
    return { phase: "failed", saml: null, oidc: null };
  }
  return { phase: "working", saml: null, oidc: { provider, state, code } };
}

export function SsoCallback() {
  const { refresh } = useSession();
  const [initial] = useState(plan);
  const [phase, setPhase] = useState<Phase>(initial.phase);
  const started = useRef(false);

  useEffect(() => {
    clearUrlSecrets();
    window.sessionStorage.removeItem(SSO_PROVIDER_KEY);
    if (started.current) return;
    started.current = true;
    const finish = () =>
      refresh().then((ok) => (ok ? navigate("/", { replace: true }) : setPhase("failed")));
    if (initial.phase === "mfa") setCsrfToken(null); // من cookie ``__Host-mansati_csrf`` (ACS).
    if (initial.phase !== "working") return;
    if (initial.oidc) {
      const { provider, state, code } = initial.oidc;
      identity.ssoCallback(provider, state, code).then(
        (out) => (out.state === "mfa_pending" ? setPhase("mfa") : void finish()),
        () => setPhase("failed"),
      );
    } else void finish();
  }, [initial, refresh]);

  return (
    <main id="main" className="auth">
      <h1>الدخول الموحّد</h1>
      {phase === "working" ? <Status>جارٍ إكمال الدخول…</Status> : null}
      {phase === "mfa" ? (
        <MfaStep
          onDone={() =>
            void refresh().then((ok) => (ok ? navigate("/", { replace: true }) : setPhase("failed")))
          }
        />
      ) : null}
      {phase === "failed" ? (
        <>
          <ErrorAlert message={ERRORS.ssoFailed} />
          <Link to="/login">العودة إلى تسجيل الدخول</Link>
        </>
      ) : null}
    </main>
  );
}
