-- 0043 (T-115): الاستشاري (C23؛ DS-03.R014، DS-03.R018، DS-03.R026).
--   - advisor.proposals: صندوق المقترحات. لا مقترح بلا سجل قرار من المحرك نفسه (مفتاح أجنبي ومشغّل)،
--     ومحتواه لا يتغير بعد إنشائه: يتغير وضعه وحده.
--   - advisor.proposal_decisions: قبول أو رفض أو تأجيل بسبب، بيد مستخدم حقيقي (مفتاح أجنبي، فلا قرار
--     لفاعل نظام ولا لنموذج). إلحاقي.
--   - advisor.radar_state: آخر ما رآه الرادار من كل فجوة أو إنذار بمعرّفه الثابت، لمنع التكرار.
-- القبول قرار مسجَّل فقط: لا شيء هنا ينفّذ مقترحاً.

CREATE SCHEMA IF NOT EXISTS advisor;

CREATE TABLE advisor.proposals (
    tenant_id            uuid        NOT NULL REFERENCES identity.tenants (id),
    id                   uuid        NOT NULL,
    subject_id           uuid        NOT NULL,
    kind                 text        NOT NULL
                         CHECK (kind IN ('gap_new', 'gap_worsened', 'gap_returned',
                                         'early_warning', 'skill')),
    code                 text        NOT NULL CHECK (code ~ '^[a-z][a-z0-9_]{2,59}$'),
    skill_id             text        CHECK (skill_id ~ '^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$'),
    lens                 text        NOT NULL CHECK (lens IN ('micro', 'macro')),
    status               text        NOT NULL
                         CHECK (status IN ('open', 'accepted', 'rejected', 'deferred', 'superseded')),
    framework_id         uuid,
    criterion_key        text        CHECK (length(criterion_key) BETWEEN 3 AND 100),
    node_code            text        CHECK (node_code ~ '^[0-9A-Za-z.]{1,20}$'),
    unit_id              uuid,
    severity             text        CHECK (severity IN ('high', 'medium', 'low')),
    detail               jsonb       NOT NULL CHECK (jsonb_typeof(detail) = 'object'),
    evidence_item_ids    uuid[]      NOT NULL,
    decision_record_id   uuid        NOT NULL,
    engine_id            text        NOT NULL,
    engine_version       text        NOT NULL,
    suggested_register   text        NOT NULL,
    situation            text        NOT NULL,
    requested_by         uuid,
    supersedes           uuid,
    superseded_by        uuid,
    created_at           timestamptz NOT NULL,
    updated_at           timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id),
    FOREIGN KEY (tenant_id, requested_by) REFERENCES identity.users (tenant_id, id),
    FOREIGN KEY (tenant_id, supersedes) REFERENCES advisor.proposals (tenant_id, id),
    FOREIGN KEY (tenant_id, superseded_by) REFERENCES advisor.proposals (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK ((kind = 'skill') = (skill_id IS NOT NULL)),
    CHECK ((kind = 'skill') = (requested_by IS NOT NULL)),
    CHECK ((status = 'superseded') = (superseded_by IS NOT NULL))
);
-- مقترح واحد قائم لكل موضوع: لا يتكرر الإنذار ولو تسابق عاملان.
CREATE UNIQUE INDEX proposals_active ON advisor.proposals (tenant_id, subject_id)
    WHERE status IN ('open', 'deferred');
CREATE INDEX proposals_recent ON advisor.proposals (tenant_id, status, created_at DESC, id);

CREATE TABLE advisor.proposal_decisions (
    tenant_id   uuid        NOT NULL REFERENCES identity.tenants (id),
    id          uuid        NOT NULL,
    proposal_id uuid        NOT NULL,
    decision    text        NOT NULL CHECK (decision IN ('accepted', 'rejected', 'deferred')),
    reason      text        NOT NULL CHECK (length(btrim(reason)) BETWEEN 3 AND 500),
    decided_by  uuid        NOT NULL,
    decided_at  timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, proposal_id) REFERENCES advisor.proposals (tenant_id, id),
    FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.users (tenant_id, id)
);
CREATE INDEX proposal_decisions_of ON advisor.proposal_decisions (tenant_id, proposal_id, decided_at);

CREATE TABLE advisor.radar_state (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    subject_id   uuid        NOT NULL,
    framework_id uuid        NOT NULL,
    severity     text        CHECK (severity IN ('high', 'medium', 'low')),
    present      boolean     NOT NULL,
    proposal_id  uuid        NOT NULL,
    run_id       uuid        NOT NULL,
    seen_at      timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, subject_id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, proposal_id) REFERENCES advisor.proposals (tenant_id, id)
);
CREATE INDEX radar_state_framework ON advisor.radar_state (tenant_id, framework_id);

COMMENT ON TABLE advisor.proposals IS 'مقترحات الاستشاري (C23): إنذار أو نتيجة مهارة بسجل قرارها وأدلتها، تنتظر قراراً بشرياً.';
COMMENT ON TABLE advisor.proposal_decisions IS 'قرارات بشرية مسببة على المقترحات. إلحاقي، والقبول لا ينفّذ شيئاً.';
COMMENT ON TABLE advisor.radar_state IS 'حالة رادار الفجوات لكل فجوة أو إنذار بمعرّفه الثابت.';

CREATE FUNCTION advisor.guard_proposal() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'open' THEN
            RAISE EXCEPTION 'advisor: proposal starts open' USING ERRCODE = 'check_violation';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM engines.decision_records d
                        WHERE d.tenant_id = NEW.tenant_id AND d.id = NEW.decision_record_id
                          AND d.engine_id = NEW.engine_id
                          AND d.engine_version = NEW.engine_version) THEN
            RAISE EXCEPTION 'advisor: proposal needs the decision record of its engine'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF (to_jsonb(NEW) - ARRAY['status', 'superseded_by', 'updated_at'])
       IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status', 'superseded_by', 'updated_at']) THEN
        RAISE EXCEPTION 'advisor: proposal content is immutable' USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.status NOT IN ('open', 'deferred') OR NEW.status = 'open' THEN
        RAISE EXCEPTION 'advisor: transition % to % refused', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status <> 'superseded' AND NOT EXISTS (
            SELECT 1 FROM advisor.proposal_decisions d
             WHERE d.tenant_id = NEW.tenant_id AND d.proposal_id = NEW.id
               AND d.decision = NEW.status AND d.decided_at = NEW.updated_at) THEN
        RAISE EXCEPTION 'advisor: status follows a human decision' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER guard_proposal BEFORE INSERT OR UPDATE ON advisor.proposals
    FOR EACH ROW EXECUTE FUNCTION advisor.guard_proposal();

CREATE FUNCTION advisor.guard_decision() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    PERFORM 1 FROM advisor.proposals
     WHERE tenant_id = NEW.tenant_id AND id = NEW.proposal_id AND status IN ('open', 'deferred')
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'advisor: proposal is not awaiting a decision'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER guard_decision BEFORE INSERT ON advisor.proposal_decisions
    FOR EACH ROW EXECUTE FUNCTION advisor.guard_decision();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['proposals', 'proposal_decisions', 'radar_state'] LOOP
        EXECUTE format('ALTER TABLE advisor.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE advisor.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON advisor.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON advisor.%I FROM PUBLIC', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA advisor TO mansati_app;
GRANT SELECT, INSERT ON advisor.proposals, advisor.proposal_decisions, advisor.radar_state
    TO mansati_app;
GRANT UPDATE (status, superseded_by, updated_at) ON advisor.proposals TO mansati_app;
GRANT UPDATE (framework_id, severity, present, proposal_id, run_id, seen_at)
    ON advisor.radar_state TO mansati_app;
