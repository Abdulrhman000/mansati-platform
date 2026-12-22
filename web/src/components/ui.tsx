/** عناصر واجهة مشتركة: حقول بتسميات، وتنبيهات، ورابط داخلي. WCAG 2.1 AA: كل حقل له تسمية. */
import { useId } from "react";
import type { InputHTMLAttributes, MouseEvent, ReactNode } from "react";
import { navigate, usePathname } from "../nav";

interface FieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: string;
  hint?: string;
  /** حقول لاتينية (بريد، رموز، معرّفات) تُكتب من اليسار داخل صفحة RTL. */
  latin?: boolean;
}

export function Field({ label, hint, latin, ...input }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        dir={latin ? "ltr" : "auto"}
        aria-describedby={hint ? hintId : undefined}
        {...input}
      />
      {hint ? (
        <p id={hintId} className="hint">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export function ErrorAlert({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="alert error">
      {message}
    </p>
  ) : null;
}

export function Status({ children }: { children: ReactNode }) {
  return (
    <p role="status" className="alert info">
      {children}
    </p>
  );
}

/** ``current`` لرابط باستعلام؛ وإلا يُقارن المسار. */
export function Link({ to, children, current }: { to: string; children: ReactNode; current?: boolean }) {
  const here = usePathname() === to;
  const onClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(to);
  };
  return (
    <a href={to} onClick={onClick} aria-current={(current ?? here) ? "page" : undefined}>
      {children}
    </a>
  );
}

/** نص لاتيني أو رقمي معزول اتجاهياً داخل سطر عربي (BiDi). */
export function Latin({ children }: { children: ReactNode }) {
  return (
    <bdi dir="ltr" className="latin">
      {children}
    </bdi>
  );
}

export function RecoveryCodesPanel({ codes }: { codes: string[] }) {
  return (
    <section aria-labelledby="recovery-title" className="panel">
      <h2 id="recovery-title">رموز الاسترداد</h2>
      <p>
        احفظ هذه الرموز في مكان آمن؛ تظهر هذه المرة فقط. كل رمز يصلح لدخول واحد إن فقدت تطبيق
        المصادقة.
      </p>
      <ul className="codes" dir="ltr">
        {codes.map((code) => (
          <li key={code}>
            <code>{code}</code>
          </li>
        ))}
      </ul>
    </section>
  );
}
