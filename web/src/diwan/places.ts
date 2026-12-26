/** مواضع تنقل الديوان: ثلاثة ظاهرة دائماً، وبقية الشاشات القائمة في لوحة واحدة مجمعة بموضوعها. */
import { AREAS } from "../areas";
import type { SessionInfo } from "../api/identity";
import { isSystemAdmin } from "../session";

export interface Place {
  path: string;
  title: string;
}

const GROUPS: [title: string, paths: string[]][] = [
  ["التميز المؤسسي", ["/frameworks", "/library", "/evidence", "/gaps", "/reports", "/premium-reports"]],
  ["المؤسسة", ["/cockpit", "/organization", "/zero-bureaucracy", "/rnd"]],
  ["الوكلاء والإدارة", ["/studio", "/capabilities", "/audit"]],
];
export const USERS: Place = { path: "/users", title: "المستخدمون" };

const named = (path: string): Place => ({ path, title: AREAS.find((a) => a.path === path)?.title ?? path });

export function otherPlaces(info: SessionInfo): { title: string; places: Place[] }[] {
  return GROUPS.map(([title, paths], i) => ({
    title,
    places: [...paths.map(named), ...(i === GROUPS.length - 1 && isSystemAdmin(info) ? [USERS] : [])],
  }));
}
