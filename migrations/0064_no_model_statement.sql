-- 0064 (T-207-cont، Q-339): زمن الانتظار بدليله، وإقرار أن الإجراء لا يستعمل نموذجاً (C31؛ DS-07.R003).
--   - figure_evidence: زمن الانتظار المقيس يُربط بدليل كالمعالجة والتكرار. لا يدخل الوفر.
--   - no_model_statements: يسجله من يدير القيود بدليل، ويعتمده غيره. إقرار قائم واحد لكل إجراء. ولا
--     حالة «ساقط» تُكتب: وجود استدعاء واحد مربوط بالإجراء يسقطه، وسجل الاستدعاءات لا يُمحى منه صف.
--   - net_savings: صافٍ بلا استدعاء مربوط لا يُكتب إلا بإقرار معتمد لم يسقط، وتكلفته صفر.

ALTER TABLE measurement.figure_evidence
    DROP CONSTRAINT figure_evidence_metric_check,
    ADD CONSTRAINT figure_evidence_metric_check
        CHECK (metric IN ('processing_minutes', 'waiting_minutes', 'repetitions'));

CREATE TABLE measurement.no_model_statements (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    id                uuid        NOT NULL,
    procedure_id      uuid        NOT NULL,
    evidence_item_id  uuid        NOT NULL,
    status            text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    created_by        uuid        NOT NULL,
    created_at        timestamptz NOT NULL,
    decided_by        uuid,
    decided_at        timestamptz,
    note_ar           text        CHECK (length(note_ar) BETWEEN 1 AND 300),
    withdrawn_by      uuid,
    withdrawn_at      timestamptz,
    withdrawn_note_ar text        CHECK (length(withdrawn_note_ar) BETWEEN 1 AND 300),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, procedure_id) REFERENCES zero_bureaucracy.procedures (tenant_id, id),
    FOREIGN KEY (tenant_id, evidence_item_id) REFERENCES evidence.items (tenant_id, id),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK (num_nonnulls(withdrawn_by, withdrawn_at, withdrawn_note_ar)
           = CASE status WHEN 'withdrawn' THEN 3 ELSE 0 END),
    CONSTRAINT no_model_two_people CHECK (decided_by <> created_by),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL)
);
CREATE UNIQUE INDEX no_model_statements_current
    ON measurement.no_model_statements (tenant_id, procedure_id)
    WHERE status IN ('pending', 'approved');
COMMENT ON TABLE measurement.no_model_statements IS
    'إقرار بدليل أن الإجراء لا يستعمل نموذجاً؛ يعتمده غير من سجله، ويسقط بأول استدعاء مربوط به.';

-- الممنوع قبل المحول لم يشغّل نموذجاً، فلا يُعد استدعاء (كما في app/model_gateway/usage.py).
CREATE FUNCTION measurement.model_ran(tenant uuid, procedure uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT EXISTS (SELECT 1 FROM model_gateway.invocations i
                   WHERE i.tenant_id = tenant AND i.procedure_id = procedure
                     AND i.status IN ('success', 'error', 'timeout'))
$$;

-- يُنشأ معلقاً، ويُحسم مرة، ويُسحب المعتمد بسبب. ولا يُسجل ولا يُعتمد بعد استدعاء مربوط.
CREATE FUNCTION measurement.no_model_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'note_ar', 'withdrawn_by',
                             'withdrawn_at', 'withdrawn_note_ar'];
BEGIN
    IF TG_OP = 'DELETE' OR (TG_OP = 'INSERT' AND NEW.status <> 'pending') THEN
        RAISE EXCEPTION 'a no-model statement starts pending and stays'
            USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND ((to_jsonb(OLD) - decision) <> (to_jsonb(NEW) - decision)
            OR (OLD.status, NEW.status) NOT IN (('pending', 'approved'), ('pending', 'rejected'),
                                                ('approved', 'withdrawn'))
            OR (OLD.status = 'approved' AND (OLD.decided_by, OLD.decided_at, OLD.note_ar)
                IS DISTINCT FROM (NEW.decided_by, NEW.decided_at, NEW.note_ar))) THEN
        RAISE EXCEPTION 'a no-model statement does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status IN ('pending', 'approved')
            AND measurement.model_ran(NEW.tenant_id, NEW.procedure_id) THEN
        RAISE EXCEPTION 'a model ran for this procedure' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER no_model_guard BEFORE INSERT OR UPDATE OR DELETE ON measurement.no_model_statements
    FOR EACH ROW EXECUTE FUNCTION measurement.no_model_guard();
CREATE TRIGGER no_truncate BEFORE TRUNCATE ON measurement.no_model_statements
    FOR EACH STATEMENT EXECUTE FUNCTION measurement.append_only();
ALTER TABLE measurement.no_model_statements ENABLE ROW LEVEL SECURITY;
ALTER TABLE measurement.no_model_statements FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON measurement.no_model_statements
    USING (tenant_id = identity.current_tenant()) WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON measurement.no_model_statements FROM PUBLIC;
GRANT SELECT, INSERT ON measurement.no_model_statements TO mansati_app;
GRANT UPDATE (status, decided_by, decided_at, note_ar, withdrawn_by, withdrawn_at,
              withdrawn_note_ar) ON measurement.no_model_statements TO mansati_app;

ALTER TABLE measurement.net_savings
    ADD COLUMN no_model_statement_id uuid,
    ADD FOREIGN KEY (tenant_id, no_model_statement_id)
        REFERENCES measurement.no_model_statements (tenant_id, id),
    ADD CHECK (no_model_statement_id IS NULL OR model_cost = 0);

-- محفز مستقل، فمحفز 0062 باقٍ كما هو.
CREATE FUNCTION measurement.net_basis_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    done uuid := (SELECT e.procedure_id FROM measurement.roi_entries e
                  WHERE e.tenant_id = NEW.tenant_id AND e.id = NEW.entry_id);
BEGIN
    IF measurement.model_ran(NEW.tenant_id, done) <> (NEW.no_model_statement_id IS NULL)
            OR (NEW.no_model_statement_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM measurement.no_model_statements s
                WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.no_model_statement_id
                  AND s.procedure_id = done AND s.status = 'approved')) THEN
        RAISE EXCEPTION 'a net saving needs linked calls or an approved no-model statement'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER net_basis_guard BEFORE INSERT ON measurement.net_savings
    FOR EACH ROW EXECUTE FUNCTION measurement.net_basis_guard();
