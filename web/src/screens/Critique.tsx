/**
 * ملاحظات الناقد التحريري (T-112، Q-320): مشورة موسومة بأنها من نموذج، بجانب الجملة التي تخصها.
 * الاقتراح يُنقل إلى المحرر ولا يُحفظ؛ الحفظ والقرار لإنسان.
 */
import type { Critique as Pass, CritiqueNote, DraftTrace } from "../api/excellence";
import { Latin, Status } from "../components/ui";
import { CRITIQUE_KINDS, labelOf } from "../labels";
import { formatDateTime } from "../strings";

/** وسوم الإسناد داخل النص (``[[EV:…]]`` ونظائرها)؛ تُعرض روابط بجانب الجملة. */
export const MARKS = /\s*\[\[[A-Z]+:[0-9a-f-]+\]\]/gi;

/** تنتظر النسخة ناقدها: الاعتماد وحده يُحجب، وطلب التعديل لا. */
export const waitsForCritic = (view: DraftTrace) =>
  view.draft.status === "awaiting_review" && view.critique?.status === "requested";

/**
 * يضع الاقتراح مكان جملته في نص المحرر، وقد يكون تغيّر عن الأصل. ``null`` إن لم تعد الجملة فيه كما
 * هي، أو تكررت فلا يُعرف أيها المقصود. المواضع الداخلة بمحارف Unicode والخارجة بوحدات UTF-16.
 */
export function placeSuggestion(current: string, original: string, note: CritiqueNote) {
  const chars = Array.from(original);
  const sentence = chars.slice(note.offset, note.end_offset).join("");
  const at = chars.slice(0, note.offset).join("").length;
  if (!sentence || note.suggestion_ar === null) return null;
  const only = current.indexOf(sentence);
  let start = only;
  if (current === original) start = at;
  else if (only < 0 || current.includes(sentence, only + 1)) return null;
  const text = current.slice(0, start) + note.suggestion_ar + current.slice(start + sentence.length);
  return { text, start, end: start + note.suggestion_ar.length };
}

export function Notes({ notes, onUse }: { notes: CritiqueNote[]; onUse: ((note: CritiqueNote) => void) | null }) {
  if (notes.length === 0) return null;
  return (
    <ul className="cards" aria-label="ملاحظات الناقد، بمساعدة نموذج">
      {notes.map((n) => (
        <li key={`${n.quote_offset}:${n.kind}:${n.quote_ar}`} className="note">
          <p>
            <strong>{labelOf(CRITIQUE_KINDS, n.kind)}</strong> (ملاحظة نموذج
            {n.pack_rule_id ? <>، بند الأسلوب <Latin>{n.pack_rule_id}</Latin></> : null}): «
            <bdi>{n.quote_ar.replace(MARKS, "")}</bdi>»
          </p>
          <p>
            <bdi>{n.comment_ar}</bdi>
          </p>
          {n.suggestion_ar ? (
            <>
              <p>
                البديل المقترح: <bdi>{n.suggestion_ar.replace(MARKS, "")}</bdi>
              </p>
              {onUse ? (
                <button type="button" onClick={() => onUse(n)}>
                  انقل الاقتراح إلى المحرر
                </button>
              ) : null}
            </>
          ) : n.suggestion_refused_ar ? (
            <p className="hint">
              <bdi>{n.suggestion_refused_ar}</bdi>
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** حال التمريرة. الملاحظات نفسها بجانب جملها. */
export function CritiqueState({ pass, waiting }: { pass: Pass; waiting: boolean }) {
  return (
    <section aria-labelledby="critique-title" className="panel">
      <h2 id="critique-title">الناقد التحريري (بمساعدة نموذج)</h2>
      <Status>{pass.message_ar}</Status>
      {pass.notes.length ? (
        <p>
          عدد الملاحظات: <Latin>{pass.notes.length}</Latin>، كل منها تحت جملتها.
        </p>
      ) : null}
      {pass.dropped_notes > 0 ? (
        <p className="hint">
          ملاحظات لم تجتز الفحص فلم تُعرض: <Latin>{pass.dropped_notes}</Latin>
        </p>
      ) : null}
      {waiting ? <p className="hint">تتحدث الصفحة وحدها حتى ينتهي.</p> : null}
      {pass.status === "requested" && pass.retry_at ? (
        <p>
          المحاولة التالية: <bdi>{formatDateTime(pass.retry_at)}</bdi>
        </p>
      ) : null}
    </section>
  );
}
