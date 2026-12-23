-- 0054 (T-201): خط الأساس لتصفير البيروقراطية (C25، T-200 ZB-1؛ DS-04.R002، DS-04.R003، DS-04.R004).
--   - procedures: الإجراء برقمه. الرقم مشترك مع دليل الإجراء (organization.sops): إن حمل الهيكل دليلاً
--     بالرقم نفسه فالصف مربوط به (sop_id)، ولا يُنسخ هنا عنوانه ولا وحدته ولا أسماء خطواته. وإلا فالإجراء
--     بلا دليل، وعنوانه ووحدته هنا.
--   - procedure_versions: مسودة واحدة تُعدَّل، ثم نسخة مجمّدة لا تتغير. القياس اللاحق نسخة جديدة. عند
--     التجميد وحده تُحفظ صورة العنوان والوحدة وأسماء الخطوات كما كانت، لأن الدليل يتغير بعدها.
--     من يجمّد غير كل من حرر (editors).
--   - procedure_steps: النوع والمستندات والموافقات والبيانات المطلوبة ومصدرها. NULL: لم يُحصر بعد، والقائمة
--     الفارغة: لا يوجد.
--   - procedure_figures: كل رقم (زمن، تكرار، حجم) صف بأساسه وثقته ومصدره. الرقم الناقص بلا صف. القيود
--     تمنع تقديراً بلا طريقة أو بثقة عالية، وتمنع طريقة تقدير على رقم مقيس (B-05).
-- المحفزات تمنع أي تغيير في المجمّد، ومن مالك القاعدة أيضاً.

CREATE SCHEMA IF NOT EXISTS zero_bureaucracy;

CREATE TABLE zero_bureaucracy.procedures (
    tenant_id  uuid        NOT NULL REFERENCES identity.tenants (id),
    id         uuid        NOT NULL,
    code       text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    sop_id     uuid,
    title_ar   text        CHECK (length(title_ar) BETWEEN 1 AND 200),
    unit_id    uuid,
    created_by uuid        NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    UNIQUE (tenant_id, sop_id),
    FOREIGN KEY (tenant_id, sop_id) REFERENCES organization.sops (tenant_id, id),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id),
    CHECK ((sop_id IS NULL) = (title_ar IS NOT NULL)),
    CHECK ((sop_id IS NULL) = (unit_id IS NOT NULL))
);
CREATE INDEX procedures_unit ON zero_bureaucracy.procedures (tenant_id, unit_id);

CREATE TABLE zero_bureaucracy.procedure_versions (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    procedure_id   uuid        NOT NULL,
    version        integer     NOT NULL CHECK (version >= 1),
    status         text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'frozen')),
    sop_digest     text        CHECK (sop_digest ~ '^[0-9a-f]{64}$'),
    source_file_id uuid,
    editors        uuid[]      NOT NULL CHECK (cardinality(editors) >= 1),
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    title_ar       text        CHECK (length(title_ar) BETWEEN 1 AND 200),
    unit_id        uuid,
    content_sha256 text        CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    frozen_by      uuid,
    frozen_at      timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, procedure_id, version),
    FOREIGN KEY (tenant_id, procedure_id) REFERENCES zero_bureaucracy.procedures (tenant_id, id),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id),
    FOREIGN KEY (tenant_id, source_file_id) REFERENCES integration.imported_files (tenant_id, id),
    CHECK (num_nonnulls(title_ar, unit_id, content_sha256, frozen_by, frozen_at)
           = CASE status WHEN 'frozen' THEN 5 ELSE 0 END),
    CHECK (frozen_by IS NULL OR frozen_by <> ALL (editors))
);
CREATE UNIQUE INDEX procedure_one_draft ON zero_bureaucracy.procedure_versions
    (tenant_id, procedure_id) WHERE status = 'draft';

CREATE TABLE zero_bureaucracy.procedure_steps (
    tenant_id   uuid    NOT NULL REFERENCES identity.tenants (id),
    version_id  uuid    NOT NULL,
    step_no     integer NOT NULL CHECK (step_no BETWEEN 1 AND 999),
    title_ar    text    CHECK (length(title_ar) BETWEEN 1 AND 200),
    step_type   text    CHECK (step_type ~ '^[a-z][a-z_]{0,39}$'),
    documents   jsonb   CHECK (jsonb_typeof(documents) = 'array'),
    approvals   jsonb   CHECK (jsonb_typeof(approvals) = 'array'),
    data_fields jsonb   CHECK (jsonb_typeof(data_fields) = 'array'),
    PRIMARY KEY (tenant_id, version_id, step_no),
    FOREIGN KEY (tenant_id, version_id)
        REFERENCES zero_bureaucracy.procedure_versions (tenant_id, id)
);

CREATE TABLE zero_bureaucracy.procedure_figures (
    tenant_id  uuid          NOT NULL REFERENCES identity.tenants (id),
    version_id uuid          NOT NULL,
    step_no    integer       NOT NULL CHECK (step_no BETWEEN 0 AND 999),
    metric     text          NOT NULL,
    value      numeric(18,2) NOT NULL CHECK (value >= 0),
    basis      text          NOT NULL CHECK (basis IN ('measured', 'estimated')),
    confidence text          NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    method     text          CHECK (method IN ('stated', 'observed_count', 'peer_median')),
    source_ar  text          NOT NULL CHECK (length(source_ar) BETWEEN 1 AND 300),
    inputs     jsonb         CHECK (jsonb_typeof(inputs) = 'object'),
    PRIMARY KEY (tenant_id, version_id, step_no, metric),
    FOREIGN KEY (tenant_id, version_id)
        REFERENCES zero_bureaucracy.procedure_versions (tenant_id, id),
    CHECK (CASE WHEN step_no = 0 THEN metric = 'annual_volume'
           ELSE metric IN ('processing_minutes', 'waiting_minutes', 'repetitions') END),
    CHECK ((basis = 'estimated') = (method IS NOT NULL)),
    CHECK (basis = 'measured' OR confidence <> 'high'),
    CHECK ((method IS NOT NULL AND method <> 'stated') = (inputs IS NOT NULL))
);

COMMENT ON TABLE zero_bureaucracy.procedures IS
    'إجراء في محرك التصفير (C25)، مربوط بدليل الإجراء إن وُجد بالرقم نفسه.';
COMMENT ON TABLE zero_bureaucracy.procedure_versions IS
    'نسخ خط الأساس: مسودة واحدة، ثم مجمّدة لا تتغير، جمّدها إنسان لم يحررها.';
COMMENT ON TABLE zero_bureaucracy.procedure_steps IS 'خطوات نسخة. NULL في قائمة: لم تُحصر.';
COMMENT ON TABLE zero_bureaucracy.procedure_figures IS
    'أرقام نسخة بأساسها وثقتها ومصدرها؛ step_no = 0 للإجراء كله، والناقص بلا صف.';

CREATE FUNCTION zero_bureaucracy.version_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'frozen' THEN
        RAISE EXCEPTION 'a frozen baseline does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.procedure_id, OLD.version, OLD.created_at)
            IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.procedure_id, NEW.version, NEW.created_at)
            OR NOT OLD.editors <@ NEW.editors THEN
        RAISE EXCEPTION 'the version identity and its editors do not change'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER version_guard BEFORE UPDATE OR DELETE ON zero_bureaucracy.procedure_versions
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.version_guard();

-- قفل صف النسخة (FOR SHARE) يمنع كتابة تتزامن مع تجميدها.
CREATE FUNCTION zero_bureaucracy.content_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    target uuid;
    state  text;
BEGIN
    FOREACH target IN ARRAY CASE TG_OP
        WHEN 'INSERT' THEN ARRAY[NEW.version_id]
        WHEN 'DELETE' THEN ARRAY[OLD.version_id]
        ELSE ARRAY[OLD.version_id, NEW.version_id] END
    LOOP
        SELECT v.status INTO state FROM zero_bureaucracy.procedure_versions v
            WHERE v.id = target FOR SHARE;
        IF state IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'a frozen baseline does not change' USING ERRCODE = 'check_violation';
        END IF;
    END LOOP;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER content_guard BEFORE INSERT OR UPDATE OR DELETE ON zero_bureaucracy.procedure_steps
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.content_guard();
CREATE TRIGGER content_guard BEFORE INSERT OR UPDATE OR DELETE ON zero_bureaucracy.procedure_figures
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.content_guard();

CREATE FUNCTION zero_bureaucracy.no_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'baselines are not truncated' USING ERRCODE = 'check_violation';
END
$$;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['procedures', 'procedure_versions', 'procedure_steps',
                             'procedure_figures'] LOOP
        EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON zero_bureaucracy.%I'
                       ' FOR EACH STATEMENT EXECUTE FUNCTION zero_bureaucracy.no_truncate()', t);
        EXECUTE format('ALTER TABLE zero_bureaucracy.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE zero_bureaucracy.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON zero_bureaucracy.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON zero_bureaucracy.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON zero_bureaucracy.%I TO mansati_app', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA zero_bureaucracy TO mansati_app;
GRANT UPDATE (sop_id, title_ar, unit_id) ON zero_bureaucracy.procedures TO mansati_app;
GRANT UPDATE (status, sop_digest, source_file_id, editors, updated_at, title_ar, unit_id,
              content_sha256, frozen_by, frozen_at)
    ON zero_bureaucracy.procedure_versions TO mansati_app;
GRANT UPDATE (title_ar) ON zero_bureaucracy.procedure_steps TO mansati_app;
GRANT DELETE ON zero_bureaucracy.procedure_steps, zero_bureaucracy.procedure_figures TO mansati_app;
