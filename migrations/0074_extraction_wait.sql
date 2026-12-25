-- 0074 (T-214-cont، A8؛ Q-352): حالة استخراج إطار من وثيقة، وانتظاره النموذج.
--   - framework.extractions: صف لكل طلب، معرّفه مهمته الأولى. ``waiting`` يحمل نص الوثيقة مشفراً مرة
--     واحدة، فلا تنسخه كل إعادة إدراج في حمولة مهمة، ويُمحى حين ينتهي الانتظار.
--   - استخراج مفتوح واحد لكل إطار: طلب أحدث يحل محل سابقه.

CREATE TABLE framework.extractions (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    id           uuid        NOT NULL,
    seq          bigint      GENERATED ALWAYS AS IDENTITY,
    framework_id uuid        NOT NULL,
    file_id      uuid        NOT NULL,
    status       text        NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'waiting', 'extracted', 'failed', 'superseded')),
    code         text        CHECK (code ~ '^[a-z0-9_]{1,60}$'),
    text_enc     bytea,
    retry_at     timestamptz,
    created_at   timestamptz NOT NULL,
    updated_at   timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    CHECK ((status = 'waiting') = (text_enc IS NOT NULL)),
    CHECK ((status = 'waiting') = (retry_at IS NOT NULL)),
    CHECK ((status = 'failed') = (code IS NOT NULL))
);
CREATE UNIQUE INDEX extractions_one_open ON framework.extractions (tenant_id, framework_id)
    WHERE status IN ('queued', 'waiting');
CREATE INDEX extractions_by_framework ON framework.extractions (tenant_id, framework_id, seq);
COMMENT ON TABLE framework.extractions IS
    'حالة استخراج إطار من وثيقة؛ نص الوثيقة مشفر وقت انتظار النموذج وحده.';

ALTER TABLE framework.extractions ENABLE ROW LEVEL SECURITY;
ALTER TABLE framework.extractions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON framework.extractions
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON framework.extractions FROM PUBLIC;
GRANT SELECT, INSERT ON framework.extractions TO mansati_app;
GRANT UPDATE (status, code, text_enc, retry_at, updated_at) ON framework.extractions TO mansati_app;

-- كما في 0073، ومعها ملف طلب الاستخراج: الاحتفاظ لا يحذف ملفاً يشير إليه.
CREATE OR REPLACE FUNCTION audit.retention_drop_files(p_run uuid, p_files uuid[], p_now timestamptz)
    RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, audit AS $$
DECLARE
    tenant uuid := identity.current_tenant();
    family uuid[];
    gone   text[];
BEGIN
    WITH RECURSIVE f AS (
        SELECT unnest(p_files) AS id
        UNION SELECT c.id FROM integration.imported_files c JOIN f ON c.parent_id = f.id
         WHERE c.tenant_id = tenant
    ) SELECT array_agg(f.id) INTO family FROM f WHERE f.id IS NOT NULL;
    LOOP
        WITH removed AS (
            DELETE FROM integration.imported_files x
             WHERE x.tenant_id = tenant AND x.id = ANY (family)
               AND NOT EXISTS (SELECT 1 FROM integration.imported_files c
                                WHERE c.tenant_id = tenant AND c.parent_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM evidence.items i
                                WHERE i.tenant_id = tenant AND i.file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM framework.versions v
                                WHERE v.tenant_id = tenant AND v.source_file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM framework.extractions e
                                WHERE e.tenant_id = tenant AND e.file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM zero_bureaucracy.procedure_versions v
                                WHERE v.tenant_id = tenant AND v.source_file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM zero_bureaucracy.ruleset_imports v
                                WHERE v.tenant_id = tenant AND v.file_id = x.id)
               AND NOT EXISTS (
                    SELECT 1 FROM (
                        SELECT o.source_file_id FROM organization.units o WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.unit_links o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.mandates o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.people o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.positions o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.sops o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.sop_steps o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.raci_assignments o
                         WHERE o.tenant_id = tenant
                    ) s WHERE s.source_file_id = x.id)
            RETURNING x.sha256
        ) SELECT array_agg(r.sha256) INTO gone FROM removed r;
        EXIT WHEN gone IS NULL;
        INSERT INTO audit.retention_files (tenant_id, sha256, run_id, queued_at)
        SELECT DISTINCT tenant, g.sha, p_run, p_now FROM unnest(gone) AS g(sha)
        ON CONFLICT DO NOTHING;
    END LOOP;
END
$$;
