/** تغيير كلمة المرور للمستخدم نفسه (``POST /users/{id}/password``)؛ يبطل كل جلساته ومنها الحالية. */
import { useState } from "react";
import type { FormEvent } from "react";
import { identity } from "../api/identity";
import { ErrorAlert, Field } from "../components/ui";
import { navigate } from "../nav";
import { useSession } from "../session";
import { ERRORS, errorMessage } from "../strings";

export function Password({ userId }: { userId: string }) {
  const { clear } = useSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (next !== confirm) {
      setError(ERRORS.passwordsDiffer);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await identity.changePassword(userId, current, next);
      clear();
      navigate("/login?notice=password_changed", { replace: true });
    } catch (err) {
      setError(errorMessage(err, "كلمة المرور الحالية غير صحيحة."));
      setBusy(false);
    }
  };

  return (
    <>
      <h1>تغيير كلمة المرور</h1>
      <form onSubmit={submit} noValidate aria-label="تغيير كلمة المرور">
        <ErrorAlert message={error} />
        <Field label="كلمة المرور الحالية" name="current" type="password" value={current}
          onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
        <Field label="كلمة المرور الجديدة" name="new" type="password" value={next}
          onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required />
        <Field label="تأكيد كلمة المرور الجديدة" name="confirm" type="password" value={confirm}
          onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" required />
        <p className="hint">تغيير كلمة المرور ينهي كل جلساتك، ومنها هذه.</p>
        <button type="submit" disabled={busy || !current || !next}>
          تغيير
        </button>
      </form>
    </>
  );
}
