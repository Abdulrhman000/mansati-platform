-- 0085 (T-435، CR-006؛ ADR-004، DS-09.R001): المستوى يحكم الخطوات (السياق 27).
--   - work.steps.needs: أدنى مستوى تعمل به الخطوة، تعلنه عند البدء. فارغ لما كُتب قبل هذه الهجرة وحده.
--   - skipped: خطوة فوق مستوى التشغيل، تُركت بسببها ولم تُنفذ. ويكتمل التشغيل بما سمح به مستواه.
--   - المخرج لا تكتبه إلا خطوة L2 في تشغيل L2.
-- المستوى نفسه (autonomy_effective) لا يتغير بعد البدء، كما في 0078. ولا جدول جديد ولا دالة احتفاظ.

ALTER TABLE work.steps
    ADD COLUMN needs text CHECK (needs IN ('L0', 'L1', 'L2')),
    DROP CONSTRAINT steps_status_check,
    ADD CONSTRAINT steps_status_check
        CHECK (status IN ('pending', 'succeeded', 'failed', 'skipped')),
    DROP CONSTRAINT steps_check1,
    ADD CONSTRAINT steps_reason CHECK (
        (status IN ('failed', 'skipped')) = (reason IS NOT NULL)),
    ADD CONSTRAINT steps_skipped CHECK (status <> 'skipped' OR (
        reason = 'above_level' AND num_nonnulls(attempt, started_at) = 0
        AND inputs = '[]'::jsonb));

CREATE OR REPLACE FUNCTION work.guard_step() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    state text;
    level text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF pg_trigger_depth() > 1 THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'work: a step is deleted with its run only'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    -- قفل التشغيل: لا تُكتب خطوة وهو ينتهي في معاملة أخرى.
    SELECT r.status, r.autonomy_effective INTO state, level FROM work.runs r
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
        IF NEW.needs IS NULL THEN
            RAISE EXCEPTION 'work: a step declares the level it needs'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'step_level';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'pending'
       OR (OLD.tenant_id, OLD.id, OLD.run_id, OLD.position, OLD.name, OLD.kind,
           OLD.needs)
            IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.run_id, NEW.position, NEW.name,
                              NEW.kind, NEW.needs) THEN
        RAISE EXCEPTION 'work: a finished step does not change'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    IF NEW.status = 'pending' OR EXISTS (
            SELECT 1 FROM work.steps s WHERE s.tenant_id = NEW.tenant_id AND s.run_id = NEW.run_id
               AND s.position < NEW.position AND s.status NOT IN ('succeeded', 'skipped')) THEN
        RAISE EXCEPTION 'work: a step ends after the ones before it'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'step_transition';
    END IF;
    -- خطوة فوق مستوى التشغيل لا تنجح، وخطوة ضمنه لا تُترك. وما لا يُعلن مستواه (ما قبل هذه الهجرة)
    -- لا ينجح ولا يُترك.
    IF (NEW.status = 'succeeded' AND coalesce(NEW.needs > level, true))
       OR (NEW.status = 'skipped' AND coalesce(NEW.needs <= level, true)) THEN
        RAISE EXCEPTION 'work: a step runs at the level of its run or is left out'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'step_level';
    END IF;
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION work.guard_run() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    moving text[] := ARRAY['status', 'reason', 'finished_at', 'turn', 'stop_request',
                           'stop_requested_by', 'stop_requested_at'];
    asked  boolean;
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF pg_trigger_depth() > 1 THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'work: a run is deleted with its task only'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'running' OR NEW.turn <> 0 OR NEW.stop_request IS NOT NULL THEN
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
       OR to_jsonb(OLD) - moving IS DISTINCT FROM to_jsonb(NEW) - moving THEN
        RAISE EXCEPTION 'work: a finished run and the versions of a run do not change'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_frozen';
    END IF;
    asked := EXISTS (SELECT 1 FROM work.run_waits w WHERE w.tenant_id = NEW.tenant_id
                        AND w.run_id = NEW.id AND w.answered_at IS NULL);
    -- الحالة نفسها تتكرر لتغيير الطلب أو السبب. ولا يفشل تشغيل متوقف: لا خطوة تعمل. ولا يعمل وسؤاله
    -- مفتوح، ولا ينتظر إنساناً بلا سؤال. ولا رجوع عن طلب إلغاء، ولا عن إيقاف قبل أن تنتهي الخطوة.
    IF (OLD.status = 'waiting' AND NEW.status NOT IN ('waiting', 'running', 'stopped'))
       OR NEW.turn <> OLD.turn + (OLD.status = 'waiting' AND NEW.status = 'running')::integer
       OR (NEW.status = 'running' AND asked)
       OR (NEW.status = 'waiting' AND NEW.reason = 'person' AND NOT asked)
       OR (OLD.stop_request = 'cancel' AND NEW.stop_request IS DISTINCT FROM 'cancel')
       OR (OLD.stop_request IS NOT NULL AND OLD.status = 'running'
           AND NEW.stop_request IS NULL) THEN
        RAISE EXCEPTION 'work: a run does not move from % to %', OLD.status, NEW.status
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_transition';
    END IF;
    IF NEW.status = 'succeeded' AND (
            SELECT count(*) FILTER (WHERE s.status = 'succeeded') = 0
                OR bool_or(s.status NOT IN ('succeeded', 'skipped')) FROM work.steps s
             WHERE s.tenant_id = NEW.tenant_id AND s.run_id = NEW.id) THEN
        RAISE EXCEPTION 'work: a run succeeds after all its steps'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_transition';
    END IF;
    RETURN NEW;
END
$$;

CREATE FUNCTION work.guard_artifact_level() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    above boolean;
BEGIN
    IF TG_TABLE_NAME = 'artifacts' THEN
        -- تشغيل لا يُرى يرده العزل أو المفتاح الأجنبي، لا هذا المشغّل.
        above := EXISTS (SELECT 1 FROM work.runs r WHERE r.tenant_id = NEW.tenant_id
                            AND r.id = NEW.run_id AND r.autonomy_effective <> 'L2');
    ELSE
        above := EXISTS (SELECT 1 FROM work.steps s JOIN work.runs r
                            ON r.tenant_id = s.tenant_id AND r.id = s.run_id
                         WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.step_id
                           AND (s.needs IS DISTINCT FROM 'L2' OR r.autonomy_effective <> 'L2'));
    END IF;
    IF above THEN
        RAISE EXCEPTION 'work: a complete artifact needs level L2'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_level';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_artifact_level BEFORE INSERT ON work.artifacts
    FOR EACH ROW EXECUTE FUNCTION work.guard_artifact_level();
CREATE TRIGGER guard_artifact_level BEFORE INSERT ON work.artifact_versions
    FOR EACH ROW EXECUTE FUNCTION work.guard_artifact_level();
REVOKE ALL ON FUNCTION work.guard_artifact_level() FROM PUBLIC;
