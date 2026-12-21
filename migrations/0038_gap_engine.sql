-- 0038 (T-108): محرك الفجوات (C5؛ DS-03.R026، DS-06.R007، DS-07.R007) وحقلا CR-004 البند 2 في C3.
--   - framework.nodes: نية المعيار والإلزام (framework-criterion 1.4.0). NULL: لم يُحدَّد، ومحرك الفجوات
--     يعامله إلزامياً. النسخ المنشورة لا تُمس، وبصمتها لا تتغير (الحقلان خارجها حين يغيبان).
--   - gap_engine.runs: تشغيل واحد لإطار = سجلا قرار (coverage.weighted ثم gap.detect). النتيجة نفسها في
--     سجل القرار مشفرة؛ هنا المعرّفات والعدد والوقت ومن طلب. إلحاقي.
--   - gap_engine.practice_links: ربط بشري لإجراء أو اختصاص ببند إطار بالرمز (لا بمعرّف النسخة، فيبقى
--     عبر النسخ). الممارسة بلا ربط فجوة undocumented_practice. تُزال الوصلة بحذفها، وكلاهما مُدقَّق.

ALTER TABLE framework.nodes
    ADD COLUMN intent_ar  text CHECK (length(intent_ar) BETWEEN 1 AND 2000),
    ADD COLUMN obligation text CHECK (obligation IN ('mandatory', 'advisory'));

CREATE SCHEMA IF NOT EXISTS gap_engine;

CREATE TABLE gap_engine.runs (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    id                 uuid        NOT NULL,
    framework_id       uuid        NOT NULL,
    version_id         uuid        NOT NULL,
    coverage_record_id uuid        NOT NULL,
    gap_record_id      uuid        NOT NULL,
    gaps               integer     NOT NULL CHECK (gaps >= 0),
    computed_by        uuid        NOT NULL,
    computed_at        timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, version_id) REFERENCES framework.versions (tenant_id, id),
    FOREIGN KEY (tenant_id, coverage_record_id) REFERENCES engines.decision_records (tenant_id, id),
    FOREIGN KEY (tenant_id, gap_record_id) REFERENCES engines.decision_records (tenant_id, id)
);
CREATE INDEX runs_latest ON gap_engine.runs (tenant_id, framework_id, computed_at DESC, id);

CREATE TABLE gap_engine.practice_links (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    framework_id uuid        NOT NULL,
    practice     text        NOT NULL CHECK (practice ~ '^(sop|mandate):[A-Za-z0-9._-]{1,40}$'),
    node_code    text        NOT NULL CHECK (node_code ~ '^[0-9A-Za-z.]{1,20}$'),
    linked_by    uuid        NOT NULL,
    linked_at    timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, framework_id, practice, node_code),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id)
);

COMMENT ON TABLE gap_engine.runs IS 'تشغيل محرك الفجوات (C5) لإطار: سجلا قراره ووقته ومن طلبه.';
COMMENT ON TABLE gap_engine.practice_links IS 'ربط إنسان لممارسة (إجراء أو اختصاص) ببند إطار.';

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['runs', 'practice_links'] LOOP
        EXECUTE format('ALTER TABLE gap_engine.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE gap_engine.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON gap_engine.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON gap_engine.%I FROM PUBLIC', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA gap_engine TO mansati_app;
GRANT SELECT, INSERT ON gap_engine.runs TO mansati_app;
GRANT SELECT, INSERT, DELETE ON gap_engine.practice_links TO mansati_app;
GRANT UPDATE (intent_ar, obligation) ON framework.nodes TO mansati_app;
