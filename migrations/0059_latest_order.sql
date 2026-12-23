-- 0059 (T-202-order، Q-331 و Q-333): «الأحدث» من القاعدة لا من ساعة الخادم، ويوم القرار بتوقيت الجهة.
--   - order_seq: رقم متسلسل يضعه مشغّل عند الكتابة، فآخر صف هو آخر ما كُتب ولو تساوى وقتان أو رجعت
--     الساعة: تشغيل الفجوات (C5)، والمسودة (C6)، ومقترح الاستشاري (C23)، والتعارض (C4)، واعتماد طبعة
--     مرجع (C3). ما كُتب قبل هذه الهجرة يحتفظ بترتيبه المعمول به.
--   - identity.local_day: يوم لحظة ما بمنطقة المستأجر (NULL = UTC، كما في 0015 و 0039). يستدعيها
--     الكود ومشغّل صاحب A، فلا يختلفان.

CREATE FUNCTION identity.next_in_order() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    NEW.order_seq := nextval(TG_ARGV[0]::regclass);
    RETURN NEW;
END
$$;

CREATE SEQUENCE gap_engine.run_order;
CREATE SEQUENCE drafting.draft_order;
CREATE SEQUENCE advisor.proposal_order;
CREATE SEQUENCE evidence.conflict_order;
-- تسلسل واحد للجدولين: يسري التحقق «لا تغيير» من لحظة تسجيله، والطبعة الجديدة من لحظة اعتمادها.
CREATE SEQUENCE framework.reference_order;

ALTER TABLE gap_engine.runs ADD COLUMN order_seq bigint;
ALTER TABLE drafting.drafts ADD COLUMN order_seq bigint;
ALTER TABLE advisor.proposals ADD COLUMN order_seq bigint;
ALTER TABLE evidence.conflicts ADD COLUMN order_seq bigint;
ALTER TABLE framework.reference_reviews ADD COLUMN order_seq bigint;
ALTER TABLE framework.reference_decisions ADD COLUMN order_seq bigint;

-- مالك الجدول يخضع لـ RLS المفروضة، ومشغّلات الحراسة تفحص كل تعديل: يُرفعان لهذا التحديث وحده، ثم
-- يعودان. الترتيب في كل جدول هو ما كان استعلامه يختاره، ومنه حسم التساوي بالمعرّف.
DO $$
DECLARE
    t   text;
    all_tables text[] := ARRAY['gap_engine.runs', 'drafting.drafts', 'advisor.proposals',
                               'evidence.conflicts', 'framework.reference_reviews',
                               'framework.reference_decisions'];
BEGIN
    FOREACH t IN ARRAY all_tables LOOP
        EXECUTE format('ALTER TABLE %s NO FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %s DISABLE TRIGGER USER', t);
    END LOOP;

    UPDATE gap_engine.runs r SET order_seq = o.place
      FROM (SELECT id, row_number() OVER (ORDER BY computed_at, id) AS place
              FROM gap_engine.runs) o WHERE o.id = r.id;
    UPDATE drafting.drafts d SET order_seq = o.place
      FROM (SELECT tenant_id, id, row_number() OVER (ORDER BY created_at, id DESC) AS place
              FROM drafting.drafts) o WHERE o.tenant_id = d.tenant_id AND o.id = d.id;
    UPDATE advisor.proposals p SET order_seq = o.place
      FROM (SELECT id, row_number() OVER (
                       ORDER BY created_at, status IN ('open', 'deferred'), id) AS place
              FROM advisor.proposals) o WHERE o.id = p.id;
    UPDATE evidence.conflicts c SET order_seq = o.place
      FROM (SELECT id, row_number() OVER (ORDER BY opened_at, id DESC) AS place
              FROM evidence.conflicts) o WHERE o.id = c.id;

    CREATE TEMPORARY TABLE reference_places ON COMMIT DROP AS
    SELECT tenant_id, id, decided, row_number() OVER (ORDER BY at, seq, decided) AS place
      FROM (SELECT tenant_id, id, false AS decided, reviewed_at AS at, seq
              FROM framework.reference_reviews
            UNION ALL
            SELECT d.tenant_id, d.review_id, true, d.decided_at, r.seq
              FROM framework.reference_decisions d JOIN framework.reference_reviews r
                ON r.tenant_id = d.tenant_id AND r.id = d.review_id) e;
    UPDATE framework.reference_reviews r SET order_seq = o.place FROM reference_places o
     WHERE NOT o.decided AND o.tenant_id = r.tenant_id AND o.id = r.id;
    UPDATE framework.reference_decisions d SET order_seq = o.place FROM reference_places o
     WHERE o.decided AND o.tenant_id = d.tenant_id AND o.id = d.review_id;

    PERFORM setval('gap_engine.run_order', count(*) + 1, false) FROM gap_engine.runs;
    PERFORM setval('drafting.draft_order', count(*) + 1, false) FROM drafting.drafts;
    PERFORM setval('advisor.proposal_order', count(*) + 1, false) FROM advisor.proposals;
    PERFORM setval('evidence.conflict_order', count(*) + 1, false) FROM evidence.conflicts;
    PERFORM setval('framework.reference_order', count(*) + 1, false) FROM reference_places;

    FOREACH t IN ARRAY all_tables LOOP
        EXECUTE format('ALTER TABLE %s ENABLE TRIGGER USER', t);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %s ALTER COLUMN order_seq SET NOT NULL', t);
        EXECUTE format('COMMENT ON COLUMN %s.order_seq IS %L', t,
                       'ترتيب الكتابة من القاعدة؛ «الأحدث» بهذا الرقم لا بالوقت.');
    END LOOP;
END
$$;

CREATE TRIGGER next_in_order BEFORE INSERT ON gap_engine.runs
    FOR EACH ROW EXECUTE FUNCTION identity.next_in_order('gap_engine.run_order');
CREATE TRIGGER next_in_order BEFORE INSERT ON drafting.drafts
    FOR EACH ROW EXECUTE FUNCTION identity.next_in_order('drafting.draft_order');
CREATE TRIGGER next_in_order BEFORE INSERT ON advisor.proposals
    FOR EACH ROW EXECUTE FUNCTION identity.next_in_order('advisor.proposal_order');
CREATE TRIGGER next_in_order BEFORE INSERT ON evidence.conflicts
    FOR EACH ROW EXECUTE FUNCTION identity.next_in_order('evidence.conflict_order');
CREATE TRIGGER next_in_order BEFORE INSERT ON framework.reference_reviews
    FOR EACH ROW EXECUTE FUNCTION identity.next_in_order('framework.reference_order');
CREATE TRIGGER next_in_order BEFORE INSERT ON framework.reference_decisions
    FOR EACH ROW EXECUTE FUNCTION identity.next_in_order('framework.reference_order');
GRANT USAGE ON SEQUENCE gap_engine.run_order, drafting.draft_order, advisor.proposal_order,
    evidence.conflict_order, framework.reference_order TO mansati_app;

DROP INDEX gap_engine.runs_latest;
CREATE INDEX runs_latest ON gap_engine.runs (tenant_id, framework_id, order_seq DESC);
DROP INDEX drafting.drafts_latest;
CREATE INDEX drafts_latest ON drafting.drafts (tenant_id, framework_id, node_code, order_seq DESC);

CREATE FUNCTION identity.local_day(t uuid, at timestamptz) RETURNS date
LANGUAGE plpgsql STABLE SET search_path = pg_catalog AS $$
DECLARE
    zone text := coalesce((SELECT n.timezone FROM identity.tenants n WHERE n.id = t), 'UTC');
BEGIN
    RETURN (at AT TIME ZONE zone)::date;
EXCEPTION WHEN invalid_parameter_value THEN
    RETURN (at AT TIME ZONE 'UTC')::date;
END
$$;
COMMENT ON FUNCTION identity.local_day(uuid, timestamptz) IS
    'يوم اللحظة بمنطقة المستأجر؛ بلا منطقة، أو بمنطقة لا تعرفها القاعدة: UTC، كما في evidence.lock_day.';
REVOKE ALL ON FUNCTION identity.local_day(uuid, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity.local_day(uuid, timestamptz) TO mansati_app;

-- 0058 كانت تحسب يوم القرار بتوقيت UTC. ما اعتُمد قبل هذه الهجرة لا يُعاد فحصه.
CREATE OR REPLACE FUNCTION zero_bureaucracy.accountable_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM organization.position_holders h
                    WHERE h.tenant_id = NEW.tenant_id AND h.id = NEW.accountable_link_id
                      AND h.status = 'approved' AND h.position_id = NEW.accountable_position_id
                      AND h.user_id = NEW.decided_by
                      AND identity.local_day(NEW.tenant_id, NEW.decided_at)
                          BETWEEN h.starts_on AND coalesce(h.ends_on, 'infinity')) THEN
        RAISE EXCEPTION 'eliminate and merge are approved by the holder of A on the day'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
