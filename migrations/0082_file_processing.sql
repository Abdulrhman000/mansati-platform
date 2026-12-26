-- 0082 (T-411، C19؛ P-18، P-25، G-25): سجل التغطية: حالة واحدة وسبب لكل ملف في جرد المصدر.
--   - integration.file_processing: صف لكل صف في source_items، يُكتب في معاملته. ثلاث طبقات: ما قاله
--     المستخرج (outcome)، وقرار الإنسان (decision)، والتكرار (duplicate_of). والحالة المعروضة
--     (state و reason) تحسبها القاعدة منها ومن الجرد، ولا يكتبها دور التطبيق.
--   - القفل: كل ما يغيّر حالة ملف يمر بقفل صف مصدره، كدفعة الجرد والحذف بالاحتفاظ. فلا يتداخل جردان
--     ولا جرد وقرار، ولا يبقى ملفان بالمحتوى نفسه محسوبين معاً.
-- الجدول إضافي: لا عمود يتغير في source_items.

CREATE TABLE integration.file_processing (
    tenant_id           uuid        NOT NULL,
    -- معرّف صف الجرد نفسه.
    id                  uuid        NOT NULL,
    source_id           uuid        NOT NULL,
    -- نسخة المسار الحالية. بها يُعد الجدول وحده ويُقابَل بعدد الجرد.
    is_current          boolean     NOT NULL,
    state               text        NOT NULL
        CHECK (state IN ('read', 'partial', 'failed', 'duplicate', 'excluded', 'waiting')),
    reason              text        NOT NULL CHECK (reason ~ '^[a-z_]{1,50}$'),
    duplicate_of        uuid        CHECK (duplicate_of <> id),
    outcome             text        NOT NULL DEFAULT 'waiting'
        CHECK (outcome IN ('waiting', 'read', 'partial', 'failed')),
    outcome_reason      text        NOT NULL DEFAULT 'not_extracted_yet'
        CHECK (outcome_reason ~ '^[a-z_]{1,50}$'),
    extractor           text        CHECK (extractor ~ '^[a-z][a-z0-9_]{0,39}$'),
    extractor_version   integer     CHECK (extractor_version >= 1),
    pages_read          integer     CHECK (pages_read >= 0),
    pages_total         integer     CHECK (pages_total >= 1),
    -- حروف النص المستخرج بلا فراغات. صفحات بلا حرف واحد ليست قراءة.
    characters          bigint      CHECK (characters >= 0),
    attempts            integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    attempt_id          uuid,
    attempt_until       timestamptz,
    -- آخر قرار إنسان في الملف. ما قبله في سجل التدقيق.
    decision            text        CHECK (decision IN ('excluded', 'included')),
    decided_by          uuid,
    decided_at          timestamptz,
    decision_reason_enc bytea       CHECK (length(decision_reason_enc) >= 29),
    updated_at          timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, id) REFERENCES integration.source_items (tenant_id, id)
        ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, source_id) REFERENCES integration.sources (tenant_id, id),
    FOREIGN KEY (tenant_id, duplicate_of) REFERENCES integration.source_items (tenant_id, id),
    CHECK (num_nonnulls(extractor, extractor_version) IN (0, 2)),
    CHECK (num_nonnulls(attempt_id, attempt_until) IN (0, 2)),
    CHECK (attempt_id IS NULL OR (outcome = 'waiting' AND extractor IS NOT NULL AND attempts >= 1)),
    CHECK (num_nonnulls(decision, decided_by, decided_at, decision_reason_enc) IN (0, 4)),
    CHECK (num_nonnulls(pages_read, pages_total, characters) IN (0, 3)),
    -- لا نتيجة بلا مستخرج حاول.
    CHECK (outcome = 'waiting' OR (extractor IS NOT NULL AND attempts >= 1)),
    CHECK (outcome <> 'waiting' OR pages_total IS NULL),
    CHECK (outcome <> 'read' OR (pages_total IS NOT NULL AND pages_read = pages_total
                                 AND characters > 0)),
    CHECK (outcome <> 'partial' OR (pages_total IS NOT NULL AND pages_read BETWEEN 1 AND
                                    pages_total - 1 AND characters > 0)),
    CHECK (outcome <> 'failed' OR coalesce(characters, 0) = 0),
    CHECK (state NOT IN ('read', 'partial', 'waiting') OR state = outcome),
    CHECK (state <> 'duplicate' OR duplicate_of IS NOT NULL),
    CHECK (decision IS DISTINCT FROM 'included' OR reason <> 'excluded_by_person'),
    CHECK (decision IS DISTINCT FROM 'excluded' OR state = 'excluded')
);
CREATE INDEX file_processing_state ON integration.file_processing
    (tenant_id, source_id, state, reason) WHERE is_current;
CREATE INDEX file_processing_duplicate ON integration.file_processing (tenant_id, duplicate_of)
    WHERE duplicate_of IS NOT NULL;
CREATE INDEX source_items_content ON integration.source_items (tenant_id, source_id, sha256)
    WHERE file_id IS NOT NULL;

COMMENT ON TABLE integration.file_processing IS
    'سجل التغطية (T-411): لكل صف في جرد المصدر حالة واحدة من ست وسبب ثابت، والمستخرج ونسخته، وما قُرئ من الصفحات.';

ALTER TABLE integration.file_processing ENABLE ROW LEVEL SECURITY;
ALTER TABLE integration.file_processing FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON integration.file_processing
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON integration.file_processing FROM PUBLIC;
-- لا INSERT ولا DELETE: الصف يأتي مع الجرد ويزول معه. ولا كتابة للحالة المعروضة ولا للتكرار.
GRANT SELECT ON integration.file_processing TO mansati_app;
GRANT UPDATE (outcome, outcome_reason, extractor, extractor_version, pages_read, pages_total,
              characters, attempts, attempt_id, attempt_until, decision, decided_by, decided_at,
              decision_reason_enc, updated_at) ON integration.file_processing TO mansati_app;

-- جدول التحويل كله. قرار الإنسان أولاً، ثم ما زال من المجلد، ثم ما لم يُحفظ، ثم التكرار، ثم قول
-- المستخرج. حالة جرد جديدة لا يعرفها تعطي NULL فترفضها القاعدة.
CREATE FUNCTION integration.coverage_state(
    p_item text, p_item_reason text, p_missing boolean, p_excluded boolean, p_duplicate boolean,
    p_outcome text, p_outcome_reason text, OUT state text, OUT reason text)
    LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT CASE WHEN p_item NOT IN ('imported', 'rejected', 'unreadable', 'refused') THEN NULL
                WHEN p_excluded OR p_missing THEN 'excluded'
                WHEN p_item <> 'imported' THEN 'failed'
                WHEN p_duplicate THEN 'duplicate'
                ELSE p_outcome END,
           CASE WHEN p_excluded THEN 'excluded_by_person'
                WHEN p_missing THEN 'missing_from_source'
                WHEN p_item <> 'imported' THEN p_item_reason
                WHEN p_duplicate THEN 'same_content'
                ELSE p_outcome_reason END
$$;

-- يحسب الحالة المعروضة عند كل كتابة. وقفل المصدر هنا أيضاً، فلا تعتمد صحته على من كتب.
CREATE FUNCTION integration.settle_processing() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    item integration.source_items%ROWTYPE;
BEGIN
    PERFORM 1 FROM integration.sources s
     WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.source_id FOR UPDATE;
    SELECT * INTO STRICT item FROM integration.source_items i
     WHERE i.tenant_id = NEW.tenant_id AND i.id = NEW.id AND i.source_id = NEW.source_id;
    NEW.is_current := item.superseded_at IS NULL;
    SELECT c.state, c.reason INTO NEW.state, NEW.reason
      FROM integration.coverage_state(item.state, item.reason, item.missing_at IS NOT NULL,
               NEW.decision IS NOT DISTINCT FROM 'excluded', NEW.duplicate_of IS NOT NULL,
               NEW.outcome, NEW.outcome_reason) c;
    RETURN NEW;
END
$$;
CREATE TRIGGER settle_processing BEFORE INSERT OR UPDATE ON integration.file_processing
    FOR EACH ROW EXECUTE FUNCTION integration.settle_processing();

-- من ملفات المصدر بالمحتوى نفسه واحد يُحسب، وما عداه مكرر له. الأولى بالحساب ما قُرئ، ثم ما قُرئ
-- بعضه، ثم الأقدم في الجرد. وما استُبعد أو زال أو تعذر فتحه لا يُحسب ولا يُكرر.
CREATE FUNCTION integration.group_same_content(p_tenant uuid, p_source uuid, p_sha256 text,
                                               p_now timestamptz) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    counted uuid;
BEGIN
    PERFORM 1 FROM integration.sources s
     WHERE s.tenant_id = p_tenant AND s.id = p_source FOR UPDATE;
    SELECT i.id INTO counted
      FROM integration.source_items i
      JOIN integration.file_processing p ON p.tenant_id = i.tenant_id AND p.id = i.id
     WHERE i.tenant_id = p_tenant AND i.source_id = p_source AND i.sha256 = p_sha256
       AND i.file_id IS NOT NULL AND i.state = 'imported' AND i.superseded_at IS NULL
       AND i.missing_at IS NULL AND p.decision IS DISTINCT FROM 'excluded'
     ORDER BY p.outcome = 'read' DESC, p.outcome = 'partial' DESC, i.seq LIMIT 1;
    UPDATE integration.file_processing p SET duplicate_of = w.target, updated_at = p_now
      FROM (SELECT i.id, CASE WHEN i.state = 'imported' AND i.superseded_at IS NULL
                                   AND i.missing_at IS NULL
                                   AND q.decision IS DISTINCT FROM 'excluded'
                                   AND i.id <> counted THEN counted END AS target
              FROM integration.source_items i
              JOIN integration.file_processing q ON q.tenant_id = i.tenant_id AND q.id = i.id
             WHERE i.tenant_id = p_tenant AND i.source_id = p_source AND i.sha256 = p_sha256
               AND i.file_id IS NOT NULL) w
     WHERE p.tenant_id = p_tenant AND p.id = w.id AND p.duplicate_of IS DISTINCT FROM w.target;
END
$$;

CREATE FUNCTION integration.track_source_item() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN  -- الحالة يحسبها settle_processing قبل الحفظ
        INSERT INTO integration.file_processing (tenant_id, id, source_id, updated_at)
        VALUES (NEW.tenant_id, NEW.id, NEW.source_id, NEW.updated_at);
    ELSE
        UPDATE integration.file_processing p SET updated_at = NEW.updated_at
         WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.id;
    END IF;
    IF NEW.file_id IS NOT NULL THEN
        PERFORM integration.group_same_content(NEW.tenant_id, NEW.source_id, NEW.sha256,
                                               NEW.updated_at);
    END IF;
    RETURN NULL;
END
$$;

CREATE FUNCTION integration.regroup_processing() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    PERFORM integration.group_same_content(i.tenant_id, i.source_id, i.sha256, NEW.updated_at)
       FROM integration.source_items i
      WHERE i.tenant_id = NEW.tenant_id AND i.id = NEW.id AND i.file_id IS NOT NULL;
    RETURN NULL;
END
$$;
CREATE TRIGGER regroup_processing AFTER UPDATE ON integration.file_processing FOR EACH ROW
    WHEN (OLD.outcome IS DISTINCT FROM NEW.outcome OR OLD.decision IS DISTINCT FROM NEW.decision)
    EXECUTE FUNCTION integration.regroup_processing();
REVOKE ALL ON FUNCTION
    integration.coverage_state(text, text, boolean, boolean, boolean, text, text),
    integration.settle_processing(), integration.track_source_item(),
    integration.group_same_content(uuid, uuid, text, timestamptz),
    integration.regroup_processing() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
    integration.coverage_state(text, text, boolean, boolean, boolean, text, text) TO mansati_app;

-- ما جُرد قبل هذه الهجرة: ينتظر، أو بحالته من الجرد.
ALTER TABLE integration.sources NO FORCE ROW LEVEL SECURITY;
ALTER TABLE integration.source_items NO FORCE ROW LEVEL SECURITY;
ALTER TABLE integration.file_processing NO FORCE ROW LEVEL SECURITY;
INSERT INTO integration.file_processing (tenant_id, id, source_id, updated_at)
SELECT i.tenant_id, i.id, i.source_id, i.updated_at FROM integration.source_items i;
SELECT integration.group_same_content(g.tenant_id, g.source_id, g.sha256, g.at)
  FROM (SELECT i.tenant_id, i.source_id, i.sha256, max(i.updated_at) AS at
          FROM integration.source_items i
         WHERE i.file_id IS NOT NULL GROUP BY 1, 2, 3 HAVING count(*) > 1) g;
ALTER TABLE integration.sources FORCE ROW LEVEL SECURITY;
ALTER TABLE integration.source_items FORCE ROW LEVEL SECURITY;
ALTER TABLE integration.file_processing FORCE ROW LEVEL SECURITY;

CREATE TRIGGER track_new_source_item AFTER INSERT ON integration.source_items
    FOR EACH ROW EXECUTE FUNCTION integration.track_source_item();
CREATE TRIGGER track_source_item AFTER UPDATE ON integration.source_items FOR EACH ROW
    WHEN ((OLD.state, OLD.reason, OLD.missing_at, OLD.superseded_at, OLD.file_id)
          IS DISTINCT FROM (NEW.state, NEW.reason, NEW.missing_at, NEW.superseded_at, NEW.file_id))
    EXECUTE FUNCTION integration.track_source_item();

-- القيد: لا يثبت صف جرد بلا صف حالة، ولو عُطّل المشغّل أو حُذف الصف وحده.
ALTER TABLE integration.source_items ADD CONSTRAINT source_items_have_a_state
    FOREIGN KEY (tenant_id, id) REFERENCES integration.file_processing (tenant_id, id)
    DEFERRABLE INITIALLY DEFERRED;
