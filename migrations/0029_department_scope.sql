-- 0029 (T-102a): نطاق الإدارة في منح الأدوار (C21، Q-180، Q-240؛ DS-02.R001 البندان 1 و 4).
-- scope_kind = 'department' ومعرّفه معرّف وحدة تنظيمية (organization.units.id)، فتغطي المنحة موارد
-- الوحدة وما تحتها. لا مفتاح أجنبي بين السياقين (identity و organization): القرار يقرأ مسار الوحدة من
-- الرسم وقت الطلب، فمنحة على وحدة غير موجودة لا تغطي شيئاً (فشل مغلق).
-- مدير النظام يبقى بنطاق المستأجر وحده (القيد القائم من 0002 لم يتغير).

DO $$
DECLARE
    c record;
BEGIN
    FOR c IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'identity.role_assignments'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%scope_kind%'
          AND pg_get_constraintdef(oid) NOT LIKE '%system_admin%'
    LOOP
        EXECUTE format('ALTER TABLE identity.role_assignments DROP CONSTRAINT %I', c.conname);
    END LOOP;
END
$$;

ALTER TABLE identity.role_assignments
    ADD CONSTRAINT role_assignments_scope_kind
        CHECK (scope_kind IN ('tenant', 'criterion', 'department')),
    ADD CONSTRAINT role_assignments_scope_id CHECK (
        (scope_kind = 'tenant' AND scope_id = '')
        OR (scope_kind = 'criterion' AND scope_id <> '')
        OR (scope_kind = 'department' AND scope_id ~
            '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
    );
