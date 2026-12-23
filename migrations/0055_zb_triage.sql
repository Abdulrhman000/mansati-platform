-- 0055 (T-202): قواعد الفرز وقراراته في محرك التصفير (C25، T-200 ZB-2 و ZB-3؛ DS-04.R003، DS-04.R006،
-- Q-328).
--   - procedure_steps.performer: من ينفذ الخطوة (Q-328 البند 9). ما حُصر قبلها «غير محدد»، بلا تخمين.
--   - rulesets: نسخ القواعد لكل مستأجر. مسودة واحدة، ثم معتمدة لا تتغير، اعتمدها إنسان لم يحررها.
--   - triage_runs: كل فرز لخط أساس مجمّد بنسخة قواعد معتمدة، وسجل قراره (engines.decision_records) الذي
--     يحمل المدخلات والتشخيص والسلّم مشفرة. هنا الروابط ومقاييس الأسبقية وحدها.
--   - triage_decisions: المسار المقترح لخطوة. لا يسري قبل اعتماد غير من فرز، ويُحسم مرة واحدة. الحذف
--     والدمج يلزمهما صاحب A في RACI ومرجع موافقته.
--   - portfolio_rankings: ترتيب الإجراءات بسجل قرار triage.mcda.

ALTER TABLE zero_bureaucracy.procedure_steps ADD COLUMN performer text NOT NULL
    DEFAULT 'unspecified' CHECK (performer IN ('customer', 'employee', 'unspecified'));

CREATE TABLE zero_bureaucracy.rulesets (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    version        integer     NOT NULL CHECK (version >= 1),
    status         text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    content        jsonb       NOT NULL CHECK (jsonb_typeof(content) = 'object'),
    content_sha256 text        NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    editors        uuid[]      NOT NULL CHECK (cardinality(editors) >= 1),
    updated_at     timestamptz NOT NULL,
    approved_by    uuid,
    approved_at    timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, version),
    CHECK (num_nonnulls(approved_by, approved_at) = CASE status WHEN 'approved' THEN 2 ELSE 0 END),
    CHECK (approved_by IS NULL OR approved_by <> ALL (editors))
);
CREATE UNIQUE INDEX ruleset_one_draft ON zero_bureaucracy.rulesets (tenant_id)
    WHERE status = 'draft';

CREATE TABLE zero_bureaucracy.triage_runs (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    id                 uuid        NOT NULL,
    procedure_id       uuid        NOT NULL,
    version_id         uuid        NOT NULL,
    ruleset_id         uuid        NOT NULL,
    decision_record_id uuid        NOT NULL,
    measures           jsonb       NOT NULL CHECK (jsonb_typeof(measures) = 'object'),
    run_no             integer     NOT NULL CHECK (run_no >= 1),
    run_by             uuid        NOT NULL,
    run_at             timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, procedure_id, run_no),
    FOREIGN KEY (tenant_id, procedure_id) REFERENCES zero_bureaucracy.procedures (tenant_id, id),
    FOREIGN KEY (tenant_id, version_id)
        REFERENCES zero_bureaucracy.procedure_versions (tenant_id, id),
    FOREIGN KEY (tenant_id, ruleset_id) REFERENCES zero_bureaucracy.rulesets (tenant_id, id),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id)
);

CREATE TABLE zero_bureaucracy.triage_decisions (
    tenant_id               uuid        NOT NULL REFERENCES identity.tenants (id),
    id                      uuid        NOT NULL,
    run_id                  uuid        NOT NULL,
    step_no                 integer     NOT NULL CHECK (step_no BETWEEN 1 AND 999),
    path                    text        NOT NULL CHECK (path IN (
        'eliminate', 'merge', 'simplify', 'replace', 'zero_input', 'proactive',
        'automate_deterministic', 'agentic_handoff')),
    status                  text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    decided_by              uuid,
    decided_at              timestamptz,
    accountable_position_id uuid,
    note_ar                 text        CHECK (length(note_ar) BETWEEN 1 AND 300),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, run_id, step_no),
    FOREIGN KEY (tenant_id, run_id) REFERENCES zero_bureaucracy.triage_runs (tenant_id, id),
    FOREIGN KEY (tenant_id, accountable_position_id)
        REFERENCES organization.positions (tenant_id, id),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL),
    CHECK ((status = 'approved' AND path IN ('eliminate', 'merge'))
           = (accountable_position_id IS NOT NULL)),
    CHECK (accountable_position_id IS NULL OR note_ar IS NOT NULL)
);

CREATE TABLE zero_bureaucracy.portfolio_rankings (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    ranking_no         integer     NOT NULL CHECK (ranking_no >= 1),
    ruleset_id         uuid        NOT NULL,
    decision_record_id uuid        NOT NULL,
    run_by             uuid        NOT NULL,
    run_at             timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, ranking_no),
    FOREIGN KEY (tenant_id, ruleset_id) REFERENCES zero_bureaucracy.rulesets (tenant_id, id),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id)
);

COMMENT ON TABLE zero_bureaucracy.rulesets IS
    'zb_ruleset: قواعد الفرز بنسخة، كل قيمة بأساسها ومصدرها؛ تُستخدم بعد اعتماد إنسان لم يحررها.';
COMMENT ON TABLE zero_bureaucracy.triage_runs IS 'فرز خط أساس مجمّد، بسجل قراره.';
COMMENT ON TABLE zero_bureaucracy.triage_decisions IS
    'المسار المقترح لخطوة؛ لا يسري منه إلا المعتمد في آخر فرز للإجراء.';
COMMENT ON TABLE zero_bureaucracy.portfolio_rankings IS 'ترتيب الإجراءات بسجل قرار triage.mcda.';

CREATE FUNCTION zero_bureaucracy.ruleset_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'approved' OR TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'an approved ruleset does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.version) IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.version)
            OR NOT OLD.editors <@ NEW.editors
            OR (NEW.status = 'approved' AND NEW.content_sha256 <> OLD.content_sha256) THEN
        RAISE EXCEPTION 'the ruleset identity and its editors do not change'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER ruleset_guard BEFORE UPDATE OR DELETE ON zero_bureaucracy.rulesets
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.ruleset_guard();

-- الفرز على مجمّد وبقواعد معتمدة، ولو كُتب من غير الخدمة.
CREATE FUNCTION zero_bureaucracy.run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM zero_bureaucracy.procedure_versions v
                   WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.version_id
                     AND v.procedure_id = NEW.procedure_id AND v.status = 'frozen')
            OR NOT EXISTS (SELECT 1 FROM zero_bureaucracy.rulesets r
                           WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.ruleset_id
                             AND r.status = 'approved') THEN
        RAISE EXCEPTION 'a triage needs a frozen baseline and an approved ruleset'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER run_guard BEFORE INSERT ON zero_bureaucracy.triage_runs
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.run_guard();

CREATE FUNCTION zero_bureaucracy.decision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'a decision starts pending' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'a decision is taken once' USING ERRCODE = 'check_violation';
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.run_id, OLD.step_no, OLD.path)
            IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.run_id, NEW.step_no, NEW.path)
            OR EXISTS (SELECT 1 FROM zero_bureaucracy.triage_runs r
                       WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.run_id
                         AND r.run_by = NEW.decided_by) THEN
        RAISE EXCEPTION 'the proposal does not change and its author does not decide it'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER decision_guard BEFORE INSERT OR UPDATE OR DELETE ON zero_bureaucracy.triage_decisions
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.decision_guard();

CREATE FUNCTION zero_bureaucracy.append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'triage history does not change' USING ERRCODE = 'check_violation';
END
$$;
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON zero_bureaucracy.triage_runs
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.append_only();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON zero_bureaucracy.portfolio_rankings
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.append_only();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['rulesets', 'triage_runs', 'triage_decisions',
                             'portfolio_rankings'] LOOP
        EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON zero_bureaucracy.%I'
                       ' FOR EACH STATEMENT EXECUTE FUNCTION zero_bureaucracy.no_truncate()', t);
        EXECUTE format('ALTER TABLE zero_bureaucracy.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE zero_bureaucracy.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON zero_bureaucracy.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON zero_bureaucracy.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON zero_bureaucracy.%I TO mansati_app', t);
    END LOOP;
END
$$;

GRANT UPDATE (status, content, content_sha256, editors, updated_at, approved_by, approved_at)
    ON zero_bureaucracy.rulesets TO mansati_app;
GRANT UPDATE (status, decided_by, decided_at, accountable_position_id, note_ar)
    ON zero_bureaucracy.triage_decisions TO mansati_app;
