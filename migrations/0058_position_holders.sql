-- 0058 (T-202-cont، Q-330 البند 7 و Q-331): ترتيب قرارات التعارض، وربط المستخدم بوظيفته.
--   - conflict_decisions.decided_seq: ترتيب القرار من القاعدة لا من الساعة. آخر قرار هو آخر ما
--     كُتب، ولو تساوى وقتان أو رجعت ساعة الخادم (C4، DS-02.R003).

CREATE SEQUENCE evidence.conflict_decision_order;
ALTER TABLE evidence.conflict_decisions ADD COLUMN decided_seq bigint;

-- القرارات القائمة تحتفظ بترتيبها المعمول به: الوقت، ثم أصغر معرّف هو الأحدث عند التساوي.
-- مالك الجدول يخضع لـ RLS المفروضة، فتُرفع عنه لهذا التحديث وحده.
ALTER TABLE evidence.conflict_decisions NO FORCE ROW LEVEL SECURITY;
UPDATE evidence.conflict_decisions d SET decided_seq = o.place
  FROM (SELECT tenant_id, conflict_id,
               row_number() OVER (ORDER BY decided_at, conflict_id DESC) AS place
          FROM evidence.conflict_decisions) o
 WHERE o.tenant_id = d.tenant_id AND o.conflict_id = d.conflict_id;
SELECT setval('evidence.conflict_decision_order', count(*) + 1, false)
  FROM evidence.conflict_decisions;
ALTER TABLE evidence.conflict_decisions FORCE ROW LEVEL SECURITY;
ALTER TABLE evidence.conflict_decisions ALTER COLUMN decided_seq SET NOT NULL;

CREATE FUNCTION evidence.order_conflict_decision() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    NEW.decided_seq := nextval('evidence.conflict_decision_order');
    RETURN NEW;
END
$$;
CREATE TRIGGER order_conflict_decision BEFORE INSERT ON evidence.conflict_decisions
    FOR EACH ROW EXECUTE FUNCTION evidence.order_conflict_decision();
GRANT USAGE ON SEQUENCE evidence.conflict_decision_order TO mansati_app;

-- ربط المستخدم بوظيفته (C2، C25؛ DS-02.R008، DS-04.R006): بتاريخ بداية ونهاية (كلاهما داخل)، يسجله
-- شخص ويعتمده آخر ليس صاحب الربط.
--   - position_holders: شاغل واحد معتمد للوظيفة في اليوم. لا شاغل معتمد في اليوم: الوظيفة شاغرة.
--     لا يُستنتج ربط من اسم ولا بريد، ولا علاقة له بصفوف organization.people المستوردة.
--   - position_endings: إنهاء ربط معتمد أو تقديم نهايته، بالدورة نفسها. اعتماده وحده يغيّر ends_on.
--     يوم قبل البداية يلغي الربط كله.
CREATE TABLE organization.position_holders (
    tenant_id   uuid        NOT NULL REFERENCES identity.tenants (id),
    id          uuid        NOT NULL,
    position_id uuid        NOT NULL,
    user_id     uuid        NOT NULL,
    starts_on   date        NOT NULL,
    ends_on     date        CHECK (ends_on >= starts_on - 1),
    status      text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    created_by  uuid        NOT NULL,
    created_at  timestamptz NOT NULL,
    decided_by  uuid,
    decided_at  timestamptz,
    note_ar     text        CHECK (length(note_ar) BETWEEN 1 AND 300),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, position_id) REFERENCES organization.positions (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK (decided_by <> created_by),
    CHECK (decided_by <> user_id),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL)
);
CREATE INDEX position_holders_position ON organization.position_holders (tenant_id, position_id);
CREATE INDEX position_holders_user ON organization.position_holders (tenant_id, user_id);

CREATE TABLE organization.position_endings (
    tenant_id  uuid        NOT NULL REFERENCES identity.tenants (id),
    id         uuid        NOT NULL,
    holder_id  uuid        NOT NULL,
    ends_on    date        NOT NULL,
    reason_ar  text        NOT NULL CHECK (length(reason_ar) BETWEEN 1 AND 300),
    status     text        NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    created_by uuid        NOT NULL,
    created_at timestamptz NOT NULL,
    decided_by uuid,
    decided_at timestamptz,
    note_ar    text        CHECK (length(note_ar) BETWEEN 1 AND 300),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, holder_id) REFERENCES organization.position_holders (tenant_id, id),
    CHECK (num_nonnulls(decided_by, decided_at) = CASE status WHEN 'pending' THEN 0 ELSE 2 END),
    CHECK (decided_by <> created_by),
    CHECK (status <> 'rejected' OR note_ar IS NOT NULL)
);
CREATE UNIQUE INDEX position_endings_open ON organization.position_endings (tenant_id, holder_id)
    WHERE status = 'pending';

COMMENT ON TABLE organization.position_holders IS
    'ربط مستخدم بوظيفة بين تاريخين؛ يعتمده غير من سجله وغير صاحبه، ولا يُستنتج من اسم.';
COMMENT ON TABLE organization.position_endings IS 'إنهاء ربط معتمد؛ يعتمده غير من سجله.';

-- القفل داخل المشغّل: اعتمادان متزامنان لوظيفة واحدة لا يتداخلان ولو كُتبا من غير الخدمة.
CREATE FUNCTION organization.holder_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'note_ar'];
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' OR NEW.ends_on < NEW.starts_on THEN
            RAISE EXCEPTION 'a position link starts pending and ends after it starts'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.status = 'approved'
            AND to_jsonb(OLD) - 'ends_on' = to_jsonb(NEW) - 'ends_on'
            AND NEW.ends_on < coalesce(OLD.ends_on, 'infinity')
            AND EXISTS (SELECT 1 FROM organization.position_endings e
                         WHERE e.tenant_id = NEW.tenant_id AND e.holder_id = NEW.id
                           AND e.status = 'approved' AND e.ends_on = NEW.ends_on) THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR OLD.status <> 'pending'
            OR to_jsonb(OLD) - decision <> to_jsonb(NEW) - decision THEN
        RAISE EXCEPTION 'a position link is decided once and does not change'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'approved' THEN
        PERFORM pg_advisory_xact_lock(
            hashtextextended('organization.position_holders:' || NEW.tenant_id, 0));
        IF EXISTS (SELECT 1 FROM organization.position_holders h
                    WHERE h.tenant_id = NEW.tenant_id AND h.position_id = NEW.position_id
                      AND h.id <> NEW.id AND h.status = 'approved'
                      AND h.starts_on <= coalesce(NEW.ends_on, 'infinity')
                      AND NEW.starts_on <= coalesce(h.ends_on, 'infinity')
                      AND h.starts_on <= coalesce(h.ends_on, 'infinity')) THEN
            RAISE EXCEPTION 'one approved holder of a position a day'
                USING ERRCODE = 'exclusion_violation';
        END IF;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER holder_guard BEFORE INSERT OR UPDATE OR DELETE ON organization.position_holders
    FOR EACH ROW EXECUTE FUNCTION organization.holder_guard();

CREATE FUNCTION organization.ending_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'note_ar'];
BEGIN
    IF TG_OP = 'DELETE' OR (TG_OP = 'INSERT' AND NEW.status <> 'pending')
            OR (TG_OP = 'UPDATE' AND (OLD.status <> 'pending'
                OR to_jsonb(OLD) - decision <> to_jsonb(NEW) - decision)) THEN
        RAISE EXCEPTION 'an ending starts pending and is decided once'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM organization.position_holders h
                    WHERE h.tenant_id = NEW.tenant_id AND h.id = NEW.holder_id
                      AND h.status = 'approved' AND NEW.ends_on >= h.starts_on - 1
                      AND NEW.ends_on < coalesce(h.ends_on, 'infinity')
                      AND h.user_id IS DISTINCT FROM NEW.decided_by) THEN
        RAISE EXCEPTION 'an ending shortens an approved link and its holder does not decide it'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER ending_guard BEFORE INSERT OR UPDATE OR DELETE ON organization.position_endings
    FOR EACH ROW EXECUTE FUNCTION organization.ending_guard();

CREATE FUNCTION organization.ending_applies() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    UPDATE organization.position_holders SET ends_on = NEW.ends_on
     WHERE tenant_id = NEW.tenant_id AND id = NEW.holder_id;
    RETURN NULL;
END
$$;
CREATE TRIGGER ending_applies AFTER UPDATE ON organization.position_endings
    FOR EACH ROW WHEN (NEW.status = 'approved')
    EXECUTE FUNCTION organization.ending_applies();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['position_holders', 'position_endings'] LOOP
        EXECUTE format('ALTER TABLE organization.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE organization.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON organization.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON organization.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON organization.%I TO mansati_app', t);
        EXECUTE format('GRANT UPDATE (status, decided_by, decided_at, note_ar)'
                       ' ON organization.%I TO mansati_app', t);
    END LOOP;
END
$$;
GRANT UPDATE (ends_on) ON organization.position_holders TO mansati_app;

-- اعتماد الحذف أو الدمج لصاحب A نفسه: ربط معتمد بين المعتمِد والوظيفة يغطي يوم القرار (UTC). تكرار لما
-- يفرضه الكود، ويبقى ولو كُتب من غير الخدمة. ما اعتُمد قبل هذه الهجرة يبقى بلا ربط ظاهراً (NULL).
ALTER TABLE zero_bureaucracy.triage_decisions
    ADD COLUMN accountable_link_id uuid,
    ADD FOREIGN KEY (tenant_id, accountable_link_id)
        REFERENCES organization.position_holders (tenant_id, id),
    ADD CHECK (accountable_link_id IS NULL OR accountable_position_id IS NOT NULL);
GRANT UPDATE (accountable_link_id) ON zero_bureaucracy.triage_decisions TO mansati_app;

CREATE FUNCTION zero_bureaucracy.accountable_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM organization.position_holders h
                    WHERE h.tenant_id = NEW.tenant_id AND h.id = NEW.accountable_link_id
                      AND h.status = 'approved' AND h.position_id = NEW.accountable_position_id
                      AND h.user_id = NEW.decided_by
                      AND (NEW.decided_at AT TIME ZONE 'UTC')::date
                          BETWEEN h.starts_on AND coalesce(h.ends_on, 'infinity')) THEN
        RAISE EXCEPTION 'eliminate and merge are approved by the holder of A on the day'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER accountable_guard BEFORE UPDATE ON zero_bureaucracy.triage_decisions
    FOR EACH ROW WHEN (NEW.status = 'approved' AND NEW.path IN ('eliminate', 'merge'))
    EXECUTE FUNCTION zero_bureaucracy.accountable_guard();
