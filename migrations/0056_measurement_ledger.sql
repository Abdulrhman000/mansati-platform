-- 0056 (T-205): دفتر القياس والعائد (C31، T-200 ZB-6؛ DS-07.R003، DS-07.R006 إلى DS-07.R008، Q-328 البند 10).
--   - reference_values: تكلفة ساعة الجهة والوسيط الإقليمي، بمصدر ودليل وتاريخ سريان، ويعتمدها غير من
--     سجلها. لا صف افتراضي: ما لم تسجله الجهة غير محدد.
--   - figure_evidence: دليل كل رقم مقيس في خط أساس مجمّد. الرقم نفسه في zero_bureaucracy ولا يُنسخ.
--     إلحاقي: الأحدث هو الحالي.
--   - roi_entries: قيد وفر مباشر أو تجنب تكلفة، بسجل قراره (engines.decision_records). لا يُحتسب
--     قبل اعتماد غير من سجله، ولا يتغير رقمه أبداً. السحب بعد الاعتماد حدث لا محو.
--   - roi_claims: العمليات التي يطالب بها القيد وفتراتها. لا قيدان معتمدان على عملية في فترة متقاطعة.

CREATE SCHEMA IF NOT EXISTS measurement;

-- ترتيب الاعتماد من القاعدة لا من الساعة: لتاريخ السريان نفسه يسري آخر ما اعتُمد، ولو تساوى وقتان
-- أو رجعت ساعة الخادم.
CREATE SEQUENCE measurement.reference_decisions;

CREATE TABLE measurement.reference_values (
    tenant_id        uuid          NOT NULL REFERENCES identity.tenants (id),
    id               uuid          NOT NULL,
    kind             text          NOT NULL CHECK (kind IN ('hour_cost', 'regional_median')),
    key              text          NOT NULL CHECK (key ~ '^[a-z][a-z0-9_]{1,59}$'),
    name_ar          text          NOT NULL CHECK (length(name_ar) BETWEEN 1 AND 200),
    value            numeric(18,2) NOT NULL CHECK (value > 0),
    currency         text          NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    tolerance        numeric(5,4)  CHECK (tolerance >= 0 AND tolerance < 1),
    source_ar        text          NOT NULL CHECK (length(source_ar) BETWEEN 1 AND 300),
    evidence_item_id uuid          NOT NULL,
    effective_from   date          NOT NULL,
    status           text          NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    created_by       uuid          NOT NULL,
    created_at       timestamptz   NOT NULL,
    decided_by       uuid,
    decided_at       timestamptz,
    note_ar          text          CHECK (length(note_ar) BETWEEN 1 AND 300),
    decided_seq      bigint,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, evidence_item_id) REFERENCES evidence.items (tenant_id, id),
    CHECK ((kind = 'hour_cost') = (key = 'hour_cost')),
    CHECK ((kind = 'hour_cost') = (tolerance IS NULL)),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK ((decided_seq IS NULL) = (status = 'pending')),
    CHECK (decided_by <> created_by),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL)
);

CREATE TABLE measurement.figure_evidence (
    tenant_id        uuid        NOT NULL REFERENCES identity.tenants (id),
    seq              bigint      GENERATED ALWAYS AS IDENTITY,
    procedure_id     uuid        NOT NULL,
    version          integer     NOT NULL CHECK (version >= 1),
    step_no          integer     NOT NULL CHECK (step_no BETWEEN 1 AND 999),
    metric           text        NOT NULL CHECK (metric IN ('processing_minutes', 'repetitions')),
    evidence_item_id uuid        NOT NULL,
    linked_by        uuid        NOT NULL,
    linked_at        timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, seq),
    FOREIGN KEY (tenant_id, procedure_id, version)
        REFERENCES zero_bureaucracy.procedure_versions (tenant_id, procedure_id, version),
    FOREIGN KEY (tenant_id, evidence_item_id) REFERENCES evidence.items (tenant_id, id)
);
CREATE INDEX figure_evidence_latest ON measurement.figure_evidence
    (tenant_id, procedure_id, version, step_no, metric, seq DESC);

CREATE TABLE measurement.roi_entries (
    tenant_id             uuid          NOT NULL REFERENCES identity.tenants (id),
    id                    uuid          NOT NULL,
    kind                  text          NOT NULL CHECK (kind IN ('direct_saving', 'cost_avoidance')),
    request               jsonb         NOT NULL CHECK (jsonb_typeof(request) = 'object'),
    unit_ids              uuid[]        NOT NULL,
    procedure_id          uuid,
    baseline_version      integer       CHECK (baseline_version >= 1),
    reference_id          uuid          NOT NULL,
    from_date             date          NOT NULL,
    to_date               date          NOT NULL CHECK (to_date >= from_date),
    amount                numeric(24,2) NOT NULL,
    low                   numeric(24,2),
    high                  numeric(24,2),
    hours_saved           numeric(24,4),
    currency              text          NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    evidence_item_ids     uuid[]        NOT NULL CHECK (cardinality(evidence_item_ids) >= 1),
    decision_record_id    uuid          NOT NULL,
    status                text          NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    created_by            uuid          NOT NULL,
    created_at            timestamptz   NOT NULL,
    decided_by            uuid,
    decided_at            timestamptz,
    withdrawn_by          uuid,
    withdrawn_at          timestamptz,
    withdrawn_note_ar     text          CHECK (length(withdrawn_note_ar) BETWEEN 1 AND 300),
    note_ar               text          CHECK (length(note_ar) BETWEEN 1 AND 300),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, procedure_id) REFERENCES zero_bureaucracy.procedures (tenant_id, id),
    FOREIGN KEY (tenant_id, reference_id) REFERENCES measurement.reference_values (tenant_id, id),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id),
    CHECK ((kind = 'direct_saving') = (procedure_id IS NOT NULL)),
    CHECK ((kind = 'direct_saving') = (baseline_version IS NOT NULL)),
    CHECK ((kind = 'direct_saving') = (hours_saved IS NOT NULL)),
    CHECK (num_nonnulls(low, high) = CASE kind WHEN 'cost_avoidance' THEN 2 ELSE 0 END),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK (num_nonnulls(withdrawn_by, withdrawn_at, withdrawn_note_ar)
           = CASE status WHEN 'withdrawn' THEN 3 ELSE 0 END),
    CHECK (decided_by <> created_by),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL)
);
CREATE INDEX roi_entries_dates ON measurement.roi_entries (tenant_id, from_date, to_date);

CREATE TABLE measurement.roi_claims (
    tenant_id uuid NOT NULL REFERENCES identity.tenants (id),
    entry_id  uuid NOT NULL,
    operation text NOT NULL CHECK (operation ~ '^[a-z]+:[A-Za-z0-9_-]{1,90}$'),
    from_date date NOT NULL,
    to_date   date NOT NULL CHECK (to_date >= from_date),
    PRIMARY KEY (tenant_id, entry_id, operation),
    FOREIGN KEY (tenant_id, entry_id) REFERENCES measurement.roi_entries (tenant_id, id)
);
CREATE INDEX roi_claims_operation ON measurement.roi_claims (tenant_id, operation);

COMMENT ON TABLE measurement.reference_values IS
    'تكلفة ساعة الجهة والوسيط الإقليمي بمصدرهما؛ لا قيمة افتراضية، ويعتمدها غير من سجلها.';
COMMENT ON TABLE measurement.figure_evidence IS
    'دليل كل رقم مقيس في خط أساس مجمّد؛ الأحدث هو الحالي.';
COMMENT ON TABLE measurement.roi_entries IS
    'قيود الدفتر بسجلات قرارها؛ لا يُحتسب إلا المعتمد القائمة أدلته.';
COMMENT ON TABLE measurement.roi_claims IS 'العمليات التي يطالب بها القيد وفتراتها (منع الازدواج).';

CREATE FUNCTION measurement.reference_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'a reference starts pending' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR OLD.status <> 'pending'
            OR (to_jsonb(OLD) - ARRAY['status', 'decided_by', 'decided_at', 'note_ar'])
               <> (to_jsonb(NEW) - ARRAY['status', 'decided_by', 'decided_at', 'note_ar']) THEN
        RAISE EXCEPTION 'a reference value is decided once and does not change'
            USING ERRCODE = 'check_violation';
    END IF;
    NEW.decided_seq := nextval('measurement.reference_decisions');
    RETURN NEW;
END
$$;
CREATE TRIGGER reference_guard BEFORE INSERT OR UPDATE OR DELETE ON measurement.reference_values
    FOR EACH ROW EXECUTE FUNCTION measurement.reference_guard();

-- الاعتماد: الأدلة معتمدة لم يحل محلها بديل، ولا قيد معتمد آخر على العملية في الفترة نفسها.
-- تكرار لما يفرضه الكود و OPA، ويبقى ولو كُتب من غير الخدمة.
CREATE FUNCTION measurement.entry_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'withdrawn_by', 'withdrawn_at',
                             'withdrawn_note_ar', 'note_ar'];
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'an entry starts pending' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR (to_jsonb(OLD) - decision) <> (to_jsonb(NEW) - decision)
            OR (OLD.status, NEW.status) NOT IN (('pending', 'approved'), ('pending', 'rejected'),
                                                ('approved', 'withdrawn'))
            OR (OLD.status = 'approved' AND (OLD.decided_by, OLD.decided_at, OLD.note_ar)
                IS DISTINCT FROM (NEW.decided_by, NEW.decided_at, NEW.note_ar)) THEN
        RAISE EXCEPTION 'a ledger entry does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'approved' THEN
        PERFORM pg_advisory_xact_lock(
            hashtextextended('measurement.ledger:' || NEW.tenant_id::text, 0));
        IF EXISTS (SELECT 1 FROM unnest(NEW.evidence_item_ids) AS cited (id)
                   WHERE NOT EXISTS (SELECT 1 FROM evidence.items i
                                     WHERE i.tenant_id = NEW.tenant_id AND i.id = cited.id
                                       AND i.status = 'approved' AND i.superseded_by IS NULL)) THEN
            RAISE EXCEPTION 'an entry counts on approved evidence only'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM measurement.roi_claims c
                       WHERE c.tenant_id = NEW.tenant_id AND c.entry_id = NEW.id)
                OR EXISTS (
                SELECT 1 FROM measurement.roi_claims mine
                JOIN measurement.roi_claims other ON other.tenant_id = mine.tenant_id
                    AND other.operation = mine.operation AND other.entry_id <> mine.entry_id
                    AND other.from_date <= mine.to_date AND mine.from_date <= other.to_date
                JOIN measurement.roi_entries e ON e.tenant_id = other.tenant_id
                    AND e.id = other.entry_id AND e.status = 'approved'
                WHERE mine.tenant_id = NEW.tenant_id AND mine.entry_id = NEW.id) THEN
            RAISE EXCEPTION 'the same saving is not counted twice'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER entry_guard BEFORE INSERT OR UPDATE OR DELETE ON measurement.roi_entries
    FOR EACH ROW EXECUTE FUNCTION measurement.entry_guard();

CREATE FUNCTION measurement.claim_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM measurement.roi_entries e WHERE e.tenant_id = NEW.tenant_id
                       AND e.id = NEW.entry_id AND e.status = 'pending') THEN
        RAISE EXCEPTION 'claims are fixed when the entry is decided'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER claim_guard BEFORE INSERT ON measurement.roi_claims
    FOR EACH ROW EXECUTE FUNCTION measurement.claim_guard();

CREATE FUNCTION measurement.append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'the ledger is append only' USING ERRCODE = 'check_violation';
END
$$;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['figure_evidence', 'roi_claims'] LOOP
        EXECUTE format('CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON measurement.%I'
                       ' FOR EACH ROW EXECUTE FUNCTION measurement.append_only()', t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['reference_values', 'figure_evidence', 'roi_entries',
                             'roi_claims'] LOOP
        EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON measurement.%I'
                       ' FOR EACH STATEMENT EXECUTE FUNCTION measurement.append_only()', t);
        EXECUTE format('ALTER TABLE measurement.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE measurement.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON measurement.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON measurement.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON measurement.%I TO mansati_app', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA measurement TO mansati_app;
GRANT USAGE ON SEQUENCE measurement.reference_decisions TO mansati_app;
GRANT UPDATE (status, decided_by, decided_at, note_ar)
    ON measurement.reference_values TO mansati_app;
GRANT UPDATE (status, decided_by, decided_at, withdrawn_by, withdrawn_at, withdrawn_note_ar,
              note_ar)
    ON measurement.roi_entries TO mansati_app;
