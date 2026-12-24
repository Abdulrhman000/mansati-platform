/** سبب رفض البناء أو تقديمه كما قاله الخادم بالعربية، ومعه ما يفعله القارئ بعده. */
import { useState } from "react";
import { ApiError } from "../api/client";
import { ErrorAlert } from "../components/ui";
import { ERRORS, errorMessage } from "../strings";

const NEXT: Record<string, string> = {
  build_exists: "افتح «متابعة مسودة البناء» في الدراسة نفسها.",
  study_not_passed: "أدخل أرقام الأثر الصافي أولاً؛ البناء لما اجتاز حكمه.",
  study_closed: "لا بناء من دراسة منتهية. إن عادت الإشارة فتح الرصد دراسة جديدة.",
  goal_needed: "اكتب هدف الفريق ومجاله ومعرّف مشرفه.",
  criteria_removed: "أغلق الدراسة واكتب أن معايير الوكيل حُذفت من الإطار.",
  gaps_stale: "أعد تشغيل الفجوات على هذا الإطار من شاشة الفجوات، ثم أعد الطلب.",
  no_gap_run: "شغّل الفجوات على هذا الإطار من شاشة الفجوات، ثم أعد الطلب.",
  partial_view: "يطلبها من منحته بنطاق الجهة كلها.",
  spec_stale: "أعد فرز الإجراء واعتمد مساره، ثم اطلب بناءً جديداً.",
  no_change: "احسم حالة واحدة على الأقل من حالات التشغيل الجاف بما يعالج الإشارة، ثم أعد التشغيل.",
  no_history: "أعد التشغيل الجاف ليضم سجلات الوكيل السابقة.",
  cases_open: "احسم الحالات المذكورة أعلاه ثم أعد التشغيل الجاف.",
  not_tested: "شغّل التشغيل الجاف على المسودة الحالية ثم قدّمها.",
  separation_of_duties: "المشرف شخص غير من طلب البناء ومن أدخل أرقام الأثر.",
  blueprint_changed: "أعد التشغيل الجاف.",
};

export interface Refused {
  message: string;
  next: string | null;
}

/** إجراء واحد في وقت واحد، ورفضه بسببه وخطوته التالية. */
export function useRefusable() {
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setRefused(null);
    try {
      await action();
    } catch (error) {
      const code = error instanceof ApiError ? error.code : null;
      setRefused({ message: errorMessage(error, ERRORS.session), next: (code && NEXT[code]) || null });
    } finally {
      setBusy(false);
    }
  };
  return { busy, refused, run };
}

export function Refusal({ of }: { of: Refused | null }) {
  return of ? (
    <>
      <ErrorAlert message={of.message} />
      {of.next ? <p className="note">الخطوة التالية: {of.next}</p> : null}
    </>
  ) : null;
}
