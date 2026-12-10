/**
 * إدارة المستخدمين (``/users``): القائمة، والدعوة، والتعديل والتعطيل، وإعادة إصدار الدعوة،
 * وإعادة تعيين MFA، ومنح الأدوار وسحبها (Q-112؛ ``POST /users/{id}/roles`` و ``/roles/revoke`` خلف
 * ``authorize()``). الرابط لمرة واحدة يُعرض مرة ثم يُمحى من الذاكرة عند الإخفاء.
 */
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { identity } from "../api/identity";
import type { Grant, Invitation, User } from "../api/identity";
import { ErrorAlert, Field, Latin, Status } from "../components/ui";
import { ROLE_NAMES, STATUS_NAMES, errorMessage, formatDateTime } from "../strings";

function roleLabel(g: Grant): string {
  const name = ROLE_NAMES[g.role] ?? g.role;
  return g.scope_kind === "tenant" ? name : `${name} (${g.scope_id})`;
}

const sameGrant = (a: Grant, b: Grant) =>
  a.role === b.role && a.scope_kind === b.scope_kind && a.scope_id === b.scope_id;

/** أدوار مستخدم: سحب كل منحة، ومنح دور بنطاق المستأجر أو معيار. كل تغيير يُنهي جلسات المستخدم. */
function RolesPanel({
  user,
  onChanged,
  onClose,
  run,
}: {
  user: User;
  onChanged: (user: User) => void;
  onClose: () => void;
  run: (action: () => Promise<void>) => Promise<void>;
}) {
  const [role, setRole] = useState("reviewer");
  const [criterion, setCriterion] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const scoped = role !== "system_admin" && criterion.trim() !== "";

  const grant = (event: FormEvent) => {
    event.preventDefault();
    const next: Grant = scoped
      ? { role, scope_kind: "criterion", scope_id: criterion.trim() }
      : { role, scope_kind: "tenant", scope_id: "" };
    if (!window.confirm(`منح ${roleLabel(next)} لـ ${user.display_name}؟ ستُنهى جلساته.`)) return;
    void run(async () => {
      const { changed } = await identity.assignRole(user.id, next);
      if (changed) onChanged({ ...user, roles: [...user.roles, next] });
      setNotice(changed ? "مُنح الدور." : "الدور ممنوح من قبل.");
      setCriterion("");
    });
  };

  const revoke = (g: Grant) => {
    if (!window.confirm(`سحب ${roleLabel(g)} من ${user.display_name}؟ ستُنهى جلساته.`)) return;
    void run(async () => {
      const { changed } = await identity.revokeRole(user.id, g);
      onChanged({ ...user, roles: user.roles.filter((x) => !sameGrant(x, g)) });
      setNotice(changed ? "سُحب الدور." : "الدور غير ممنوح.");
    });
  };

  return (
    <section aria-labelledby="roles-title" className="panel">
      <h2 id="roles-title">
        أدوار <bdi>{user.display_name}</bdi>
      </h2>
      {notice ? <Status>{notice}</Status> : null}
      {user.roles.length === 0 ? (
        <p>لا أدوار.</p>
      ) : (
        <ul aria-label="الأدوار الحالية">
          {user.roles.map((g) => (
            <li key={`${g.role}:${g.scope_kind}:${g.scope_id}`}>
              {roleLabel(g)}{" "}
              <button type="button" onClick={() => revoke(g)} aria-label={`سحب ${roleLabel(g)}`}>
                سحب
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={grant} aria-label="منح دور">
        <div className="field">
          <label htmlFor="grant-role">الدور</label>
          <select id="grant-role" value={role} onChange={(e) => setRole(e.target.value)}>
            {Object.entries(ROLE_NAMES).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </div>
        {role !== "system_admin" ? (
          <Field label="المعيار (اختياري)" name="criterion" value={criterion}
            hint="اتركه فارغاً لمنح الدور على مستوى الجهة كلها."
            onChange={(e) => setCriterion(e.target.value)} maxLength={100} latin />
        ) : null}
        <button type="submit">منح الدور</button>
        <button type="button" onClick={onClose}>
          إغلاق
        </button>
      </form>
    </section>
  );
}

function OneTimeLink({ invitation, onDismiss }: { invitation: Invitation; onDismiss: () => void }) {
  const url = `${window.location.origin}${invitation.path}`;
  const title = invitation.purpose === "mfa_reset" ? "رابط إعادة تسجيل التحقق" : "رابط الدعوة";
  const [copied, setCopied] = useState(false);
  return (
    <section aria-labelledby="otl-title" className="panel">
      <h2 id="otl-title">{title}</h2>
      <p>
        يظهر هذا الرابط مرة واحدة ولا يمكن استرجاعه. سلّمه للمستخدم بقناة آمنة. ينتهي في{" "}
        <bdi>{formatDateTime(invitation.expires_at)}</bdi>.
      </p>
      <Field label="الرابط" value={url} readOnly latin onFocus={(e) => e.target.select()} />
      <button
        type="button"
        onClick={() => void navigator.clipboard?.writeText(url).then(() => setCopied(true))}
      >
        نسخ الرابط
      </button>
      <button type="button" onClick={onDismiss}>
        تم، أخفِ الرابط
      </button>
      {copied ? <Status>نُسخ الرابط.</Status> : null}
    </section>
  );
}

export function Users({ selfId }: { selfId: string }) {
  const [users, setUsers] = useState<User[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState<Invitation | null>(null);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<User | null>(null);
  const [editName, setEditName] = useState("");
  const [rolesOf, setRolesOf] = useState<User | null>(null);

  const load = useCallback(() => {
    identity.listUsers().then(setUsers, (err: unknown) => setError(errorMessage(err)));
  }, []);
  useEffect(load, [load]);

  const replace = (user: User) =>
    setUsers((list) => (list ?? []).map((u) => (u.id === user.id ? user : u)));

  const run = async (action: () => Promise<void>) => {
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const invite = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const created = await identity.createUser(email.trim(), name.trim());
      const { invitation, ...user } = created;
      setUsers((list) => [...(list ?? []), user]);
      setLink(invitation);
      setEmail("");
      setName("");
    });
  };

  const saveEdit = (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    void run(async () => {
      replace(await identity.updateUser(editing.id, { display_name: editName.trim() }));
      setEditing(null);
    });
  };

  const toggle = (user: User) => {
    const disabling = user.status === "active";
    const prompt = disabling
      ? `تعطيل ${user.display_name}؟ ستُنهى كل جلساته.`
      : `إعادة تفعيل ${user.display_name}؟`;
    if (!window.confirm(prompt)) return;
    void run(async () =>
      replace(await identity.updateUser(user.id, { status: disabling ? "disabled" : "active" })),
    );
  };

  const reissue = (user: User) => {
    if (!window.confirm(`إعادة إصدار دعوة ${user.display_name}؟ تُمحى كلمة مروره و MFA وتُنهى جلساته.`)) return;
    void run(async () => setLink(await identity.reissueInvitation(user.id)));
  };

  const resetMfa = (user: User) => {
    if (!window.confirm(`إعادة تعيين التحقق بخطوتين لـ ${user.display_name}؟ تُنهى جلساته.`)) return;
    void run(async () => setLink(await identity.resetMfa(user.id)));
  };

  return (
    <>
      <h1>المستخدمون</h1>
      <ErrorAlert message={error} />
      {link ? <OneTimeLink invitation={link} onDismiss={() => setLink(null)} /> : null}
      <form onSubmit={invite} aria-labelledby="invite-title" className="panel">
        <h2 id="invite-title">دعوة مستخدم</h2>
        <Field label="البريد الإلكتروني" name="email" type="email" value={email}
          onChange={(e) => setEmail(e.target.value)} autoComplete="off" required latin />
        <Field label="الاسم" name="display_name" value={name}
          onChange={(e) => setName(e.target.value)} autoComplete="off" required />
        <button type="submit" disabled={!email.trim() || !name.trim()}>
          إرسال الدعوة
        </button>
      </form>
      {editing ? (
        <form onSubmit={saveEdit} aria-labelledby="edit-title" className="panel">
          <h2 id="edit-title">
            تعديل <bdi>{editing.display_name}</bdi>
          </h2>
          <Field label="الاسم" name="edit_name" value={editName}
            onChange={(e) => setEditName(e.target.value)} required />
          <button type="submit" disabled={!editName.trim()}>
            حفظ
          </button>
          <button type="button" onClick={() => setEditing(null)}>
            إلغاء
          </button>
        </form>
      ) : null}
      {rolesOf ? (
        <RolesPanel
          key={rolesOf.id}
          user={rolesOf}
          run={run}
          onClose={() => setRolesOf(null)}
          onChanged={(u) => {
            replace(u);
            setRolesOf(u);
          }}
        />
      ) : null}
      {users === null ? (
        error ? null : <Status>جارٍ التحميل…</Status>
      ) : (
        <table>
          <caption>مستخدمو الجهة</caption>
          <thead>
            <tr>
              <th scope="col">الاسم</th>
              <th scope="col">البريد</th>
              <th scope="col">الحالة</th>
              <th scope="col">الأدوار</th>
              <th scope="col">الإجراءات</th>
            </tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <tr key={user.id}>
                <th scope="row">
                  <bdi>{user.display_name}</bdi>
                </th>
                <td>
                  <Latin>{user.email}</Latin>
                </td>
                <td>{STATUS_NAMES[user.status] ?? user.status}</td>
                <td>{user.roles.map(roleLabel).join("، ") || "—"}</td>
                <td className="actions">
                  <button type="button" onClick={() => { setEditing(user); setEditName(user.display_name); }}
                    aria-label={`تعديل ${user.display_name}`}>
                    تعديل
                  </button>
                  {user.id !== selfId ? (
                    <>
                      <button type="button" onClick={() => toggle(user)}
                        aria-label={`${user.status === "active" ? "تعطيل" : "تفعيل"} ${user.display_name}`}>
                        {user.status === "active" ? "تعطيل" : "تفعيل"}
                      </button>
                      <button type="button" onClick={() => setRolesOf(user)}
                        aria-label={`أدوار ${user.display_name}`}>
                        الأدوار
                      </button>
                      <button type="button" onClick={() => reissue(user)}
                        aria-label={`إعادة إصدار دعوة ${user.display_name}`}>
                        إعادة إصدار الدعوة
                      </button>
                    </>
                  ) : null}
                  <button type="button" onClick={() => resetMfa(user)}
                    aria-label={`إعادة تعيين التحقق بخطوتين لـ ${user.display_name}`}>
                    إعادة تعيين MFA
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
