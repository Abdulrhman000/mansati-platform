/** من يحمل كل مهمة الآن: قراءة لحالتها ومنفذها ومالكها كما أعادها الخادم، بلا حالة مخترعة. */
import type { Project, Task, TaskStatus } from "../api/work";
import type { SessionInfo } from "../api/identity";
import { can } from "../permissions";

export const TASK_STATUS: Record<TaskStatus, string> = {
  created: "لم يُكلَّف بها",
  assigned: "قيد العمل",
  completed: "أُغلقت منجزة",
  cancelled: "أُلغيت",
};

/** ``wait`` تنتظر القارئ نفسه، و ``moving`` عند غيره، و ``idle`` لم يُكلَّف بها، و ``done`` أُغلقت. */
export type Carrier = "done" | "moving" | "wait" | "idle";

export const CARRIERS: [Carrier, string][] = [
  ["done", "أُغلقت منجزة"],
  ["moving", "عند غيرك"],
  ["wait", "تنتظرك"],
  ["idle", "لم يُكلَّف بها"],
];

/** ``null`` للملغاة: ليست من عمل المشروع. */
export function carrier(task: Task, me: string): Carrier | null {
  switch (task.status) {
    case "completed":
      return "done";
    case "cancelled":
      return null;
    case "assigned":
      return task.executor.kind === "human" && task.executor.user_id === me ? "wait" : "moving";
    default:
      return task.owner_id === me ? "wait" : "idle";
  }
}

/** قبل التكليف لا منفذ بعد، بل من اقتُرح لها. */
export const executorLabel = (task: Task) => (task.assigned_at ? "المنفذ" : "المنفذ المقترح");

/** مالك المهمة أو مالك المشروع، في مشروع مفتوح. عرض لا حراسة. */
export const manages = (info: SessionInfo, project: Project, task: Task): boolean =>
  project.status === "active" && can(info, "task.manage") && (project.my_role === "owner" || task.owner_id === info.user_id);

export const placeOf = (project: string, task?: string) =>
  `/projects?project=${project}${task ? `&task=${task}` : ""}`;
