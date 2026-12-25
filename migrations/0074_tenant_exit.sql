-- 0074 في هذا الفرع (الرقم المخصص 0076؛ يعيد المعماري الترقيم عند الدمج): خروج الجهة
-- (T-213-cont، C12؛ ADR-005، DS-11.R005).
--   - audit.tenant_exits: طلب تصدير الجهة أو حذفها، يعتمده غير من طلبه. يبقى بعد حذف الجهة بشهادته.
-- لا دالة حذف هنا ولا صلاحية DELETE لدور التطبيق: الحذف أمر مشغّل بدور المالك وحده.

CREATE TABLE audit.tenant_exits (
    tenant_id       uuid        NOT NULL REFERENCES identity.tenants (id),
    id              uuid        NOT NULL,
    order_seq       bigint      GENERATED ALWAYS AS IDENTITY,
    kind            text        NOT NULL CHECK (kind IN ('export', 'deletion')),
    status          text        NOT NULL
        CHECK (status IN ('requested', 'approved', 'withdrawn', 'erased', 'done')),
    reason_ar       text        NOT NULL CHECK (length(reason_ar) BETWEEN 1 AND 500),
    -- تنازل مكتوب عن التصدير: مرجع وثيقته. بلا تنازل يلزم تصدير مفحوص لم يتغير ما بعده.
    waiver_ar       text        CHECK (length(waiver_ar) BETWEEN 1 AND 500),
    requested_by    uuid        NOT NULL,
    requested_at    timestamptz NOT NULL,
    approved_by     uuid,
    approved_at     timestamptz,
    withdrawn_by    uuid,
    finished_at     timestamptz,
    result          jsonb       CHECK (jsonb_typeof(result) = 'object'),
    certificate     text,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    CHECK (approved_by <> requested_by),
    CHECK (num_nonnulls(approved_by, approved_at) IN (0, 2)),
    CHECK (status NOT IN ('approved', 'erased', 'done') OR approved_by IS NOT NULL),
    CHECK (status <> 'requested' OR approved_by IS NULL),
    CHECK ((status = 'withdrawn') = (withdrawn_by IS NOT NULL)),
    CHECK ((status IN ('done', 'withdrawn')) = (finished_at IS NOT NULL)),
    CHECK ((status IN ('erased', 'done')) = (result IS NOT NULL)),
    CHECK (kind = 'deletion' OR (waiver_ar IS NULL AND certificate IS NULL AND status <> 'erased')),
    CHECK (kind = 'export' OR (status = 'done') = (certificate IS NOT NULL))
);
CREATE UNIQUE INDEX tenant_exit_one_open ON audit.tenant_exits (tenant_id, kind)
    WHERE status IN ('requested', 'approved', 'erased');

COMMENT ON TABLE audit.tenant_exits IS
    'طلب تصدير الجهة أو حذفها باعتماد شخص ثان (C12). erased: زالت الصفوف ولم تصدر الشهادة بعد.';

CREATE FUNCTION audit.tenant_exit_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'requested' THEN
            RAISE EXCEPTION 'an exit starts as a request' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'an exit record is never removed' USING ERRCODE = 'check_violation';
    END IF;
    IF (OLD.kind, OLD.status, NEW.status) NOT IN (
            ('export', 'requested', 'approved'), ('export', 'requested', 'withdrawn'),
            ('export', 'approved', 'withdrawn'), ('export', 'approved', 'done'),
            ('deletion', 'requested', 'approved'), ('deletion', 'requested', 'withdrawn'),
            ('deletion', 'approved', 'withdrawn'), ('deletion', 'approved', 'erased'),
            ('deletion', 'erased', 'erased'), ('deletion', 'erased', 'done'))
        OR (OLD.tenant_id, OLD.id, OLD.kind, OLD.reason_ar, OLD.waiver_ar, OLD.requested_by,
            OLD.requested_at) IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.kind, NEW.reason_ar,
            NEW.waiver_ar, NEW.requested_by, NEW.requested_at)
        OR (OLD.approved_by IS NOT NULL AND (OLD.approved_by, OLD.approved_at)
            IS DISTINCT FROM (NEW.approved_by, NEW.approved_at)) THEN
        RAISE EXCEPTION 'this change to an exit is not allowed' USING ERRCODE = 'check_violation';
    END IF;
    -- حال ما بعد الحذف يكتبه أمر المشغّل وحده، لا دور التطبيق.
    IF NEW.kind = 'deletion' AND NEW.status IN ('erased', 'done')
            AND row_security_active('audit.tenant_exits'::regclass) THEN
        RAISE EXCEPTION 'only the operator records an erasure' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER tenant_exit_guard BEFORE INSERT OR UPDATE OR DELETE ON audit.tenant_exits
    FOR EACH ROW EXECUTE FUNCTION audit.tenant_exit_guard();
REVOKE ALL ON FUNCTION audit.tenant_exit_guard() FROM PUBLIC;

ALTER TABLE audit.tenant_exits ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.tenant_exits FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.tenant_exits
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
GRANT SELECT, INSERT ON audit.tenant_exits TO mansati_app;
-- certificate لا تُمنح: يكتبها أمر الحذف بدور المالك.
GRANT UPDATE (status, approved_by, approved_at, withdrawn_by, finished_at, result)
    ON audit.tenant_exits TO mansati_app;
