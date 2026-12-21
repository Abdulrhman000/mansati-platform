-- 0039 (T-106-cont2): يوم القفل بتوقيت المستأجر، ومنهجية سلسلة المؤشر (C4؛ DS-06.R007، DS-07.R007؛
-- Q-289 البند 8، Q-291 البند 2).
--   - evidence.lock_day: الدليل بلا تاريخ يقع في فترة يوم رفعه **بمنطقة المستأجر الزمنية**
--     (identity.tenants.timezone، 0015 و 0021؛ NULL = UTC)، والمربوط يوم رفع أصله. اسم المنطقة يتحقق منه
--     التطبيق من tzdata؛ إن لم تعرفه قاعدة البيانات فاليوم بتوقيت UTC (السلوك قبل هذه الهجرة) لا خطأ
--     يوقف الرفع. محفز الدليل (0037) يستدعي الدالة نفسها، فالكود والقاعدة يحسبان اليوم نفسه.
--   - kpi_series.methodology_*: منهجية المؤشر (kpi-series 1.1.0): المعادلة والمصدر معاً أو لا شيء،
--     والنطاق والعينة والوحدة المالكة اختيارية ولا تُحفظ بلا معادلة. الوحدة من وحدات المستأجر نفسه
--     (مفتاح مركب). تُعدَّل بعد الإنشاء (حدث kpi.updated)؛ القيم والاسم والوحدة لا تُعدَّل.

CREATE OR REPLACE FUNCTION evidence.lock_day(t uuid, d date, created timestamptz, linked_from uuid)
    RETURNS date LANGUAGE plpgsql STABLE AS $$
DECLARE
    at   timestamptz;
    zone text;
BEGIN
    IF d IS NOT NULL THEN
        RETURN d;
    END IF;
    at := coalesce(
        (SELECT o.created_at FROM evidence.items o WHERE o.tenant_id = t AND o.id = linked_from),
        created);
    zone := coalesce((SELECT n.timezone FROM identity.tenants n WHERE n.id = t), 'UTC');
    BEGIN
        RETURN (at AT TIME ZONE zone)::date;
    EXCEPTION WHEN invalid_parameter_value THEN
        RETURN (at AT TIME ZONE 'UTC')::date;
    END;
END
$$;

ALTER TABLE evidence.kpi_series
    ADD COLUMN methodology_formula_ar    text CHECK (length(methodology_formula_ar) BETWEEN 1 AND 1000),
    ADD COLUMN methodology_source_ar     text CHECK (length(methodology_source_ar) BETWEEN 1 AND 300),
    ADD COLUMN methodology_scope_ar      text CHECK (length(methodology_scope_ar) BETWEEN 1 AND 300),
    ADD COLUMN methodology_sample_ar     text CHECK (length(methodology_sample_ar) BETWEEN 1 AND 300),
    ADD COLUMN methodology_owner_unit_id uuid,
    ADD FOREIGN KEY (tenant_id, methodology_owner_unit_id)
        REFERENCES organization.units (tenant_id, id),
    ADD CHECK ((methodology_formula_ar IS NULL) = (methodology_source_ar IS NULL)),
    ADD CHECK (methodology_formula_ar IS NOT NULL OR (methodology_scope_ar IS NULL
               AND methodology_sample_ar IS NULL AND methodology_owner_unit_id IS NULL));

GRANT UPDATE (methodology_formula_ar, methodology_source_ar, methodology_scope_ar,
              methodology_sample_ar, methodology_owner_unit_id)
    ON evidence.kpi_series TO mansati_app;
