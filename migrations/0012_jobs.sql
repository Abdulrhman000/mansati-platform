-- 0012 (T-008a): طابور المهام والجدولة الدائمة على PostgreSQL (C13، DS-10.R004، DS-10.R007،
-- DS-10.R010، DS-10.R031). لا وسيط رسائل (CLAUDE.md §2). الجداول في مخطط سياقها (audit، السياق 4).
--
-- عزل المستأجرين بـ RLS كجداول 0002. العامل لا يعرف المستأجر قبل الحجز، فدالتان بصلاحية المالك
-- (SECURITY DEFINER، Q-19) تعيدان المعرّفات فقط: حجز مهمة مستحقة، وقائمة الجداول المستحقة.
-- تنفيذ المعالج وكل قراءة أو كتابة بعدهما داخل tenant_scope تحت RLS (app/audit/jobs/).
-- الوقت يُمرَّر من التطبيق (ساعة محقونة)، لا now() في المنطق.

CREATE TABLE audit.jobs (
    tenant_id       uuid        NOT NULL,
    id              uuid        NOT NULL,
    job_type        text        NOT NULL CHECK (job_type ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    payload         jsonb       NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    idempotency_key text        CHECK (length(idempotency_key) BETWEEN 1 AND 200),
    status          text        NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'dead')),
    attempts        integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts    integer     NOT NULL CHECK (max_attempts >= 1),
    run_at          timestamptz NOT NULL,
    lease_until     timestamptz,
    claim_token     uuid,
    locked_by       text        CHECK (length(locked_by) <= 200),
    last_error      text        CHECK (length(last_error) <= 500),
    schedule_id     uuid,
    created_at      timestamptz NOT NULL,
    finished_at     timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, idempotency_key),
    CHECK ((status = 'running') = (lease_until IS NOT NULL AND claim_token IS NOT NULL))
);
CREATE INDEX jobs_queued_run_at ON audit.jobs (run_at) WHERE status = 'queued';
CREATE INDEX jobs_running_lease ON audit.jobs (lease_until) WHERE status = 'running';

COMMENT ON TABLE audit.jobs IS
    'طابور المهام (C13): حجز بـ FOR UPDATE SKIP LOCKED، ومهلة إيجار، ومحاولات بتراجع، وحالة dead بعد الحد.';

-- الجداول الدورية: cron (UTC) أو فاصل ثابت بالثواني من نقطة ارتكاز. next_run_at هو الموعد التالي
-- غير المُدرَج؛ إدراج الموعد ومفتاح idempotency 'schedule:<id>:<موعد>' يضمنان إدراجاً واحداً لكل موعد.
CREATE TABLE audit.job_schedules (
    tenant_id        uuid        NOT NULL,
    id               uuid        NOT NULL,
    name             text        NOT NULL CHECK (name ~ '^[a-z0-9][a-z0-9_.-]{0,99}$'),
    job_type         text        NOT NULL CHECK (job_type ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    payload          jsonb       NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    cron             text        CHECK (length(cron) BETWEEN 9 AND 200),
    interval_seconds integer     CHECK (interval_seconds >= 1),
    anchor_at        timestamptz NOT NULL,
    catchup          text        NOT NULL CHECK (catchup IN ('latest', 'all')),
    enabled          boolean     NOT NULL DEFAULT true,
    next_run_at      timestamptz NOT NULL,
    last_slot_at     timestamptz,
    created_at       timestamptz NOT NULL,
    updated_at       timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, name),
    CHECK ((cron IS NULL) <> (interval_seconds IS NULL))
);
CREATE INDEX job_schedules_due ON audit.job_schedules (next_run_at) WHERE enabled;

ALTER TABLE audit.jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.jobs
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

ALTER TABLE audit.job_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.job_schedules FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.job_schedules
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- حجز مهمة واحدة مستحقة من أي مستأجر: queued حان موعدها، أو running انتهى إيجارها (عامل مات).
-- SKIP LOCKED: لا ينتظر عامل عاملاً، ولا تُحجز مهمة مرتين. المهمة التي ينفذها عامل حي مقفلة بـ
-- FOR UPDATE طوال تنفيذها، فلا تُحجز ولو تجاوزت إيجارها. ما استنفد محاولاته وانتهى إيجاره ← dead.
-- تعيد المعرّفات ورمز الحجز (fencing) فقط؛ الحمولة تُقرأ بعدها تحت RLS.
CREATE FUNCTION audit.jobs_claim(p_worker text, p_now timestamptz, p_lease_seconds integer)
    RETURNS TABLE (tenant_id uuid, id uuid, claim_token uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
BEGIN
    UPDATE audit.jobs j
       SET status = 'dead', lease_until = NULL, claim_token = NULL, finished_at = p_now,
           last_error = 'lease_expired'
      FROM (SELECT x.tenant_id, x.id FROM audit.jobs x
             WHERE x.status = 'running' AND x.lease_until <= p_now
               AND x.attempts >= x.max_attempts
             FOR UPDATE SKIP LOCKED) d
     WHERE j.tenant_id = d.tenant_id AND j.id = d.id;

    RETURN QUERY
    UPDATE audit.jobs j
       SET status = 'running', attempts = j.attempts + 1, claim_token = gen_random_uuid(),
           locked_by = p_worker, lease_until = p_now + make_interval(secs => p_lease_seconds)
      FROM (SELECT x.tenant_id, x.id FROM audit.jobs x
             WHERE (x.status = 'queued' AND x.run_at <= p_now)
                OR (x.status = 'running' AND x.lease_until <= p_now)
             ORDER BY x.run_at, x.id
             LIMIT 1
             FOR UPDATE SKIP LOCKED) c
     WHERE j.tenant_id = c.tenant_id AND j.id = c.id
    RETURNING j.tenant_id, j.id, j.claim_token;
END
$$;

-- الجداول المستحقة من كل المستأجرين (معرّفات فقط)؛ الإدراج نفسه تحت RLS بقفل الصف.
CREATE FUNCTION audit.job_schedules_due(p_now timestamptz, p_limit integer)
    RETURNS TABLE (tenant_id uuid, id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
    SELECT s.tenant_id, s.id FROM audit.job_schedules s
     WHERE s.enabled AND s.next_run_at <= p_now
     ORDER BY s.next_run_at, s.id
     LIMIT p_limit
$$;

-- لا حذف ولا تعديل للحمولة أو النوع بعد الإدراج؛ تنظيف المنتهي يأتي مع الاحتفاظ (C12).
REVOKE ALL ON audit.jobs, audit.job_schedules FROM PUBLIC;
GRANT SELECT, INSERT ON audit.jobs TO mansati_app;
GRANT UPDATE (status, attempts, run_at, lease_until, claim_token, locked_by, last_error, finished_at)
    ON audit.jobs TO mansati_app;
GRANT SELECT, INSERT ON audit.job_schedules TO mansati_app;
GRANT UPDATE (enabled, next_run_at, last_slot_at, updated_at) ON audit.job_schedules TO mansati_app;
REVOKE ALL ON FUNCTION audit.jobs_claim(text, timestamptz, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.job_schedules_due(timestamptz, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.jobs_claim(text, timestamptz, integer) TO mansati_app;
GRANT EXECUTE ON FUNCTION audit.job_schedules_due(timestamptz, integer) TO mansati_app;
