/** أسماء أعضاء المشروع كما يعيدها الخادم لعضو فيه. من لا اسم له هنا يظهر بأول معرّفه، ولا يُخترع اسم. */
import { useCallback } from "react";
import type { ReactNode } from "react";
import type { SessionInfo } from "../api/identity";
import { work } from "../api/work";
import type { NamedMember } from "../api/work";
import { useLoad } from "../components/async";
import type { Loaded } from "../components/async";
import { ShortId } from "../components/pickers";

export interface People {
  of: Loaded<{ items: NamedMember[] }>;
  name: (id: string) => ReactNode;
  /** الاسم نصاً لخيار قائمة أو اسم زر. */
  text: (id: string) => string;
}

export function usePeople(info: SessionInfo, project: string): People {
  const of = useLoad(useCallback(() => work.members(project), [project]));
  const known = (id: string) => (id === info.user_id ? "أنت" : of.data?.items.find((m) => m.user_id === id)?.name);
  // من ذُكر في مهمة ولم يرد بين الأعضاء كان عضواً وخرج.
  const kind = of.data ? "عضو سابق" : "عضو";
  return {
    of,
    name: (id) => {
      const found = known(id);
      return found ? <bdi>{found}</bdi> : <>{kind} <ShortId id={id} /></>;
    },
    text: (id) => known(id) ?? `${kind} \u2066${id.slice(0, 8)}\u2069`,
  };
}
