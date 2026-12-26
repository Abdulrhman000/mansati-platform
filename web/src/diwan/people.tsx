/**
 * أسماء أعضاء المشروع. الخادم يعيدها معرّفات، وقائمة الأسماء لمدير النظام وحده؛ فغيره يرى «أنت» وأول
 * المعرّف، ولا يُخترع اسم.
 */
import type { ReactNode } from "react";
import { identity } from "../api/identity";
import type { SessionInfo, User } from "../api/identity";
import { useLoad } from "../components/async";
import { ShortId } from "../components/pickers";
import { isSystemAdmin } from "../session";

export interface People {
  /** من يُختار منهم عضو جديد؛ فارغة لمن لا يقرأ القائمة. */
  users: User[];
  name: (id: string) => ReactNode;
  /** الاسم نصاً لخيار قائمة أو اسم زر. */
  text: (id: string) => string;
}

export function usePeople(info: SessionInfo): People {
  const loaded = useLoad(identity.listUsers, isSystemAdmin(info));
  const users = loaded.data ?? [];
  const known = (id: string) => (id === info.user_id ? "أنت" : users.find((u) => u.id === id)?.display_name);
  return {
    users,
    name: (id) => {
      const found = known(id);
      return found ? <bdi>{found}</bdi> : <>عضو <ShortId id={id} /></>;
    },
    text: (id) => known(id) ?? `عضو \u2066${id.slice(0, 8)}\u2069`,
  };
}
