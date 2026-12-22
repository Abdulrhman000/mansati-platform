-- 0052 (T-120): فهرس مكتبة المراجع (C3؛ CR-005، DS-10.R015 بالكلمات وحده، DS-11.R011).
--   - framework.library_documents: مرجع وطبعة ولغة مفهرسة، وحالة حقوق استعمالها.
--   - framework.library_pages: نص كل صفحة ومتجه كلماتها. بحث PostgreSQL المدمج وحده، بلا امتداد.
--   مشتركان بين المستأجرين: لا بيانات مستأجر هنا، فلا RLS، وجائزة الجهة الداخلية لا تدخلهما.
--   يكتبهما المالك وحده (أمر المشغّل app.framework.library install)، والتطبيق يقرأ.

CREATE TABLE framework.library_documents (
    reference_id text        NOT NULL CHECK (reference_id ~ '^[a-z0-9][a-z0-9.-]{0,59}$'),
    edition      text        NOT NULL CHECK (length(btrim(edition)) BETWEEN 1 AND 60),
    language     text        NOT NULL CHECK (language IN ('ar', 'en')),
    release      text        NOT NULL
                 CHECK (release IN ('owner_test_only', 'unreviewed', 'client_allowed')),
    text_reviews jsonb       NOT NULL,
    page_count   integer     NOT NULL CHECK (page_count BETWEEN 1 AND 9999),
    installed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (reference_id, edition, language),
    CHECK (jsonb_typeof(text_reviews) = 'array'
           AND jsonb_array_length(text_reviews) <> 1)
);
COMMENT ON TABLE framework.library_documents IS
    'مراجع المكتبة المفهرسة بطبعاتها وحالة حقوق استعمالها؛ يستبدلها أمر المشغّل كاملة.';

CREATE TABLE framework.library_pages (
    reference_id text     NOT NULL,
    edition      text     NOT NULL,
    language     text     NOT NULL,
    page         integer  NOT NULL CHECK (page BETWEEN 1 AND 9999),
    body         text     NOT NULL CHECK (length(body) BETWEEN 1 AND 200000),
    text_source  text     NOT NULL CHECK (text_source IN ('extracted', 'ocr', 'transcribed')),
    search       tsvector NOT NULL,
    PRIMARY KEY (reference_id, edition, language, page),
    FOREIGN KEY (reference_id, edition, language)
        REFERENCES framework.library_documents (reference_id, edition, language) ON DELETE CASCADE
);
CREATE INDEX library_pages_search ON framework.library_pages USING gin (search);
COMMENT ON TABLE framework.library_pages IS
    'نص صفحات المراجع للبحث وحده؛ لا مسار يعيد صفحة كاملة، ولا يصل نصها إلى نموذج مستضاف.';

REVOKE ALL ON framework.library_documents, framework.library_pages FROM PUBLIC, mansati_app;
-- مصدر النص ومراجعوه للمشغّل وحده، فلا تصل إليهما خدمة البحث.
GRANT SELECT (reference_id, edition, language, release, page_count, installed_at)
    ON framework.library_documents TO mansati_app;
GRANT SELECT (reference_id, edition, language, page, body, search)
    ON framework.library_pages TO mansati_app;
