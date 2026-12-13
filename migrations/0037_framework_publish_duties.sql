-- 0037 (T-104-cont): فصل الأيدي في نشر الإطار (C3؛ Q-260؛ DS-03.R027، DS-06.R002).
--   - versions.editors: كل من أنشأ المسودة أو استوردها أو استخرجها أو حرّر بنودها أو مسطرتها أو قبل
--     بنداً مقترحاً من نموذج. تكبر ولا تنقص (محفز)، ويضيف إليها الكود في معاملة كل تحرير.
--   - القيد versions_publisher_not_editor: الناشر ليس واحداً منهم، ولو تجاوز الكود فحصه (أربع أعين).
--   - المسودات القائمة: منشئها ومن قبل بنودها. النسخ المنشورة قبل هذه الهجرة تبقى بلا قائمة لأنها
--     مقفلة، ومحررها غير معروف بعد نشرها، فلا يُدَّعى عنها شيء.

ALTER TABLE framework.versions ADD COLUMN editors uuid[] NOT NULL DEFAULT '{}';

UPDATE framework.versions v
SET editors = ARRAY(
    SELECT DISTINCT e FROM unnest(
        ARRAY[v.created_by] || ARRAY(
            SELECT n.reviewed_by FROM framework.nodes n
            WHERE n.tenant_id = v.tenant_id AND n.version_id = v.id AND n.reviewed_by IS NOT NULL
        )
    ) AS e
)
WHERE v.status = 'draft';

ALTER TABLE framework.versions ADD CONSTRAINT versions_publisher_not_editor
    CHECK (published_by IS NULL OR published_by <> ALL (editors));
ALTER TABLE framework.versions ADD CONSTRAINT versions_draft_lists_creator
    CHECK (status = 'published' OR created_by = ANY (editors));

COMMENT ON COLUMN framework.versions.editors IS
    'من حرّر النسخة أو استوردها (Q-260): لا ينشرها أحد منهم.';

CREATE OR REPLACE FUNCTION framework.guard_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'published' THEN
        RAISE EXCEPTION 'framework version % is published and immutable', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND NOT (NEW.editors @> OLD.editors) THEN
        RAISE EXCEPTION 'framework version % editors can only grow', NEW.id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'versions_editors_grow';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.status = 'published' AND EXISTS (
        SELECT 1 FROM framework.nodes n
        WHERE n.tenant_id = NEW.tenant_id AND n.version_id = NEW.id
          AND n.review_status = 'pending'
    ) THEN
        RAISE EXCEPTION 'framework version % has model-proposed nodes awaiting human review', NEW.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$$;

GRANT UPDATE (editors) ON framework.versions TO mansati_app;
