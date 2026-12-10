-- 0023 (T-015a): سجل القرار decision_record لمنفذ المحركات الحتمية S4 (C17، decision-record 1.0.0؛
-- DS-01.R008، DS-10.R004). صف لكل نتيجة محرك: المعرّف والإصدار والحتمية والبذرة، وبصمتا المدخلات
-- والمخرجات، ومفاتيح التبرير، ومن أطلق التشغيل.
--
-- **قابل لإعادة الإنتاج:** لقطة المدخلات محفوظة مع السجل، فإعادة التشغيل من السجل تعيد output_hash
-- نفسه (A2). **مشفر:** المدخلات والمخرجات سرية (x-sensitivity: confidential) فتُشفَّر بمفتاح بيانات
-- المستأجر (DS-10.R031)، والبصمات والمعرّفات صريحة للفهرسة والمقارنة.
-- **إلحاقي:** دور التطبيق يقرأ ويُدرج فقط؛ التصحيح سجل جديد يشير إلى سابقه (supersedes).

CREATE SCHEMA IF NOT EXISTS engines;

CREATE TABLE engines.decision_records (
    tenant_id      uuid        NOT NULL,
    id             uuid        NOT NULL,
    engine_id      text        NOT NULL CHECK (engine_id ~ '^[a-z][a-z0-9_.]{2,60}$'),
    engine_version text        NOT NULL CHECK (engine_version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'),
    determinism    text        NOT NULL CHECK (determinism IN ('exact', 'seeded')),
    seed           bigint      CHECK (seed >= 0),
    input_hash     text        NOT NULL CHECK (input_hash ~ '^[a-f0-9]{64}$'),
    output_hash    text        NOT NULL CHECK (output_hash ~ '^[a-f0-9]{64}$'),
    inputs_ref     text        NOT NULL CHECK (length(inputs_ref) BETWEEN 1 AND 200),
    -- نسخة الصيغة (1) + nonce (12) + الوسم (16) على الأقل (0014)
    inputs_enc     bytea       NOT NULL CHECK (length(inputs_enc) >= 29),
    output_enc     bytea       NOT NULL CHECK (length(output_enc) >= 29),
    rationale_keys text[]      NOT NULL DEFAULT '{}'
        CHECK (array_position(rationale_keys, NULL) IS NULL),
    computed_at    timestamptz NOT NULL,
    triggered_by   text        NOT NULL
        CHECK (triggered_by IN ('user', 'pipeline', 'schedule', 'threshold', 'event')),
    supersedes     uuid,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, supersedes) REFERENCES engines.decision_records (tenant_id, id),
    -- البذرة للمحاكاة وحدها، وإلزامية لها (decision-record: seeded مع حفظ البذرة).
    CHECK ((determinism = 'seeded') = (seed IS NOT NULL)),
    CHECK (supersedes IS NULL OR supersedes <> id)
);
CREATE INDEX decision_records_engine ON engines.decision_records (tenant_id, engine_id, computed_at);
CREATE INDEX decision_records_input ON engines.decision_records (tenant_id, engine_id, input_hash);

COMMENT ON TABLE engines.decision_records IS
    'decision_record (C17، S4): نتيجة محرك حتمي ببصمتي المدخلات والمخرجات ولقطة مدخلات مشفرة.';

ALTER TABLE engines.decision_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE engines.decision_records FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON engines.decision_records
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON engines.decision_records FROM PUBLIC;
GRANT USAGE ON SCHEMA engines TO mansati_app;
GRANT SELECT, INSERT ON engines.decision_records TO mansati_app;
