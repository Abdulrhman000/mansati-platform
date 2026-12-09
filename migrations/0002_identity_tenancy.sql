-- 0002: المستأجرون والمستخدمون والأدوار، والعزل بين المستأجرين بـ Row Level Security (C1، T-006a).
--
-- العزل في القاعدة لا في التطبيق وحده: كل جدول فيه tenant_id، وسياسة RLS (مع FORCE) تقصر القراءة
-- والكتابة على المستأجر في الإعداد app.tenant_id للمعاملة الحالية (app/shared/tenancy.py).
-- الإعداد غير مضبوط ← لا صفوف ولا كتابة (فشل مغلق). دور التطبيق ليس مالكاً ولا BYPASSRLS.

CREATE SCHEMA IF NOT EXISTS identity;

-- المستأجر الحالي من إعداد المعاملة. NULL إن لم يُضبط، فلا تطابق أي سياسة.
CREATE FUNCTION identity.current_tenant() RETURNS uuid
    LANGUAGE sql STABLE
AS $$
    SELECT nullif(current_setting('app.tenant_id', true), '')::uuid
$$;

CREATE TABLE identity.tenants (
    id         uuid        PRIMARY KEY,
    slug       text        NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
    name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE identity.users (
    tenant_id     uuid        NOT NULL REFERENCES identity.tenants (id),
    id            uuid        NOT NULL,
    email         text        NOT NULL CHECK (email = lower(email) AND length(email) BETWEEN 3 AND 254),
    display_name  text        NOT NULL CHECK (length(display_name) BETWEEN 1 AND 200),
    password_hash text        NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    status        text        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, email)
);

-- الأدوار الأربعة (ADR-003 §4) بنطاق: المستأجر كاملاً، أو معيار مسند (scope_kind = 'criterion').
CREATE TABLE identity.role_assignments (
    tenant_id  uuid        NOT NULL,
    user_id    uuid        NOT NULL,
    role       text        NOT NULL
        CHECK (role IN ('system_admin', 'criterion_owner', 'evidence_contributor', 'reviewer')),
    scope_kind text        NOT NULL CHECK (scope_kind IN ('tenant', 'criterion')),
    scope_id   text        NOT NULL DEFAULT '',
    granted_by uuid        NOT NULL,
    granted_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, user_id, role, scope_kind, scope_id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id),
    CHECK ((scope_kind = 'tenant' AND scope_id = '') OR (scope_kind = 'criterion' AND scope_id <> '')),
    CHECK (role <> 'system_admin' OR scope_kind = 'tenant')
);

ALTER TABLE identity.tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.tenants FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.tenants
    USING (id = identity.current_tenant())
    WITH CHECK (id = identity.current_tenant());

ALTER TABLE identity.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.users FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.users
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

ALTER TABLE identity.role_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.role_assignments FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.role_assignments
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- سجل التدقيق (0001) يُعزل بالطريقة نفسها: لا يقرأ مستأجر سلسلة غيره ولا يكتب فيها.
ALTER TABLE audit.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.events
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- الصلاحيات: لا حذف في V1.0 (إخفاء هوية المستخدم يأتي مع C12)، والتعديل على الأعمدة المسموحة فقط.
REVOKE ALL ON SCHEMA identity FROM PUBLIC;
GRANT USAGE ON SCHEMA identity TO mansati_app;
REVOKE ALL ON ALL TABLES IN SCHEMA identity FROM PUBLIC;
GRANT SELECT, INSERT ON identity.tenants TO mansati_app;
GRANT SELECT, INSERT ON identity.users TO mansati_app;
GRANT UPDATE (display_name, status, password_hash) ON identity.users TO mansati_app;
GRANT SELECT, INSERT, DELETE ON identity.role_assignments TO mansati_app;
REVOKE ALL ON FUNCTION identity.current_tenant() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity.current_tenant() TO mansati_app;
