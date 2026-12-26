-- 0078 (T-421، CR-006؛ DS-10.R007): سجل التشغيل ولقطة الوكيل (السياق 27، work).
--   - work.agent_snapshots: ما عمل به التشغيل كاملاً، مشفراً، ومعنوناً ببصمته: تعريفان متطابقان لقطة
--     واحدة. لا مفتاح إلى agents: الوكيل غير المنشور لا صف له هناك.
--   - work.runs: تشغيل مهمة. حالاته هنا running ثم succeeded أو failed. و waiting و stopped اسمان
--     محجوزان لـ T-437، والمشغّل يرفض دخولهما حتى تفتحهما هجرتها. وليست منها حالة من حالات المهمة.
--   - work.steps: خطواته بترتيبها، تُكتب كلها عند البدء. pending ثم succeeded أو failed. والخطوة
--     الجارية تُعرف من مهمتها في audit.jobs، لا من حالة ثانية هنا. وما بقي pending في تشغيل منتهٍ لم
--     يُنفذ.
-- لا طابور هنا: كل خطوة مهمة في audit.jobs، وإيجارها وإعادتها وموتها له.
-- الحذف: لا طريق إلا مع المهمة نفسها (فئة projects_archived)، بالمفتاح المتتالي. فدوال الاحتفاظ لم
-- تُستبدل. واللقطة تزول مع آخر تشغيل يذكرها.

CREATE FUNCTION work.references_valid(p jsonb) RETURNS boolean
    LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN jsonb_typeof(p) <> 'array' THEN false ELSE NOT EXISTS (
        SELECT 1 FROM jsonb_array_elements(p) e
         WHERE CASE WHEN jsonb_typeof(e) <> 'object' THEN true
               ELSE e - ARRAY['type', 'id', 'sha256'] <> '{}'::jsonb
                 OR coalesce(e ->> 'type', '') !~ '^[a-z][a-z0-9_]{0,40}$'
                 OR coalesce(e ->> 'id', '') !~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                 OR coalesce(e ->> 'sha256', '') !~ '^[0-9a-f]{64}$' END) END
$$;

CREATE TABLE work.agent_snapshots (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    id           uuid        NOT NULL,
    sha256       text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    document_enc bytea       NOT NULL,
    created_at   timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, sha256)
);

CREATE TABLE work.runs (
    tenant_id          uuid        NOT NULL,
    id                 uuid        NOT NULL,
    project_id         uuid        NOT NULL,
    task_id            uuid        NOT NULL,
    seq                bigint      GENERATED ALWAYS AS IDENTITY,
    -- معرّف يولّده الطالب: إعادة الطلب نفسه تعيد التشغيل نفسه، ولو انتهى.
    request_id         uuid        NOT NULL,
    status             text        NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'waiting', 'succeeded', 'failed', 'stopped')),
    -- رمز ثابت، لا رسالة خطأ.
    reason             text        CHECK (reason ~ '^[a-z][a-z0-9_]{0,63}$'),
    snapshot_id        uuid        NOT NULL,
    -- من أين أُخذت اللقطة: وكيل مسجل برقم تعريفه، أو عضو في مسودة فرقة برقم مراجعتها.
    agent_kind         text        NOT NULL CHECK (agent_kind IN ('registered', 'draft')),
    agent_id           uuid        NOT NULL,
    agent_member       text        CHECK (agent_member ~ '^[a-z][a-z0-9_]{0,63}$'),
    agent_revision     integer     NOT NULL CHECK (agent_revision >= 0),
    pipeline_name      text        NOT NULL CHECK (pipeline_name ~ '^[a-z][a-z0-9_.]{0,63}$'),
    pipeline_version   text        NOT NULL CHECK (pipeline_version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'),
    pipeline_sha256    text        NOT NULL CHECK (pipeline_sha256 ~ '^[0-9a-f]{64}$'),
    -- لا L3 ولا L4 في صف: التشغيل فوق L2 يُرفض قبل أن يوجد، وهذا الحد الثاني.
    autonomy_requested text        NOT NULL CHECK (autonomy_requested IN ('L0', 'L1', 'L2')),
    autonomy_effective text        NOT NULL CHECK (autonomy_effective IN ('L0', 'L1', 'L2')),
    -- يعمل التشغيل بصلاحية من بدأه، وتُفحص من جديد قبل كل خطوة.
    started_by         uuid        NOT NULL,
    started_at         timestamptz NOT NULL,
    finished_at        timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, task_id, request_id),
    FOREIGN KEY (tenant_id, project_id, task_id)
        REFERENCES work.tasks (tenant_id, project_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, project_id, started_by)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    FOREIGN KEY (tenant_id, snapshot_id) REFERENCES work.agent_snapshots (tenant_id, id),
    CHECK (autonomy_effective <= autonomy_requested),
    CHECK ((agent_kind = 'draft') = (agent_member IS NOT NULL)),
    CHECK ((status IN ('succeeded', 'failed', 'stopped')) = (finished_at IS NOT NULL)),
    CHECK (CASE status WHEN 'failed' THEN reason IS NOT NULL
                       WHEN 'running' THEN reason IS NULL
                       WHEN 'succeeded' THEN reason IS NULL ELSE true END)
);
-- مهمة واحدة، تشغيل قائم واحد: لا يعتمد على فحص في الكود.
CREATE UNIQUE INDEX runs_one_active ON work.runs (tenant_id, task_id)
    WHERE status IN ('running', 'waiting');
CREATE INDEX runs_of_snapshot ON work.runs (tenant_id, snapshot_id);

CREATE TABLE work.steps (
    tenant_id   uuid        NOT NULL,
    id          uuid        NOT NULL,
    run_id      uuid        NOT NULL,
    position    integer     NOT NULL CHECK (position >= 1),
    name        text        NOT NULL CHECK (name ~ '^[a-z][a-z0-9_]{0,63}$'),
    kind        text        NOT NULL CHECK (kind IN ('deterministic', 'model')),
    status      text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'succeeded', 'failed')),
    -- مراجع وبصمات لا نص حر. وما لا سجل له في مكان آخر يُحفظ مشفراً في output_enc، ومرجعه الخطوة.
    inputs      jsonb       NOT NULL DEFAULT '[]' CHECK (work.references_valid(inputs)),
    outputs     jsonb       NOT NULL DEFAULT '[]' CHECK (work.references_valid(outputs)),
    output_enc  bytea,
    attempt     integer     CHECK (attempt >= 1),
    reason      text        CHECK (reason ~ '^[a-z][a-z0-9_]{0,63}$'),
    started_at  timestamptz,
    finished_at timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, run_id, position),
    UNIQUE (tenant_id, run_id, name),
    FOREIGN KEY (tenant_id, run_id) REFERENCES work.runs (tenant_id, id) ON DELETE CASCADE,
    CHECK ((status = 'pending') = (finished_at IS NULL)),
    CHECK ((status = 'failed') = (reason IS NOT NULL)),
    CHECK (status <> 'succeeded' OR num_nonnulls(attempt, started_at) = 2),
    CHECK (status = 'succeeded' OR (output_enc IS NULL AND outputs = '[]'::jsonb))
);

COMMENT ON TABLE work.agent_snapshots IS
    'نسخة ثابتة مشفرة من كل ما حدد عمل وكيل في تشغيل؛ محتواها في عقد run. لا تتغير بعد كتابتها.';
COMMENT ON TABLE work.runs IS
    'تشغيل مهمة بنسخه المثبتة ومستواه. المنتهي لا يتغير، وللمهمة تشغيل قائم واحد.';
COMMENT ON TABLE work.steps IS
    'خطوات التشغيل بمداخلها ومخارجها مراجع وبصمات؛ تنفيذها مهام في audit.jobs.';

-- مشغّل العمق: حذف مباشر عمقه 1، والحذف المتتالي من المهمة عمقه أكبر.
CREATE FUNCTION work.guard_snapshot() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'work: an agent snapshot does not change'
        USING ERRCODE = 'check_violation', CONSTRAINT = 'snapshot_frozen';
END
$$;
CREATE TRIGGER guard_snapshot BEFORE UPDATE OR DELETE ON work.agent_snapshots
    FOR EACH ROW EXECUTE FUNCTION work.guard_snapshot();

CREATE FUNCTION work.guard_run() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF pg_trigger_depth() > 1 THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'work: a run is deleted with its task only'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'running' THEN
            RAISE EXCEPTION 'work: a run starts as running'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'run_transition';
        END IF;
        PERFORM work.touch_project(NEW.tenant_id, NEW.project_id);
        IF NOT EXISTS (SELECT 1 FROM work.tasks t
                        WHERE t.tenant_id = NEW.tenant_id AND t.id = NEW.task_id
                          AND t.status = 'assigned' AND t.executor_kind = 'agent') THEN
            RAISE EXCEPTION 'work: a run is for a task assigned to an agent'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'task_not_runnable';
        END IF;
        IF NOT work.is_member(NEW.tenant_id, NEW.project_id, NEW.started_by) THEN
            RAISE EXCEPTION 'work: a member starts the run'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'not_a_member';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status IN ('succeeded', 'failed', 'stopped')
       OR to_jsonb(OLD) - ARRAY['status', 'reason', 'finished_at']
            IS DISTINCT FROM to_jsonb(NEW) - ARRAY['status', 'reason', 'finished_at'] THEN
        RAISE EXCEPTION 'work: a finished run and the versions of a run do not change'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    IF (OLD.status, NEW.status) NOT IN (('running', 'succeeded'), ('running', 'failed')) THEN
        RAISE EXCEPTION 'work: a run does not move from % to %', OLD.status, NEW.status
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_transition';
    END IF;
    IF NEW.status = 'succeeded' AND (
            SELECT count(*) = 0 OR bool_or(s.status <> 'succeeded') FROM work.steps s
             WHERE s.tenant_id = NEW.tenant_id AND s.run_id = NEW.id) THEN
        RAISE EXCEPTION 'work: a run succeeds after all its steps'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_transition';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_run BEFORE INSERT OR UPDATE OR DELETE ON work.runs
    FOR EACH ROW EXECUTE FUNCTION work.guard_run();

CREATE FUNCTION work.guard_step() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    state text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF pg_trigger_depth() > 1 THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'work: a step is deleted with its run only'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    -- قفل التشغيل: لا تُكتب خطوة وهو ينتهي في معاملة أخرى.
    SELECT r.status INTO state FROM work.runs r
     WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.run_id FOR UPDATE;
    IF state IS DISTINCT FROM 'running' THEN
        RAISE EXCEPTION 'work: the steps of a run change while it runs only'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' OR EXISTS (
                SELECT 1 FROM work.steps s WHERE s.tenant_id = NEW.tenant_id
                   AND s.run_id = NEW.run_id AND s.status <> 'pending') THEN
            RAISE EXCEPTION 'work: the steps are written before the first of them runs'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'step_transition';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'pending'
       OR (OLD.tenant_id, OLD.id, OLD.run_id, OLD.position, OLD.name, OLD.kind)
            IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.run_id, NEW.position, NEW.name,
                              NEW.kind) THEN
        RAISE EXCEPTION 'work: a finished step does not change'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    IF NEW.status = 'pending' OR EXISTS (
            SELECT 1 FROM work.steps s WHERE s.tenant_id = NEW.tenant_id AND s.run_id = NEW.run_id
               AND s.position < NEW.position AND s.status <> 'succeeded') THEN
        RAISE EXCEPTION 'work: a step ends after the ones before it'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'step_transition';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_step BEFORE INSERT OR UPDATE OR DELETE ON work.steps
    FOR EACH ROW EXECUTE FUNCTION work.guard_step();

-- اللقطة التي لم يبق تشغيل يذكرها تزول معه. وتشغيل جديد يذكرها في اللحظة نفسها يمنعه المفتاح
-- الأجنبي، فتتراجع دفعة الحذف وتُعاد.
CREATE FUNCTION work.drop_unused_snapshots() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    DELETE FROM work.agent_snapshots a USING (SELECT DISTINCT g.tenant_id, g.snapshot_id FROM gone g) d
     WHERE a.tenant_id = d.tenant_id AND a.id = d.snapshot_id
       AND NOT EXISTS (SELECT 1 FROM work.runs r
                        WHERE r.tenant_id = a.tenant_id AND r.snapshot_id = a.id);
    RETURN NULL;
END
$$;
CREATE TRIGGER drop_unused_snapshots AFTER DELETE ON work.runs
    REFERENCING OLD TABLE AS gone FOR EACH STATEMENT EXECUTE FUNCTION work.drop_unused_snapshots();

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['agent_snapshots', 'runs', 'steps'] LOOP
        EXECUTE format('ALTER TABLE work.%I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE work.%I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY tenant_isolation ON work.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', name);
        EXECUTE format('REVOKE ALL ON work.%I FROM PUBLIC', name);
        EXECUTE format('GRANT SELECT, INSERT ON work.%I TO mansati_app', name);
    END LOOP;
END
$$;
GRANT UPDATE (status, reason, finished_at) ON work.runs TO mansati_app;
GRANT UPDATE (status, inputs, outputs, output_enc, attempt, reason, started_at, finished_at)
    ON work.steps TO mansati_app;
REVOKE ALL ON FUNCTION work.references_valid(jsonb), work.guard_snapshot(), work.guard_run(),
    work.guard_step(), work.drop_unused_snapshots() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION work.references_valid(jsonb) TO mansati_app;
