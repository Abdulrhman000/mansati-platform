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
