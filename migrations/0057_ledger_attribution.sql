-- 0057 (T-205-cont، Q-331): تكملة دفتر القياس (C31؛ DS-07.R003، DS-07.R007، DS-07.R008).
--   - series_links: ربط سلسلة مؤشر بإجراء، بدور (زمن المعاملة أو عددها)، يعتمده غير من ربطه. الوفر
--     المباشر يقرأ المربوط المعتمد وحده. سلسلة واحدة لإجراء واحد في الوقت نفسه.
--   - roi_entries: وفر بالساعات وحدها قبل تكلفة الساعة (المبلغ والعملة والمرجع NULL، لا صفر)، وأثر
--     متتابع بمصدره وثقته، وسجل قرار الإسناد حين يشترك أكثر من مساهم.

CREATE TABLE measurement.series_links (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    id                uuid        NOT NULL,
    procedure_id      uuid        NOT NULL,
    series_id         uuid        NOT NULL,
    role              text        NOT NULL CHECK (role IN ('duration', 'volume')),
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
    FOREIGN KEY (tenant_id, series_id) REFERENCES evidence.kpi_series (tenant_id, id),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK (num_nonnulls(withdrawn_by, withdrawn_at, withdrawn_note_ar)
           = CASE status WHEN 'withdrawn' THEN 3 ELSE 0 END),
    CHECK (decided_by <> created_by),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL)
);
CREATE UNIQUE INDEX series_links_current ON measurement.series_links (tenant_id, series_id)
    WHERE status = 'approved';
CREATE INDEX series_links_procedure ON measurement.series_links (tenant_id, procedure_id);

COMMENT ON TABLE measurement.series_links IS
    'سلسلة المؤشر التي تقيس زمن إجراء أو عدد معاملاته؛ يعتمد الربط غير من سجله.';

-- يُنشأ معلقاً، ويُحسم مرة، ويُسحب المعتمد بسبب. ما عدا القرار لا يتغير.
CREATE FUNCTION measurement.series_link_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'note_ar', 'withdrawn_by',
                             'withdrawn_at', 'withdrawn_note_ar'];
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'a series link starts pending' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR (to_jsonb(OLD) - decision) <> (to_jsonb(NEW) - decision)
            OR (OLD.status, NEW.status) NOT IN (('pending', 'approved'), ('pending', 'rejected'),
                                                ('approved', 'withdrawn'))
            OR (OLD.status = 'approved' AND (OLD.decided_by, OLD.decided_at, OLD.note_ar)
                IS DISTINCT FROM (NEW.decided_by, NEW.decided_at, NEW.note_ar)) THEN
        RAISE EXCEPTION 'a series link does not change' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER series_link_guard BEFORE INSERT OR UPDATE OR DELETE ON measurement.series_links
    FOR EACH ROW EXECUTE FUNCTION measurement.series_link_guard();
CREATE TRIGGER no_truncate BEFORE TRUNCATE ON measurement.series_links
    FOR EACH STATEMENT EXECUTE FUNCTION measurement.append_only();
ALTER TABLE measurement.series_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE measurement.series_links FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON measurement.series_links
    USING (tenant_id = identity.current_tenant()) WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON measurement.series_links FROM PUBLIC;
GRANT SELECT, INSERT ON measurement.series_links TO mansati_app;
GRANT UPDATE (status, decided_by, decided_at, note_ar, withdrawn_by, withdrawn_at,
              withdrawn_note_ar) ON measurement.series_links TO mansati_app;

ALTER TABLE measurement.roi_entries
    ALTER COLUMN amount DROP NOT NULL,
    ALTER COLUMN currency DROP NOT NULL,
    ALTER COLUMN reference_id DROP NOT NULL,
    ADD COLUMN confidence text CHECK (confidence IN ('low', 'medium', 'high')),
    ADD COLUMN source_entry_id uuid,
    ADD COLUMN attribution_record_id uuid,
    ADD FOREIGN KEY (tenant_id, source_entry_id) REFERENCES measurement.roi_entries (tenant_id, id),
    ADD FOREIGN KEY (tenant_id, attribution_record_id)
        REFERENCES engines.decision_records (tenant_id, id),
    DROP CONSTRAINT roi_entries_kind_check,
    ADD CONSTRAINT roi_entries_kind_check
        CHECK (kind IN ('direct_saving', 'cost_avoidance', 'cascade')),
    ADD CONSTRAINT roi_entries_amount_with_currency CHECK ((amount IS NULL) = (currency IS NULL)),
    ADD CONSTRAINT roi_entries_hours_only
        CHECK (amount IS NOT NULL OR (kind = 'direct_saving' AND reference_id IS NULL)),
    ADD CONSTRAINT roi_entries_reference
        CHECK (CASE WHEN kind = 'cascade' THEN reference_id IS NULL
                    ELSE (reference_id IS NULL) = (amount IS NULL) END),
    ADD CONSTRAINT roi_entries_cascade
        CHECK (num_nonnulls(source_entry_id, confidence) = CASE kind WHEN 'cascade' THEN 2 ELSE 0 END),
    ADD CONSTRAINT roi_entries_attribution
        CHECK (attribution_record_id IS NULL OR kind = 'direct_saving');

-- الأثر المتتابع لا يُعتمد إلا ومصدره وفر مباشر معتمد. محفز مستقل، فمحفز 0056 باقٍ كما هو.
CREATE FUNCTION measurement.cascade_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'approved' AND OLD.status = 'pending' AND NEW.kind = 'cascade'
            AND NOT EXISTS (SELECT 1 FROM measurement.roi_entries s
                            WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.source_entry_id
                              AND s.kind = 'direct_saving' AND s.status = 'approved') THEN
        RAISE EXCEPTION 'a cascade needs its approved source' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER cascade_guard BEFORE UPDATE ON measurement.roi_entries
    FOR EACH ROW EXECUTE FUNCTION measurement.cascade_guard();
