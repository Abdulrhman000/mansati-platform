/**
 * إدارة المستخدمين (``/users``): القائمة، والدعوة، والتعديل والتعطيل، وإعادة إصدار الدعوة،
 * وإعادة تعيين MFA. الرابط لمرة واحدة يُعرض مرة ثم يُمحى من الذاكرة عند الإخفاء.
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
