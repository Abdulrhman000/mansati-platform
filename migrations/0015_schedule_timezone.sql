-- 0015 (T-024c): منطقة زمنية IANA لكل جدول (Q-66، DS-10.R010)، وتعديل الجداول من التطبيق.
--
-- identity.tenants.timezone: منطقة المستأجر الافتراضية لجداوله (NULL = UTC). لا مسار يضبطها بعد؛
-- إعدادات المستأجر تأتي مع مهامها. صحة الاسم يتحقق منها التطبيق بقاعدة tzdata (cron.load_zone).
ALTER TABLE identity.tenants
    ADD COLUMN timezone text CHECK (timezone IS NULL OR length(timezone) BETWEEN 1 AND 64);

-- الجداول القائمة كانت بتوقيت UTC (T-008)، فتبقى عليه.
ALTER TABLE audit.job_schedules
    ADD COLUMN timezone text NOT NULL DEFAULT 'UTC' CHECK (length(timezone) BETWEEN 1 AND 64);
ALTER TABLE audit.job_schedules ALTER COLUMN timezone DROP DEFAULT;

-- update_schedule: الموعد والمنطقة واللحاق والحمولة (مشفرة). الاسم والنوع والمستأجر ثابتة.
GRANT UPDATE (cron, interval_seconds, timezone, anchor_at, catchup, payload_enc)
    ON audit.job_schedules TO mansati_app;
