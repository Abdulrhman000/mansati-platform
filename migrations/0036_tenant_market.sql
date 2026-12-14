-- 0036 (T-109-cont2): سوق المستأجر identity.tenants.market (Q-242؛ DS-05.R003، DS-05.R002).
--
-- ae (الإمارات) أو sa (السعودية): تقرؤه بوابة النص (C7) فلا تطبّق بنداً أو مصطلحاً من سوق آخر (Q-230).
-- يُضبط عند التأهيل (create_tenant، Q-14) ويعدّله مدير النظام بـ settings.manage مع حدث تدقيق.
-- بلا قيمة افتراضية (Q-242): المستأجر القائم قبل هذه الهجرة يبقى NULL حتى يضبطه مديره، والبوابة
-- ترفض العمل له (فشل مغلق) بدل أن تفترض سوقاً.
ALTER TABLE identity.tenants
    ADD COLUMN market text CHECK (market IS NULL OR market IN ('ae', 'sa'));

GRANT UPDATE (market) ON identity.tenants TO mansati_app;
