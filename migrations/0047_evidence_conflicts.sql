-- 0047 (T-116-cont): تعارض أرقام المؤشرات بين الإدارات وحسمه (C4، C35؛ DS-02.R003، DS-01.R004؛ Q-292، Q-298).
--   - evidence.conflicts: تعارض مفتوح في اسم مؤشر واحد بين سلسلتين معتمدتين أو أكثر. لا عمود حالة: مفتوح ما
--     دام بلا قرار. previous_id: آخر تعارض محسوم أعاد دليل جديد فتحه.
--   - evidence.conflict_sources: كل رقم محل خلاف ومصدره كما ورد: السلسلة واسمها وفترتها وقيمتها، ودليلها،
--     والدليل الذي استندت إليه، ومن قدّم الرقم.
--   - evidence.conflict_decisions: قرار بشري واحد مسبب لكل تعارض: merge (المؤشر نفسه: سلسلة معتمدة واحدة
--     وقيمها وتعريفها ومالكها) أو rename (مؤشران مختلفان).
--   - evidence.kpi_renames: الاسم القديم والجديد. صف السلسلة لا يتغير، والاسم الساري آخر إعادة تسمية.
--   - evidence.conflict_scans: فُحصت أدلة المستأجر السابقة لهذه الهجرة.
-- لا شيء هنا يغيّر حالة دليل ولا قيمة. الجداول إلحاقية: لا تعديل ولا حذف.
-- **القاعدة تفرض ولو تجاوزه الكود:** المقرر مستخدم حقيقي في المستأجر لم يقدّم أياً من الأرقام، وقرار واحد
-- لكل تعارض، والمعتمَد والمعاد تسميته من سلاسل التعارض نفسه، ولا مصدر يُضاف بعد القرار.

CREATE TABLE evidence.conflicts (
    tenant_id   uuid        NOT NULL REFERENCES identity.tenants (id),
    id          uuid        NOT NULL,
    fact_key    text        NOT NULL CHECK (length(fact_key) BETWEEN 1 AND 500),
    fact_ar     text        NOT NULL CHECK (length(fact_ar) BETWEEN 1 AND 500),
    reason      text        NOT NULL CHECK (reason IN ('values_differ', 'not_comparable')),
    previous_id uuid,
    opened_at   timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, previous_id) REFERENCES evidence.conflicts (tenant_id, id)
);

CREATE TABLE evidence.conflict_sources (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    conflict_id       uuid        NOT NULL,
    evidence_id       uuid        NOT NULL,
    series_id         uuid        NOT NULL,
    origin            text        NOT NULL CHECK (origin IN ('kpi_value', 'kpi_baseline')),
    period            text        NOT NULL,
    name_ar           text        NOT NULL,
    unit              text        NOT NULL,
    value             text        NOT NULL,
    canonical         text        NOT NULL,
    cited_evidence_id uuid        NOT NULL,
    submitters        uuid[]      NOT NULL CHECK (cardinality(submitters) > 0),
    added_at          timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, conflict_id, evidence_id, origin, period),
    FOREIGN KEY (tenant_id, conflict_id) REFERENCES evidence.conflicts (tenant_id, id),
    FOREIGN KEY (tenant_id, evidence_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, cited_evidence_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, series_id) REFERENCES evidence.kpi_series (tenant_id, id)
);
CREATE INDEX conflict_sources_evidence ON evidence.conflict_sources (tenant_id, evidence_id);
CREATE INDEX conflict_sources_cited ON evidence.conflict_sources (tenant_id, cited_evidence_id);

CREATE TABLE evidence.conflict_decisions (
    tenant_id           uuid        NOT NULL REFERENCES identity.tenants (id),
    conflict_id         uuid        NOT NULL,
    outcome             text        NOT NULL CHECK (outcome IN ('merge', 'rename')),
    reason_ar           text        NOT NULL CHECK (length(btrim(reason_ar)) BETWEEN 3 AND 1000),
    adopted_evidence_id uuid,
    definition          jsonb       CHECK (jsonb_typeof(definition) = 'object'),
    approved_values     jsonb       CHECK (jsonb_typeof(approved_values) = 'array'),
    owner_unit_id       uuid,
    owner_position_id   uuid,
    decided_by          uuid        NOT NULL,
    decided_at          timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, conflict_id),
    FOREIGN KEY (tenant_id, conflict_id) REFERENCES evidence.conflicts (tenant_id, id),
    FOREIGN KEY (tenant_id, adopted_evidence_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, owner_unit_id) REFERENCES organization.units (tenant_id, id),
    FOREIGN KEY (tenant_id, owner_position_id) REFERENCES organization.positions (tenant_id, id),
    FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.users (tenant_id, id),
    CHECK (CASE outcome
        WHEN 'merge' THEN adopted_evidence_id IS NOT NULL AND definition IS NOT NULL
            AND approved_values IS NOT NULL AND num_nonnulls(owner_unit_id, owner_position_id) = 1
        ELSE num_nonnulls(adopted_evidence_id, definition, approved_values, owner_unit_id,
                          owner_position_id) = 0 END)
);

CREATE TABLE evidence.kpi_renames (
    tenant_id   uuid   NOT NULL REFERENCES identity.tenants (id),
    seq         bigint GENERATED ALWAYS AS IDENTITY,
    conflict_id uuid   NOT NULL,
    series_id   uuid   NOT NULL,
    old_name_ar text   NOT NULL,
    new_name_ar text   NOT NULL CHECK (length(btrim(new_name_ar)) BETWEEN 1 AND 500),
    PRIMARY KEY (tenant_id, conflict_id, series_id),
    FOREIGN KEY (tenant_id, conflict_id) REFERENCES evidence.conflict_decisions (tenant_id, conflict_id),
    FOREIGN KEY (tenant_id, series_id) REFERENCES evidence.kpi_series (tenant_id, id),
    CHECK (old_name_ar <> new_name_ar)
);
CREATE INDEX kpi_renames_series ON evidence.kpi_renames (tenant_id, series_id, seq DESC);

CREATE TABLE evidence.conflict_scans (
    tenant_id  uuid        PRIMARY KEY REFERENCES identity.tenants (id),
    scanned_at timestamptz NOT NULL
);

COMMENT ON TABLE evidence.conflicts IS 'تعارض أرقام مؤشر بين سلاسل معتمدة؛ مفتوح ما دام بلا قرار بشري.';
COMMENT ON TABLE evidence.conflict_sources IS 'الأرقام محل التعارض ومصادرها كما وردت. إلحاقي.';
COMMENT ON TABLE evidence.conflict_decisions IS 'قرار بشري مسبب واحد لكل تعارض. إلحاقي.';
COMMENT ON TABLE evidence.kpi_renames IS 'إعادة تسمية مؤشر بقرار تعارض: الاسم القديم والجديد. إلحاقي.';
COMMENT ON TABLE evidence.conflict_scans IS 'آخر فحص للتعارضات في الأدلة السابقة لهذه الميزة.';

CREATE FUNCTION evidence.guard_conflict_source() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM evidence.conflict_decisions d
                WHERE d.tenant_id = NEW.tenant_id AND d.conflict_id = NEW.conflict_id) THEN
        RAISE EXCEPTION 'evidence: conflict is decided' USING ERRCODE = 'restrict_violation';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM evidence.items i
                    WHERE i.tenant_id = NEW.tenant_id AND i.id = NEW.evidence_id
                      AND i.kpi_series_id = NEW.series_id AND i.status = 'approved') THEN
        RAISE EXCEPTION 'evidence: conflict source is an approved series'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_conflict_source BEFORE INSERT ON evidence.conflict_sources
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_conflict_source();

CREATE FUNCTION evidence.guard_conflict_decision() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM evidence.conflict_sources s
                WHERE s.tenant_id = NEW.tenant_id AND s.conflict_id = NEW.conflict_id
                  AND NEW.decided_by = ANY (s.submitters)) THEN
        RAISE EXCEPTION 'evidence: a submitter cannot decide the conflict'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.outcome = 'merge' AND NOT EXISTS (
            SELECT 1 FROM evidence.conflict_sources s
             WHERE s.tenant_id = NEW.tenant_id AND s.conflict_id = NEW.conflict_id
               AND s.evidence_id = NEW.adopted_evidence_id) THEN
        RAISE EXCEPTION 'evidence: adopted series is not in the conflict'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_conflict_decision BEFORE INSERT ON evidence.conflict_decisions
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_conflict_decision();

CREATE FUNCTION evidence.guard_kpi_rename() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (
            SELECT 1 FROM evidence.conflict_decisions d
              JOIN evidence.conflict_sources s
                ON s.tenant_id = d.tenant_id AND s.conflict_id = d.conflict_id
             WHERE d.tenant_id = NEW.tenant_id AND d.conflict_id = NEW.conflict_id
               AND d.outcome = 'rename' AND s.series_id = NEW.series_id) THEN
        RAISE EXCEPTION 'evidence: rename follows a human decision on this series'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_kpi_rename BEFORE INSERT ON evidence.kpi_renames
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_kpi_rename();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['conflicts', 'conflict_sources', 'conflict_decisions', 'kpi_renames',
                             'conflict_scans'] LOOP
        EXECUTE format('ALTER TABLE evidence.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE evidence.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON evidence.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON evidence.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON evidence.%I TO mansati_app', t);
    END LOOP;
END
$$;
