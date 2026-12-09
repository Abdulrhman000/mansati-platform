-- 0014 (T-024b): حذف الحمولة الصريحة للمهام والجداول (DS-10.R031). يسبقه في المعاملة نفسها تشفير
-- الحمولات القائمة (خطوة البيانات 0013 في app/shared/migrate.py). أي حمولة لم تُشفَّر تُفشل الهجرة كلها.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM audit.jobs WHERE payload_enc IS NULL)
       OR EXISTS (SELECT 1 FROM audit.job_schedules WHERE payload_enc IS NULL) THEN
        RAISE EXCEPTION 'حمولة مهمة صريحة لم تُشفَّر؛ لا حذف للعمود';
    END IF;
END
$$;

ALTER TABLE audit.jobs DROP COLUMN payload;
ALTER TABLE audit.jobs ALTER COLUMN payload_enc SET NOT NULL;
-- نسخة الصيغة (1) + nonce (12) + الوسم (16) على الأقل
ALTER TABLE audit.jobs ADD CONSTRAINT jobs_payload_enc_size CHECK (length(payload_enc) >= 29);

ALTER TABLE audit.job_schedules DROP COLUMN payload;
ALTER TABLE audit.job_schedules ALTER COLUMN payload_enc SET NOT NULL;
ALTER TABLE audit.job_schedules
    ADD CONSTRAINT job_schedules_payload_enc_size CHECK (length(payload_enc) >= 29);
