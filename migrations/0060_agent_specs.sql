-- 0060 (T-204): مسودة وكيل من مسار تحويل معتمد (C25 الخطوة 4، C22؛ DS-04.R003، DS-04.R006، Q-330).
--   - studio.builds.source يقبل agent_spec.
--   - studio.agent_specs: رابط المسودة بقرار فرزها، ومنه الفرز وسجل قراره وخط أساسه. مسودة واحدة لكل
--     قرار، والرابط لا يتغير.
-- المسار الذي استُبدل أو قدُم خط أساسه يوقف التقديم والموافقة والنشر هنا أيضاً لا في الخدمة وحدها.
-- «الأحدث» برقم الفرز ورقم النسخة، لا بالساعة.

ALTER TABLE studio.builds DROP CONSTRAINT builds_source_check;
ALTER TABLE studio.builds ADD CONSTRAINT builds_source_check
    CHECK (source IN ('goal', 'institutional_advisor', 'agent_spec'));

CREATE TABLE studio.agent_specs (
    tenant_id   uuid NOT NULL REFERENCES identity.tenants (id),
    build_id    uuid NOT NULL,
    decision_id uuid NOT NULL,
    PRIMARY KEY (tenant_id, build_id),
    UNIQUE (tenant_id, decision_id),
    FOREIGN KEY (tenant_id, build_id) REFERENCES studio.builds (tenant_id, id),
    FOREIGN KEY (tenant_id, decision_id)
        REFERENCES zero_bureaucracy.triage_decisions (tenant_id, id)
);
COMMENT ON TABLE studio.agent_specs IS
    'مسودة المصنع ← قرار الفرز المعتمد الذي جاءت منه (agent_spec_draft).';

CREATE FUNCTION studio.handoff_effective(tenant uuid, decision uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM zero_bureaucracy.triage_decisions d
          JOIN zero_bureaucracy.triage_runs r ON r.tenant_id = d.tenant_id AND r.id = d.run_id
          JOIN zero_bureaucracy.procedure_versions v
            ON v.tenant_id = r.tenant_id AND v.id = r.version_id
         WHERE d.tenant_id = tenant AND d.id = decision
           AND d.status = 'approved' AND d.path = 'agentic_handoff'
           AND NOT EXISTS (SELECT 1 FROM zero_bureaucracy.triage_runs n
                            WHERE n.tenant_id = r.tenant_id AND n.procedure_id = r.procedure_id
                              AND n.run_no > r.run_no)
           AND NOT EXISTS (SELECT 1 FROM zero_bureaucracy.procedure_versions n
                            WHERE n.tenant_id = r.tenant_id AND n.procedure_id = r.procedure_id
                              AND n.status = 'frozen' AND n.version > v.version))
$$;

CREATE FUNCTION studio.guard_spec() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT studio.handoff_effective(NEW.tenant_id, NEW.decision_id)
       OR NOT EXISTS (SELECT 1 FROM studio.builds b
                       WHERE b.tenant_id = NEW.tenant_id AND b.id = NEW.build_id
                         AND b.source = 'agent_spec') THEN
        RAISE EXCEPTION 'studio: a spec comes from an effective handoff'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_spec BEFORE INSERT ON studio.agent_specs
    FOR EACH ROW EXECUTE FUNCTION studio.guard_spec();

-- يُفحص على التقديم والنشر (builds) وعلى كل موافقة (approvals). الرفض مفتوح دائماً.
CREATE FUNCTION studio.guard_spec_effective() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    build uuid := CASE TG_TABLE_NAME WHEN 'builds' THEN to_jsonb(NEW) ->> 'id'
                                     ELSE to_jsonb(NEW) ->> 'build_id' END;
BEGIN
    IF EXISTS (SELECT 1 FROM studio.builds b
                WHERE b.tenant_id = NEW.tenant_id AND b.id = build AND b.source = 'agent_spec')
       AND NOT EXISTS (SELECT 1 FROM studio.agent_specs s
                        WHERE s.tenant_id = NEW.tenant_id AND s.build_id = build
                          AND studio.handoff_effective(s.tenant_id, s.decision_id)) THEN
        RAISE EXCEPTION 'studio: the handoff behind this spec is no longer effective'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_spec_effective BEFORE UPDATE ON studio.builds
    FOR EACH ROW WHEN (NEW.status IN ('submitted', 'deployed'))
    EXECUTE FUNCTION studio.guard_spec_effective();
CREATE TRIGGER guard_spec_effective BEFORE INSERT ON studio.approvals
    FOR EACH ROW WHEN (NEW.decision = 'approved')
    EXECUTE FUNCTION studio.guard_spec_effective();

ALTER TABLE studio.agent_specs ENABLE ROW LEVEL SECURITY;
ALTER TABLE studio.agent_specs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON studio.agent_specs
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON studio.agent_specs FROM PUBLIC;
GRANT SELECT, INSERT ON studio.agent_specs TO mansati_app;
