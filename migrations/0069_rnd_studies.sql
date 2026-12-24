-- 0069 (T-209): إشارات البحث والتطوير ودراساتها (C24؛ DS-09.R007، DS-09.R009، DS-09.R010).
--   - maturity.rnd_policies: عتبات الجهة بنسخ، يعتمدها غير من حررها.
--   - maturity.rnd_studies: دراسة فتحتها إشارة تجاوزت عتبتها، بسجل قرارها.
--   - maturity.rnd_assessments: أثر الدراسة الصافي بسجل قراره. إلحاقي، ومنه سبب كل إسقاط.
-- القاعدة تفرض مع الخدمة: لا دراسة بلا سجل تجاوز عتبة معتمدة، ولا دراسة تجتاز أو تسقط بلا سجل أثر
-- بالحكم نفسه. وليس هنا اعتماد ولا تنفيذ: الدراسة التي اجتازت تنتظر المصنع وقرار إنسان.

CREATE TABLE maturity.rnd_policies (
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
    CHECK (num_nonnulls(approved_by, approved_at) = CASE status WHEN 'approved' THEN 2 ELSE 0 END),
    CHECK (approved_by IS NULL OR approved_by <> ALL (editors))
);
CREATE UNIQUE INDEX rnd_policy_one_draft ON maturity.rnd_policies (tenant_id) WHERE status = 'draft';
CREATE TRIGGER guard_rnd_policy BEFORE UPDATE ON maturity.rnd_policies
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_policy();

CREATE TABLE maturity.rnd_studies (
    tenant_id          uuid          NOT NULL REFERENCES identity.tenants (id),
    id                 uuid          NOT NULL,
    seq                bigint        GENERATED ALWAYS AS IDENTITY,
    signal             text          NOT NULL
        CHECK (signal IN ('drift', 'framework_change', 'bottleneck', 'peer')),
    subject_key        text          NOT NULL CHECK (length(subject_key) BETWEEN 3 AND 200),
    agent_id           uuid,
    unit_id            uuid,
    policy_version     integer       NOT NULL,
    decision_record_id uuid          NOT NULL,
    value              numeric(14,2) NOT NULL,
    status             text          NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'passed', 'dropped')),
    present            boolean       NOT NULL DEFAULT true,
    opened_at          timestamptz   NOT NULL,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, agent_id) REFERENCES agents.agent_definitions (tenant_id, id),
    FOREIGN KEY (tenant_id, policy_version) REFERENCES maturity.rnd_policies (tenant_id, version),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id),
    CHECK (num_nonnulls(agent_id, unit_id) >= 1)
);
CREATE UNIQUE INDEX rnd_study_one_active ON maturity.rnd_studies (tenant_id, signal, subject_key)
    WHERE status IN ('open', 'passed');
CREATE INDEX rnd_study_agent ON maturity.rnd_studies (tenant_id, agent_id, seq);

CREATE TABLE maturity.rnd_assessments (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    study_id           uuid        NOT NULL,
    number             integer     NOT NULL CHECK (number >= 1),
    verdict            text        NOT NULL CHECK (verdict IN ('incomplete', 'passed', 'dropped')),
    drop_reason        text        CHECK (drop_reason IN ('mandate_conflict', 'below_threshold')),
    policy_version     integer     NOT NULL,
    decision_record_id uuid        NOT NULL,
    reach_record_id    uuid,
    note_ar            text        CHECK (length(btrim(note_ar)) BETWEEN 3 AND 500),
    assessed_by        uuid        NOT NULL,
    assessed_at        timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, study_id, number),
    FOREIGN KEY (tenant_id, study_id) REFERENCES maturity.rnd_studies (tenant_id, id),
    FOREIGN KEY (tenant_id, policy_version) REFERENCES maturity.rnd_policies (tenant_id, version),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id),
    FOREIGN KEY (tenant_id, reach_record_id) REFERENCES engines.decision_records (tenant_id, id),
    FOREIGN KEY (tenant_id, assessed_by) REFERENCES identity.users (tenant_id, id),
    CHECK ((verdict = 'dropped') = (drop_reason IS NOT NULL))
);

COMMENT ON TABLE maturity.rnd_policies IS 'عتبات إشارات البحث والتطوير والجدوى بمصادرها؛ لا دراسة قبل اعتماد نسخة.';
COMMENT ON TABLE maturity.rnd_studies IS 'دراسة فتحتها إشارة تجاوزت عتبتها. لا تعتمد شيئاً ولا تنفذه.';
COMMENT ON COLUMN maturity.rnd_studies.present IS 'هل الإشارة قائمة في آخر رصد قاسها؟ زوالها ثم عودتها يفتح دراسة جديدة.';
COMMENT ON TABLE maturity.rnd_assessments IS 'حساب الأثر الصافي لدراسة، ومنه سبب إسقاطها. إلحاقي.';

CREATE FUNCTION maturity.guard_rnd_study() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'open'
           OR NOT EXISTS (SELECT 1 FROM maturity.rnd_policies p WHERE p.tenant_id = NEW.tenant_id
                           AND p.version = NEW.policy_version AND p.status = 'approved')
           OR NOT EXISTS (SELECT 1 FROM engines.decision_records d
                           WHERE d.tenant_id = NEW.tenant_id AND d.id = NEW.decision_record_id
                             AND 'exceeded' = ANY (d.rationale_keys)
                             AND d.engine_id = CASE NEW.signal
                                 WHEN 'drift' THEN 'drift.detect'
                                 WHEN 'framework_change' THEN 'framework.change'
                                 WHEN 'bottleneck' THEN 'graph.bottleneck'
                                 WHEN 'peer' THEN 'peer.compare' END) THEN
            RAISE EXCEPTION 'maturity: a study needs a signal above an approved threshold'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status <> 'open' OR NOT EXISTS (
        SELECT 1 FROM maturity.rnd_assessments a
         WHERE a.tenant_id = NEW.tenant_id AND a.study_id = NEW.id AND a.verdict = NEW.status
           AND NOT EXISTS (SELECT 1 FROM maturity.rnd_assessments n
                            WHERE n.tenant_id = a.tenant_id AND n.study_id = a.study_id
                              AND n.number > a.number))) THEN
        RAISE EXCEPTION 'maturity: a study closes only by its net impact record'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_rnd_study BEFORE INSERT OR UPDATE ON maturity.rnd_studies
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_rnd_study();

CREATE FUNCTION maturity.guard_rnd_assessment() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM maturity.rnd_studies s WHERE s.tenant_id = NEW.tenant_id
                    AND s.id = NEW.study_id AND s.status = 'open')
       OR NOT EXISTS (SELECT 1 FROM maturity.rnd_policies p WHERE p.tenant_id = NEW.tenant_id
                       AND p.version = NEW.policy_version AND p.status = 'approved')
       OR NOT EXISTS (SELECT 1 FROM engines.decision_records d
                       WHERE d.tenant_id = NEW.tenant_id AND d.id = NEW.decision_record_id
                         AND d.engine_id = 'roi.net_institutional'
                         AND 'verdict:' || NEW.verdict = ANY (d.rationale_keys)
                         AND (NEW.drop_reason IS NULL
                              OR 'reason:' || NEW.drop_reason = ANY (d.rationale_keys))) THEN
        RAISE EXCEPTION 'maturity: an assessment needs its net impact record'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_rnd_assessment BEFORE INSERT ON maturity.rnd_assessments
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_rnd_assessment();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['maturity.rnd_policies', 'maturity.rnd_studies',
                             'maturity.rnd_assessments'] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %s USING (tenant_id ='
                       ' identity.current_tenant()) WITH CHECK (tenant_id ='
                       ' identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON %s FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON %s TO mansati_app', t);
    END LOOP;
END
$$;
GRANT UPDATE (status, content, content_sha256, editors, updated_at, approved_by, approved_at)
    ON maturity.rnd_policies TO mansati_app;
GRANT UPDATE (status, present) ON maturity.rnd_studies TO mansati_app;
