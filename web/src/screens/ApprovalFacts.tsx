/** ما يقرؤه المعتمد قبل قراره، لكل نوع (C30): من خدمة السياق المالك نفسها، ولا يُعرض هنا رقم محسوب. */
import { useCallback, useState } from "react";
import type { ReactNode } from "react";
import { cockpit } from "../api/cockpit";
import type { Certificate, LogDestination, SettingDraft, Waiting, WaitingKind } from "../api/cockpit";
import { organization } from "../api/organization";
import { Loadable, useLoad } from "../components/async";
import { ShortId } from "../components/pickers";
import { AgentFigures, EntryPanel, EvidenceList } from "../components/proof";
import { Latin, Link } from "../components/ui";
import { PERSONA_DEPTHS, STAGE_STATES, labelOf } from "../labels";
import { withQuery } from "../nav";
import { formatDateTime } from "../strings";

export function FrameworkChange({ of }: { of?: { version_no: number; note_ar: string } | null | undefined }) {
  return of ? (
    <p className="note">
      {of.note_ar} (نسخة الإطار <Latin>{of.version_no}</Latin>)
    </p>
  ) : null;
}

function ProposalFacts({ id }: { id: string }) {
  const loaded = useLoad(useCallback(() => cockpit.proposal(id), [id]));
  return (
    <Loadable of={loaded}>
      {(p) => (
        <>
          <p>{p.action_ar}</p>
          <FrameworkChange of={p.framework_change} />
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
          {b.charter.llm_assisted ? <p><span className="tag medium">نص الخطة كتبه نموذج وقبله إنسان</span></p> : null}
          <p><Link to={withQuery("/studio", { build: id })}>اقرأ الخطة كاملة في الاستوديو</Link></p>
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
              {b.dry_run.within_targets ? "ضمن الحدود المعتمدة." : "خارج الحدود المعتمدة، فاعتماد الإدارة يلزمه سبب."}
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

function PathFacts({ item }: { item: Waiting }) {
  const loaded = useLoad(useCallback(() => cockpit.why(item.id), [item.id]));
  return (
    <Loadable of={loaded}>
      {(c) => (
        <>
          <p>{c.proposal_ar}</p>
          <p>{c.why_ar}</p>
          <ul>
            {c.numbers.map((n) => (
              <li key={n.key}>
                {n.label_ar}: <Latin>{n.value}</Latin> {n.unit_ar}
                {n.period ? <>، <Latin>{n.period}</Latin></> : null}
              </li>
            ))}
            {c.missing.map((m) => (
              <li key={m.code + m.message_ar}>لم يُعرض: {m.message_ar}</li>
            ))}
          </ul>
          <p>
            سجل القرار <ShortId id={c.sources.decision_record_id} />
          </p>
          <EvidenceList ids={c.sources.evidence_item_ids} />
          {item.approval_blocked_ar ? (
            <p className="note">الاعتماد غير متاح لك الآن: {item.approval_blocked_ar}. ولك الرفض بسبب.</p>
          ) : null}
        </>
      )}
    </Loadable>
  );
}

const personas = async () => {
  const [{ items }, { people }] = await Promise.all([cockpit.personas(), organization.graph("", true)]);
  return { items, people };
};
const UNSET = "غير محدد";
const yesNo = (value: boolean | null) => (value === null ? UNSET : value ? "نعم" : "لا");

function PersonaFacts({ id, onSeen }: { id: string; onSeen: () => void }) {
  const [asked, setAsked] = useState(false);
  const loaded = useLoad(personas, asked);
  if (!asked)
    return (
      <p>
        تفضيلات شخص بعينه، وقراءتها تُسجل في التدقيق.{" "}
        <button type="button" onClick={() => { setAsked(true); onSeen(); }}>
          اعرضها
        </button>
      </p>
    );
  return (
    <Loadable of={loaded}>
      {({ items, people }) => {
        const p = items.find((i) => i.id === id);
        if (!p) return <p>لم تعد معلقة، أو ليست في أول صفحة من القائمة.</p>;
        const f = p.preferences;
        if (f === "***") return <p>محتوى الملف محجوب عن دورك.</p>;
        const said: [string, string][] = [
          ["عمق التقرير", f.depth ? labelOf(PERSONA_DEPTHS, f.depth) : UNSET],
          ["أقصى أسطر", f.max_lines === null ? UNSET : String(f.max_lines)],
          ["أرقام بالأحمر والأخضر", yesNo(f.red_green_figures)],
          ["المقارنات", yesNo(f.comparisons)],
          ["المخاطر القانونية", yesNo(f.legal_risks)],
          ["التسليم", f.delivery_ar ?? UNSET],
          ["عبارات مفضلة", f.preferred_phrases_ar.join("، ") || UNSET],
          ["عبارات متجنبة", f.avoided_phrases_ar.join("، ") || UNSET],
        ];
        return (
          <>
            <p>
              الشخص: {people.find((x) => x.id === p.entry_id)?.name_ar ?? <ShortId id={p.entry_id} />}
            </p>
            <ul>
              {said.map(([name, value]) => (
                <li key={name}>
                  {name}: <bdi>{value}</bdi>
                </li>
              ))}
            </ul>
          </>
        );
      }}
    </Loadable>
  );
}

const side = (text: string | null) => (text === null ? "غير موجودة" : <bdi>{text}</bdi>);

function DraftFacts({ draft }: { draft: SettingDraft }) {
  if (draft.changes.length === 0) return <p>لا فرق في القيم عن {draft.against_ar}.</p>;
  return (
    <div className="scroll">
      <table>
        <caption>
          ما تغيّره المسودة عن: {draft.against_ar} (<Latin>{draft.changes.length}</Latin>)
        </caption>
        <thead>
          <tr>
            <th scope="col">الموضع</th>
            <th scope="col">قبل</th>
            <th scope="col">بعد</th>
          </tr>
        </thead>
        <tbody>
          {draft.changes.map((c) => (
            <tr key={c.path}>
              <th scope="row">
                <Latin>{c.path}</Latin>
              </th>
              <td>{side(c.before)}</td>
              <td>{side(c.after)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CertificateText({ of }: { of: Certificate }) {
  return (
    <>
      <Latin>{of.subject}</Latin>، تنتهي <bdi>{formatDateTime(of.expires_at)}</bdi>، بصمتها SHA-256:{" "}
      <Latin>
        <span className="break">{of.sha256}</span>
      </Latin>
    </>
  );
}

/** الوجهة كاملة وبجانبها السارية: الاعتماد يحوّل سجل التدقيق كله إلى هذا المضيف. */
function DestinationFacts({ next, current }: { next: LogDestination; current: LogDestination | null }) {
  const rows: [string, (d: LogDestination) => ReactNode][] = [
    ["المضيف", (d) => <Latin>{d.host}</Latin>],
    ["المنفذ", (d) => <Latin>{d.port}</Latin>],
    ["شهادات الثقة", (d) => (
      <ul>
        {d.trust_anchors.map((c) => (
          <li key={c.sha256}>
            <CertificateText of={c} />
          </li>
        ))}
      </ul>
    )],
    ["شهادة المنصة عند المستقبل", (d) => (d.client_certificate ? <CertificateText of={d.client_certificate} /> : "بلا شهادة")],
    ["ما يُرسل من السجل السابق", (d) => (d.replay ? "السجل كله من أوله" : "لا شيء مما سبق إرساله: من حيث وصل التصدير، أو من لحظة الاعتماد لأول وجهة")],
    ["انتظار إغلاق المستقبل", (d) => (d.confirm_close ? "نعم" : "لا")],
  ];
  return (
    <>
      <p className="note">
        بعد الاعتماد يُرسل كل حدث تدقيق في هذه الجهة إلى هذا المضيف. طابق البصمات مع ما سلّمه لك مسؤول المستقبل من
        قناة أخرى قبل أن تعتمد.
      </p>
      <div className="scroll">
        <table>
          <caption>{current ? "الوجهة المقترحة والسارية" : "الوجهة المقترحة، ولا وجهة سارية الآن"}</caption>
          <thead>
            <tr>
              <th scope="col">الإعداد</th>
              <th scope="col">المقترح</th>
              {current ? <th scope="col">الساري الآن</th> : null}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, show]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{show(next)}</td>
                {current ? <td>{show(current)}</td> : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {current && !current.enabled ? <p>التصدير إلى الوجهة السارية موقوف الآن، والاعتماد يشغّله.</p> : null}
    </>
  );
}

/** اسم المستخدم بيان شخصي يُقرأ بطلب صريح من مساره المدقَّق. */
function HolderFacts({ item, pending, onSeen }: { item: Waiting; pending: boolean; onSeen: () => void }) {
  const [asked, setAsked] = useState(false);
  const loaded = useLoad(
    useCallback(() => cockpit.holders(item.position_id ?? "", pending ? "pending" : "approved"), [item.position_id, pending]),
    asked,
  );
  if (!asked)
    return (
      <p>
        اسم المستخدم المربوط بيان شخصي، وقراءته تُسجل في التدقيق.{" "}
        <button type="button" onClick={() => { setAsked(true); onSeen(); }}>
          اعرض الاسم
        </button>
      </p>
    );
  return (
    <Loadable of={loaded}>
      {({ items }) => {
        const held = items.find((i) => i.id === item.link_id);
        return <p>{held ? `المستخدم: ${held.user_name_ar}` : "لم يعد هذا الربط في القائمة."}</p>;
      }}
    </Loadable>
  );
}

function ReferenceFacts({ item }: { item: Waiting }) {
  return (
    <>
      <p>
        المرجع <Latin>{item.reference_id}</Latin>. افتح المصدر بنفسك وطابق الطبعة قبل القرار:{" "}
        <Latin>
          <span className="break">{item.source_url ?? "بلا رابط"}</span>
        </Latin>
      </p>
      {item.approval_blocked_ar ? <p className="note">{item.approval_blocked_ar}.</p> : null}
    </>
  );
}

export function Facts({ kind, item, onSeen }: { kind: WaitingKind; item: Waiting; onSeen: () => void }) {
  if (kind === "roi_entry") return <EntryPanel id={item.id} />;
  if (kind === "proposal") return <ProposalFacts id={item.id} />;
  if (kind === "agent_build") return <BuildFacts id={item.id} />;
  if (kind === "zb_decision") return <PathFacts item={item} />;
  if (kind === "persona") return <PersonaFacts id={item.id} onSeen={onSeen} />;
  if (item.draft) return <DraftFacts draft={item.draft} />;
  if (item.destination) return <DestinationFacts next={item.destination} current={item.current ?? null} />;
  if (item.position_id) return <HolderFacts item={item} pending={kind === "position_link"} onSeen={onSeen} />;
  if (item.reference_id) return <ReferenceFacts item={item} />;
  if (item.agent_id) return <AgentFacts id={item.agent_id} />;
  return <EvidenceList ids={item.evidence_item_ids ?? []} />;
}

