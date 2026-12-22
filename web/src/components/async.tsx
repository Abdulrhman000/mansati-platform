/** حالات كل شاشة: التحميل، والخطأ مع إعادة المحاولة، والإجراء الجاري ونتيجته. */
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { errorMessage, ERRORS } from "../strings";
import { ErrorAlert, Status } from "./ui";

export interface Loaded<T> {
  data: T | null;
  error: unknown;
  loading: boolean;
  reload: () => void;
  /** قراءة دورية صامتة: فشلها يبقي المعروض وما كتبه المستخدم فيه. */
  refresh: () => void;
}

/** يحمّل بـ ``load`` (ثابتة المرجع) ما دام ``when``. ``reload`` يبقي المعروض حتى يصل الجديد. */
export function useLoad<T>(load: () => Promise<T>, when = true): Loaded<T> {
  const [round, setRound] = useState(0);
  const [state, setState] = useState<{ by: unknown; data: T | null; error: unknown }>({
    by: null,
    data: null,
    error: null,
  });
  // رقم آخر قراءة صريحة: رد دوري بدأ قبلها لا يطمس نتيجتها.
  const latest = useRef(0);
  useEffect(() => {
    latest.current += 1;
    if (!when) return;
    let live = true;
    load().then(
      (data) => live && setState({ by: load, data, error: null }),
      (error: unknown) => live && setState({ by: load, data: null, error }),
    );
    return () => {
      live = false;
    };
  }, [load, when, round]);
  const reload = useCallback(() => setRound((n) => n + 1), []);
  const refresh = useCallback(() => {
    const asked = latest.current;
    load().then(
      (data) => {
        if (latest.current === asked) setState({ by: load, data, error: null });
      },
      () => undefined,
    );
  }, [load]);
  const mine = when && state.by === load;
  return {
    data: mine ? state.data : null,
    error: mine ? state.error : null,
    loading: when && !mine,
    reload,
    refresh,
  };
}

export function Loadable<T>({ of, children }: { of: Loaded<T>; children: (data: T) => ReactNode }) {
  if (of.loading) return <Status>جارٍ التحميل…</Status>;
  if (of.error)
    return (
      <>
        <ErrorAlert message={errorMessage(of.error, ERRORS.session)} />
        <button type="button" onClick={of.reload}>
          إعادة المحاولة
        </button>
      </>
    );
  return of.data === null ? null : children(of.data);
}

/** إجراء واحد في وقت واحد: ``busy`` يعطل الأزرار، والنتيجة رسالة نجاح أو خطأ. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const run = async (action: () => Promise<string | null>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setNotice(await action());
    } catch (err) {
      setError(errorMessage(err, ERRORS.session));
    } finally {
      setBusy(false);
    }
  };
  const outcome = (
    <>
      <ErrorAlert message={error} />
      {notice ? <Status>{notice}</Status> : null}
    </>
  );
  return { busy, run, outcome };
}
