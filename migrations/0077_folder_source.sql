-- 0077 (T-410، C19؛ CR-006 البند 5، DS-10.R026، DS-11.R007): مصدر المجلد المحلي وجرده.
--   - integration.sources: جذر من قائمة المشغّل باسمه، ومجلد فرعي مشفر، وإقرار G5 بصاحبه ووقته، وحال
--     آخر جرد ومؤشره.
--   - integration.source_items: حالة واحدة وسبب لكل ملف. تغيّر المحتوى يضيف نسخة ولا يغير السابقة.
--   - audit.jobs.queue: مهمة الجرد في طابور sources وحده، فلا يحجزها العامل الذي يستدعي النموذج.
--   - دوال الاحتفاظ: فئة source_files. retention_classes و retention_due و retention_delete بنص 0076،
--     و retention_drop_files بنص 0074، ومعها ما يخص الجرد وحده.
--   - work.project_sources: مفتاحها إلى المصادر ومنحة الإضافة، كما تركتهما 0076.

CREATE TABLE integration.sources (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    id                uuid        NOT NULL,
    kind              text        NOT NULL DEFAULT 'local_folder' CHECK (kind IN ('local_folder')),
    name_enc          bytea       NOT NULL CHECK (length(name_enc) >= 29),
    -- اسم الجذر في إعداد المشغّل، لا مساره.
    root              text        NOT NULL CHECK (root ~ '^[a-z][a-z0-9_-]{0,39}$'),
    folder_enc        bytea       NOT NULL CHECK (length(folder_enc) >= 29),
    folder_mac        text        NOT NULL CHECK (folder_mac ~ '^[0-9a-f]{64}$'),
    -- G5: الملفات ليست من مشاريع عملاء سابقين. لا مصدر بلا إقرار.
    declaration_ar    text        NOT NULL CHECK (length(declaration_ar) BETWEEN 1 AND 500),
    declared_by       uuid        NOT NULL,
    declared_at       timestamptz NOT NULL,
    scan_no           integer     NOT NULL DEFAULT 0 CHECK (scan_no >= 0),
    scan_status       text        NOT NULL DEFAULT 'never'
        CHECK (scan_status IN ('never', 'queued', 'running', 'done', 'failed')),
    scan_code         text        CHECK (scan_code ~ '^[a-z_]{1,50}$'),
    scan_found        integer     NOT NULL DEFAULT 0 CHECK (scan_found >= 0),
    scan_cursor_enc   bytea       CHECK (length(scan_cursor_enc) >= 29),
    scan_requested_by uuid,
    scan_started_at   timestamptz,
    scan_finished_at  timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, root, folder_mac),
    CHECK ((scan_status = 'never') = (scan_no = 0)),
    CHECK (num_nonnulls(scan_requested_by, scan_started_at) = CASE scan_no WHEN 0 THEN 0 ELSE 2 END),
    CHECK ((scan_status = 'failed') = (scan_code IS NOT NULL)),
    CHECK ((scan_status IN ('done', 'failed')) = (scan_finished_at IS NOT NULL))
);

CREATE TABLE integration.source_items (
    tenant_id      uuid        NOT NULL,
    id             uuid        NOT NULL,
    seq            bigint      GENERATED ALWAYS AS IDENTITY,
    source_id      uuid        NOT NULL,
    path_enc       bytea       NOT NULL CHECK (length(path_enc) >= 29),
    -- بصمة المسار بمفتاح الجهة: تطابق المسار نفسه بلا كشفه.
    path_mac       text        NOT NULL CHECK (path_mac ~ '^[0-9a-f]{64}$'),
    version        integer     NOT NULL DEFAULT 1 CHECK (version >= 1),
    state          text        NOT NULL
        CHECK (state IN ('imported', 'rejected', 'unreadable', 'refused')),
    reason         text        NOT NULL CHECK (reason ~ '^[a-z_]{1,50}$'),
    size_bytes     bigint      CHECK (size_bytes >= 0),
    modified_at    timestamptz,
    sha256         text        CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    file_id        uuid,
    last_seen_scan integer     NOT NULL CHECK (last_seen_scan >= 1),
    -- لم يُر في آخر جرد مكتمل. يُعلَّم ولا يُحذف.
    missing_at     timestamptz,
    superseded_at  timestamptz,
    updated_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, source_id, path_mac, version),
    FOREIGN KEY (tenant_id, source_id) REFERENCES integration.sources (tenant_id, id),
    FOREIGN KEY (tenant_id, file_id) REFERENCES integration.imported_files (tenant_id, id),
    CHECK (state <> 'imported' OR file_id IS NOT NULL),
    -- ملف حُفظ ثم تعذر فتحه يبقى مربوطاً بآخر محتوى قُرئ منه.
    CHECK (file_id IS NULL OR (sha256 IS NOT NULL AND state IN ('imported', 'unreadable')))
);
CREATE UNIQUE INDEX source_items_one_current ON integration.source_items
    (tenant_id, source_id, path_mac) WHERE superseded_at IS NULL;
CREATE UNIQUE INDEX source_items_file ON integration.source_items (tenant_id, file_id)
    WHERE file_id IS NOT NULL;
CREATE INDEX source_items_page ON integration.source_items (tenant_id, source_id, seq);

COMMENT ON TABLE integration.sources IS
    'مصدر ملفات للقراءة فقط (C19، T-410): جذر مسموح به بالاسم، ومجلد فرعي مشفر، وإقرار G5، وحال الجرد.';
COMMENT ON TABLE integration.source_items IS
    'جرد المصدر: حالة واحدة وسبب لكل ملف، ومساره مشفر، ونسخة لكل محتوى. حالات القراءة ليست هنا.';

CREATE FUNCTION integration.source_item_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.superseded_at IS NOT NULL
            OR (OLD.file_id IS NOT NULL AND NEW.file_id IS DISTINCT FROM OLD.file_id)
            OR (OLD.file_id IS NOT NULL AND NEW.sha256 IS DISTINCT FROM OLD.sha256) THEN
        RAISE EXCEPTION 'a stored version of a source file does not change'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER source_item_guard BEFORE UPDATE ON integration.source_items
    FOR EACH ROW EXECUTE FUNCTION integration.source_item_guard();
REVOKE ALL ON FUNCTION integration.source_item_guard() FROM PUBLIC;

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['sources', 'source_items'] LOOP
        EXECUTE format('ALTER TABLE integration.%I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE integration.%I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY tenant_isolation ON integration.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', name);
        EXECUTE format('REVOKE ALL ON integration.%I FROM PUBLIC', name);
        EXECUTE format('GRANT SELECT, INSERT ON integration.%I TO mansati_app', name);
    END LOOP;
END
$$;
GRANT UPDATE (scan_no, scan_status, scan_code, scan_found, scan_cursor_enc, scan_requested_by,
              scan_started_at, scan_finished_at) ON integration.sources TO mansati_app;
GRANT UPDATE (state, reason, size_bytes, modified_at, sha256, file_id, last_seen_scan, missing_at,
              superseded_at, updated_at) ON integration.source_items TO mansati_app;

ALTER TABLE work.project_sources ADD FOREIGN KEY (tenant_id, source_id)
    REFERENCES integration.sources (tenant_id, id);
GRANT INSERT ON work.project_sources TO mansati_app;
COMMENT ON TABLE work.project_sources IS 'مصادر المشروع من مصادر الجهة نفسها.';

-- طابور لكل نوع من العمال. القائم كله main، والدالة بلا اسم طابور تحجز منه وحده.
ALTER TABLE audit.jobs ADD COLUMN queue text NOT NULL DEFAULT 'main'
    CHECK (queue ~ '^[a-z][a-z0-9_]{0,39}$');

CREATE FUNCTION audit.jobs_claim(p_worker text, p_now timestamptz, p_lease_seconds integer,
                                 p_queue text)
    RETURNS TABLE (tenant_id uuid, id uuid, claim_token uuid)
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
BEGIN
    RETURN QUERY
    WITH c AS MATERIALIZED (
        SELECT x.tenant_id, x.id FROM audit.jobs x
         WHERE x.queue = p_queue
           AND ((x.status = 'queued' AND x.run_at <= p_now)
                OR (x.status = 'running' AND x.lease_until <= p_now
                    AND x.attempts < x.max_attempts))
         ORDER BY x.run_at, x.id
         LIMIT 1
         FOR UPDATE SKIP LOCKED
    )
    UPDATE audit.jobs j
       SET status = 'running', attempts = j.attempts + 1, claim_token = gen_random_uuid(),
           locked_by = p_worker, lease_until = p_now + make_interval(secs => p_lease_seconds)
      FROM c
     WHERE j.tenant_id = c.tenant_id AND j.id = c.id
    RETURNING j.tenant_id, j.id, j.claim_token;
END
$$;
CREATE OR REPLACE FUNCTION audit.jobs_claim(p_worker text, p_now timestamptz, p_lease_seconds integer)
    RETURNS TABLE (tenant_id uuid, id uuid, claim_token uuid)
    LANGUAGE sql SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
    SELECT * FROM audit.jobs_claim(p_worker, p_now, p_lease_seconds, 'main')
$$;
REVOKE ALL ON FUNCTION audit.jobs_claim(text, timestamptz, integer, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.jobs_claim(text, timestamptz, integer, text) TO mansati_app;

CREATE OR REPLACE FUNCTION audit.retention_classes() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
    SELECT ARRAY['evidence_unapproved', 'drafts_unapproved', 'model_invocations', 'finished_jobs',
                 'domain_events', 'persona_versions', 'projects_archived', 'source_files']
$$;

CREATE OR REPLACE FUNCTION audit.retention_due(p_class text, p_cutoff timestamptz)
    RETURNS TABLE (item_id uuid, aliases uuid[], reason text, since timestamptz)
    LANGUAGE plpgsql STABLE SET search_path = pg_catalog, audit AS $$
DECLARE
    tenant uuid := identity.current_tenant();
BEGIN
    CASE p_class
    WHEN 'evidence_unapproved' THEN
        -- الرسالة ومرفقاتها تبقى معاً أو تُحذف معاً.
        RETURN QUERY
        WITH base AS (
            SELECT i.id, i.kpi_series_id, t.root_id AS root,
                   coalesce(i.decided_at, i.submitted_at, i.created_at) AS at,
                   CASE WHEN i.status = 'approved' THEN 'approved'
                        WHEN coalesce(i.decided_at, i.submitted_at, i.created_at) >= p_cutoff
                            THEN 'young'
                        WHEN i.status = 'submitted' THEN 'awaiting_decision'
                        WHEN audit.retention_held(p_class, i.id) THEN 'held'
                        WHEN evidence.locked(i.tenant_id, i.criterion_key,
                                             evidence.lock_day(i.tenant_id, i.evidence_date,
                                                               i.created_at, i.linked_from_id))
                            THEN 'period_locked' END AS kept
              FROM evidence.items i JOIN audit.retention_tree() t ON t.item_id = i.id
             WHERE i.tenant_id = tenant
        ), family AS (SELECT b.root, bool_or(b.kept IS NOT NULL) AS stays FROM base b GROUP BY 1)
        SELECT b.id, array_remove(ARRAY[b.id, b.kpi_series_id], NULL),
               coalesce(b.kept, CASE WHEN f.stays THEN 'family_kept' END), b.at
          FROM base b JOIN family f ON f.root = b.root
         WHERE b.kept IS NULL OR b.kept NOT IN ('approved', 'young');
    WHEN 'drafts_unapproved' THEN
        RETURN QUERY
        SELECT d.id, d.id || ARRAY(SELECT c.id FROM drafting.claims c
                                    WHERE c.tenant_id = tenant AND c.draft_id = d.id),
               CASE WHEN d.status IN ('requested', 'generating') THEN 'in_progress'
                    WHEN d.status = 'awaiting_review' THEN 'awaiting_decision'
                    WHEN audit.retention_held(p_class, d.id) THEN 'held' END, d.updated_at
          FROM drafting.drafts d
         WHERE d.tenant_id = tenant AND d.status <> 'approved' AND d.updated_at < p_cutoff;
    WHEN 'model_invocations' THEN
        RETURN QUERY
        SELECT m.id, ARRAY[m.id],
               CASE WHEN m.agent_id IS NOT NULL OR m.procedure_id IS NOT NULL
                        THEN 'used_in_savings'
                    WHEN audit.retention_held(p_class, m.id) THEN 'held' END, m.finished_at
          FROM model_gateway.invocations m
         WHERE m.tenant_id = tenant AND m.finished_at < p_cutoff;
    WHEN 'finished_jobs' THEN
        RETURN QUERY
        SELECT j.id, ARRAY[j.id],
               CASE WHEN j.status = 'dead' THEN 'failed_job'
                    WHEN audit.retention_held(p_class, j.id) THEN 'held' END, j.finished_at
          FROM audit.jobs j
         WHERE j.tenant_id = tenant AND j.status IN ('succeeded', 'dead')
           AND j.finished_at < p_cutoff;
    WHEN 'domain_events' THEN
        -- آخر حدث يبقى: رقمه أساس الرقم التالي، ورقم يتكرر لا يصل مشتركاً تجاوزه مؤشره.
        RETURN QUERY
        SELECT e.id, ARRAY[e.id],
               CASE WHEN e.seq = (SELECT max(o.seq) FROM audit.domain_events o
                                   WHERE o.tenant_id = tenant) THEN 'last_event'
                    WHEN audit.retention_held(p_class, e.id) THEN 'held' END, e.occurred_at
          FROM audit.domain_events e WHERE e.tenant_id = tenant AND e.occurred_at < p_cutoff;
    WHEN 'persona_versions' THEN
        -- أعلى نسخة تبقى ولو رُفضت: رقمها أساس الرقم التالي، فلا يتكرر رقم.
        RETURN QUERY
        SELECT k.id, ARRAY[k.id],
               CASE WHEN k.version = (SELECT max(o.version) FROM organization.knowledge_versions o
                                       WHERE o.tenant_id = tenant AND o.kind = k.kind
                                         AND o.entry_id = k.entry_id) THEN 'latest_version'
                    WHEN audit.retention_held(p_class, k.id) THEN 'held' END,
               greatest(k.decided_at, k.closed_at)
          FROM organization.knowledge_versions k
         WHERE k.tenant_id = tenant AND k.kind = 'persona'
           AND k.status IN ('rejected', 'superseded', 'retired')
           AND greatest(k.decided_at, k.closed_at) < p_cutoff;
    WHEN 'projects_archived' THEN
        -- المشروع ومهامه وحدة واحدة: ذكر مهمة منه في غيره يبقيه كله.
        RETURN QUERY
        SELECT p.id, p.id || ARRAY(SELECT t.id FROM work.tasks t
                                    WHERE t.tenant_id = tenant AND t.project_id = p.id),
               CASE WHEN audit.retention_held(p_class, p.id) THEN 'held' END, p.archived_at
          FROM work.projects p
         WHERE p.tenant_id = tenant AND p.status = 'archived' AND p.archived_at < p_cutoff;
    WHEN 'source_files' THEN
        -- ما زال من مصدره أو حلّت محله نسخة أحدث. الموجود في المصدر لا يُحذف من هنا. ويُذكر العنصر
        -- بملفه وبكل مرفق استُخرج منه.
        RETURN QUERY
        SELECT i.id, i.id || ARRAY(
                   WITH RECURSIVE f AS (
                       SELECT i.file_id AS id WHERE i.file_id IS NOT NULL
                       UNION SELECT c.id FROM integration.imported_files c JOIN f
                           ON c.parent_id = f.id WHERE c.tenant_id = tenant
                   ) SELECT f.id FROM f),
               CASE WHEN s.scan_status IN ('queued', 'running') THEN 'in_progress'
                    WHEN audit.retention_held(p_class, i.id) THEN 'held' END,
               coalesce(i.superseded_at, i.missing_at)
          FROM integration.source_items i
          JOIN integration.sources s ON s.tenant_id = i.tenant_id AND s.id = i.source_id
         WHERE i.tenant_id = tenant AND coalesce(i.superseded_at, i.missing_at) < p_cutoff;
    ELSE
        RAISE EXCEPTION 'unknown retention class' USING ERRCODE = 'invalid_parameter_value';
    END CASE;
END
$$;

CREATE OR REPLACE FUNCTION audit.retention_drop_files(p_run uuid, p_files uuid[], p_now timestamptz)
    RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, audit AS $$
DECLARE
    tenant uuid := identity.current_tenant();
    family uuid[];
    gone   text[];
BEGIN
    WITH RECURSIVE f AS (
        SELECT unnest(p_files) AS id
        UNION SELECT c.id FROM integration.imported_files c JOIN f ON c.parent_id = f.id
         WHERE c.tenant_id = tenant
    ) SELECT array_agg(f.id) INTO family FROM f WHERE f.id IS NOT NULL;
    -- ملف يحمله جرد مصدر يبقى هو ومرفقاته كلها حتى يُحذف صف الجرد نفسه.
    WITH RECURSIVE up AS (
        SELECT f.id, f.id AS at FROM unnest(family) AS f(id)
        UNION SELECT u.id, x.parent_id FROM up u JOIN integration.imported_files x ON x.id = u.at
         WHERE x.tenant_id = tenant AND x.parent_id IS NOT NULL
    ) SELECT array_agg(f.id) INTO family FROM unnest(family) AS f(id)
       WHERE NOT EXISTS (SELECT 1 FROM up u JOIN integration.source_items i ON i.file_id = u.at
                          WHERE i.tenant_id = tenant AND u.id = f.id);
    LOOP
        WITH removed AS (
            DELETE FROM integration.imported_files x
             WHERE x.tenant_id = tenant AND x.id = ANY (family)
               AND NOT EXISTS (SELECT 1 FROM integration.imported_files c
                                WHERE c.tenant_id = tenant AND c.parent_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM evidence.items i
                                WHERE i.tenant_id = tenant AND i.file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM framework.versions v
                                WHERE v.tenant_id = tenant AND v.source_file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM framework.extractions e
                                WHERE e.tenant_id = tenant AND e.file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM zero_bureaucracy.procedure_versions v
                                WHERE v.tenant_id = tenant AND v.source_file_id = x.id)
               AND NOT EXISTS (SELECT 1 FROM zero_bureaucracy.ruleset_imports v
                                WHERE v.tenant_id = tenant AND v.file_id = x.id)
               AND NOT EXISTS (
                    SELECT 1 FROM (
                        SELECT o.source_file_id FROM organization.units o WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.unit_links o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.mandates o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.people o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.positions o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.sops o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.sop_steps o
                         WHERE o.tenant_id = tenant
                        UNION ALL SELECT o.source_file_id FROM organization.raci_assignments o
                         WHERE o.tenant_id = tenant
                    ) s WHERE s.source_file_id = x.id)
            RETURNING x.sha256
        ) SELECT array_agg(r.sha256) INTO gone FROM removed r;
        EXIT WHEN gone IS NULL;
        INSERT INTO audit.retention_files (tenant_id, sha256, run_id, queued_at)
        SELECT DISTINCT tenant, g.sha, p_run, p_now FROM unnest(gone) AS g(sha)
        ON CONFLICT DO NOTHING;
    END LOOP;
END
$$;

CREATE OR REPLACE FUNCTION audit.retention_delete(p_run uuid, p_limit integer, p_now timestamptz)
    RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, audit AS $$
DECLARE
    tenant uuid := identity.current_tenant();
    run    audit.retention_runs%ROWTYPE;
    days   jsonb;
    part   record;
    files  uuid[];
    series uuid[];
    total  integer := 0;
    locked integer;
BEGIN
    IF tenant IS NULL OR p_limit IS NULL OR p_limit < 1 THEN
        RAISE EXCEPTION 'a batch needs a tenant and a size' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    SELECT * INTO run FROM audit.retention_runs r
     WHERE r.tenant_id = tenant AND r.id = p_run FOR UPDATE;
    IF NOT FOUND OR run.status <> 'approved' THEN
        RETURN 'not_approved';
    END IF;
    SELECT p.periods INTO days FROM audit.retention_policies p
     WHERE p.tenant_id = tenant AND p.version = run.policy_version AND p.status = 'approved'
       AND NOT EXISTS (SELECT 1 FROM audit.retention_policies n
                        WHERE n.tenant_id = tenant AND n.status = 'approved'
                          AND n.version > run.policy_version);
    IF NOT FOUND THEN
        RETURN 'policy_changed';
    END IF;
    FOR part IN
        SELECT b.class, array_agg(b.item_id) AS ids FROM (
            SELECT i.class, i.item_id FROM audit.retention_items i
             WHERE i.tenant_id = tenant AND i.run_id = p_run AND i.deleted_at IS NULL
             ORDER BY i.position LIMIT p_limit) b
         GROUP BY b.class
    LOOP
        IF part.class = 'source_files' THEN  -- جرد يبدأ الآن ينتظر، فلا يعود ملف إلى ما يُحذف
            PERFORM 1 FROM integration.sources s
             WHERE s.tenant_id = tenant AND s.id IN (
                   SELECT i.source_id FROM integration.source_items i
                    WHERE i.tenant_id = tenant AND i.id = ANY (part.ids))
             ORDER BY s.id FOR UPDATE;
        END IF;
        IF NOT days ? part.class OR cardinality(part.ids) <> (
                SELECT count(*) FROM audit.retention_due(
                    part.class, run.as_of - make_interval(days => (days ->> part.class)::integer)) d
                 WHERE d.item_id = ANY (part.ids) AND d.reason IS NULL) THEN
            IF total > 0 THEN  -- فئة سابقة في الدفعة نفسها حُذفت: تتراجع المعاملة كلها
                RAISE EXCEPTION 'retention items changed' USING ERRCODE = 'serialization_failure';
            END IF;
            RETURN 'items_changed';
        END IF;
        CASE part.class
        WHEN 'evidence_unapproved' THEN
            SELECT array_agg(i.file_id), array_agg(i.kpi_series_id) INTO files, series
              FROM evidence.items i WHERE i.tenant_id = tenant AND i.id = ANY (part.ids);
            DELETE FROM evidence.items i WHERE i.tenant_id = tenant AND i.id = ANY (part.ids);
            DELETE FROM evidence.kpi_values v WHERE v.tenant_id = tenant
               AND v.series_id = ANY (series)
               AND NOT EXISTS (SELECT 1 FROM evidence.items i
                                WHERE i.tenant_id = tenant AND i.kpi_series_id = v.series_id);
            DELETE FROM evidence.kpi_series s WHERE s.tenant_id = tenant AND s.id = ANY (series)
               AND NOT EXISTS (SELECT 1 FROM evidence.items i
                                WHERE i.tenant_id = tenant AND i.kpi_series_id = s.id);
            PERFORM audit.retention_drop_files(p_run, files, p_now);
        WHEN 'drafts_unapproved' THEN
            DELETE FROM drafting.critiques c
             WHERE c.tenant_id = tenant AND c.draft_id = ANY (part.ids);
            DELETE FROM drafting.claims c
             WHERE c.tenant_id = tenant AND c.draft_id = ANY (part.ids);
            DELETE FROM drafting.drafts d WHERE d.tenant_id = tenant AND d.id = ANY (part.ids);
        WHEN 'model_invocations' THEN
            DELETE FROM model_gateway.invocations m
             WHERE m.tenant_id = tenant AND m.id = ANY (part.ids);
        WHEN 'finished_jobs' THEN
            DELETE FROM audit.jobs j WHERE j.tenant_id = tenant AND j.id = ANY (part.ids);
        WHEN 'domain_events' THEN
            DELETE FROM audit.event_inbox b
             WHERE b.tenant_id = tenant AND b.event_id = ANY (part.ids);
            DELETE FROM audit.domain_events e WHERE e.tenant_id = tenant AND e.id = ANY (part.ids);
        WHEN 'persona_versions' THEN
            DELETE FROM organization.knowledge_versions k
             WHERE k.tenant_id = tenant AND k.id = ANY (part.ids);
        WHEN 'source_files' THEN
            SELECT array_agg(i.file_id) INTO files FROM integration.source_items i
             WHERE i.tenant_id = tenant AND i.id = ANY (part.ids);
            DELETE FROM integration.source_items i
             WHERE i.tenant_id = tenant AND i.id = ANY (part.ids);
            PERFORM audit.retention_drop_files(p_run, files, p_now);
        WHEN 'projects_archived' THEN
            -- قفل المشاريع قبل حذف ما تحتها: إعادة فتح أحدها في هذه اللحظة، ولو أُرشف ثانية، تلغي
            -- الدفعة كلها.
            PERFORM 1 FROM work.projects p WHERE p.tenant_id = tenant AND p.id = ANY (part.ids)
                AND p.status = 'archived' AND p.archived_at
                    < run.as_of - make_interval(days => (days ->> part.class)::integer)
                FOR UPDATE;
            GET DIAGNOSTICS locked = ROW_COUNT;
            IF locked <> cardinality(part.ids) THEN
                RAISE EXCEPTION 'retention items changed' USING ERRCODE = 'serialization_failure';
            END IF;
            DELETE FROM work.task_dependencies d
             WHERE d.tenant_id = tenant AND d.project_id = ANY (part.ids);
            DELETE FROM work.project_sources s
             WHERE s.tenant_id = tenant AND s.project_id = ANY (part.ids);
            DELETE FROM work.tasks t WHERE t.tenant_id = tenant AND t.project_id = ANY (part.ids);
            DELETE FROM work.project_members m
             WHERE m.tenant_id = tenant AND m.project_id = ANY (part.ids);
            DELETE FROM work.projects p WHERE p.tenant_id = tenant AND p.id = ANY (part.ids);
        END CASE;
        UPDATE audit.retention_items i SET deleted_at = p_now
         WHERE i.tenant_id = tenant AND i.run_id = p_run AND i.class = part.class
           AND i.item_id = ANY (part.ids);
        total := total + cardinality(part.ids);
    END LOOP;
    UPDATE audit.retention_runs r
       SET deleted_count = r.deleted_count + total, batches = r.batches + 1,
           status = CASE WHEN r.deleted_count + total = r.item_count THEN 'done' ELSE r.status END,
           finished_at = CASE WHEN r.deleted_count + total = r.item_count THEN p_now END
     WHERE r.tenant_id = tenant AND r.id = p_run;
    RETURN 'ok';
END
$$;
