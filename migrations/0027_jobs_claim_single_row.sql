-- 0027 (T-026b، Q-191، Q-207): حجز مهمة واحدة بالضبط لكل استدعاء، أياً كانت خطة المخطِّط (C13،
-- DS-10.R004، DS-10.R007).
--
-- كان المرشح استعلاماً فرعياً في FROM: UPDATE audit.jobs j ... FROM (SELECT ... LIMIT 1 FOR UPDATE
-- SKIP LOCKED) c. حين يحلّل autovacuum الجدول وهو فارغ (بعد تفريغ الطابور) يقدّر المخطِّط j بصف واحد
-- فيجعله الحلقة الخارجية ويعيد مسح الاستعلام الفرعي لكل صف منه. الصف الذي حدّثه الأمر نفسه يُتخطى عند
-- إعادة القفل، فيعيد الاستعلام الفرعي المهمة التالية: استدعاء واحد يحجز مهمتين أو أكثر، والتطبيق يأخذ
-- الأولى، والباقية تبقى running برمز حجز لا يعرفه أحد حتى ينتهي إيجارها.
--
-- الإصلاح: المرشح في CTE بـ MATERIALIZED، يُحسب مرة واحدة ويُقرأ من ناتجه المخزن مهما أُعيد مسحه.
-- الشروط والترتيب والإيجار ورمز الحجز كما في 0016 بلا تغيير.

CREATE OR REPLACE FUNCTION audit.jobs_claim(p_worker text, p_now timestamptz, p_lease_seconds integer)
    RETURNS TABLE (tenant_id uuid, id uuid, claim_token uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
BEGIN
    RETURN QUERY
    WITH c AS MATERIALIZED (
        SELECT x.tenant_id, x.id FROM audit.jobs x
         WHERE (x.status = 'queued' AND x.run_at <= p_now)
            OR (x.status = 'running' AND x.lease_until <= p_now
                AND x.attempts < x.max_attempts)
         ORDER BY x.run_at, x.id
         LIMIT 1
         FOR UPDATE SKIP LOCKED
    )
    UPDATE audit.jobs j
       SET status = 'running', attempts = j.attempts + 1, claim_token = gen_random_uuid(),
           locked_by = p_worker, lease_until = p_now + make_interval(secs => p_lease_seconds)
      FROM c
     WHERE j.tenant_id = c.tenant_id AND j.id = c.id
    RETURNING j.tenant_id, j.id, j.claim_token;
END
$$;

REVOKE ALL ON FUNCTION audit.jobs_claim(text, timestamptz, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.jobs_claim(text, timestamptz, integer) TO mansati_app;
