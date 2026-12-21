-- 0042 (T-114): مصنع الوكلاء (C22؛ DS-03.R007..R009، DS-03.R028، DS-09.R001، DS-09.R003).
--   - studio.builds: مسودة فرقة من هدف أو من الاستشاري المؤسسي: الميثاق والخطة وتقرير التشغيل الجاف في
--     body. المختوم (submitted) لا يتغير، والمنشور نهائي؛ التعديل يعيد المسودة ويلغي ختمها.
--   - studio.approvals: قرارات المشرفين والإدارة على مراجعة بعينها (revision وبصمتها). إلحاقي.
-- قواعد القبول مفروضة هنا أيضاً لا في الخدمة وحدها: لا نشر بلا موافقة كل مشرف واعتماد إدارة من غير محرر
-- المسودة ولا مشرفها، وكل يد مستخدم حقيقي بمفتاح أجنبي (فلا قرار لفاعل نظام ولا لنموذج).

CREATE SCHEMA IF NOT EXISTS studio;

CREATE TABLE studio.builds (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    id           uuid        NOT NULL,
    source       text        NOT NULL CHECK (source IN ('goal', 'institutional_advisor')),
    domain       text        NOT NULL CHECK (domain ~ '^[a-z][a-z0-9_]{1,39}$'),
    status       text        NOT NULL
                 CHECK (status IN ('draft', 'tested', 'submitted', 'rejected', 'deployed')),
    body         jsonb       NOT NULL CHECK (jsonb_typeof(body) = 'object'),
    proposal     jsonb,
    editors      uuid[]      NOT NULL CHECK (cardinality(editors) >= 1),
    revision     integer     NOT NULL DEFAULT 0 CHECK (revision >= 0),
    seal         text        CHECK (seal ~ '^[a-f0-9]{64}$'),
    created_by   uuid        NOT NULL,
    created_at   timestamptz NOT NULL,
    updated_at   timestamptz NOT NULL,
    submitted_by uuid,
    submitted_at timestamptz,
    deployed_by  uuid,
    deployed_at  timestamptz,
    agent_ids    jsonb,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, created_by) REFERENCES identity.users (tenant_id, id),
    FOREIGN KEY (tenant_id, submitted_by) REFERENCES identity.users (tenant_id, id),
    FOREIGN KEY (tenant_id, deployed_by) REFERENCES identity.users (tenant_id, id),
    CHECK ((status IN ('submitted', 'deployed'))
           <= (seal IS NOT NULL AND submitted_by IS NOT NULL AND submitted_at IS NOT NULL)),
    CHECK ((status = 'deployed')
           = (deployed_by IS NOT NULL AND deployed_at IS NOT NULL AND agent_ids IS NOT NULL))
);
CREATE INDEX builds_recent ON studio.builds (tenant_id, updated_at DESC, id);

CREATE TABLE studio.approvals (
    tenant_id  uuid        NOT NULL REFERENCES identity.tenants (id),
    id         uuid        NOT NULL,
    build_id   uuid        NOT NULL,
    revision   integer     NOT NULL CHECK (revision >= 1),
    seal       text        NOT NULL CHECK (seal ~ '^[a-f0-9]{64}$'),
    kind       text        NOT NULL CHECK (kind IN ('supervisor', 'management')),
    decision   text        NOT NULL CHECK (decision IN ('approved', 'rejected')),
    reason     text        CHECK (length(reason) BETWEEN 3 AND 500),
    decided_by uuid        NOT NULL,
    decided_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, build_id, revision, kind, decided_by),
    FOREIGN KEY (tenant_id, build_id) REFERENCES studio.builds (tenant_id, id),
    FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.users (tenant_id, id),
    CHECK (decision = 'approved' OR reason IS NOT NULL)
);

COMMENT ON TABLE studio.builds IS 'مسودات المصنع (C22): الميثاق وخطة الفرقة وتقرير التشغيل الجاف وختمها.';
COMMENT ON TABLE studio.approvals IS 'قرارات بشرية على مراجعة مختومة: موافقة المشرف واعتماد الإدارة. إلحاقي.';

-- مشرفو أعضاء الخطة كما خُتمت.
CREATE FUNCTION studio.supervisors(body jsonb) RETURNS uuid[]
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT coalesce(array_agg(DISTINCT (m ->> 'supervisor_user_id')::uuid), '{}')
      FROM jsonb_array_elements(coalesce(body -> 'members', '[]'::jsonb)) AS m
$$;

CREATE FUNCTION studio.guard_build() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    needed  uuid[];
    allowed boolean;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' OR NEW.seal IS NOT NULL OR NEW.revision <> 0
           OR NOT NEW.created_by = ANY (NEW.editors) THEN
            RAISE EXCEPTION 'studio: build starts as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF (NEW.tenant_id, NEW.id, NEW.source, NEW.created_by, NEW.created_at)
       IS DISTINCT FROM (OLD.tenant_id, OLD.id, OLD.source, OLD.created_by, OLD.created_at)
       OR NOT NEW.editors @> OLD.editors THEN
        RAISE EXCEPTION 'studio: identity and editors are kept' USING ERRCODE = 'check_violation';
    END IF;
    allowed := CASE OLD.status
        WHEN 'draft' THEN NEW.status IN ('draft', 'tested')
        WHEN 'tested' THEN NEW.status IN ('draft', 'tested', 'submitted')
        WHEN 'submitted' THEN NEW.status IN ('rejected', 'deployed')
        WHEN 'rejected' THEN NEW.status = 'draft'
                             OR (NEW.status = 'rejected' AND NEW.body = OLD.body)
        ELSE false END;
    IF NOT allowed THEN
        RAISE EXCEPTION 'studio: transition % to % refused', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.revision <> OLD.revision + (NEW.status = 'submitted')::int THEN
        RAISE EXCEPTION 'studio: revision changes at submission' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'submitted' AND (NEW.body IS DISTINCT FROM OLD.body
                                     OR NOT NEW.submitted_by = ANY (NEW.editors)
                                     OR cardinality(studio.supervisors(NEW.body)) = 0) THEN
        RAISE EXCEPTION 'studio: submission seals the tested body' USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.status = 'submitted' THEN
        IF (NEW.body, NEW.seal, NEW.editors, NEW.domain, NEW.submitted_by, NEW.submitted_at)
           IS DISTINCT FROM
           (OLD.body, OLD.seal, OLD.editors, OLD.domain, OLD.submitted_by, OLD.submitted_at) THEN
            RAISE EXCEPTION 'studio: sealed build is immutable' USING ERRCODE = 'check_violation';
        END IF;
        allowed := EXISTS (SELECT 1 FROM studio.approvals a
                            WHERE a.tenant_id = NEW.tenant_id AND a.build_id = NEW.id
                              AND a.revision = NEW.revision AND a.decision = 'rejected');
        IF allowed <> (NEW.status = 'rejected') THEN
            RAISE EXCEPTION 'studio: rejection decides the build' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF NEW.status = 'deployed' THEN
        needed := studio.supervisors(NEW.body);
        IF EXISTS (SELECT 1 FROM unnest(needed) AS s (id) WHERE NOT EXISTS (
                SELECT 1 FROM studio.approvals a
                 WHERE a.tenant_id = NEW.tenant_id AND a.build_id = NEW.id
                   AND a.revision = NEW.revision AND a.seal = NEW.seal
                   AND a.kind = 'supervisor' AND a.decided_by = s.id))
           OR NOT EXISTS (
                SELECT 1 FROM studio.approvals a
                 WHERE a.tenant_id = NEW.tenant_id AND a.build_id = NEW.id
                   AND a.revision = NEW.revision AND a.seal = NEW.seal
                   AND a.kind = 'management') THEN
            RAISE EXCEPTION 'studio: deployment needs every human approval'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER guard_build BEFORE INSERT OR UPDATE ON studio.builds
    FOR EACH ROW EXECUTE FUNCTION studio.guard_build();

CREATE FUNCTION studio.guard_approval() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    b studio.builds%ROWTYPE;
BEGIN
    SELECT * INTO b FROM studio.builds
     WHERE tenant_id = NEW.tenant_id AND id = NEW.build_id FOR UPDATE;
    IF NOT FOUND OR b.status <> 'submitted' OR b.revision <> NEW.revision OR b.seal <> NEW.seal THEN
        RAISE EXCEPTION 'studio: approval binds the sealed revision' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.kind = 'supervisor' AND NOT NEW.decided_by = ANY (studio.supervisors(b.body)) THEN
        RAISE EXCEPTION 'studio: not a supervisor of this team' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.kind = 'management' AND NEW.decided_by = ANY (b.editors || studio.supervisors(b.body)) THEN
        RAISE EXCEPTION 'studio: separation of duties' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER guard_approval BEFORE INSERT ON studio.approvals
    FOR EACH ROW EXECUTE FUNCTION studio.guard_approval();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['builds', 'approvals'] LOOP
        EXECUTE format('ALTER TABLE studio.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE studio.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON studio.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON studio.%I FROM PUBLIC', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA studio TO mansati_app;
GRANT SELECT, INSERT ON studio.builds, studio.approvals TO mansati_app;
GRANT UPDATE (domain, status, body, proposal, editors, revision, seal, updated_at, submitted_by,
              submitted_at, deployed_by, deployed_at, agent_ids) ON studio.builds TO mansati_app;
