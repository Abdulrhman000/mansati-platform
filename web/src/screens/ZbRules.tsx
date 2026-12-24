/** جداول قواعد التصفير: الفروق، وحساب ملف الأداة كاملاً بلا طي ولا ترقيم، ليُقرأ كله قبل الاعتماد. */
import type { ReactNode } from "react";
import type { Change, ToolAccount, ToolItem } from "../api/zb";
import { Latin } from "../components/ui";
import { labelOf } from "../labels";
import { formatDateTime } from "../strings";

export function Table({ title, heads, children }: { title: string; heads: string[]; children: ReactNode }) {
  return (
    <div className="scroll">
      <table>
        <caption>{title}</caption>
        <thead>
          <tr>{heads.map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const Shown = ({ value }: { value: string | null }) =>
  value === null || value === "" ? <span className="hint">لا قيمة</span> : <bdi>{value}</bdi>;

export function ChangesTable({ rows, title, before, after, none }: {
  rows: Change[]; title: string; before: string; after: string; none: string;
}) {
  if (rows.length === 0) return <p>{title}: {none}</p>;
  return (
    <Table title={title} heads={["القاعدة", before, after]}>
      {rows.map((r) => (
        <tr key={r.field}>
          <th scope="row">{r.label_ar}</th>
          <td><Shown value={r.before_ar} /></td>
          <td><Shown value={r.after_ar} /></td>
        </tr>
      ))}
    </Table>
  );
}

const Ksa = ({ on }: { on: boolean }) => (on ? <> <span className="tag">يخص السعودية</span></> : null);

const GROUPS: [ToolItem["status"], string][] = [
  ["not_imported", "ما لم يُستورد، وسببه"],
  ["imported", "ما استُورد"],
  ["matched", "ما طابق منطق المنصة، فلا يُنقل"],
];

export function ToolAccountView({ account }: { account: ToolAccount }) {
  const { counts } = account;
  return (
    <section aria-labelledby="tool-title">
      <h2 id="tool-title">حساب ملف الأداة</h2>
      <p className="note"><strong>تنبيه: </strong>{account.notice_ar}</p>
      {account.edited_after ? (
        <p className="note"><strong>تنبيه: </strong>تغيّرت القواعد بعد هذا الاستيراد. الحساب يصف الملف، والفروق أعلاه تصف القواعد كما هي الآن.</p>
      ) : null}
      <p>
        استُورد <bdi>{formatDateTime(account.imported_at)}</bdi>
        {account.tool_version ? <>، ونسخة الأداة <bdi>{account.tool_version}</bdi></> : null}. عناصر استُوردت:{" "}
        <Latin>{counts.imported}</Latin>، وطابقت: <Latin>{counts.matched}</Latin>، ولم تُستورد:{" "}
        <Latin>{counts.not_imported}</Latin>. وأوراق الملف: <Latin>{counts.sheets}</Latin>.
      </p>
      {GROUPS.map(([status, title]) => {
        const rows = account.items.filter((i) => i.status === status);
        const why = status !== "imported";
        return rows.length === 0 ? <p key={status}>{title}: لا شيء.</p> : (
          <Table key={status} title={title} heads={["العنصر", "المجال", "موضعه في الملف", "قيمته", why ? "السبب" : "القاعدة"]}>
            {rows.map((i) => (
              <tr key={`${i.sheet}!${i.cell}:${i.label}`}>
                <th scope="row"><bdi>{i.label}</bdi><Ksa on={i.ksa} /></th>
                <td>{labelOf(account.areas, i.area)}</td>
                <td><Latin>{`${i.sheet}!${i.cell}`}</Latin></td>
                <td className="break"><Shown value={i.value} /></td>
                <td>{why && i.reason ? labelOf(account.reasons, i.reason) : i.target_ar}</td>
              </tr>
            ))}
          </Table>
        );
      })}
      <Table title="أوراق الملف" heads={["الورقة", "ما جرى لها"]}>
        {account.sheets.map((s) => (
          <tr key={s.sheet}>
            <th scope="row"><Latin>{s.sheet}</Latin><Ksa on={s.ksa} /></th>
            <td>{labelOf(account.reasons, s.reason)}</td>
          </tr>
        ))}
      </Table>
    </section>
  );
}
