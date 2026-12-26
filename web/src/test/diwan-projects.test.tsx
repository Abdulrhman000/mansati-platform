import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import projectSchema from "../../../docs/architecture/03-data-contracts/project.schema.json?raw";
import barRule from "./project-bar.json?raw";
import taskSchema from "../../../docs/architecture/03-data-contracts/task.schema.json?raw";
import type { Bar, Carrier, MyTask, Project, ProjectView, Task, TaskView } from "../api/work";
import { ROLE_IN } from "../diwan/Projects";
import { TASK_STATUS, carrier } from "../diwan/tasks";
import { withDiwan } from "./diwan-helpers";
import { SESSION, USER, axeViolations, mockApi, renderAt } from "./helpers";
import type { Routes } from "./helpers";

const ME = SESSION.user_id;
const OTHER = USER.id;
const P1 = "55555555-5555-4555-8555-555555555551";
const P2 = "55555555-5555-4555-8555-555555555552";
const uid = (n: number) => `66666666-6666-4666-8666-${String(n).padStart(12, "0")}`;
const role = (...names: string[]) => names.map((name) => ({ role: name, scope_kind: "tenant", scope_id: "" }));
const as = (...names: string[]) => ({ status: 200, json: { ...SESSION, roles: role(...names) } });

const project = (over: Partial<Project> = {}): Project => ({
  id: P1, status: "active", name: "ملف التقييم", goal: "تجهيز الملف", my_role: "owner",
  created_at: "2026-12-01T08:00:00Z", updated_at: "2026-12-02T08:00:00Z", ...over,
});
const view = (over: Partial<ProjectView> = {}): ProjectView => ({
  ...project(), members: [ME, OTHER].map((user_id, i) => ({ user_id, role: i ? "member" : "owner", added_at: "2026-12-01T08:00:00Z" })), ...over,
});
const task = (n: number, over: Partial<Task> = {}): Task => ({
  id: uid(n), project_id: P1, status: "assigned", title: `مهمة ${n}`, owner_id: ME, executor: { kind: "human", user_id: OTHER, agent_id: null },
  created_at: `2026-12-${String(n).padStart(2, "0")}T08:00:00Z`, assigned_at: "2026-12-20T08:00:00Z", closed_at: null, ...over,
});
const names = (...extra: [string, string][]) => ({
  status: 200,
  json: { items: [[ME, "اسمي"], [OTHER, "عمر خالد"], ...extra].map(([user_id, name]) => ({ user_id, name, role: "member", added_at: "2026-12-01T08:00:00Z" })) },
});
/** شريط كما يعيده الخادم؛ أعداد ما لم يُذكر أصفار. */
const barOf = (counts: Partial<Record<Carrier, number>>, tasks: [number, Carrier][] = []): Bar => ({
  counts: { done: 0, moving: 0, wait: 0, idle: 0, ...counts },
  tasks: tasks.map(([n, by]) => ({ id: uid(n), title: `مهمة ${n}`, carrier: by })),
});
const full = (t: Task): TaskView => ({ ...t, request: "اكتب الفقرة", goal: null });
const page = (items: unknown[], next_cursor: string | null = null) => ({ status: 200, json: { items, next_cursor } });
const mine = { kind: "human", user_id: ME, agent_id: null } as const;
const EXPIRED = { status: 403, json: { detail: { code: "license_expired", message: "انتهت الرخصة ومهلة السماح" } } };
const NO_INBOX = { status: 200, json: { groups: [], shown_per_group: 20, not_covered_ar: [] } };

const base = (tasks: Task[], extra: Routes = {}): Routes => ({
  "GET /auth/session": as("criterion_owner"),
  [`GET /projects/${P1}`]: { status: 200, json: view() },
  [`GET /projects/${P1}/tasks`]: page(tasks),
  [`GET /projects/${P1}/bar`]: { status: 200, json: barOf({}) },
  [`GET /projects/${P1}/members`]: names(),
  [`GET /projects/${P1}/sources`]: { status: 200, json: { items: [] } },
  ...Object.fromEntries(tasks.map((t) => [`GET /tasks/${t.id}`, { status: 200, json: full(t) }])),
  ...extra,
});
const HERE = `/projects?project=${P1}`;

describe("مطابقة العقد", () => {
  it("لكل حالة مهمة ودور في المشروع اسم", () => {
    const props = (raw: string) => (JSON.parse(raw) as { properties: Record<string, { enum: string[] }> }).properties;
    expect(Object.keys(TASK_STATUS)).toEqual(props(taskSchema).status?.enum);
    expect(Object.keys(ROLE_IN)).toEqual(props(projectSchema).my_role?.enum);
  });
});

describe("قاعدة الشريط", () => {
  it("من يحمل المهمة هنا هو نفسه في شريط الخادم", () => {
    type Case = { status: Task["status"]; owner: string; executor: string; carrier: Carrier | null };
    const { tasks } = JSON.parse(barRule) as { tasks: Case[] };
    const id = (who: string) => (who === "me" ? ME : OTHER);
    const found = tasks.map((c) =>
      carrier(task(1, {
        status: c.status, owner_id: id(c.owner),
        executor: c.executor === "agent" ? { kind: "agent", user_id: null, agent_id: uid(99) } : { kind: "human", user_id: id(c.executor), agent_id: null },
      }), ME));
    expect(found).toEqual(tasks.map((c) => c.carrier));
  });
});

describe("المشاريع", () => {
  withDiwan();

  it("القائمة بصفحاتها، بلا عدد إجمالي", async () => {
    const { find } = mockApi({
      "GET /auth/session": as("reviewer"),
      "GET /projects": [page([project()], P1), page([project({ id: P2, name: "مشروع قديم", status: "archived", my_role: "member", goal: null })])],
    });
    const { container } = renderAt("/projects");
    expect(await screen.findByRole("link", { name: "ملف التقييم" })).toHaveAttribute("href", HERE);
    expect(screen.queryByRole("button", { name: "مشروع جديد" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "اعرض مشاريع أقدم" }));
    expect((await screen.findByRole("link", { name: "مشروع قديم" })).closest("li")).toHaveTextContent("عضو، مؤرشف");
    expect(find("GET /projects")[1]?.path).toBe(`/projects?cursor=${P1}`);
    expect(screen.queryByRole("button", { name: "اعرض مشاريع أقدم" })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("إنشاء مشروع: الرخصة المنتهية ترفضه بسببها وخطوتها، ثم ينجح ويُفتح", async () => {
    const { find } = mockApi(base([], { "GET /projects": page([]), "POST /projects": [EXPIRED, { status: 201, json: view() }] }));
    renderAt("/projects");
    const user = userEvent.setup();
    expect(await screen.findByText(/أنشئ مشروعاً، أو اطلب/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "مشروع جديد" }));
    await user.type(screen.getByLabelText("اسم المشروع"), " ملف التقييم ");
    await user.click(screen.getByRole("button", { name: "أنشئ المشروع" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("انتهت الرخصة ومهلة السماح");
    expect(alert).toHaveTextContent("تجديد الرخصة عند مدير النظام");
    expect(alert).not.toHaveTextContent("license_expired");
    expect(screen.getByLabelText("اسم المشروع")).toHaveValue(" ملف التقييم ");
    await user.click(screen.getByRole("button", { name: "أنشئ المشروع" }));
    expect(await screen.findByRole("heading", { level: 1, name: "ملف التقييم" })).toBeInTheDocument();
    expect(find("POST /projects")[1]?.body).toEqual({ name: "ملف التقييم", goal: null });
    expect(window.location.search).toBe(`?project=${P1}`);
  });

  it.each([
    ["رفض", { status: 403, json: { detail: "غير مصرح" } }, "رُفض الطلب", false],
    ["لا اتصال", { status: 503 }, "لم يكتمل الطلب", true],
    ["جلسة انتهت", { status: 401 }, "انتهت الجلسة", false],
    ["غير موجود", { status: 404, json: { detail: { code: "x", message: "المشروع غير موجود، أو لست عضواً فيه" } } }, "لست عضواً فيه", false],
  ])("القراءة: %s", async (_, reply, text, retry) => {
    mockApi({ "GET /auth/session": as("criterion_owner"), "GET /projects": reply });
    renderAt("/projects");
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.queryByRole("button", { name: "إعادة المحاولة" }) !== null).toBe(retry);
  });

  it("من لا يقرأ المشاريع لا رابط له، والخادم يرفضه إن فتح العنوان", async () => {
    mockApi({ "GET /auth/session": as("system_admin"), "GET /projects": { status: 403, json: { detail: "غير مصرح" } } });
    renderAt("/projects");
    expect(await screen.findByRole("alert")).toHaveTextContent("رُفض الطلب");
    expect(screen.queryByRole("link", { name: "المشاريع" })).toBeNull();
  });

  it("معرّف غير صالح لا يصل الخادم", async () => {
    const { calls } = mockApi({ "GET /auth/session": as("reviewer") });
    renderAt("/projects?project=../users");
    expect(await screen.findByRole("heading", { level: 1, name: "الرابط غير صحيح" })).toBeInTheDocument();
    expect(calls.map((c) => c.path)).toEqual(["/auth/session"]);
  });
});

describe("صفحة المشروع", () => {
  withDiwan();

  it("الشريط بمن يحمل كل مهمة، والملغاة خارجه، ولا حال تشغيل لم يرد", async () => {
    mockApi(base([
      task(5, { status: "created", owner_id: OTHER, assigned_at: null }), task(4, { executor: mine }), task(3),
      task(2, { status: "completed" }), task(1, { status: "cancelled" }), task(6, { executor: { kind: "agent", user_id: null, agent_id: uid(99) } }),
    ], {
      [`GET /projects/${P1}/bar`]: { status: 200, json: barOf({ done: 1, moving: 2, wait: 1, idle: 1 }, [[2, "done"], [3, "moving"], [6, "moving"], [4, "wait"], [5, "idle"]]) },
      [`GET /projects/${P1}/sources`]: { status: 200, json: { items: [{ source_id: uid(50), name: "مجلد الجودة" }] } } }));
    const { container } = renderAt(HERE);
    const bar = await screen.findByRole("list", { name: "المهام بحسب من يحملها" });
    expect(within(bar).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "مهمة 2 أُغلقت منجزة", "مهمة 3 عند غيرك", "مهمة 6 عند غيرك", "مهمة 4 تنتظرك", "مهمة 5 لم يُكلَّف بها",
    ]);
    const tasks = screen.getByRole("region", { name: "المهام" });
    expect(within(tasks).getByText("أُلغيت")).toBeInTheDocument();
    expect(within(tasks).getByRole("link", { name: "مهمة 6" }).closest("li")).toHaveTextContent("المنفذ: وكيل");
    // قبل التكليف لا منفذ، بل من اقتُرح.
    expect(within(tasks).getByRole("link", { name: "مهمة 5" }).closest("li")).toHaveTextContent(/المنفذ المقترح: عمر خالد.*لم يُكلَّف بها/);
    expect(within(tasks).getByRole("link", { name: "مهمة 3" }).closest("li")).toHaveTextContent("المنفذ: عمر خالد");
    expect(await screen.findByText("مجلد الجودة")).toBeInTheDocument();
    expect(screen.queryByText(/يعمل الآن|تشغيل/)).toBeNull();
    expect(screen.getByRole("region", { name: "الأعضاء" })).toHaveTextContent("أنت");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("ما زاد على سعة الشريط يُجمع بعدده من الخادم، والصفحة الأقدم من المهام تُطلب", async () => {
    const bar = barOf({ moving: 1010, wait: 1 }, [[9, "wait"], ...[1, 2, 3, 4, 5, 6].map((n): [number, Carrier] => [n, "moving"])]);
    mockApi(base([], {
      [`GET /projects/${P1}/bar`]: { status: 200, json: bar },
      [`GET /projects/${P1}/tasks`]: [page([task(20)], uid(20)), page([task(19)])],
    }));
    renderAt(HERE);
    const list = await screen.findByRole("list", { name: "المهام بحسب من يحملها" });
    expect(within(list).getByRole("link", { name: "غيرها 1004" })).toHaveAttribute("href", HERE);
    expect(screen.getByRole("region", { name: "شريط المشروع" })).toHaveTextContent("عند غيرك 1010");
    await userEvent.click(screen.getByRole("button", { name: "اعرض مهام أقدم" }));
    expect(await screen.findByRole("link", { name: "مهمة 19" })).toBeInTheDocument();
  });

  it("تعذر الشريط لا يُسقط المهام، ويُعاد طلبه بعد كل تغيير", async () => {
    const t = task(3);
    const { find } = mockApi(base([t], {
      [`GET /projects/${P1}/bar`]: [{ status: 503 }, { status: 200, json: barOf({ done: 1 }, [[3, "done"]]) }],
      [`POST /tasks/${t.id}/status`]: { status: 200, json: full(t) },
    }));
    renderAt(`${HERE}&task=${t.id}`);
    const bar = await screen.findByRole("region", { name: "شريط المشروع" });
    expect(await within(bar).findByRole("alert")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "أغلقها منجزة" }));
    expect(await within(bar).findByRole("link", { name: "مهمة 3 أُغلقت منجزة" })).toBeInTheDocument();
    expect(find(`GET /projects/${P1}/bar`)).toHaveLength(2);
  });

  it("إنشاء مهمة بمنفذها، ثم تكليف غيره، ثم إغلاقها", async () => {
    const made = task(7, { status: "created", title: "قياس الرضا", assigned_at: null });
    const [given, closed] = [{ ...made, status: "assigned" as const, executor: mine }, { ...made, status: "completed" as const, closed_at: "2026-12-22T08:00:00Z" }];
    const reply = (t: Task) => ({ status: 200, json: full(t) });
    const { find } = mockApi(base([], {
      [`GET /projects/${P1}/tasks`]: [page([]), page([made]), page([given]), page([closed])],
      [`POST /projects/${P1}/tasks`]: { status: 201, json: full(made) },
      [`GET /tasks/${made.id}`]: [reply(made), reply(given), reply(closed)],
      [`PATCH /tasks/${made.id}`]: reply(made),
      [`POST /tasks/${made.id}/status`]: [reply(given), reply(closed)],
    }));
    const { container } = renderAt(HERE);
    const user = userEvent.setup();
    expect(await screen.findByText(/أنشئ أول مهمة/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "مهمة جديدة" }));
    await user.type(screen.getByLabelText("العنوان"), "قياس الرضا");
    await user.type(screen.getByLabelText("المطلوب"), "اكتب الفقرة");
    await user.selectOptions(screen.getByLabelText("المنفذ المقترح"), OTHER);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "أنشئ المهمة" }));
    const panel = await screen.findByRole("region", { name: "المهمة المفتوحة" });
    expect(await within(panel).findByRole("heading", { name: "قياس الرضا" })).toHaveFocus();
    expect(find(`POST /projects/${P1}/tasks`)[0]?.body).toEqual({ title: "قياس الرضا", request: "اكتب الفقرة", executor: { kind: "human", user_id: OTHER } });
    await user.selectOptions(within(panel).getByLabelText("من ينفذها؟"), ME);
    await user.click(within(panel).getByRole("button", { name: "كلّفه بها" }));
    expect(await within(panel).findByText("كُلّف المنفذ بالمهمة.")).toBeInTheDocument();
    expect(find(`PATCH /tasks/${made.id}`)[0]?.body).toEqual({ executor: { kind: "human", user_id: ME } });
    await user.click(await within(panel).findByRole("button", { name: "أغلقها منجزة" }));
    expect(await within(panel).findByText("أُغلقت المهمة منجزة.")).toBeInTheDocument();
    expect(find(`POST /tasks/${made.id}/status`).map((c) => c.body)).toEqual([{ to: "assigned" }, { to: "completed" }]);
    await waitFor(() => expect(within(panel).queryByRole("button")).toBeNull());
  });

  it("الإلغاء بتأكيد، ورفض الخادم بسببه يعيد قراءة الحال", async () => {
    const t = task(3);
    const { find } = mockApi(base([t], {
      [`POST /tasks/${t.id}/status`]: { status: 409, json: { detail: { code: "task_transition", message: "لا تنتقل المهمة من حالتها الحالية إلى هذه الحالة" } } },
    }));
    renderAt(`${HERE}&task=${t.id}`);
    const user = userEvent.setup();
    window.confirm = () => false;
    await user.click(await screen.findByRole("button", { name: "ألغِ المهمة" }));
    expect(find(`POST /tasks/${t.id}/status`)).toEqual([]);
    window.confirm = () => true;
    await user.click(screen.getByRole("button", { name: "ألغِ المهمة" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("لا تنتقل المهمة من حالتها الحالية");
    expect(alert).not.toHaveTextContent("task_transition");
    expect(find(`GET /tasks/${t.id}`).length).toBe(2);
  });

  it("المراجع يقرأ ولا يعدل، والمؤرشف لا يُكتب فيه", async () => {
    const t = task(3, { owner_id: OTHER });
    mockApi(base([t], { "GET /auth/session": as("reviewer"), [`GET /projects/${P1}`]: { status: 200, json: view({ my_role: "member" }) } }));
    const first = renderAt(`${HERE}&task=${t.id}`);
    expect(await screen.findByText("التكليف والإغلاق لمالك المهمة أو مالك المشروع.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /مهمة جديدة|أغلقها|إخراج/ })).toBeNull();
    first.unmount();
    mockApi(base([task(3)], { [`GET /projects/${P1}`]: { status: 200, json: view({ status: "archived" }) } }));
    renderAt(`${HERE}&task=${uid(3)}`);
    expect(await screen.findByText(/المشروع مؤرشف/)).toBeInTheDocument();
    await screen.findByText("اكتب الفقرة");
    expect(screen.queryByRole("button", { name: /مهمة جديدة|أغلقها|ألغِ|أخرج/ })).toBeNull();
  });

  it("مهمة من مشروع آخر: رابط إلى مكانها", async () => {
    const t = task(3, { project_id: P2 });
    mockApi(base([], { [`GET /tasks/${t.id}`]: { status: 200, json: full(t) } }));
    renderAt(`${HERE}&task=${t.id}`);
    expect(await screen.findByRole("link", { name: "افتحها فيه" })).toHaveAttribute("href", `/projects?project=${P2}&task=${t.id}`);
  });

  it("إضافة عضو: بحث ببريده كاملاً، ثم اسمه، ثم دوره، بلا قائمة مستخدمين", async () => {
    const third = uid(70);
    const looked = `POST /projects/${P1}/member-lookup`;
    const added = view({ members: [...view().members, { user_id: third, role: "owner", added_at: "2026-12-03T08:00:00Z" }] });
    const { find, calls } = mockApi(base([], {
      [`GET /projects/${P1}`]: [{ status: 200, json: view() }, { status: 200, json: added }],
      [`GET /projects/${P1}/members`]: [names(), names([third, "ليلى حسن"])],
      [looked]: [
        { status: 404, json: { detail: { code: "unknown_person", message: "لا حساب نشطاً بهذا البريد في الجهة" } } },
        { status: 200, json: { user_id: third, name: "ليلى حسن" } },
        { status: 200, json: { user_id: OTHER, name: "عمر خالد" } },
      ],
      [`PUT /projects/${P1}/members/${third}`]: { status: 200, json: added },
    }));
    const { container } = renderAt(HERE);
    const user = userEvent.setup();
    const members = await screen.findByRole("region", { name: "الأعضاء" });
    expect(await within(members).findByText("عمر خالد")).toBeInTheDocument();
    const email = within(members).getByLabelText("أضف عضواً ببريده");
    await user.type(email, "layla@entity.test");
    await user.click(within(members).getByRole("button", { name: "ابحث" }));
    const alert = await within(members).findByRole("alert");
    expect(alert).toHaveTextContent("لا حساب نشطاً بهذا البريد");
    expect(alert).not.toHaveTextContent("unknown_person");
    await user.click(within(members).getByRole("button", { name: "ابحث" }));
    expect(await within(members).findByText("ليلى حسن")).toBeInTheDocument();
    expect(find(`PUT /projects/${P1}/members/${third}`)).toEqual([]); // لا يُضاف أحد قبل أن يُرى اسمه
    expect(await axeViolations(container)).toEqual([]);
    await user.selectOptions(within(members).getByLabelText("دوره"), "owner");
    await user.click(within(members).getByRole("button", { name: "أضفه إلى المشروع" }));
    expect(await within(members).findByText("أُضيف العضو إلى المشروع.")).toBeInTheDocument();
    expect(find(looked)[0]?.body).toEqual({ email: "layla@entity.test" });
    expect(find(`PUT /projects/${P1}/members/${third}`)[0]?.body).toEqual({ role: "owner" });
    expect(await within(members).findByRole("button", { name: "أخرج ليلى حسن من المشروع" })).toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith("/users"))).toBe(false);
    // من هو عضو يُقال إنه عضو، وتغيير البريد يُسقط الاسم السابق
    await user.type(email, "omar@entity.test");
    await user.click(within(members).getByRole("button", { name: "ابحث" }));
    expect(await within(members).findByText(/عضو في المشروع بالفعل/)).toBeInTheDocument();
    expect(within(members).queryByRole("button", { name: /أضفه|ابحث/ })).toBeNull();
    await user.type(email, "x");
    expect(within(members).queryByText(/عضو في المشروع بالفعل/)).toBeNull();
  });

  it("العضو يقرأ الأسماء ولا يضيف، ومن خرج يظهر بمعرّفه لا باسم مخترع", async () => {
    mockApi(base([task(3, { status: "completed", executor: { kind: "human", user_id: uid(80), agent_id: null } })], {
      [`GET /projects/${P1}`]: { status: 200, json: view({ my_role: "member" }) },
    }));
    renderAt(HERE);
    const members = await screen.findByRole("region", { name: "الأعضاء" });
    expect(await within(members).findByText("عمر خالد")).toBeInTheDocument();
    expect(within(members).queryByRole("form")).toBeNull();
    expect((await screen.findByRole("link", { name: "مهمة 3" })).closest("li")).toHaveTextContent(`عضو سابق ${uid(80).slice(0, 8)}`);
  });

  it("تعذر الأسماء لا يُسقط الصفحة، وتُعاد قراءتها؛ والإخراج يرفضه الخادم بسببه", async () => {
    mockApi(base([], {
      [`GET /projects/${P1}/members`]: [{ status: 503 }, names()],
      [`DELETE /projects/${P1}/members/${OTHER}`]: [{ status: 409, json: { detail: { code: "member_has_open_tasks", message: "لهذا العضو مهام مفتوحة. انقلها أو أغلقها قبل إخراجه" } } }, { status: 204 }],
    }));
    renderAt(HERE);
    const user = userEvent.setup();
    const members = await screen.findByRole("region", { name: "الأعضاء" });
    expect(await within(members).findByText(/تعذرت قراءة الأسماء/)).toBeInTheDocument();
    expect(members).toHaveTextContent(`عضو ${OTHER.slice(0, 8)}`);
    await user.click(within(members).getByRole("button", { name: "أعد قراءتها" }));
    const out = await within(members).findByRole("button", { name: "أخرج عمر خالد من المشروع" });
    await user.click(out);
    expect(await within(members).findByRole("alert")).toHaveTextContent("لهذا العضو مهام مفتوحة");
    await user.click(out);
    expect(await within(members).findByText("خرج العضو من المشروع.")).toBeInTheDocument();
  });
});

const row = (t: Task, over: Partial<Project> = {}): MyTask => {
  const { id, name, my_role } = project(over);
  return { task: t, project: { id, name, my_role } };
};
const barRow = (over: Partial<Project> = {}, bar = barOf({ wait: 1, done: 1 }, [[2, "done"], [5, "wait"]])) => {
  const { id, name, my_role } = project(over);
  return { project: { id, name, my_role }, ...bar };
};
const today = (extra: Routes): Routes => ({
  "GET /auth/session": as("criterion_owner"), "GET /cockpit/inbox": NO_INBOX, "GET /projects/bars": page([barRow()]), "GET /tasks/mine": page([]), ...extra,
});

describe("اليوم: المهام", () => {
  withDiwan();

  it("ما كُلّفت به أولاً ثم ما ينتظر تكليفك، وما ينتظر غيرك منفصل، بلا قراءة مشروع مشروع", async () => {
    const made = { status: "created", assigned_at: null } as const;
    const { calls } = mockApi(today({
"GET /projects/bars": page([barRow(), barRow({ id: P2, name: "الثاني", my_role: "member" }, barOf({}))]),
      "GET /tasks/mine": page([
        row(task(7, { ...made, owner_id: OTHER })), row(task(6, { ...made, owner_id: OTHER, executor: mine })),
        row(task(5, made)), row(task(4, { executor: mine }), { id: P2, name: "الثاني" }),
      ]),
    }));
    const { container } = renderAt("/");
    const waiting = await screen.findByRole("region", { name: "ينتظرك" });
    await within(waiting).findByRole("heading", { name: "مهمة 4" });
    const items = within(waiting).getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(items).toEqual(["مهمة 4", "مهمة 5"]);
    const others = screen.getByRole("region", { name: "تنتظر تكليفاً من غيرك" });
    const line = (name: string, where = others) => within(where).getByRole("heading", { name }).closest("li");
    expect(line("مهمة 4", waiting)).toHaveTextContent(/كُلّفت بها .*ضمن مشروع الثاني/);
    expect(within(waiting).getByRole("link", { name: "كلّف بها" })).toHaveAttribute("href", `${HERE}&task=${uid(5)}`);
    expect(line("مهمة 6")).toHaveTextContent("اقتُرحت لتنفذها");
    expect(line("مهمة 7")).toHaveTextContent("أنشأتها وتنتظر تكليف مالكها");
    expect(waiting).not.toHaveTextContent("لم تُقرأ كلها");
    const projects = screen.getByRole("region", { name: "مشاريعك" });
    const bar = await within(projects).findByRole("list", { name: "مهام ملف التقييم بحسب من يحملها" });
    expect(within(bar).getAllByRole("link").map((l) => l.textContent)).toEqual(["مهمة 2 أُغلقت منجزة", "مهمة 5 تنتظرك"]);
    expect(within(projects).getByText("لا مهام فيه بعد.").closest("article")).toHaveTextContent("الثاني");
    expect(projects).not.toHaveTextContent("ولك غيرها");
    expect(calls.map((c) => c.path).filter((p) => /^\/(projects|tasks|users)/.test(p)).sort()).toEqual(["/projects/bars", "/tasks/mine"]);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("تعذر المهام لا يُسقط المشاريع، ولا يُقال إنه لا شيء ينتظر", async () => {
    mockApi(today({ "GET /tasks/mine": { status: 500 } }));
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("لم يكتمل الطلب");
    expect(await screen.findByRole("link", { name: "ملف التقييم" })).toHaveAttribute("href", HERE);
    expect(screen.queryByText(/لا مهمة تنتظرك/)).toBeNull();
  });

  it("قراءة محدودة: بعد السقف يُقال إن هناك بقية", async () => {
    const { find } = mockApi(today({ "GET /tasks/mine": page([row(task(1, { status: "created", assigned_at: null, owner_id: OTHER }))], uid(1)), "GET /projects/bars": page([barRow()], P1) }));
    renderAt("/");
    expect(await screen.findByText("لا مهمة تنتظرك فيما قُرئ.")).toBeInTheDocument();
    expect(screen.getByText(/لم تُقرأ كلها هنا/)).toBeInTheDocument();
    expect(await screen.findByText(/من مشاريعك المفتوحة، ولك غيرها/)).toHaveTextContent("هذه أحدث 1 من مشاريعك");
    expect(find("GET /projects/bars")).toHaveLength(1);
    expect(find("GET /tasks/mine")).toHaveLength(4);
    expect(find("GET /tasks/mine")[1]?.path).toBe(`/tasks/mine?cursor=${uid(1)}`);
  });

  it("الرخصة المنتهية تُقال، وما لا يحتاجها يبقى", async () => {
    mockApi(today({ "GET /projects/bars": EXPIRED, "GET /tasks/mine": EXPIRED }));
    renderAt("/");
    expect((await screen.findAllByRole("alert"))[0]).toHaveTextContent("الرخصة لا تسمح بهذا الآن");
    expect(await screen.findByText("لا قرار ينتظرك.")).toBeInTheDocument();
  });
});
