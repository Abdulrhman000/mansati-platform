-- 0080 (T-437، CR-006؛ DS-10.R007): إيقاف التشغيل وانتظاره إنساناً واستئنافه وإلغاؤه (السياق 27).
--   - تفتح waiting و stopped اللذين حجزتهما 0078. waiting بسببه: paused أوقفه إنسان، و person ينتظر
--     جواباً. و stopped ألغاه إنسان، وهو نهاية كغيرها. وما تم من الخطوات لا يتغير في أي منها.
--   - stop_request: طلب وقف وصل والخطوة تعمل، فيُنفذ حين تنتهي. ويبقى مع التشغيل ما دام أثره قائماً.
--   - turn: يزيد مع كل استئناف. مهمة طابور من دور سابق لا تنفذ شيئاً.
--   - work.run_waits: سؤال خطوة لإنسان وجوابه، مشفران.
-- لا طابور هنا ولا إيجار: الانتظار صف. ولا دالة احتفاظ تُستبدل: الانتظار يزول مع تشغيله بالمفتاح.

ALTER TABLE work.runs
    ADD COLUMN turn              integer     NOT NULL DEFAULT 0 CHECK (turn >= 0),
    ADD COLUMN stop_request      text        CHECK (stop_request IN ('pause', 'cancel')),
    ADD COLUMN stop_requested_by uuid,
    ADD COLUMN stop_requested_at timestamptz,
    ADD CONSTRAINT runs_stop_request CHECK (
        num_nonnulls(stop_request, stop_requested_by, stop_requested_at) IN (0, 3)),
    -- لا يقف تشغيل ولا يُلغى بلا من طلب ذلك، ولا يُسجل ناجحاً ما طُلب إلغاؤه.
    ADD CONSTRAINT runs_stop_state CHECK (CASE status
        WHEN 'waiting' THEN (reason, stop_request) IS NOT DISTINCT FROM ('paused', 'pause')
                         OR (reason, stop_request) IS NOT DISTINCT FROM ('person', NULL)
        WHEN 'stopped' THEN (reason, stop_request) IS NOT DISTINCT FROM ('cancelled', 'cancel')
        WHEN 'succeeded' THEN stop_request IS DISTINCT FROM 'cancel'
        ELSE true END);

CREATE TABLE work.run_waits (
    tenant_id    uuid        NOT NULL,
    id           uuid        NOT NULL,
    seq          bigint      GENERATED ALWAYS AS IDENTITY,
    run_id       uuid        NOT NULL,
    step_id      uuid        NOT NULL,
    -- اسم السؤال في خطوته: به تقرأ الخطوة جوابه حين تُعاد، ولا يُسأل مرتين.
    key          text        NOT NULL CHECK (key ~ '^[a-z][a-z0-9_]{0,63}$'),
    question_enc bytea       NOT NULL,
    -- عضو بعينه، أو فارغ: من يملك إيقاف التشغيل.
    for_user     uuid,
    asked_at     timestamptz NOT NULL,
    remind_at    timestamptz NOT NULL,
    reminded_at  timestamptz,
    answer_enc   bytea,
    answered_by  uuid,
    answered_at  timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, step_id, key),
    FOREIGN KEY (tenant_id, run_id) REFERENCES work.runs (tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, step_id) REFERENCES work.steps (tenant_id, id) ON DELETE CASCADE,
    CHECK (num_nonnulls(answer_enc, answered_by, answered_at) IN (0, 3)),
    CHECK (for_user IS NULL OR answered_by IS NULL OR answered_by = for_user),
    CHECK (remind_at > asked_at AND reminded_at >= remind_at)
);
CREATE UNIQUE INDEX run_waits_one_open ON work.run_waits (tenant_id, run_id)
    WHERE answered_at IS NULL;
COMMENT ON TABLE work.run_waits IS
    'سؤال خطوة لإنسان وجوابه، مشفران. الجواب يُكتب مرة، والتأخر تذكير لا إلغاء.';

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
            SELECT count(*) = 0 OR bool_or(s.status <> 'succeeded') FROM work.steps s
             WHERE s.tenant_id = NEW.tenant_id AND s.run_id = NEW.id) THEN
        RAISE EXCEPTION 'work: a run succeeds after all its steps'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'run_transition';
    END IF;
    RETURN NEW;
END
$$;

CREATE FUNCTION work.guard_wait() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    run work.runs%ROWTYPE;
    written text[] := ARRAY['reminded_at', 'answer_enc', 'answered_by', 'answered_at'];
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF pg_trigger_depth() > 1 THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'work: a question is deleted with its run only'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'wait_frozen';
    END IF;
    SELECT * INTO run FROM work.runs r
     WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.run_id FOR NO KEY UPDATE;
    IF TG_OP = 'INSERT' THEN
        -- الخطوة السائلة أول ما لم يتم من خطوات تشغيل يعمل.
        IF run.status IS DISTINCT FROM 'running' OR NEW.answered_at IS NOT NULL
           OR NEW.step_id IS DISTINCT FROM (
                SELECT s.id FROM work.steps s WHERE s.tenant_id = NEW.tenant_id
                   AND s.run_id = NEW.run_id AND s.status = 'pending'
                 ORDER BY s.position LIMIT 1) THEN
            RAISE EXCEPTION 'work: the current step of a running run asks'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'wait_transition';
        END IF;
    ELSIF OLD.answered_at IS NOT NULL OR run.status <> 'waiting'
       OR to_jsonb(OLD) - written IS DISTINCT FROM to_jsonb(NEW) - written
       OR (OLD.reminded_at IS NOT NULL AND NEW.reminded_at IS DISTINCT FROM OLD.reminded_at) THEN
        RAISE EXCEPTION 'work: a question changes by its one answer while the run waits'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'wait_frozen';
    END IF;
    IF (NEW.for_user IS NOT NULL AND TG_OP = 'INSERT'
            AND NOT work.is_member(NEW.tenant_id, run.project_id, NEW.for_user))
       OR (NEW.answered_by IS NOT NULL
            AND NOT work.is_member(NEW.tenant_id, run.project_id, NEW.answered_by)) THEN
        RAISE EXCEPTION 'work: a member answers'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'not_a_member';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_wait BEFORE INSERT OR UPDATE OR DELETE ON work.run_waits
    FOR EACH ROW EXECUTE FUNCTION work.guard_wait();

ALTER TABLE work.run_waits ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.run_waits FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON work.run_waits
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON work.run_waits FROM PUBLIC;
GRANT SELECT, INSERT ON work.run_waits TO mansati_app;
GRANT UPDATE (reminded_at, answer_enc, answered_by, answered_at) ON work.run_waits TO mansati_app;
GRANT UPDATE (turn, stop_request, stop_requested_by, stop_requested_at) ON work.runs TO mansati_app;
REVOKE ALL ON FUNCTION work.guard_wait() FROM PUBLIC;
