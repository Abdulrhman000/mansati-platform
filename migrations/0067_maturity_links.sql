-- 0067 (T-208-cont): انتهاء التفويض وسحبه، والدرجة المجدولة (C24؛ DS-09.R005، DS-09.R013، Q-336 البندان 10 و 11).
--   - maturity.delegation_withdrawals: سحب تفويض بسبب مكتوب. إلحاقي، والتفويض نفسه لا يتغير.
--   - maturity.notices: سبب ثالث ``delegation_lapsed``، ومفتوح واحد منه لكل وكيل. يُرفع من جديد إن حُسم
--     ثم سقط التفويض مرة أخرى.
--   - لا إبقاء على L3 أو L4 بلا تفويض سارٍ: المشرف لا يرفض الاقتراح إلا وتفويض آخر سارٍ، وإبقاؤه يربط
--     الوكيل به. و ``execution_mode`` لا يُمس هنا ولا في الخدمة.
--   - maturity.scorecards.computed_by: فارغ لدرجة حسبها الجدول.

CREATE TABLE maturity.delegation_withdrawals (
    tenant_id     uuid        NOT NULL REFERENCES identity.tenants (id),
    delegation_id uuid        NOT NULL,
    reason_ar     text        NOT NULL CHECK (length(btrim(reason_ar)) BETWEEN 3 AND 500),
    withdrawn_by  uuid        NOT NULL,
    withdrawn_at  timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, delegation_id),
    FOREIGN KEY (tenant_id, delegation_id) REFERENCES maturity.delegations (tenant_id, id),
    FOREIGN KEY (tenant_id, withdrawn_by) REFERENCES identity.users (tenant_id, id)
);
COMMENT ON TABLE maturity.delegation_withdrawals IS 'سحب تفويض بسببه ومن سحبه. إلحاقي.';
ALTER TABLE maturity.delegation_withdrawals ENABLE ROW LEVEL SECURITY;
ALTER TABLE maturity.delegation_withdrawals FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON maturity.delegation_withdrawals
    USING (tenant_id = identity.current_tenant()) WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON maturity.delegation_withdrawals FROM PUBLIC;
GRANT SELECT, INSERT ON maturity.delegation_withdrawals TO mansati_app;

ALTER TABLE maturity.scorecards ALTER COLUMN computed_by DROP NOT NULL;
COMMENT ON COLUMN maturity.scorecards.computed_by IS 'من طلب الحساب؛ فارغ لدرجة حسبها الجدول.';

ALTER TABLE maturity.notices DROP CONSTRAINT notices_cause_check;
ALTER TABLE maturity.notices ADD CONSTRAINT notices_cause_check
    CHECK (cause IN ('score_below_safety', 'handoff_ineffective', 'delegation_lapsed'));
ALTER TABLE maturity.notices DROP CONSTRAINT notices_tenant_id_agent_id_cause_cause_ref_key;
CREATE UNIQUE INDEX notice_once ON maturity.notices (tenant_id, agent_id, cause, cause_ref)
    WHERE cause <> 'delegation_lapsed';
CREATE UNIQUE INDEX notice_delegation_open ON maturity.notices (tenant_id, agent_id)
    WHERE cause = 'delegation_lapsed' AND status = 'open';

-- سارٍ اليوم بتوقيت الجهة، ولم يُسحب، ودليله معتمد لم يحل محله بديل. الخدمة تفحص معه وقف احتساب الدليل.
CREATE FUNCTION maturity.delegation_in_force(
    p_tenant uuid, p_agent uuid, p_delegation text, p_level text
) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM maturity.delegations g
          JOIN evidence.items i ON i.tenant_id = g.tenant_id AND i.id = g.evidence_item_id
         WHERE g.tenant_id = p_tenant AND g.agent_id = p_agent
           AND (p_delegation IS NULL OR g.id::text = p_delegation)
           AND g.level >= p_level
           AND identity.local_day(p_tenant, clock_timestamp()) BETWEEN g.starts_on AND g.ends_on
           AND i.status = 'approved' AND i.superseded_by IS NULL
           AND NOT EXISTS (SELECT 1 FROM maturity.delegation_withdrawals w
                            WHERE w.tenant_id = g.tenant_id AND w.delegation_id = g.id))
$$;
COMMENT ON FUNCTION maturity.delegation_in_force(uuid, uuid, text, text) IS
    'هل للوكيل تفويض سارٍ لهذا المستوى؟ p_delegation فارغ: أي تفويض له.';

CREATE OR REPLACE FUNCTION maturity.guard_request() RETURNS trigger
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
        AND (NEW.to_level NOT IN ('L3', 'L4') OR maturity.delegation_in_force(
             NEW.tenant_id, NEW.agent_id, NEW.delegation_id::text, NEW.to_level))) THEN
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

CREATE OR REPLACE FUNCTION maturity.guard_notice() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    a agents.agent_definitions;
BEGIN
    SELECT * INTO a FROM agents.agent_definitions
     WHERE tenant_id = NEW.tenant_id AND id = NEW.agent_id;
    IF OLD.status <> 'open' OR NEW.status = 'open'
       OR (to_jsonb(NEW) - ARRAY['status', 'agent_version', 'decided_by', 'decided_at', 'reason_ar'])
          IS DISTINCT FROM
          (to_jsonb(OLD) - ARRAY['status', 'agent_version', 'decided_by', 'decided_at', 'reason_ar'])
       OR a.supervisor_user_id IS DISTINCT FROM NEW.decided_by THEN
        RAISE EXCEPTION 'maturity: the supervisor decides a notice once'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.cause = 'delegation_lapsed' AND NEW.status = 'declined' AND a.status = 'deployed'
       AND a.maturity_level IN ('L3', 'L4')
       AND NOT maturity.delegation_in_force(a.tenant_id, a.id, NULL, a.maturity_level) THEN
        RAISE EXCEPTION 'maturity: no agent stays on this level without a delegation in force'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION maturity.guard_level() RETURNS trigger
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
    -- سقوط التفويض يُقترح من L4 وقد يُحسم بعد تخفيض آخر إلى L3، فيُقبل من مستوى أعلى من الحالي.
    IF NEW.version = OLD.version + 1 AND NEW.maturity_level < OLD.maturity_level
       AND NEW.autonomy_level <= OLD.autonomy_level AND EXISTS (
        SELECT 1 FROM maturity.notices n
         WHERE n.tenant_id = NEW.tenant_id AND n.agent_id = NEW.id AND n.status = 'accepted'
           AND n.proposal = 'demote' AND n.agent_version = OLD.version
           AND (n.from_level = OLD.maturity_level
                OR (n.cause = 'delegation_lapsed' AND n.from_level > OLD.maturity_level))) THEN
        RETURN NEW;
    END IF;
    -- إبقاء المستوى بتفويض آخر سارٍ: يتغير مرجع التفويض وحده، بقرار المشرف.
    IF NEW.version = OLD.version + 1
       AND (NEW.maturity_level, NEW.autonomy_level, NEW.maturity_score)
           IS NOT DISTINCT FROM (OLD.maturity_level, OLD.autonomy_level, OLD.maturity_score)
       AND NEW.autonomy_mandate_ref IS NOT NULL
       AND maturity.delegation_in_force(
           NEW.tenant_id, NEW.id, NEW.autonomy_mandate_ref, NEW.maturity_level)
       AND EXISTS (
        SELECT 1 FROM maturity.notices n
         WHERE n.tenant_id = NEW.tenant_id AND n.agent_id = NEW.id AND n.status = 'declined'
           AND n.cause = 'delegation_lapsed' AND n.agent_version = OLD.version) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'maturity: the level changes only through the gate'
        USING ERRCODE = 'check_violation';
END
$$;
