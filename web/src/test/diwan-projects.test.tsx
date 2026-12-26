import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import projectSchema from "../../../docs/architecture/03-data-contracts/project.schema.json?raw";
import taskSchema from "../../../docs/architecture/03-data-contracts/task.schema.json?raw";
import type { Project, ProjectView, Task, TaskView } from "../api/work";
import { ROLE_IN } from "../diwan/Projects";
import { TASK_STATUS } from "../diwan/tasks";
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
const full = (t: Task): TaskView => ({ ...t, request: "اكتب الفقرة", goal: null });
const page = (items: unknown[], next_cursor: string | null = null) => ({ status: 200, json: { items, next_cursor } });
const mine = { kind: "human", user_id: ME, agent_id: null } as const;
const EXPIRED = { status: 403, json: { detail: { code: "license_expired", message: "انتهت الرخصة ومهلة السماح" } } };
const NO_INBOX = { status: 200, json: { groups: [], shown_per_group: 20, not_covered_ar: [] } };

const base = (tasks: Task[], extra: Routes = {}): Routes => ({
  "GET /auth/session": as("criterion_owner"),
  [`GET /projects/${P1}`]: { status: 200, json: view() },
  [`GET /projects/${P1}/tasks`]: page(tasks),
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
      task(5, { status: "created", owner_id: OTHER }), task(4, { executor: mine }), task(3),
      task(2, { status: "completed" }), task(1, { status: "cancelled" }), task(6, { executor: { kind: "agent", user_id: null, agent_id: uid(99) } }),
    ], { [`GET /projects/${P1}/sources`]: { status: 200, json: { items: [{ source_id: uid(50), name: "مجلد الجودة" }] } } }));
    const { container } = renderAt(HERE);
    const bar = await screen.findByRole("list", { name: "المهام بحسب من يحملها" });
    expect(within(bar).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "مهمة 2 أُغلقت منجزة", "مهمة 6 عند غيرك", "مهمة 3 عند غيرك", "مهمة 4 تنتظرك", "مهمة 5 لم يُكلَّف بها",
    ]);
    const tasks = screen.getByRole("region", { name: "المهام" });
    expect(within(tasks).getByText("أُلغيت")).toBeInTheDocument();
    expect(within(tasks).getByRole("link", { name: "مهمة 6" }).closest("li")).toHaveTextContent("المنفذ: وكيل");
    expect(await screen.findByText("مجلد الجودة")).toBeInTheDocument();
    expect(screen.queryByText(/يعمل الآن|تشغيل/)).toBeNull();
    // القارئ ليس مدير النظام: لا اسم يُخترع، ولا نموذج إضافة لا يعمل.
    expect(screen.getByRole("region", { name: "الأعضاء" })).toHaveTextContent(`عضو ${OTHER.slice(0, 8)}`);
    expect(screen.queryByRole("form", { name: "إضافة عضو" })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("ما زاد على سعة الشريط يُجمع، وما ينتظر القارئ لا يسقط، والصفحة الأقدم تُطلب", async () => {
    const many = Array.from({ length: 10 }, (_, i) => task(20 - i));
    mockApi(base([], { [`GET /projects/${P1}/tasks`]: [page([...many, task(9, { executor: mine })], uid(9)), page([task(1)])] }));
    renderAt(HERE);
    const bar = await screen.findByRole("list", { name: "المهام بحسب من يحملها" });
    expect(within(bar).getByRole("link", { name: "مهمة 9 تنتظرك" })).toBeInTheDocument();
    expect(within(bar).getByRole("link", { name: "غيرها 4" })).toBeInTheDocument();
    expect(screen.getByText(/في أحدث/)).toHaveTextContent("في أحدث 11 مهمة");
    await userEvent.click(screen.getByRole("button", { name: "اعرض مهام أقدم" }));
    expect(await screen.findByRole("link", { name: "مهمة 1" })).toBeInTheDocument();
    expect(screen.queryByText(/في أحدث/)).toBeNull();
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
    await user.selectOptions(screen.getByLabelText("المنفذ"), OTHER);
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

  it("الأعضاء لمن يقرأ القائمة: أسماء، وإضافة، وإخراج يرفضه الخادم بسببه", async () => {
    const third = { ...USER, id: uid(70), display_name: "ليلى حسن" };
    const { find } = mockApi(base([], {
      "GET /auth/session": as("criterion_owner", "system_admin"),
      "GET /users": { status: 200, json: [USER, third, { ...USER, id: uid(71), display_name: "معطل", status: "disabled" }] },
      [`PUT /projects/${P1}/members/${third.id}`]: { status: 200, json: view() },
      [`DELETE /projects/${P1}/members/${OTHER}`]: [{ status: 409, json: { detail: { code: "member_has_open_tasks", message: "لهذا العضو مهام مفتوحة. انقلها أو أغلقها قبل إخراجه" } } }, { status: 204 }],
    }));
    renderAt(HERE);
    const user = userEvent.setup();
    const members = await screen.findByRole("region", { name: "الأعضاء" });
    expect(await within(members).findByText("عمر خالد")).toBeInTheDocument();
    const pick = within(members).getByLabelText("أضف عضواً");
    expect(within(pick).getAllByRole("option").map((o) => o.textContent)).toEqual(["اختر الشخص", "ليلى حسن"]);
    await user.selectOptions(pick, third.id);
    await user.selectOptions(within(members).getByLabelText("دوره"), "owner");
    await user.click(within(members).getByRole("button", { name: "أضف إلى المشروع" }));
    expect(await within(members).findByText("أُضيف العضو إلى المشروع.")).toBeInTheDocument();
    expect(find(`PUT /projects/${P1}/members/${third.id}`)[0]?.body).toEqual({ role: "owner" });
    const out = within(members).getByRole("button", { name: "أخرج عمر خالد من المشروع" });
    await user.click(out);
    expect(await within(members).findByRole("alert")).toHaveTextContent("لهذا العضو مهام مفتوحة");
    await user.click(out);
    expect(await within(members).findByText("خرج العضو من المشروع.")).toBeInTheDocument();
  });
});

describe("اليوم: المهام", () => {
  withDiwan();

  it("ما كُلّفت به أولاً ثم ما ينتظر التكليف، بلا ما عند غيرك، ثم المشاريع بأشرطتها", async () => {
    mockApi({
      "GET /auth/session": as("criterion_owner"), "GET /cockpit/inbox": NO_INBOX, "GET /projects": page([project(), project({ id: P2, status: "archived" })]),
      [`GET /projects/${P1}/tasks`]: page([task(5, { status: "created", assigned_at: null }), task(4, { executor: mine }), task(3)]),
    });
    const { container } = renderAt("/");
    const waiting = await screen.findByRole("region", { name: "ينتظرك" });
    await within(waiting).findByRole("heading", { name: "مهمة 4" });
    expect(within(waiting).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["مهمة 4", "مهمة 5"]);
    expect(within(waiting).getByRole("link", { name: "كلّف بها" })).toHaveAttribute("href", `${HERE}&task=${uid(5)}`);
    expect(waiting).not.toHaveTextContent("لم تُقرأ كل مهامك");
    expect(screen.getByRole("list", { name: "مهام ملف التقييم بحسب من يحملها" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("مشروع تعذرت قراءته لا يُسقط الشاشة، ولا تقول إنه لا شيء ينتظر", async () => {
    mockApi({
      "GET /auth/session": as("criterion_owner"), "GET /cockpit/inbox": NO_INBOX, "GET /projects": page([project(), project({ id: P2, name: "الثاني" })]),
      [`GET /projects/${P1}/tasks`]: { status: 500 }, [`GET /projects/${P2}/tasks`]: page([task(1, { status: "cancelled" })]),
    });
    renderAt("/");
    expect(await screen.findByText(/تعذرت قراءة مهامه/)).toBeInTheDocument();
    expect(screen.getByText("لا مهمة تنتظرك فيما قُرئ.")).toBeInTheDocument();
    expect(screen.getByText(/لم تُقرأ كل مهامك هنا/)).toBeInTheDocument();
    expect(screen.getByText("لا مهام فيه بعد.")).toBeInTheDocument();
  });

  it("قراءة محدودة: بعد السقف يُقال إن هناك بقية", async () => {
    const { find } = mockApi({
      "GET /auth/session": as("criterion_owner"), "GET /cockpit/inbox": NO_INBOX, "GET /projects": page([project()]),
      [`GET /projects/${P1}/tasks`]: page([task(1)], uid(1)),
    });
    renderAt("/");
    expect(await screen.findByText(/لم تُقرأ كل مهامك هنا/)).toBeInTheDocument();
    expect(find(`GET /projects/${P1}/tasks`)).toHaveLength(4);
  });

  it("رفض قراءة المشاريع والرخصة المنتهية يُقالان", async () => {
    mockApi({ "GET /auth/session": as("criterion_owner"), "GET /cockpit/inbox": NO_INBOX, "GET /projects": EXPIRED });
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("الرخصة لا تسمح بهذا الآن");
    expect(await screen.findByText("لا قرار ينتظرك.")).toBeInTheDocument();
    expect(screen.getByText("تظهر حين تكتمل القراءة.")).toBeInTheDocument();
  });
});
