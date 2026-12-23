-- 0061 (T-208): بطاقة الأداء ودرجة النضج وبوابة الترقية (C24؛ DS-09.R003، DS-09.R005، DS-09.R013، A15).
--   - advisor.skill_runs: كل تشغيل مهارة باسم وكيل، وما رفعه، ومخالفاته. منه وحده تُحسب البطاقة.
--   - maturity.policies: أوزان الجهة وعتباتها بنسخ، يعتمدها غير من حررها.
--   - maturity.scorecards: درجة بسجل قرارها، مرقمة لكل وكيل.
--   - maturity.delegations: التفويض المكتوب لـ L3 و L4 بدليله المعتمد.
--   - maturity.promotion_requests و promotion_decisions: طلب، وموافقة المشرف، واعتماد الإدارة.
--   - maturity.notices: اقتراح تخفيض أو إيقاف يقرره المشرف.
-- **لا ترقية بشرط واحد ولو تجاوز أحد الخدمة:** المستوى لا يرتفع إلا بطلب معتمد، والطلب لا يُعتمد إلا
-- بدرجة تبلغ العتبة وقرارين من شخصين غير الطالب، وبتفويض سارٍ لـ L3 و L4. ولا ينخفض إلا باقتراح قبله
-- المشرف. «الأحدث» برقم متسلسل، واليوم بتوقيت الجهة.

CREATE SCHEMA IF NOT EXISTS maturity;

CREATE TABLE advisor.skill_runs (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    id           uuid        NOT NULL,
    seq          bigint      GENERATED ALWAYS AS IDENTITY,
    agent_id     uuid        NOT NULL,
    skill_id     text        NOT NULL CHECK (skill_id ~ '^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$'),
    outcome      text        NOT NULL CHECK (outcome IN ('completed', 'refused')),
    violations   text[]      NOT NULL,
    proposal_ids uuid[]      NOT NULL,
    run_by       uuid        NOT NULL,
    run_at       timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, agent_id) REFERENCES agents.agent_definitions (tenant_id, id),
    CHECK (outcome = 'completed' OR (cardinality(violations) >= 1 AND cardinality(proposal_ids) = 0))
);
CREATE INDEX skill_runs_agent ON advisor.skill_runs (tenant_id, agent_id, seq);
COMMENT ON TABLE advisor.skill_runs IS 'تشغيل مهارة باسم وكيل: ما رفعه من مقترحات ومخالفاته. إلحاقي.';

CREATE TABLE maturity.policies (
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
CREATE UNIQUE INDEX policy_one_draft ON maturity.policies (tenant_id) WHERE status = 'draft';

CREATE TABLE maturity.scorecards (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    id                 uuid        NOT NULL,
    agent_id           uuid        NOT NULL,
    card_no            integer     NOT NULL CHECK (card_no >= 1),
    policy_version     integer     NOT NULL,
    window_start       date        NOT NULL,
    window_end         date        NOT NULL CHECK (window_end >= window_start),
    decision_record_id uuid        NOT NULL,
    maturity_score     numeric(5,2) CHECK (maturity_score BETWEEN 0 AND 100),
    eligible_level     text        CHECK (eligible_level IN ('L0', 'L1', 'L2', 'L3', 'L4')),
    computed_by        uuid        NOT NULL,
    computed_at        timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, agent_id, card_no),
    UNIQUE (tenant_id, agent_id, id),
    FOREIGN KEY (tenant_id, agent_id) REFERENCES agents.agent_definitions (tenant_id, id),
    FOREIGN KEY (tenant_id, policy_version) REFERENCES maturity.policies (tenant_id, version),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id),
    CHECK ((maturity_score IS NULL) = (eligible_level IS NULL))
);

CREATE TABLE maturity.delegations (
    tenant_id        uuid        NOT NULL REFERENCES identity.tenants (id),
    id               uuid        NOT NULL,
    seq              bigint      GENERATED ALWAYS AS IDENTITY,
    agent_id         uuid        NOT NULL,
    level            text        NOT NULL CHECK (level IN ('L3', 'L4')),
    operations_ar    text        NOT NULL CHECK (length(btrim(operations_ar)) BETWEEN 3 AND 500),
    reference_ar     text        NOT NULL CHECK (length(btrim(reference_ar)) BETWEEN 3 AND 300),
    evidence_item_id uuid        NOT NULL,
    starts_on        date        NOT NULL,
    ends_on          date        NOT NULL CHECK (ends_on >= starts_on),
    recorded_by      uuid        NOT NULL,
    recorded_at      timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, agent_id, id),
    FOREIGN KEY (tenant_id, agent_id) REFERENCES agents.agent_definitions (tenant_id, id),
    FOREIGN KEY (tenant_id, evidence_item_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, recorded_by) REFERENCES identity.users (tenant_id, id)
);

CREATE TABLE maturity.promotion_requests (
    tenant_id     uuid        NOT NULL REFERENCES identity.tenants (id),
    id            uuid        NOT NULL,
    seq           bigint      GENERATED ALWAYS AS IDENTITY,
    agent_id      uuid        NOT NULL,
    agent_version integer     NOT NULL,
    from_level    text        NOT NULL,
    to_level      text        NOT NULL,
    scorecard_id  uuid        NOT NULL,
    build_id      uuid        NOT NULL,
    delegation_id uuid,
    reason_ar     text        NOT NULL CHECK (length(btrim(reason_ar)) BETWEEN 3 AND 500),
    status        text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    requested_by  uuid        NOT NULL,
    requested_at  timestamptz NOT NULL,
    runs_through  bigint,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, agent_id, scorecard_id)
        REFERENCES maturity.scorecards (tenant_id, agent_id, id),
    FOREIGN KEY (tenant_id, agent_id, delegation_id)
        REFERENCES maturity.delegations (tenant_id, agent_id, id),
    FOREIGN KEY (tenant_id, build_id) REFERENCES studio.builds (tenant_id, id),
    FOREIGN KEY (tenant_id, requested_by) REFERENCES identity.users (tenant_id, id),
    CHECK ((from_level, to_level) IN (('L0', 'L1'), ('L1', 'L2'), ('L2', 'L3'), ('L3', 'L4'))),
    CHECK (to_level NOT IN ('L3', 'L4') OR delegation_id IS NOT NULL),
    CHECK ((status = 'approved') = (runs_through IS NOT NULL))
);
COMMENT ON COLUMN maturity.promotion_requests.runs_through IS
    'آخر تشغيل للوكيل عند اعتماد الترقية، تكتبه القاعدة؛ الدرجة التالية مما بعده وحده.';
CREATE UNIQUE INDEX promotion_one_pending ON maturity.promotion_requests (tenant_id, agent_id)
    WHERE status = 'pending';
-- درجة واحدة لا ترقّي مرتين: كل مستوى بدرجته.
CREATE UNIQUE INDEX promotion_one_per_score ON maturity.promotion_requests (tenant_id, scorecard_id)
    WHERE status = 'approved';

CREATE TABLE maturity.promotion_decisions (
    tenant_id  uuid        NOT NULL REFERENCES identity.tenants (id),
    request_id uuid        NOT NULL,
    kind       text        NOT NULL CHECK (kind IN ('supervisor', 'management')),
    decision   text        NOT NULL CHECK (decision IN ('approved', 'rejected')),
    reason_ar  text        CHECK (length(btrim(reason_ar)) BETWEEN 3 AND 500),
    decided_by uuid        NOT NULL,
    decided_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, request_id, kind),
    UNIQUE (tenant_id, request_id, decided_by),
    FOREIGN KEY (tenant_id, request_id) REFERENCES maturity.promotion_requests (tenant_id, id),
    FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.users (tenant_id, id),
    CHECK (decision = 'approved' OR reason_ar IS NOT NULL)
);

CREATE TABLE maturity.notices (
    tenant_id     uuid        NOT NULL REFERENCES identity.tenants (id),
    id            uuid        NOT NULL,
    seq           bigint      GENERATED ALWAYS AS IDENTITY,
    agent_id      uuid        NOT NULL,
    cause         text        NOT NULL CHECK (cause IN ('score_below_safety', 'handoff_ineffective')),
    cause_ref     uuid        NOT NULL,
    detail_code   text        NOT NULL CHECK (detail_code ~ '^[a-z][a-z_]{2,59}$'),
    proposal      text        NOT NULL CHECK (proposal IN ('demote', 'suspend')),
    from_level    text        NOT NULL CHECK (from_level IN ('L0', 'L1', 'L2', 'L3', 'L4')),
    status        text        NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'accepted', 'declined')),
    raised_at     timestamptz NOT NULL,
    agent_version integer,
    decided_by    uuid,
    decided_at    timestamptz,
    reason_ar     text        CHECK (length(btrim(reason_ar)) BETWEEN 3 AND 500),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, agent_id, cause, cause_ref),
    FOREIGN KEY (tenant_id, agent_id) REFERENCES agents.agent_definitions (tenant_id, id),
    FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.users (tenant_id, id),
    CHECK (proposal <> 'demote' OR from_level <> 'L0'),
    CHECK (num_nonnulls(agent_version, decided_by, decided_at, reason_ar)
           = CASE status WHEN 'open' THEN 0 ELSE 4 END)
);

COMMENT ON TABLE maturity.policies IS 'أوزان درجة النضج وعتباتها بمصادرها؛ لا درجة قبل اعتماد نسخة.';
COMMENT ON TABLE maturity.scorecards IS 'درجة نضج وكيل في فترة رصد بسجل قرارها. إلحاقي.';
COMMENT ON TABLE maturity.delegations IS 'تفويض الجهة المكتوب لـ L3 و L4 بفئة عملياته ومدته ودليله. إلحاقي.';
COMMENT ON TABLE maturity.promotion_requests IS 'طلب ترقية مستوى واحد؛ لا يُعتمد إلا بدرجة وقرارين.';
COMMENT ON TABLE maturity.promotion_decisions IS 'موافقة المشرف واعتماد الإدارة. إلحاقي.';
COMMENT ON TABLE maturity.notices IS 'اقتراح تخفيض أو إيقاف ينتظر مشرف الوكيل؛ لا ينفذ شيئاً وحده.';

CREATE FUNCTION maturity.guard_policy() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.status = 'approved' OR (NEW.status = 'approved' AND
       (NEW.content, NEW.content_sha256, NEW.editors)
       IS DISTINCT FROM (OLD.content, OLD.content_sha256, OLD.editors)) THEN
        RAISE EXCEPTION 'maturity: approved policy is immutable' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_policy BEFORE UPDATE ON maturity.policies
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_policy();

CREATE FUNCTION maturity.guard_scorecard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM maturity.policies p WHERE p.tenant_id = NEW.tenant_id
                    AND p.version = NEW.policy_version AND p.status = 'approved')
       OR NOT EXISTS (SELECT 1 FROM engines.decision_records d WHERE d.tenant_id = NEW.tenant_id
                       AND d.id = NEW.decision_record_id AND d.engine_id = 'maturity.score') THEN
        RAISE EXCEPTION 'maturity: a score needs its record and an approved policy'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_scorecard BEFORE INSERT ON maturity.scorecards
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_scorecard();

CREATE FUNCTION maturity.guard_decision() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    r maturity.promotion_requests;
    supervisor uuid;
BEGIN
    SELECT * INTO r FROM maturity.promotion_requests
     WHERE tenant_id = NEW.tenant_id AND id = NEW.request_id FOR UPDATE;
    SELECT supervisor_user_id INTO supervisor FROM agents.agent_definitions
     WHERE tenant_id = NEW.tenant_id AND id = r.agent_id;
    IF r.status IS DISTINCT FROM 'pending' OR NEW.decided_by = r.requested_by
       OR (NEW.kind = 'supervisor') <> (NEW.decided_by = supervisor) THEN
        RAISE EXCEPTION 'maturity: decision refused' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_decision BEFORE INSERT ON maturity.promotion_decisions
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_decision();

-- الشروط معاً عند الاعتماد: درجة آخر بطاقة تبلغ عتبة سياستها، والسياسة هي الأحدث، وقراران، وتفويض سارٍ.
CREATE FUNCTION maturity.guard_request() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'maturity: a request starts pending' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'pending'
       OR (to_jsonb(NEW) - 'status') IS DISTINCT FROM (to_jsonb(OLD) - 'status') THEN
        RAISE EXCEPTION 'maturity: request is immutable' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'approved' AND NOT (
        EXISTS (SELECT 1 FROM maturity.scorecards c
                  JOIN maturity.policies p
                    ON p.tenant_id = c.tenant_id AND p.version = c.policy_version
                 WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.scorecard_id
                   AND c.maturity_score >= (p.content #>> ARRAY['promote', NEW.to_level, 'value'])::numeric
                   AND NOT EXISTS (SELECT 1 FROM maturity.scorecards n
                                    WHERE n.tenant_id = c.tenant_id AND n.agent_id = c.agent_id
                                      AND n.card_no > c.card_no)
                   AND NOT EXISTS (SELECT 1 FROM maturity.policies n
                                    WHERE n.tenant_id = p.tenant_id AND n.status = 'approved'
                                      AND n.version > p.version))
        AND (SELECT count(*) FROM maturity.promotion_decisions d
              WHERE d.tenant_id = NEW.tenant_id AND d.request_id = NEW.id
                AND d.decision = 'approved') = 2
        AND NOT EXISTS (SELECT 1 FROM maturity.notices n WHERE n.tenant_id = NEW.tenant_id
                         AND n.agent_id = NEW.agent_id AND n.status = 'open')
        AND (NEW.to_level NOT IN ('L3', 'L4') OR EXISTS (
             SELECT 1 FROM maturity.delegations g
              WHERE g.tenant_id = NEW.tenant_id AND g.id = NEW.delegation_id
                AND g.level >= NEW.to_level
                AND identity.local_day(NEW.tenant_id, clock_timestamp())
                    BETWEEN g.starts_on AND g.ends_on))) THEN
        RAISE EXCEPTION 'maturity: promotion needs a measured score and human approvals'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'approved' THEN  -- فترة رصد جديدة لكل مستوى: السجلات نفسها لا ترقّي مرتين
        SELECT coalesce(max(s.seq), 0) INTO NEW.runs_through FROM advisor.skill_runs s
         WHERE s.tenant_id = NEW.tenant_id AND s.agent_id = NEW.agent_id;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_request BEFORE INSERT OR UPDATE ON maturity.promotion_requests
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_request();

CREATE FUNCTION maturity.guard_notice() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.status <> 'open' OR NEW.status = 'open'
       OR (to_jsonb(NEW) - ARRAY['status', 'agent_version', 'decided_by', 'decided_at', 'reason_ar'])
          IS DISTINCT FROM
          (to_jsonb(OLD) - ARRAY['status', 'agent_version', 'decided_by', 'decided_at', 'reason_ar'])
       OR NOT EXISTS (SELECT 1 FROM agents.agent_definitions a
                       WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.agent_id
                         AND a.supervisor_user_id = NEW.decided_by) THEN
        RAISE EXCEPTION 'maturity: the supervisor decides a notice once'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_notice BEFORE UPDATE ON maturity.notices
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_notice();

-- المستوى لا يتغير بلا قراره، والقرار لا يُستعمل مرتين: مربوط بنسخة الوكيل، والنسخة تزيد معه.
CREATE FUNCTION maturity.guard_level() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.version < OLD.version THEN
        RAISE EXCEPTION 'maturity: agent version never goes back' USING ERRCODE = 'check_violation';
    END IF;
    IF (NEW.maturity_level, NEW.autonomy_level, NEW.maturity_score, NEW.autonomy_mandate_ref)
       IS NOT DISTINCT FROM
       (OLD.maturity_level, OLD.autonomy_level, OLD.maturity_score, OLD.autonomy_mandate_ref) THEN
        RETURN NEW;
    END IF;
    IF NEW.version = OLD.version + 1 AND NEW.maturity_level > OLD.maturity_level AND EXISTS (
        SELECT 1 FROM maturity.promotion_requests r
          JOIN maturity.scorecards c ON c.tenant_id = r.tenant_id AND c.id = r.scorecard_id
         WHERE r.tenant_id = NEW.tenant_id AND r.agent_id = NEW.id AND r.status = 'approved'
           AND r.agent_version = OLD.version AND r.from_level = OLD.maturity_level
           AND r.to_level = NEW.maturity_level AND c.maturity_score = NEW.maturity_score
           AND r.delegation_id::text IS NOT DISTINCT FROM NEW.autonomy_mandate_ref) THEN
        RETURN NEW;
    END IF;
    IF NEW.version = OLD.version + 1 AND NEW.maturity_level < OLD.maturity_level
       AND NEW.autonomy_level <= OLD.autonomy_level AND EXISTS (
        SELECT 1 FROM maturity.notices n
         WHERE n.tenant_id = NEW.tenant_id AND n.agent_id = NEW.id AND n.status = 'accepted'
           AND n.proposal = 'demote' AND n.from_level = OLD.maturity_level
           AND n.agent_version = OLD.version) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'maturity: the level changes only through the gate'
        USING ERRCODE = 'check_violation';
END
$$;
CREATE TRIGGER guard_level BEFORE UPDATE ON agents.agent_definitions
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_level();

CREATE FUNCTION maturity.guard_start() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.maturity_level <> 'L0' OR NEW.maturity_score IS NOT NULL THEN
        RAISE EXCEPTION 'maturity: an agent starts at L0' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_start BEFORE INSERT ON agents.agent_definitions
    FOR EACH ROW EXECUTE FUNCTION maturity.guard_start();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['advisor.skill_runs', 'maturity.policies', 'maturity.scorecards',
                             'maturity.delegations', 'maturity.promotion_requests',
                             'maturity.promotion_decisions', 'maturity.notices'] LOOP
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
GRANT USAGE ON SCHEMA maturity TO mansati_app;
GRANT UPDATE (status, content, content_sha256, editors, updated_at, approved_by, approved_at)
    ON maturity.policies TO mansati_app;
GRANT UPDATE (status) ON maturity.promotion_requests TO mansati_app;
GRANT UPDATE (status, agent_version, decided_by, decided_at, reason_ar)
    ON maturity.notices TO mansati_app;
GRANT UPDATE (maturity_level, maturity_score, autonomy_level, autonomy_mandate_ref)
    ON agents.agent_definitions TO mansati_app;
