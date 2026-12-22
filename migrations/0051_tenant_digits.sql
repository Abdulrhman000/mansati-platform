-- 0051 (T-113): صورة الأرقام في ملفات التصدير identity.tenants.digits (C1، C8؛ CLAUDE.md §5).
--
-- western (0–9) افتراضاً، أو arabic_indic (٠–٩)؛ يعدّله مدير النظام بـ settings.manage مع حدث التدقيق
-- القائم. يخص عرض النص والخلايا الرقمية؛ الرموز والبصمات والتواريخ تبقى غربية دائماً.
ALTER TABLE identity.tenants
    ADD COLUMN digits text NOT NULL DEFAULT 'western'
        CHECK (digits IN ('western', 'arabic_indic'));

GRANT UPDATE (digits) ON identity.tenants TO mansati_app;
