/**
 * صندوق الاعتماد (C30، T-211): ما ينتظر قرار القارئ من كل سياق. قرار واحد لعنصر واحد في مساره القائم؛
 * لا اعتماد جماعي، والخادم يعيد فحص الصلاحية وفصل المهام عند كل قرار.
 */
import { useCallback, useState } from "react";
import { cockpit, decisionOf } from "../api/cockpit";
import type { Waiting, WaitingGroup, WaitingKind } from "../api/cockpit";
import { Loadable, useAction, useLoad } from "../components/async";
import { Pager, Select, TextArea } from "../components/pickers";
import { EvidenceList } from "../components/proof";
import { Latin, Link } from "../components/ui";
import { SEVERITY, labelOf } from "../labels";
import { withQuery } from "../nav";
import { can } from "../permissions";
import { formatDateTime } from "../strings";
import type { SessionInfo } from "../api/identity";
import { Facts, FrameworkChange } from "./ApprovalFacts";

/** ما له شاشة بت قائمة يُفتح فيها. */
const PLACES: Partial<Record<WaitingKind, (item: Waiting) => string>> = {
  evidence: ({ id }) => withQuery("/evidence", { item: id }),
  evidence_conflict: ({ id }) => withQuery("/evidence", { conflict: id }),
  draft: ({ id }) => withQuery("/reports", { draft: id }),
  zb_ruleset: () => "/zero-bureaucracy",
  framework_draft: (i) => withQuery("/frameworks", { framework: i.framework_id, version: String(i.version_no) }),
};
const YES_NO: [string, string][] = [["approved", "اعتماد"], ["rejected", "رفض"]];
const APPROVE_ONLY: [string, string][] = [["approved", "اعتماد"]];
const CHOICES: Partial<Record<WaitingKind, [string, string][]>> = {
  proposal: [["accepted", "قبول"], ["rejected", "رفض"], ["deferred", "تأجيل"]],
  agent_notice: [["accepted", "قبول الاقتراح"], ["declined", "رده والإبقاء على الحال"]],
  maturity_policy: APPROVE_ONLY,
  rnd_policy: APPROVE_ONLY,
  register_matrix: APPROVE_ONLY,
  siem_destination: APPROVE_ONLY,
  persona: [["owner", "اعتماد بموافقة صاحب الملف"], ["office", "اعتماد بموافقة مكتبه"], ["rejected", "رفض"]],
};
/** مسارها لا يقبل سبباً مع الاعتماد. */
const PLAIN_APPROVAL: WaitingKind[] = ["lexicon", "lesson", "persona"];
const ALWAYS_REASONED: WaitingKind[] = ["proposal", "agent_notice"];

function Decide({ kind, item, onDone }: { kind: WaitingKind; item: Waiting; onDone: () => void }) {
  const all = CHOICES[kind] ?? YES_NO;
  const choices = item.approval_blocked_ar ? all.filter(([value]) => value === "rejected") : all;
  const setting = all === APPROVE_ONLY;
  const [decision, setDecision] = useState("");
  const [reason, setReason] = useState("");
  const [read, setRead] = useState(false);
  const [seen, setSeen] = useState(false);
  const action = useAction();
  const needed = ALWAYS_REASONED.includes(kind) || decision === "rejected" ||
    (item.within_targets === false && item.role !== "supervisor");
  const unseen = (kind === "persona" || Boolean(item.position_id)) && !seen && decision !== "" && decision !== "rejected";
  const cites = item.reference_chars != null && decision === "approved";
  const least = (cites && item.reference_chars) || 3;
  const silent = setting || (PLAIN_APPROVAL.includes(kind) && decision !== "rejected");
  const written = silent ? "" : reason.trim();
  const short = !silent && (needed || cites) && written.length < least;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void action.run(async () => {
          await cockpit.decide(...decisionOf(kind, item, decision, written));
          onDone();
          return null;
        });
      }}
    >
      <Facts kind={kind} item={item} onSeen={() => setSeen(true)} />
      <Select label="القرار" value={decision} onChange={setDecision} options={choices} empty="اختر القرار" required />
      {silent ? null : (
        <TextArea label={cites ? "مرجع الموافقة المكتوبة" : needed ? "السبب" : "السبب (اختياري)"} value={reason}
          onChange={setReason} maxLength={300} required={needed || cites} hint={`الطول من ${least} إلى 300 حرف.`} />
      )}
      {setting ? (
        <>
          <p className="hint">لا رفض في هذا المسار: ما لا توافق عليه يعدّله محرره بنسخة جديدة.</p>
          <p>
            <label>
              <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> قرأت ما سبق كله
            </label>
          </p>
        </>
      ) : null}
      {unseen ? <p className="note">اعرض البيان أعلاه قبل أن تعتمده.</p> : null}
      <button type="submit" disabled={action.busy || !decision || short || unseen || (setting && !read)}>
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
        ينتظر منذ <bdi>{formatDateTime(item.since)}</bdi>
        {item.severity ? `، الشدة: ${labelOf(SEVERITY, item.severity)}` : ""}
        {item.role ? `، قرارك فيه: ${item.role === "supervisor" ? "المشرف" : "الإدارة"}` : ""}
      </p>
      {place ? (
        <Link to={place(item)}>افتحه للبت فيه</Link>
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

/** قُرئ ولا شيء فيه للقارئ ولا من عمله: يُذكر باسمه في آخر الشاشة، فلا يدفن ما ينتظر. */
const quiet = (g: WaitingGroup) => g.available && g.total === 0 && !g.own;

function Quiet({ groups }: { groups: WaitingGroup[] }) {
  if (groups.length === 0) return null;
  return (
    <section aria-labelledby="quiet-groups">
      <h2 id="quiet-groups">لا شيء ينتظر قرارك في</h2>
      <p>{groups.map((g) => g.title_ar).join("؛ ")}.</p>
    </section>
  );
}

/** ما أغلقه النظام لأن بنده حُذف من النسخة الجديدة: للعلم، ولا قرار عليه. */
function ClosedProposals() {
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const loaded = useLoad(useCallback(() => cockpit.closedProposals(offset), [offset]), open);
  return (
    <section aria-labelledby="closed-proposals">
      <h2 id="closed-proposals">مقترحات أُغلقت لزوال بندها</h2>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "إخفاء" : "عرضها"}
      </button>
      {open ? (
        <Loadable of={loaded}>
          {(page) => (
            <>
              {page.total === 0 ? <p>لا مقترح أُغلق لهذا السبب فيما تقرؤه.</p> : null}
              <ul className="cards">
                {page.items.map((p) => (
                  <li key={p.id} className="panel">
                    <h3>
                      {p.node_code ? <Latin>{p.node_code}</Latin> : null} {p.action_ar}
                    </h3>
                    <FrameworkChange of={p.framework_change} />
                    <EvidenceList ids={p.evidence_item_ids} />
                  </li>
                ))}
              </ul>
              <Pager total={page.total} limit={page.limit} offset={page.offset} onMove={setOffset} />
            </>
          )}
        </Loadable>
      ) : null}
    </section>
  );
}

export function Approvals({ info }: { info: SessionInfo }) {
  const loaded = useLoad(cockpit.inbox);
  return (
    <>
      <h1>صندوق الاعتماد</h1>
      <Loadable of={loaded}>
        {(data) => (
          <>
            {data.groups.filter((g) => !quiet(g)).map((g) => (
              <Group key={g.kind} group={g} onDone={loaded.reload} />
            ))}
            <Quiet groups={data.groups.filter(quiet)} />
            <section aria-labelledby="not-covered">
              <h2 id="not-covered">ما ليس في هذا الصندوق</h2>
              <ul>
                {data.not_covered_ar.map((text) => (
                  <li key={text}>{text}.</li>
                ))}
              </ul>
            </section>
          </>
        )}
      </Loadable>
      {can(info, "advisor.proposal.read") ? <ClosedProposals /> : null}
    </>
  );
}
