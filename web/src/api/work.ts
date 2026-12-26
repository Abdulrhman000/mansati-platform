/** المشاريع والمهام (السياق 27، T-420) ومصادر المشروع (T-410) كما يعيدها الخادم، بلا حقول مخترعة. */
import { withQuery } from "../nav";
import { request } from "./client";

export type ProjectRole = "owner" | "member";
export type TaskStatus = "created" | "assigned" | "completed" | "cancelled";

export interface Member {
  user_id: string;
  role: ProjectRole;
  added_at: string;
}

export interface NamedMember extends Member {
  name: string;
}

/** صاحب بريد بحساب نشط: اسمه وحده. */
export interface Person {
  user_id: string;
  name: string;
}

export interface Project {
  id: string;
  status: "active" | "archived";
  name: string;
  goal: string | null;
  my_role: ProjectRole;
  created_at: string;
  updated_at: string;
}

export interface ProjectView extends Project {
  members: Member[];
}

/** مرجع المنفذ فارغ قبل التكليف فقط. */
export interface Executor {
  kind: "human" | "agent";
  user_id: string | null;
  agent_id: string | null;
}

export interface Task {
  id: string;
  project_id: string;
  status: TaskStatus;
  title: string;
  owner_id: string;
  executor: Executor;
  created_at: string;
  assigned_at: string | null;
  closed_at: string | null;
}

export interface TaskView extends Task {
  request: string;
  goal: string | null;
}

/** مهمة للقارئ ومشروعها، من ``GET /tasks/mine``. */
export interface MyTask {
  task: Task;
  project: Pick<Project, "id" | "name" | "my_role">;
}

/** ``wait`` تنتظر القارئ نفسه، و ``moving`` عند غيره، و ``idle`` لم يُكلَّف بها، و ``done`` أُغلقت. */
export type Carrier = "done" | "moving" | "wait" | "idle";

/** شريط مشروع كما يحسبه الخادم للقارئ: الأعداد كلها، وأول المهام بترتيب العرض. */
export interface Bar {
  counts: Record<Carrier, number>;
  tasks: { id: string; title: string; carrier: Carrier }[];
}

export interface ProjectBarItem extends Bar {
  project: Pick<Project, "id" | "name" | "my_role">;
}

export interface LinkedSource {
  source_id: string;
  name: string;
}

export interface PageOf<T> {
  items: T[];
  next_cursor: string | null;
}

const human = (user_id: string) => ({ kind: "human", user_id });

export const work = {
  projects: (cursor: string | null) => request<PageOf<Project>>("GET", withQuery("/projects", { cursor })),
  project: (id: string) => request<ProjectView>("GET", `/projects/${id}`),
  createProject: (name: string, goal: string) => request<ProjectView>("POST", "/projects", { name, goal: goal || null }),
  bars: () => request<PageOf<ProjectBarItem>>("GET", "/projects/bars"),
  bar: (project: string) => request<Bar>("GET", `/projects/${project}/bar`),
  members: (project: string) => request<{ items: NamedMember[] }>("GET", `/projects/${project}/members`),
  findPerson: (project: string, email: string) => request<Person>("POST", `/projects/${project}/member-lookup`, { email }),
  putMember: (project: string, user: string, role: ProjectRole) =>
    request<ProjectView>("PUT", `/projects/${project}/members/${user}`, { role }),
  removeMember: (project: string, user: string) => request<undefined>("DELETE", `/projects/${project}/members/${user}`),
  sources: (project: string) => request<{ items: LinkedSource[] }>("GET", `/projects/${project}/sources`),
  tasks: (project: string, cursor: string | null) =>
    request<PageOf<Task>>("GET", withQuery(`/projects/${project}/tasks`, { cursor })),
  myTasks: (cursor: string | null) => request<PageOf<MyTask>>("GET", withQuery("/tasks/mine", { cursor })),
  task: (id: string) => request<TaskView>("GET", `/tasks/${id}`),
  createTask: (project: string, title: string, text: string, executor: string) =>
    request<TaskView>("POST", `/projects/${project}/tasks`, { title, request: text, executor: human(executor) }),
  setExecutor: (id: string, user: string) => request<TaskView>("PATCH", `/tasks/${id}`, { executor: human(user) }),
  move: (id: string, to: Exclude<TaskStatus, "created">) => request<TaskView>("POST", `/tasks/${id}/status`, { to }),
};
