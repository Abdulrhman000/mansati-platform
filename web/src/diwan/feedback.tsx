/** ما يراه المستخدم حين لا تكتمل قراءة أو إجراء: ما حدث، وما يفعله بعده. لا رمز داخلياً على الشاشة. */
import { useState } from "react";
import type { ReactNode } from "react";
import { ApiError } from "../api/client";
import type { Loaded } from "../components/async";
import { ERRORS, errorMessage } from "../strings";

interface Told {
  title: string;
  message: string;
  next: string | null;
  /** تنفع معه إعادة المحاولة. */
  retry: boolean;
}

export function tell(error: unknown): Told {
  const message = errorMessage(error, ERRORS.session);
  const status = error instanceof ApiError ? error.status : null;
  if (error instanceof ApiError && status === 403 && error.code?.startsWith("license_"))
    return { title: "الرخصة لا تسمح بهذا الآن", message, next: "ما سُجل محفوظ. تجديد الرخصة عند مدير النظام.", retry: false };
  if (status === 403)
    return { title: "رُفض الطلب", message, next: "يمنح مدير النظام الأدوار، ويضيف مالك المشروع أعضاءه.", retry: false };
  if (status === 401)
    return { title: "انتهت الجلسة", message: "سجّل الدخول من جديد لتكمل.", next: null, retry: false };
  if (status === 0) return { title: "لا اتصال بالخادم", message, next: null, retry: true };
  if (status !== null && status < 500 && status !== 429) return { title: "لم يكتمل الطلب", message, next: null, retry: false };
  return { title: "لم يكتمل الطلب", message, next: null, retry: true };
}

export function Problem({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const told = tell(error);
  return (
    <div role="alert" className="dw-problem">
      <p>
        <strong>{told.title}</strong>
      </p>
      <p>{told.message}</p>
      {told.next ? <p>{told.next}</p> : null}
      {told.retry && onRetry ? (
        <button type="button" onClick={onRetry}>
          إعادة المحاولة
        </button>
      ) : null}
    </div>
  );
}

/** قراءة بحالاتها الثلاث. ``what`` اسم ما يُقرأ: «المشاريع». */
export function Read<T>({ of, what, children }: { of: Loaded<T>; what: string; children: (data: T) => ReactNode }) {
  if (of.loading)
    return (
      <p role="status" className="dw-loading">
        جارٍ تحميل {what}…
      </p>
    );
  if (of.error) return <Problem error={of.error} onRetry={of.reload} />;
  return of.data === null ? null : children(of.data);
}

/** إجراء واحد في وقت واحد: نتيجته جملة، أو سبب عدم اكتماله. */
export function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);
  const run = async (action: () => Promise<string | null>) => {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      setDone(await action());
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  const outcome = (
    <>
      {error ? <Problem error={error} /> : null}
      <p role="status" className="dw-done">
        {done}
      </p>
    </>
  );
  return { busy, run, outcome };
}
