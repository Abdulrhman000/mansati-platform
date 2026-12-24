-- 0066 (T-203): استيراد ملف أداة التصفير إلى مسودة قواعد (C25، T-200 §2).
--   - ruleset_imports: كل استيراد بملفه المحفوظ (integration.imported_files)، وبصمة المحتوى الذي
--     أنتجه، وحساب كل عنصر في الملف: مستورد بموضعه، أو غير مستورد بسببه. إضافة فقط.
--   - الاستيراد لا يفعّل شيئاً: لا يُكتب إلا على مسودة، ومن استورد من محرريها، فلا يعتمدها
--     (قيد rulesets في 0055).

CREATE TABLE zero_bureaucracy.ruleset_imports (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    import_no      integer     NOT NULL CHECK (import_no >= 1),
    ruleset_id     uuid        NOT NULL,
    content_sha256 text        NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    file_id        uuid        NOT NULL,
    file_sha256    text        NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
    report         jsonb       NOT NULL CHECK (jsonb_typeof(report) = 'object'),
    imported_by    uuid        NOT NULL,
    imported_at    timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, import_no),
    FOREIGN KEY (tenant_id, ruleset_id) REFERENCES zero_bureaucracy.rulesets (tenant_id, id),
    FOREIGN KEY (tenant_id, file_id) REFERENCES integration.imported_files (tenant_id, id)
);
CREATE INDEX ruleset_imports_ruleset ON zero_bureaucracy.ruleset_imports (tenant_id, ruleset_id);
COMMENT ON TABLE zero_bureaucracy.ruleset_imports IS
    'استيراد ملف أداة التصفير إلى مسودة قواعد، وحساب كل ما في الملف؛ لا يفعّل شيئاً.';

CREATE FUNCTION zero_bureaucracy.import_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM zero_bureaucracy.rulesets r
                   WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.ruleset_id
                     AND r.status = 'draft' AND r.content_sha256 = NEW.content_sha256
                     AND NEW.imported_by = ANY (r.editors)) THEN
        RAISE EXCEPTION 'an import writes a draft and its importer is an editor of it'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER import_guard BEFORE INSERT ON zero_bureaucracy.ruleset_imports
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.import_guard();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON zero_bureaucracy.ruleset_imports
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.append_only();
CREATE TRIGGER no_truncate BEFORE TRUNCATE ON zero_bureaucracy.ruleset_imports
    FOR EACH STATEMENT EXECUTE FUNCTION zero_bureaucracy.no_truncate();

ALTER TABLE zero_bureaucracy.ruleset_imports ENABLE ROW LEVEL SECURITY;
ALTER TABLE zero_bureaucracy.ruleset_imports FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON zero_bureaucracy.ruleset_imports
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON zero_bureaucracy.ruleset_imports FROM PUBLIC;
GRANT SELECT, INSERT ON zero_bureaucracy.ruleset_imports TO mansati_app;
