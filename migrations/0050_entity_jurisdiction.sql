-- 0050 (T-119-cont): اختصاص الجهة المكاني (Q-310 البندان 1 و 2؛ DS-06.R004، DS-03.R026).
--
-- identity.tenants.entity_jurisdiction: اتحادية أو أبوظبي أو دبي، يضبطه مدير النظام بـ settings.manage
-- مع حدث تدقيق. NULL = غير محدد، ولا يُفترض اختصاص لمستأجر قائم.
-- gap_engine.runs.entity_jurisdiction: الاختصاص الذي حُسب به التشغيل، فيظهر قديماً إن غيّر الاختصاص
-- الجديد إلزام إطاره. التشغيلات السابقة كلها حُسبت وهو غير محدد، فـ NULL وصف صحيح لها.
ALTER TABLE identity.tenants
    ADD COLUMN entity_jurisdiction text
        CHECK (entity_jurisdiction IN ('uae_federal', 'abu_dhabi', 'dubai'));
GRANT UPDATE (entity_jurisdiction) ON identity.tenants TO mansati_app;

ALTER TABLE gap_engine.runs
    ADD COLUMN entity_jurisdiction text
        CHECK (entity_jurisdiction IN ('uae_federal', 'abu_dhabi', 'dubai'));

COMMENT ON COLUMN identity.tenants.entity_jurisdiction IS
    'اختصاص الجهة المكاني؛ NULL غير محدد (Q-310).';
COMMENT ON COLUMN gap_engine.runs.entity_jurisdiction IS
    'اختصاص الجهة وقت التشغيل؛ NULL كان غير محدد.';
