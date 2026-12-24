-- 0070 (T-209-cont): من الدراسة إلى المصنع (C24، C22؛ DS-09.R004، DS-09.R010، Q-346 البندان 3 و 4).
--   - studio.builds.source يقبل rnd_study، و studio.study_links رابط المسودة بدراستها. مسودة واحدة لكل
--     دراسة، والرابط لا يتغير.
--   - لا تقديم ولا موافقة ولا نشر إلا والدراسة مجتازة، ولا تقديم بلا حالة من سجلات سابقة.
--   - لا يقرر في المسودة (موافقة ولا اعتماداً) من طلب بناءها، ولا من أدخل أرقام أثر دراستها.
--   - الدراسة تُغلق بسبب مكتوب: ليس إسقاطاً ولا نجاحاً.
--   - advisor.radar_state و advisor.proposals: الفجوة نفسها عبر نسخ الإطار، ومقترح بند حُذف يُغلق بسببه.
--   - maturity.rnd_scans: كل رصد وأعداده والوكلاء الذين قيست لهم إشارة. منه يُعرف الصفر من غير المقيس.

ALTER TABLE maturity.rnd_studies
    DROP CONSTRAINT rnd_studies_status_check,
    ADD CONSTRAINT rnd_studies_status_check
        CHECK (status IN ('open', 'passed', 'dropped', 'closed')),
    ADD COLUMN closed_by uuid,
    ADD COLUMN closed_at timestamptz,
    ADD COLUMN closed_reason_ar text CHECK (length(btrim(closed_reason_ar)) BETWEEN 3 AND 500),
    ADD FOREIGN KEY (tenant_id, closed_by) REFERENCES identity.users (tenant_id, id),
    ADD CONSTRAINT rnd_study_closure CHECK (num_nonnulls(closed_by, closed_at, closed_reason_ar)
                                            = CASE status WHEN 'closed' THEN 3 ELSE 0 END);
GRANT UPDATE (closed_by, closed_at, closed_reason_ar) ON maturity.rnd_studies TO mansati_app;

-- كما في 0069، ومعه الإغلاق: من مفتوحة أو مجتازة، ولا رجوع منه.
CREATE OR REPLACE FUNCTION maturity.guard_rnd_study() RETURNS trigger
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
    IF OLD.status = 'closed' AND (NEW.status, NEW.closed_by, NEW.closed_at, NEW.closed_reason_ar)
       IS DISTINCT FROM (OLD.status, OLD.closed_by, OLD.closed_at, OLD.closed_reason_ar) THEN
        RAISE EXCEPTION 'maturity: a closed study does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'closed' AND OLD.status IN ('open', 'passed') THEN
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

CREATE TABLE maturity.rnd_scans (
    tenant_id       uuid        NOT NULL REFERENCES identity.tenants (id),
    seq             bigint      GENERATED ALWAYS AS IDENTITY,
    policy_version  integer     NOT NULL,
    triggered_by    text        NOT NULL CHECK (triggered_by IN ('user', 'schedule')),
    signals         jsonb       NOT NULL CHECK (jsonb_typeof(signals) = 'object'),
    measured_agents uuid[]      NOT NULL,
    scanned_at      timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, seq),
    FOREIGN KEY (tenant_id, policy_version) REFERENCES maturity.rnd_policies (tenant_id, version)
);
COMMENT ON TABLE maturity.rnd_scans IS
    'كل رصد كامل: أعداده لكل إشارة، والوكلاء الذين كفت سجلاتهم لقياس إشارة. إلحاقي.';

ALTER TABLE studio.builds DROP CONSTRAINT builds_source_check;
ALTER TABLE studio.builds ADD CONSTRAINT builds_source_check
    CHECK (source IN ('goal', 'institutional_advisor', 'agent_spec', 'rnd_study'));

CREATE TABLE studio.study_links (
    tenant_id uuid NOT NULL REFERENCES identity.tenants (id),
    build_id  uuid NOT NULL,
    study_id  uuid NOT NULL,
    PRIMARY KEY (tenant_id, build_id),
    UNIQUE (tenant_id, study_id),
    FOREIGN KEY (tenant_id, build_id) REFERENCES studio.builds (tenant_id, id),
    FOREIGN KEY (tenant_id, study_id) REFERENCES maturity.rnd_studies (tenant_id, id)
);
COMMENT ON TABLE studio.study_links IS 'مسودة المصنع ← دراسة البحث والتطوير المجتازة التي طُلبت منها.';

CREATE FUNCTION studio.study_passed(tenant uuid, study uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT EXISTS (SELECT 1 FROM maturity.rnd_studies s
                    WHERE s.tenant_id = tenant AND s.id = study AND s.status = 'passed')
$$;

-- من طلب البناء، ومن أدخل أرقام الأثر في أي حساب. الحساب يتوقف بعد الحكم فالقائمة نهائية.
CREATE FUNCTION studio.study_people(tenant uuid, build uuid) RETURNS uuid[]
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT coalesce(array_agg(DISTINCT p.id), '{}') FROM (
        SELECT b.created_by AS id FROM studio.builds b
         WHERE b.tenant_id = tenant AND b.id = build AND b.source = 'rnd_study'
        UNION
        SELECT a.assessed_by FROM studio.study_links l
          JOIN maturity.rnd_assessments a ON a.tenant_id = l.tenant_id AND a.study_id = l.study_id
         WHERE l.tenant_id = tenant AND l.build_id = build) AS p
$$;

CREATE FUNCTION studio.guard_study_link() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT studio.study_passed(NEW.tenant_id, NEW.study_id)
       OR NOT EXISTS (SELECT 1 FROM studio.builds b
                       WHERE b.tenant_id = NEW.tenant_id AND b.id = NEW.build_id
                         AND b.source = 'rnd_study') THEN
        RAISE EXCEPTION 'studio: a study build comes from a passed study'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_study_link BEFORE INSERT ON studio.study_links
    FOR EACH ROW EXECUTE FUNCTION studio.guard_study_link();

CREATE FUNCTION studio.guard_study_build() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    -- القفل يمنع إغلاق الدراسة بين الفحص والحفظ.
    PERFORM 1 FROM studio.study_links l
        JOIN maturity.rnd_studies s ON s.tenant_id = l.tenant_id AND s.id = l.study_id
     WHERE l.tenant_id = NEW.tenant_id AND l.build_id = NEW.id AND s.status = 'passed'
       FOR SHARE OF s;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'studio: the study behind this build is no longer passed'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NOT coalesce(NEW.body #> '{dry_run,cases}', '[]'::jsonb) @> '[{"source": "historical"}]' THEN
        RAISE EXCEPTION 'studio: a study build is tested on past records first'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_study_build BEFORE UPDATE ON studio.builds
    FOR EACH ROW WHEN (NEW.source = 'rnd_study' AND NEW.status IN ('submitted', 'deployed'))
    EXECUTE FUNCTION studio.guard_study_build();

CREATE FUNCTION studio.guard_study_approval() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.decided_by = ANY (studio.study_people(NEW.tenant_id, NEW.build_id)) THEN
        RAISE EXCEPTION 'studio: separation of duties on a study build'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.decision = 'approved'
       AND EXISTS (SELECT 1 FROM studio.builds b WHERE b.tenant_id = NEW.tenant_id
                    AND b.id = NEW.build_id AND b.source = 'rnd_study')
       AND NOT EXISTS (SELECT 1 FROM studio.study_links l WHERE l.tenant_id = NEW.tenant_id
                        AND l.build_id = NEW.build_id
                        AND studio.study_passed(l.tenant_id, l.study_id)) THEN
        RAISE EXCEPTION 'studio: the study behind this build is no longer passed'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_study_approval BEFORE INSERT ON studio.approvals
    FOR EACH ROW EXECUTE FUNCTION studio.guard_study_approval();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['maturity.rnd_scans', 'studio.study_links'] LOOP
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

-- تتبع الفجوة عبر نسخ الإطار (Q-291 البند 10، Q-303 البند 6): الرادار يحفظ مكان ما رآه ونسخته، ومقترح
-- بند حُذف يُغلق بسببه بلا قرار بشري. القاعدة تتحقق أن البند ليس في النسخة المذكورة.
ALTER TABLE advisor.radar_state
    ADD COLUMN version_id         uuid,
    ADD COLUMN place              jsonb CHECK (jsonb_typeof(place) = 'array'),
    ADD COLUMN changed_version_no integer CHECK (changed_version_no >= 2);
GRANT UPDATE (version_id, place, changed_version_no) ON advisor.radar_state TO mansati_app;

ALTER TABLE advisor.proposals
    ADD COLUMN closed_reason     text CHECK (closed_reason = 'node_removed'),
    ADD COLUMN closed_version_no integer,
    DROP CONSTRAINT proposals_status_check,
    ADD CONSTRAINT proposals_status_check CHECK (status IN
        ('open', 'accepted', 'rejected', 'deferred', 'superseded', 'closed')),
    ADD CONSTRAINT proposals_closure CHECK ((status = 'closed') = (closed_reason IS NOT NULL)
        AND (status = 'closed') = (closed_version_no IS NOT NULL));
GRANT UPDATE (closed_reason, closed_version_no) ON advisor.proposals TO mansati_app;

CREATE OR REPLACE FUNCTION advisor.guard_proposal() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    movable text[] := ARRAY['status', 'superseded_by', 'updated_at', 'closed_reason',
                            'closed_version_no'];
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
    IF (to_jsonb(NEW) - movable) IS DISTINCT FROM (to_jsonb(OLD) - movable) THEN
        RAISE EXCEPTION 'advisor: proposal content is immutable' USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.status NOT IN ('open', 'deferred') OR NEW.status = 'open' THEN
        RAISE EXCEPTION 'advisor: transition % to % refused', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'closed' THEN
        IF NEW.node_code IS NULL OR NEW.kind = 'skill' OR NOT EXISTS (
                SELECT 1 FROM framework.versions v
                 WHERE v.tenant_id = NEW.tenant_id AND v.framework_id = NEW.framework_id
                   AND v.version_no = NEW.closed_version_no AND v.status = 'published'
                   AND NOT EXISTS (SELECT 1 FROM framework.nodes n
                                    WHERE n.tenant_id = v.tenant_id AND n.version_id = v.id
                                      AND n.code = NEW.node_code)) THEN
            RAISE EXCEPTION 'advisor: only a node removed from a published version closes this'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF NEW.status <> 'superseded' AND NOT EXISTS (
            SELECT 1 FROM advisor.proposal_decisions d
             WHERE d.tenant_id = NEW.tenant_id AND d.proposal_id = NEW.id
               AND d.decision = NEW.status AND d.decided_at = NEW.updated_at) THEN
        RAISE EXCEPTION 'advisor: status follows a human decision' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
