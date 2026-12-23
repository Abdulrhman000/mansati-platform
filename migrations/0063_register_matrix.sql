-- 0063 (T-206): مصفوفة السجل الخاصة بالجهة (C26؛ DS-05.R006؛ Q-288 البند 4).
--   - register.matrices: نسخ كاملة، يحررها شخص ويعتمدها غيره. الأحدث برقم النسخة، والمعتمدة لا تتغير.
--   - بلا نسخة معتمدة تسري مصفوفة المنصة ``config/register/register-matrix.json``.

CREATE SCHEMA IF NOT EXISTS register;

CREATE TABLE register.matrices (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    version        integer     NOT NULL CHECK (version >= 1),
    status         text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    content        jsonb       NOT NULL CHECK (jsonb_typeof(content) = 'object'),
    content_sha256 text        NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    editors        uuid[]      NOT NULL CHECK (cardinality(editors) >= 1),
    updated_at     timestamptz NOT NULL,
    approved_by    uuid,
    approved_at    timestamptz,
    PRIMARY KEY (tenant_id, version),
    FOREIGN KEY (tenant_id, approved_by) REFERENCES identity.users (tenant_id, id),
    CHECK (num_nonnulls(approved_by, approved_at) = CASE status WHEN 'approved' THEN 2 ELSE 0 END),
    CHECK (approved_by IS NULL OR approved_by <> ALL (editors))
);
CREATE UNIQUE INDEX matrix_one_draft ON register.matrices (tenant_id) WHERE status = 'draft';
COMMENT ON TABLE register.matrices IS
    'مصفوفة الموقع والموقف للجهة بنسخ؛ لا تسري نسخة قبل أن يعتمدها غير من حررها.';

-- لا نسخة تولد معتمدة، ولا يتغير المعتمد، ولا يُعتمد غير ما حُفظ، ولا يُحذف محرر من قائمة المحررين.
CREATE FUNCTION register.guard_matrix() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'register: a matrix starts as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = 'approved' OR NOT NEW.editors @> OLD.editors OR (NEW.status = 'approved' AND
       (NEW.content, NEW.content_sha256, NEW.editors)
       IS DISTINCT FROM (OLD.content, OLD.content_sha256, OLD.editors)) THEN
        RAISE EXCEPTION 'register: approved matrix is immutable' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_matrix BEFORE INSERT OR UPDATE ON register.matrices
    FOR EACH ROW EXECUTE FUNCTION register.guard_matrix();

ALTER TABLE register.matrices ENABLE ROW LEVEL SECURITY;
ALTER TABLE register.matrices FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON register.matrices
    USING (tenant_id = identity.current_tenant()) WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON register.matrices FROM PUBLIC;
GRANT USAGE ON SCHEMA register TO mansati_app;
GRANT SELECT, INSERT ON register.matrices TO mansati_app;
GRANT UPDATE (status, content, content_sha256, editors, updated_at, approved_by, approved_at)
    ON register.matrices TO mansati_app;
