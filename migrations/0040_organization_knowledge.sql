-- 0040 (T-103): المعرفة المؤسسية (C2: executive_persona و lexicon_entry و lesson؛ DS-02.R007، DS-05.R005).
--   - صف لكل **نسخة** من مدخل: التعديل نسخة جديدة pending، ولا تسري إلا باعتماد إنسان غير محررها
--     (القيد decided_by <> created_by). المعتمد يبقى سارياً حتى تُعتمد نسخة أحدث (superseded) أو يُسحب
--     (retired). نسخة معتمدة واحدة ونسخة معلقة واحدة لكل مدخل.
--   - المحتوى JSON مشفر (0005): الملف القيادي بيانات شخصية، والدرس يحمل أسباب تعثر وملاحظات مقيمين.
--   - المدخل entry_id للملف القيادي هو الشخص نفسه (organization.people)؛ و unit_id وحدة الدرس لنطاق
--     الإدارة. approval_source: من وافق على الملف القيادي، صاحبه أو مكتبه (DS-05.R005).
--   - لا حذف ولا تعديل محتوى: دور التطبيق يحدّث حقول القرار وحدها، والمحفز يمنع انتقالاً غير مسموح.

CREATE TABLE organization.knowledge_versions (
    tenant_id       uuid        NOT NULL REFERENCES identity.tenants (id),
    id              uuid        NOT NULL,
    kind            text        NOT NULL CHECK (kind IN ('lexicon', 'lesson', 'persona')),
    entry_id        uuid        NOT NULL,
    version         integer     NOT NULL CHECK (version >= 1),
    status          text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'superseded', 'retired')),
    person_id       uuid,
    unit_id         uuid,
    content_enc     bytea       NOT NULL,
    created_by      uuid        NOT NULL,
    created_at      timestamptz NOT NULL,
    decided_by      uuid,
    decided_at      timestamptz,
    approval_source text        CHECK (approval_source IN ('owner', 'office')),
    reason_enc      bytea,
    closed_by       uuid,
    closed_at       timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, kind, entry_id, version),
    FOREIGN KEY (tenant_id, person_id) REFERENCES organization.people (tenant_id, id),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id),
    CHECK ((kind = 'persona') = (person_id IS NOT NULL)),
    CHECK (person_id IS NULL OR person_id = entry_id),
    CHECK (unit_id IS NULL OR kind = 'lesson'),
    CHECK (decided_by <> created_by),
    CHECK ((decided_by IS NULL) = (decided_at IS NULL)),
    CHECK ((closed_by IS NULL) = (closed_at IS NULL)),
    CHECK (status NOT IN ('approved', 'rejected', 'retired') OR decided_by IS NOT NULL),
    CHECK ((status IN ('superseded', 'retired')) = (closed_by IS NOT NULL)),
    CHECK ((status IN ('rejected', 'retired')) = (reason_enc IS NOT NULL)),
    CHECK (approval_source IS NULL OR kind = 'persona'),
    CHECK (kind <> 'persona' OR status NOT IN ('approved', 'retired')
           OR approval_source IS NOT NULL)
);
CREATE UNIQUE INDEX knowledge_one_approved ON organization.knowledge_versions
    (tenant_id, kind, entry_id) WHERE status = 'approved';
CREATE UNIQUE INDEX knowledge_one_pending ON organization.knowledge_versions
    (tenant_id, kind, entry_id) WHERE status = 'pending';
CREATE INDEX knowledge_listing ON organization.knowledge_versions
    (tenant_id, kind, status, created_at, id);

COMMENT ON TABLE organization.knowledge_versions IS
    'نسخ القاموس المؤسسي والدروس المستفادة والملفات القيادية (C2)، يعتمدها إنسان غير محررها.';

CREATE FUNCTION organization.knowledge_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT ((OLD.status = 'pending' AND NEW.status IN ('approved', 'rejected', 'superseded'))
            OR (OLD.status = 'approved' AND NEW.status IN ('superseded', 'retired'))) THEN
        RAISE EXCEPTION 'knowledge transition % to % is not allowed', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.decided_by IS NOT NULL AND (OLD.decided_by, OLD.decided_at, OLD.approval_source)
            IS DISTINCT FROM (NEW.decided_by, NEW.decided_at, NEW.approval_source) THEN
        RAISE EXCEPTION 'the recorded decision does not change' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER knowledge_transition BEFORE UPDATE ON organization.knowledge_versions
    FOR EACH ROW EXECUTE FUNCTION organization.knowledge_transition();

ALTER TABLE organization.knowledge_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization.knowledge_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON organization.knowledge_versions
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON organization.knowledge_versions FROM PUBLIC;
GRANT SELECT ON organization.knowledge_versions TO mansati_app;
GRANT INSERT (tenant_id, id, kind, entry_id, version, person_id, unit_id, content_enc, created_by,
              created_at) ON organization.knowledge_versions TO mansati_app;
GRANT UPDATE (status, decided_by, decided_at, approval_source, reason_enc, closed_by, closed_at)
    ON organization.knowledge_versions TO mansati_app;
