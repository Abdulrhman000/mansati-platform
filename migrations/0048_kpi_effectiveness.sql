-- 0048 (T-108-cont2): اقتراح بنود الممارسة ومراجعة فاعلية المؤشر (C5؛ DS-03.R026؛ Q-300، Q-301).
--   - gap_engine.practice_rejections: بند مقترح رفضه إنسان فلا يُقترح ثانية. تأكيده لاحقاً يحذف الصف،
--     وكلاهما مُدقَّق. الاقتراح نفسه لا يُحفظ هنا: يُحسب في لقطة كل تشغيل بسببه.
--   - gap_engine.kpi_assessments: ما لا يُستنتج من السجل فيقرره إنسان: ملاءمة المؤشر للبند، ومبرر
--     المستهدف، ونسبة النتيجة إلى الخطط، والمقارنة المعيارية. إلحاقي؛ الأخير لكل جانب هو الساري.
--   - evidence.kpi_series.methodology_frequency: دورية القياس ضمن المنهجية (kpi-series 1.2.0، Q-307 البند 5)،
--     اختيارية ولا تُحفظ بلا معادلة.
--   - gap_engine.runs: سجل قرار kpi.effectiveness. NULL: لا مؤشر محتسباً، أو تشغيل قبل هذه الهجرة.

CREATE TABLE gap_engine.practice_rejections (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    framework_id uuid        NOT NULL,
    practice     text        NOT NULL CHECK (practice ~ '^(sop|mandate):[A-Za-z0-9._-]{1,40}$'),
    node_code    text        NOT NULL CHECK (node_code ~ '^[0-9A-Za-z.]{1,20}$'),
    rejected_by  uuid        NOT NULL,
    rejected_at  timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, framework_id, practice, node_code),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id)
);

CREATE TABLE gap_engine.kpi_assessments (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    seq               bigint      GENERATED ALWAYS AS IDENTITY,
    framework_id      uuid        NOT NULL,
    evidence_id       uuid        NOT NULL,
    node_code         text        NOT NULL CHECK (node_code ~ '^[0-9A-Za-z.]{1,20}$'),
    aspect            text        NOT NULL
        CHECK (aspect IN ('relevance', 'target_justification', 'attribution', 'benchmark')),
    outcome           text        NOT NULL CHECK (outcome IN ('confirmed', 'rejected')),
    note_ar           text        CHECK (length(note_ar) BETWEEN 1 AND 1000),
    evidence_item_ids uuid[]      NOT NULL DEFAULT '{}',
    assessed_by       uuid        NOT NULL,
    assessed_at       timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, seq),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, evidence_id) REFERENCES evidence.items (tenant_id, id),
    CHECK (note_ar IS NOT NULL OR (outcome = 'confirmed' AND aspect <> 'target_justification')),
    CHECK (cardinality(evidence_item_ids) > 0 OR NOT (
        aspect = 'benchmark' OR (aspect = 'attribution' AND outcome = 'confirmed')))
);
CREATE INDEX kpi_assessments_current
    ON gap_engine.kpi_assessments (tenant_id, framework_id, evidence_id, node_code, aspect, seq DESC);

COMMENT ON TABLE gap_engine.practice_rejections IS 'بند اقتُرح لممارسة ورفضه إنسان.';
COMMENT ON TABLE gap_engine.kpi_assessments IS
    'حكم إنسان على جانب من فاعلية مؤشر لا يُستنتج من السجل؛ إلحاقي.';

ALTER TABLE gap_engine.runs
    ADD COLUMN kpi_review_record_id uuid,
    ADD FOREIGN KEY (tenant_id, kpi_review_record_id)
        REFERENCES engines.decision_records (tenant_id, id);
COMMENT ON COLUMN gap_engine.runs.kpi_review_record_id IS
    'سجل kpi.effectiveness؛ NULL حين لا مؤشر محتسباً وقت التشغيل.';

ALTER TABLE evidence.kpi_series
    ADD COLUMN methodology_frequency text
        CHECK (methodology_frequency IN ('monthly', 'quarterly', 'semiannual', 'annual')),
    ADD CHECK (methodology_formula_ar IS NOT NULL OR methodology_frequency IS NULL);
GRANT UPDATE (methodology_frequency) ON evidence.kpi_series TO mansati_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['practice_rejections', 'kpi_assessments'] LOOP
        EXECUTE format('ALTER TABLE gap_engine.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE gap_engine.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON gap_engine.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON gap_engine.%I FROM PUBLIC', t);
    END LOOP;
END
$$;

GRANT SELECT, INSERT, DELETE ON gap_engine.practice_rejections TO mansati_app;
GRANT SELECT, INSERT ON gap_engine.kpi_assessments TO mansati_app;
