-- 0016 (T-024d): نقل المهام منتهية الإيجار بعد آخر محاولة إلى dead من التطبيق، كي يُكتب حدث
-- job.dead_lettered في معاملة الانتقال نفسها (Q-73، DS-10.R031). الحجز لم يعد ينقلها؛ يتخطاها فقط.

CREATE OR REPLACE FUNCTION audit.jobs_claim(p_worker text, p_now timestamptz, p_lease_seconds integer)
    RETURNS TABLE (tenant_id uuid, id uuid, claim_token uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
BEGIN
    RETURN QUERY
    UPDATE audit.jobs j
       SET status = 'running', attempts = j.attempts + 1, claim_token = gen_random_uuid(),
           locked_by = p_worker, lease_until = p_now + make_interval(secs => p_lease_seconds)
      FROM (SELECT x.tenant_id, x.id FROM audit.jobs x
             WHERE (x.status = 'queued' AND x.run_at <= p_now)
                OR (x.status = 'running' AND x.lease_until <= p_now
                    AND x.attempts < x.max_attempts)
             ORDER BY x.run_at, x.id
             LIMIT 1
             FOR UPDATE SKIP LOCKED) c
     WHERE j.tenant_id = c.tenant_id AND j.id = c.id
    RETURNING j.tenant_id, j.id, j.claim_token;
END
$$;

-- المنتهي إيجارها بعد آخر محاولة من كل المستأجرين (معرّفات فقط)؛ النقل إلى dead تحت RLS بقفل الصف.
CREATE FUNCTION audit.jobs_expired(p_now timestamptz, p_limit integer)
    RETURNS TABLE (tenant_id uuid, id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
    SELECT j.tenant_id, j.id FROM audit.jobs j
     WHERE j.status = 'running' AND j.lease_until <= p_now AND j.attempts >= j.max_attempts
     ORDER BY j.lease_until, j.id
     LIMIT p_limit
$$;

REVOKE ALL ON FUNCTION audit.jobs_expired(timestamptz, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.jobs_expired(timestamptz, integer) TO mansati_app;
