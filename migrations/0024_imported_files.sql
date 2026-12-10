-- 0024 (T-016a): سجل الملفات المستوردة لمنفذ الموصلات S11 (C19، file_import؛ DS-07.R011، DS-10.R026).
-- صف لكل ملف قبله المستورد بعد فحص نوعه من المحتوى وحدوده: بصمته ونوعه وحجمه وبياناته الوصفية
-- الحتمية، والأصل إن كان مرفقاً مستخرجاً من إيميل (parent_id، depth).
--
-- **لا محتوى خام هنا:** البايتات مشفرة بمفتاح بيانات المستأجر في مخزن الملفات
-- (files/<tenant_id>/<sha256[0:2]>/<sha256>)، والصف يحمل البصمة مرجعاً لها.
-- **مشفر:** الاسم الأصلي والبيانات الوصفية سرية أو شخصية (evidence-item: file و extracted_metadata)
-- فتُشفَّر بمفتاح بيانات المستأجر؛ البصمة والنوع والحجم صريحة للفهرسة والمطابقة.
-- **إلحاقي:** دور التطبيق يقرأ ويُدرج فقط؛ الاستيراد نفسه مرتين صفان لبصمة واحدة.

CREATE SCHEMA IF NOT EXISTS integration;

CREATE TABLE integration.imported_files (
    tenant_id    uuid        NOT NULL,
    id           uuid        NOT NULL,
    connector    text        NOT NULL CHECK (connector IN ('file_import')),
    sha256       text        NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    media_type   text        NOT NULL CHECK (media_type ~ '^[a-z]+/[a-z0-9.+-]{1,120}$'),
    size_bytes   bigint      NOT NULL CHECK (size_bytes >= 1),
    -- نسخة الصيغة (1) + nonce (12) + الوسم (16) على الأقل (0014)
    name_enc     bytea       NOT NULL CHECK (length(name_enc) >= 29),
    metadata_enc bytea       NOT NULL CHECK (length(metadata_enc) >= 29),
    parent_id    uuid,
    depth        smallint    NOT NULL CHECK (depth >= 0),
    imported_at  timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES integration.imported_files (tenant_id, id),
    -- المرفق المستخرج وحده له أصل، وعمقه أكبر من الصفر.
    CHECK ((parent_id IS NULL) = (depth = 0)),
    CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE INDEX imported_files_sha ON integration.imported_files (tenant_id, sha256);
CREATE INDEX imported_files_parent ON integration.imported_files (tenant_id, parent_id)
    WHERE parent_id IS NOT NULL;

COMMENT ON TABLE integration.imported_files IS
    'ملف مستورد (C19، S11): البصمة والنوع من المحتوى والحجم، والاسم والبيانات الوصفية مشفرة.';

ALTER TABLE integration.imported_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE integration.imported_files FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON integration.imported_files
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON integration.imported_files FROM PUBLIC;
GRANT USAGE ON SCHEMA integration TO mansati_app;
GRANT SELECT, INSERT ON integration.imported_files TO mansati_app;
