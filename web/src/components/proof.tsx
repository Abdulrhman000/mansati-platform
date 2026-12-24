/** درج الإثبات (DS-08.R007): من الرقم إلى قيوده وسجل قراره وأدلته، بما يقرؤه المستخدم منها. */
import { useCallback, useState } from "react";
import { cockpit } from "../api/cockpit";
import type { AgentCard, Figure, RecordFigure } from "../api/cockpit";
import { AGENT_FIGURES, AGENT_REASONS, labelOf } from "../labels";
import { Loadable, useLoad } from "./async";
import { EvidenceLink, ShortId } from "./pickers";
import { Latin } from "./ui";
import { formatDateTime } from "../strings";

const SHOWN = 20;

export function EvidenceList({ ids }: { ids: string[] }) {
  if (ids.length === 0) return null;
  return (
    <ul>
      {ids.slice(0, SHOWN).map((id) => (
        <li key={id}>
          <EvidenceLink id={id} />
        </li>
      ))}
      {ids.length > SHOWN ? <li>المعروض أول <Latin>{SHOWN}</Latin> من <Latin>{ids.length}</Latin></li> : null}
    </ul>
  );
}

export function EntryPanel({ id }: { id: string }) {
  const entry = useLoad(useCallback(() => cockpit.entry(id), [id]));
  return (
    <Loadable of={entry}>
      {(e) => (
        <dl className="facts">
          <div>
            <dt>القيد</dt>
            <dd>
              {e.kind_ar}، {e.label_ar}
              {e.counts ? "" : " (غير محتسب الآن)"}
            </dd>
          </div>
          <div>
            <dt>المدة</dt>
            <dd>
              <Latin>{e.from}</Latin> إلى <Latin>{e.to}</Latin>
            </dd>
          </div>
          <div>
            <dt>القيمة</dt>
            <dd>
              {e.amount === null ? "بلا مبلغ" : <Latin>{`${e.amount} ${e.currency ?? ""}`}</Latin>}
              {e.hours_saved === null ? null : <>، ساعات: <Latin>{e.hours_saved}</Latin></>}
            </dd>
          </div>
          <div>
            <dt>سجل القرار</dt>
            <dd>
              <ShortId id={e.decision_record_id} />
              {e.proof ? <>، المحرك <Latin>{`${e.proof.engine_id} ${e.proof.engine_version}`}</Latin></> : null}
            </dd>
          </div>
          {e.proof ? (
            <div>
              <dt>بصمة المخرج</dt>
              <dd>
                <Latin>{e.proof.output_hash}</Latin>
              </dd>
            </div>
          ) : null}
          <div>
            <dt>الأدلة</dt>
            <dd>{e.evidence_item_ids.length ? <EvidenceList ids={e.evidence_item_ids} /> : "لا دليل مرتبطاً"}</dd>
          </div>
        </dl>
      )}
    </Loadable>
  );
}

/** قيود يفتح المستخدم واحداً منها في كل مرة. */
export function EntryPicker({ ids }: { ids: string[] }) {
  const [open, setOpen] = useState<string | null>(ids.length === 1 ? (ids[0] ?? null) : null);
  return (
    <>
      <ul className="actions">
        {ids.map((id) => (
          <li key={id}>
            <button type="button" aria-expanded={open === id} onClick={() => setOpen(open === id ? null : id)}>
              القيد <ShortId id={id} />
            </button>
          </li>
        ))}
      </ul>
      {open ? <EntryPanel key={open} id={open} /> : null}
    </>
  );
}

export function FigureProof({ figure }: { figure: Figure }) {
  return (
    <section aria-label={`مصدر: ${figure.label_ar}`} className="note">
      {figure.entry_ids.length ? <EntryPicker ids={figure.entry_ids} /> : null}
      {figure.record ? (
        <p>
          سجل القرار <ShortId id={figure.record.decision_record_id} />، المحرك{" "}
          <Latin>{figure.record.engine_id}</Latin>، حُسب <bdi>{formatDateTime(figure.record.computed_at)}</bdi>
        </p>
      ) : null}
      {figure.evidence_item_ids.length ? (
        <>
          <p>الأدلة المعتمدة التي دخلت الحساب:</p>
          <EvidenceList ids={figure.evidence_item_ids} />
        </>
      ) : null}
    </section>
  );
}

export function FigureRow({ name, of }: { name: string; of: RecordFigure }) {
  const records = of.record_ids ?? of.studies ?? [];
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        {of.value === null ? (
          `غير مقيس: ${of.reason_ar ?? labelOf(AGENT_REASONS, of.reason ?? "")}`
        ) : (
          <>
            <Latin>{of.value}</Latin>
            {records.length ? (
              <details>
                <summary>
                  السجلات (<Latin>{records.length}</Latin>)
                </summary>
                {records.slice(0, SHOWN).map((id) => (
                  <span key={id}>
                    <ShortId id={id} />{" "}
                  </span>
                ))}
              </details>
            ) : null}
          </>
        )}
      </dd>
    </div>
  );
}

export function AgentFigures({ card }: { card: AgentCard }) {
  return (
    <>
      <p>
        من <Latin>{card.window_start}</Latin> إلى <Latin>{card.window_end}</Latin>
      </p>
      <dl className="facts">
        {Object.entries(card.figures).map(([key, found]) => (
          <FigureRow key={key} name={labelOf(AGENT_FIGURES, key)} of={found} />
        ))}
      </dl>
    </>
  );
}
