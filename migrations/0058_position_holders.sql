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
