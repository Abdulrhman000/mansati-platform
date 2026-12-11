-- 0032 (T-104a): محرك الأطر، الإطار كبيانات (C3، S3؛ DS-03.R027، DS-06.R002، DS-06.R003).
--   - frameworks: الإطار برمزه الثابت ونوعه (كل أنواع C3، ومنها zero_bureaucracy).
--   - versions: نسخ مرقمة؛ draft تتغير، و published مقفلة ببصمة SHA-256 لمحتواها. مسودة واحدة على
--     الأكثر لكل إطار؛ التغيير بعد النشر نسخة جديدة. الاسم والمسطرة العامة في النسخة لا في الإطار.
--   - nodes: شجرة بعمق غير محدد هنا (السقف إعداد)، بالرمز داخل النسخة، والأصل بالرمز، والوزن عشري
--     دقيق، والترتيب، ومتطلبات الأدلة ومسطرة البند (jsonb)، وعلم llm_assisted وحالة المراجعة البشرية.
--
-- **المنشور غير قابل للتعديل (02 C3):** محفزات القاعدة ترفض أي تعديل أو حذف لنسخة منشورة أو لعقدها
-- أو إضافة عقدة إليها، ولو تجاوز الكود فحصه؛ وترفض نشر نسخة فيها عقدة مقترحة من نموذج لم يقبلها
-- إنسان (CLAUDE.md §3.2). النشر نفسه تحديث الحالة من draft إلى published، بإنسان (published_by).
-- كـ 0028: مفاتيح مركبة داخل المستأجر، و RLS مفروض، ولا حذف لإطار ولا لنسخة.

CREATE SCHEMA IF NOT EXISTS framework;

CREATE TABLE framework.frameworks (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    code           text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    framework_type text        NOT NULL CHECK (framework_type IN ('award', 'internal_award',
        'star_rating', 'zero_bureaucracy', 'iso_standard', 'methodology', 'custom')),
    created_by     uuid        NOT NULL,
    created_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code)
);

CREATE TABLE framework.versions (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    framework_id   uuid        NOT NULL,
    version_no     integer     NOT NULL CHECK (version_no >= 1),
    status         text        NOT NULL CHECK (status IN ('draft', 'published')),
    origin         text        NOT NULL CHECK (origin IN ('manual', 'xlsx', 'document', 'copy')),
    llm_assisted   boolean     NOT NULL DEFAULT false,
    name_ar        text        NOT NULL CHECK (length(name_ar) BETWEEN 1 AND 300),
    name_en        text        CHECK (length(name_en) <= 300),
    rubric         jsonb,
    source_file_id uuid,
    content_sha256 text        CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    created_by     uuid        NOT NULL,
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    published_by   uuid,
    published_at   timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, framework_id, version_no),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    CHECK ((status = 'published') = (published_by IS NOT NULL)),
    CHECK ((status = 'published') = (published_at IS NOT NULL)),
    CHECK ((status = 'published') = (content_sha256 IS NOT NULL))
);
CREATE UNIQUE INDEX versions_one_draft ON framework.versions (tenant_id, framework_id)
    WHERE status = 'draft';

CREATE TABLE framework.nodes (
    tenant_id       uuid          NOT NULL REFERENCES identity.tenants (id),
    id              uuid          NOT NULL,
    version_id      uuid          NOT NULL,
    code            text          NOT NULL CHECK (code ~ '^[0-9A-Za-z.]{1,20}$'),
    kind            text          NOT NULL CHECK (kind IN ('dimension', 'criterion',
        'subcriterion', 'requirement', 'accelerator', 'outcome')),
    title_ar        text          NOT NULL CHECK (length(title_ar) BETWEEN 1 AND 300),
    title_en        text          CHECK (length(title_en) <= 300),
    parent_code     text,
    weight          numeric(7, 4) NOT NULL CHECK (weight BETWEEN 0 AND 100),
    ordinal         integer       NOT NULL CHECK (ordinal >= 0),
    clause_ref      text          CHECK (length(clause_ref) <= 40),
    results_periods text[]        NOT NULL DEFAULT '{}',
    evidence        jsonb         NOT NULL DEFAULT '[]',
    rubric          jsonb,
    llm_assisted    boolean       NOT NULL DEFAULT false,
    review_status   text          NOT NULL CHECK (review_status IN ('not_required', 'pending',
        'accepted')),
    reviewed_by     uuid,
    reviewed_at     timestamptz,
    created_at      timestamptz   NOT NULL,
    updated_at      timestamptz   NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, version_id, code),
    FOREIGN KEY (tenant_id, version_id) REFERENCES framework.versions (tenant_id, id),
    FOREIGN KEY (tenant_id, version_id, parent_code)
        REFERENCES framework.nodes (tenant_id, version_id, code) DEFERRABLE INITIALLY DEFERRED,
    CHECK (parent_code IS NULL OR parent_code <> code),
    CHECK (llm_assisted OR review_status = 'not_required'),
    CHECK ((review_status = 'accepted') = (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))
);

COMMENT ON TABLE framework.frameworks IS 'إطار مرجعي برمزه ونوعه (C3، الإطار كبيانات).';
COMMENT ON TABLE framework.versions IS 'نسخة إطار: draft تتغير، و published مقفلة ببصمة محتواها.';
COMMENT ON TABLE framework.nodes IS 'عقدة في شجرة نسخة: محور أو معيار أو معيار فرعي أو متطلب أو مسرّع أو نتيجة.';

CREATE FUNCTION framework.guard_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'published' THEN
        RAISE EXCEPTION 'framework version % is published and immutable', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.status = 'published' AND EXISTS (
        SELECT 1 FROM framework.nodes n
        WHERE n.tenant_id = NEW.tenant_id AND n.version_id = NEW.id
          AND n.review_status = 'pending'
    ) THEN
        RAISE EXCEPTION 'framework version % has model-proposed nodes awaiting human review', NEW.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$$;

CREATE FUNCTION framework.guard_node() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    row_version uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.version_id ELSE NEW.version_id END;
    row_tenant  uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.tenant_id ELSE NEW.tenant_id END;
BEGIN
    IF EXISTS (
        SELECT 1 FROM framework.versions v
        WHERE v.tenant_id = row_tenant AND v.id = row_version AND v.status = 'published'
    ) THEN
        RAISE EXCEPTION 'framework version % is published and immutable', row_version
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER versions_immutable BEFORE UPDATE OR DELETE ON framework.versions
    FOR EACH ROW EXECUTE FUNCTION framework.guard_version();
CREATE TRIGGER nodes_immutable BEFORE INSERT OR UPDATE OR DELETE ON framework.nodes
    FOR EACH ROW EXECUTE FUNCTION framework.guard_node();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['frameworks', 'versions', 'nodes'] LOOP
        EXECUTE format('ALTER TABLE framework.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE framework.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON framework.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON framework.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON framework.%I TO mansati_app', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA framework TO mansati_app;
GRANT UPDATE (status, origin, llm_assisted, name_ar, name_en, rubric, source_file_id,
              content_sha256, updated_at, published_by, published_at)
    ON framework.versions TO mansati_app;
GRANT UPDATE (kind, title_ar, title_en, parent_code, weight, ordinal, clause_ref, results_periods,
              evidence, rubric, review_status, reviewed_by, reviewed_at, updated_at)
    ON framework.nodes TO mansati_app;
GRANT DELETE ON framework.nodes TO mansati_app;
