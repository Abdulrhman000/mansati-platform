-- 0084 (T-413، C19؛ P-26، DS-11.R007): ملفات داخل أرشيف في جرد المصدر.
--   - source_items.parent_id: الأرشيف الذي فيه الملف. و name_guessed: اسمه في الأرشيف بلا ترميز معلن،
--     والمعروض تخمين.
--   - حالة الجرد opened: أرشيف فُتح. حاوية كالمجلد لا ملف يُقرأ، فلا يُعد في الجرد ولا في الحالات،
--     وكل ملف فيه يُعد. وما لم يُفتح يبقى ملفاً معدوداً بسببه.
-- تُستبدل ثلاث دوال من 0077 و 0082: source_item_guard و coverage_state و settle_processing.

ALTER TABLE integration.source_items
    ADD COLUMN parent_id uuid CHECK (parent_id <> id),
    ADD COLUMN name_guessed boolean NOT NULL DEFAULT false,
    -- حذف صف الأرشيف بالاحتفاظ لا يحذف ما بقي من ملفاته.
    ADD FOREIGN KEY (tenant_id, parent_id) REFERENCES integration.source_items (tenant_id, id)
        ON DELETE SET NULL (parent_id),
    DROP CONSTRAINT source_items_state_check,
    ADD CONSTRAINT source_items_state_check
        CHECK (state IN ('imported', 'rejected', 'unreadable', 'refused', 'opened')),
    ADD CHECK (state <> 'opened' OR (file_id IS NULL AND sha256 IS NOT NULL));
CREATE INDEX source_items_parent ON integration.source_items (tenant_id, parent_id)
    WHERE parent_id IS NOT NULL;
GRANT UPDATE (parent_id) ON integration.source_items TO mansati_app;

-- كما في 0077، ويُسمح لنسخة قديمة أن تفقد أرشيفها وحده حين يُحذف.
CREATE OR REPLACE FUNCTION integration.source_item_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF (OLD.superseded_at IS NOT NULL AND (NEW.parent_id IS NOT NULL
            OR to_jsonb(NEW) - 'parent_id' IS DISTINCT FROM to_jsonb(OLD) - 'parent_id'))
            OR (OLD.file_id IS NOT NULL AND NEW.file_id IS DISTINCT FROM OLD.file_id)
            OR (OLD.file_id IS NOT NULL AND NEW.sha256 IS DISTINCT FROM OLD.sha256) THEN
        RAISE EXCEPTION 'a stored version of a source file does not change'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

-- كما في 0082، ومعها الأرشيف المفتوح: صفه خارج العدّ (is_current في settle_processing).
CREATE OR REPLACE FUNCTION integration.coverage_state(
    p_item text, p_item_reason text, p_missing boolean, p_excluded boolean, p_duplicate boolean,
    p_outcome text, p_outcome_reason text, OUT state text, OUT reason text)
    LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN p_item NOT IN ('imported', 'rejected', 'unreadable', 'refused', 'opened')
                    THEN NULL
                WHEN p_excluded OR p_missing OR p_item = 'opened' THEN 'excluded'
                WHEN p_item <> 'imported' THEN 'failed'
                WHEN p_duplicate THEN 'duplicate'
                ELSE p_outcome END,
           CASE WHEN p_excluded THEN 'excluded_by_person'
                WHEN p_missing THEN 'missing_from_source'
                WHEN p_item <> 'imported' THEN p_item_reason
                WHEN p_duplicate THEN 'same_content'
                ELSE p_outcome_reason END
$$;

CREATE OR REPLACE FUNCTION integration.settle_processing() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    item integration.source_items%ROWTYPE;
BEGIN
    PERFORM 1 FROM integration.sources s
     WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.source_id FOR UPDATE;
    SELECT * INTO STRICT item FROM integration.source_items i
     WHERE i.tenant_id = NEW.tenant_id AND i.id = NEW.id AND i.source_id = NEW.source_id;
    NEW.is_current := item.superseded_at IS NULL AND item.state <> 'opened';
    SELECT c.state, c.reason INTO NEW.state, NEW.reason
      FROM integration.coverage_state(item.state, item.reason, item.missing_at IS NOT NULL,
               NEW.decision IS NOT DISTINCT FROM 'excluded', NEW.duplicate_of IS NOT NULL,
               NEW.outcome, NEW.outcome_reason) c;
    RETURN NEW;
END
$$;

COMMENT ON COLUMN integration.source_items.parent_id IS
    'الأرشيف الذي فيه الملف (T-413)، و NULL لملف في المجلد نفسه.';
COMMENT ON COLUMN integration.source_items.name_guessed IS
    'اسم الملف في الأرشيف بلا ترميز معلن، والمسار المعروض أقرب قراءة له.';
COMMENT ON COLUMN integration.file_processing.is_current IS
    'يُعد في التغطية: نسخة المسار الحالية، وليست أرشيفاً مفتوحاً.';
