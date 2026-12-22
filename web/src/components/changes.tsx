/** حقول بند إطار كما تُقرأ، ومقارنتها بين نسختين. */
import type { ReactNode } from "react";
import type { Change } from "../api/frameworks";
import { NODE_FIELDS, labelOf } from "../labels";
import { Latin } from "./ui";

/** قيمة حقل: نص، أو قائمة متطلبات بأوصافها، أو فترات، أو مصدر وزن. */
function fieldText(value: unknown): ReactNode {
  if (value === null || value === undefined || value === "") return "غير محدد";
  if (Array.isArray(value))
    return value.length === 0 ? (
      "لا شيء"
    ) : (
      <ul>
        {value.map((v, n) => (
          <li key={n}>
            <bdi>{typeof v === "object" && v !== null && "description_ar" in v ? String(v.description_ar) : String(v)}</bdi>
          </li>
        ))}
      </ul>
    );
  if (typeof value === "object") return <Latin>{JSON.stringify(value)}</Latin>;
  return <bdi>{String(value)}</bdi>;
}

export function ChangeTable({ caption, change }: { caption: ReactNode; change: Change }) {
  return (
    <div className="scroll">
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">الحقل</th>
            <th scope="col">قبل</th>
            <th scope="col">بعد</th>
          </tr>
        </thead>
        <tbody>
          {change.fields.map((f) => (
            <tr key={f}>
              <th scope="row">{labelOf(NODE_FIELDS, f)}</th>
              <td>{fieldText(change.from[f])}</td>
              <td>{fieldText(change.to[f])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
