/**
 * صندوق الاعتماد (C30، T-211): ما ينتظر قرار القارئ من كل سياق. قرار واحد لعنصر واحد في مساره القائم؛
 * لا اعتماد جماعي، والخادم يعيد فحص الصلاحية وفصل المهام عند كل قرار.
 */
import { useCallback, useState } from "react";
import { cockpit, decisionOf } from "../api/cockpit";
import type { Waiting, WaitingGroup, WaitingKind } from "../api/cockpit";
import { Loadable, useAction, useLoad } from "../components/async";
import { Select, ShortId, TextArea } from "../components/pickers";
import { AgentFigures, EntryPanel, EvidenceList } from "../components/proof";
import { Latin, Link } from "../components/ui";
import { SEVERITY, STAGE_STATES, labelOf } from "../labels";
import { withQuery } from "../nav";

/** ما له شاشة بت قائمة يُفتح فيها. */
const PLACES: Partial<Record<WaitingKind, (id: string) => string>> = {
  evidence: (id) => withQuery("/evidence", { item: id }),
  evidence_conflict: (id) => withQuery("/evidence", { conflict: id }),
  draft: (id) => withQuery("/reports", { draft: id }),
};
const YES_NO: [string, string][] = [["approved", "اعتماد"], ["rejected", "رفض"]];
const CHOICES: Partial<Record<WaitingKind, [string, string][]>> = {
  proposal: [["accepted", "قبول"], ["rejected", "رفض"], ["deferred", "تأجيل"]],
  agent_notice: [["accepted", "قبول الاقتراح"], ["declined", "رده والإبقاء على الحال"]],
};
const ALWAYS_REASONED: WaitingKind[] = ["proposal", "agent_notice"];

function ProposalFacts({ id }: { id: string }) {
  const loaded = useLoad(useCallback(() => cockpit.proposal(id), [id]));
  return (
    <Loadable of={loaded}>
      {(p) => (
        <>
          <p>{p.action_ar}</p>
          <p>
            سجل القرار <ShortId id={p.decision_record_id} />، المحرك <Latin>{p.engine_id}</Latin>
          </p>
          <EvidenceList ids={p.evidence_item_ids} />
        </>
      )}
    </Loadable>
  );
}

function BuildFacts({ id }: { id: string }) {
  const loaded = useLoad(useCallback(() => cockpit.build(id), [id]));
  return (
    <Loadable of={loaded}>
      {(b) => (
        <>
          <ul>
            {b.members.map((m) => (
              <li key={m.key}>
                {m.name_ar}: {m.goal_ar} (<Latin>{m.skills.join(", ")}</Latin>). سبب استدعائه: {m.invocation_reason.text_ar}
              </li>
            ))}
          </ul>
          <ol aria-label="مراحل البناء">
            {b.stages.map((s) => (
              <li key={s.id}>
                {s.name_ar}: {labelOf(STAGE_STATES, s.state)}
              </li>
            ))}
          </ol>
          {b.dry_run ? (
            <p>
              التشغيل الجاف: <Latin>{b.dry_run.total}</Latin> حالة، تلقائي{" "}
              <Latin>{b.dry_run.shares_percent.auto}%</Latin>، مراجعة <Latin>{b.dry_run.shares_percent.review}%</Latin>،
              تصعيد <Latin>{b.dry_run.shares_percent.escalate}%</Latin>.{" "}
              {b.dry_run.within_targets ? "ضمن الحدود المعتمدة." : "خارج الحدود المعتمدة، فالاعتماد يلزمه سبب."}
            </p>
          ) : null}
        </>
      )}
    </Loadable>
  );
}

function AgentFacts({ id }: { id: string }) {
  const loaded = useLoad(useCallback(() => cockpit.agentCard(id), [id]));
  return <Loadable of={loaded}>{(card) => <AgentFigures card={card} />}</Loadable>;
}

function Facts({ kind, item }: { kind: WaitingKind; item: Waiting }) {
  if (kind === "roi_entry") return <EntryPanel id={item.id} />;
  if (kind === "proposal") return <ProposalFacts id={item.id} />;
  if (kind === "agent_build") return <BuildFacts id={item.id} />;
  if (item.agent_id) return <AgentFacts id={item.agent_id} />;
  return <EvidenceList ids={item.evidence_item_ids ?? []} />;
}

function Decide({ kind, item, onDone }: { kind: WaitingKind; item: Waiting; onDone: () => void }) {
  const choices = CHOICES[kind] ?? YES_NO;
  const [decision, setDecision] = useState("");
  const [reason, setReason] = useState("");
  const action = useAction();
  const needed = ALWAYS_REASONED.includes(kind) || decision === "rejected" || item.within_targets === false;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void action.run(async () => {
          await cockpit.decide(...decisionOf(kind, item, decision, reason.trim()));
          onDone();
          return null;
        });
      }}
    >
      <Facts kind={kind} item={item} />
      <Select label="القرار" value={decision} onChange={setDecision} options={choices} empty="اختر القرار" required />
      <TextArea label={needed ? "السبب" : "السبب (اختياري)"} value={reason} onChange={setReason} maxLength={300}
        required={needed} hint="من 3 أحرف إلى 300." />
      <button type="submit" disabled={action.busy || !decision || (needed && reason.trim().length < 3)}>
        تسجيل القرار
      </button>
      {action.outcome}
    </form>
  );
}

function Item({ kind, item, onDone }: { kind: WaitingKind; item: Waiting; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const place = PLACES[kind];
  return (
    <li className="panel">
      <h3>{item.title_ar}</h3>
      {item.text_ar ? <p>{item.text_ar}</p> : null}
      <p className="hint">
        ينتظر منذ <Latin>{item.since}</Latin>
        {item.severity ? `، الشدة: ${labelOf(SEVERITY, item.severity)}` : ""}
        {item.role ? `، قرارك فيه: ${item.role === "supervisor" ? "المشرف" : "الإدارة"}` : ""}
      </p>
      {place ? (
        <Link to={place(item.id)}>افتحه للبت فيه</Link>
      ) : (
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "إغلاق" : "عرض التفاصيل والبت"}
        </button>
      )}
      {open ? <Decide kind={kind} item={item} onDone={onDone} /> : null}
    </li>
  );
}

function Group({ group, onDone }: { group: WaitingGroup; onDone: () => void }) {
  const id = `group-${group.kind}`;
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>
        {group.title_ar}
        {group.total === null ? null : <> (<Latin>{group.total}</Latin>)</>}
      </h2>
      {group.available ? null : <p>{group.reason_ar}</p>}
      {group.total === 0 ? <p>لا شيء ينتظر قرارك هنا.</p> : null}
      {group.own ? (
        <p className="note">
          من عملك أنت، فيقرره غيرك: <Latin>{group.own}</Latin>
        </p>
      ) : null}
      <ul className="cards">
        {group.items.map((i) => (
          <Item key={i.id} kind={group.kind} item={i} onDone={onDone} />
        ))}
      </ul>
      {(group.total ?? 0) > group.items.length ? (
        <p>
          المعروض أقدم <Latin>{group.items.length}</Latin>، ويظهر ما بعدها حين تبت فيها.
        </p>
      ) : null}
    </section>
  );
}

export function Approvals() {
  const loaded = useLoad(cockpit.inbox);
  return (
    <>
      <h1>صندوق الاعتماد</h1>
      <Loadable of={loaded}>
        {(data) => (
          <>
            {data.groups.map((g) => (
              <Group key={g.kind} group={g} onDone={loaded.reload} />
            ))}
            <p className="hint">ليس في هذا الصندوق، ويُبت فيه من مساره: {data.not_covered_ar.join("؛ ")}.</p>
          </>
        )}
      </Loadable>
    </>
  );
}
