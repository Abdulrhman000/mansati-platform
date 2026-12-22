-- 0046 (T-105-cont2): وزن بمصدره أو بلا وزن، وحالة تطبيق بنود أيزو (C3؛ DS-06.R002، DS-06.R003، DS-03.R027؛ Q-290).
--   - framework.nodes.weight يقبل NULL: المصدر لم ينشر وزناً (ليس صفراً). و weight_source موضع الوزن في
--     مصدره {reference_id, edition, page}؛ NULL لوزن أدخله المستأجر أو نُشر قبل هذه الهجرة. لا تعبئة ولا
--     تغيير في النسخ المنشورة: تبقى بأوزانها وبصمتها، والتصحيح نسخة جديدة.
--   - evidence.carry_suspends: إضافة مصدر الوزن أو حذف الوزن لا يوقف احتساب الدليل، كتغير الوزن (0044).
--   - framework.clause_statuses: حالة تطبيق بند في معيار أيزو كما حكم بها إنسان. إلحاقي: الأحدث هو الحالي،
--     وما قبله تاريخ. لا يدخل حساب التغطية ولا يحل محل الدليل.

ALTER TABLE framework.nodes ALTER COLUMN weight DROP NOT NULL;
ALTER TABLE framework.nodes ADD COLUMN weight_source jsonb;
ALTER TABLE framework.nodes ADD CONSTRAINT nodes_weight_source CHECK (
    weight_source IS NULL OR (
        weight IS NOT NULL
        AND coalesce(weight_source ->> 'reference_id' ~ '^[a-z0-9][a-z0-9.-]{0,59}$', false)
        AND coalesce(length(weight_source ->> 'edition') BETWEEN 1 AND 60, false)
        AND coalesce(weight_source ->> 'page' ~ '^[1-9][0-9]{0,3}$', false)));
GRANT UPDATE (weight_source) ON framework.nodes TO mansati_app;
COMMENT ON COLUMN framework.nodes.weight IS 'وزن البند بين إخوته؛ NULL: لم ينشر المصدر وزناً.';
COMMENT ON COLUMN framework.nodes.weight_source IS 'المرجع والإصدار والصفحة التي نُشر فيها الوزن.';

CREATE OR REPLACE FUNCTION evidence.carry_suspends(t uuid, outcome text, fields text[], old_node uuid,
                                                   new_node uuid) RETURNS boolean
    LANGUAGE sql STABLE AS $$
    SELECT outcome = 'changed' AND (
        NOT fields <@ ARRAY['weight', 'weight_source', 'evidence']
        OR ('evidence' = ANY(fields) AND coalesce((
            SELECT evidence.requirements_unweighted(a.evidence)
                   IS DISTINCT FROM evidence.requirements_unweighted(b.evidence)
            FROM framework.nodes a JOIN framework.nodes b ON b.tenant_id = a.tenant_id
            WHERE a.tenant_id = t AND a.id = old_node AND b.id = new_node), true)))
$$;

CREATE TABLE framework.clause_statuses (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    id           uuid        NOT NULL,
    seq          bigint      GENERATED ALWAYS AS IDENTITY,
    framework_id uuid        NOT NULL,
    version_id   uuid        NOT NULL,
    node_code    text        NOT NULL,
    status       text        NOT NULL CHECK (status IN ('applied', 'partial', 'not_applied',
        'not_applicable')),
    reason       text        CHECK (length(btrim(reason)) BETWEEN 1 AND 2000),
    set_by       uuid        NOT NULL,
    set_at       timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, version_id, node_code)
        REFERENCES framework.nodes (tenant_id, version_id, code),
    CONSTRAINT clause_not_applicable_reason
        CHECK (status <> 'not_applicable' OR reason IS NOT NULL)
);
CREATE INDEX clause_statuses_latest
    ON framework.clause_statuses (tenant_id, framework_id, node_code, seq DESC);
COMMENT ON TABLE framework.clause_statuses IS
    'حالة تطبيق بند أيزو بحكم إنسان (إلحاقي، الأحدث هو الحالي)؛ لا تحل محل تغطية الأدلة.';

CREATE FUNCTION framework.guard_clause_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM framework.versions v
        JOIN framework.frameworks f ON f.tenant_id = v.tenant_id AND f.id = v.framework_id
        WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.version_id
          AND f.id = NEW.framework_id AND f.framework_type = 'iso_standard'
          AND v.status = 'published'
    ) THEN
        RAISE EXCEPTION 'clause status needs a published iso_standard version'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER clause_statuses_guard BEFORE INSERT ON framework.clause_statuses
    FOR EACH ROW EXECUTE FUNCTION framework.guard_clause_status();

ALTER TABLE framework.clause_statuses ENABLE ROW LEVEL SECURITY;
ALTER TABLE framework.clause_statuses FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON framework.clause_statuses
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON framework.clause_statuses FROM PUBLIC;
GRANT SELECT, INSERT ON framework.clause_statuses TO mansati_app;
