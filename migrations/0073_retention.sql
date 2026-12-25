-- 0073 (T-213-cont، C12؛ ADR-005، DS-11.R005): مدد الاحتفاظ، والحجز القانوني، والحذف بمعاينة واعتماد.
--   - audit.retention_policies: مدد الجهة بنسخ، يعتمدها غير من حررها. فئة بلا مدة لا يُحذف منها شيء.
--   - audit.retention_holds: حجز على كل بيانات الجهة أو فئة أو عنصر. يرفعه غير من وضعه.
--   - audit.retention_runs و retention_items: المعاينة بعناصرها، ثم اعتمادها من غير طالبها، ثم حذفها.
--   - audit.retention_files: ملف زال آخر سجل له وينتظر محوه من المخزن.
-- دور التطبيق بلا DELETE على هذه الجداول. طريق الحذف الوحيد audit.retention_delete، وتعيد الدالة
-- فحص الاعتماد والمدة والحجز والحالة لكل عنصر قبل حذفه.

CREATE FUNCTION audit.retention_classes() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
    SELECT ARRAY['evidence_unapproved', 'drafts_unapproved', 'model_invocations', 'finished_jobs',
                 'domain_events', 'persona_versions']
$$;

-- أرضية 31 يوماً [افتراض]: خطأ كتابة لا يمحو الأسبوع الماضي، وحصة الشهر الجاري لا تنقص.
CREATE FUNCTION audit.retention_periods_valid(p jsonb) RETURNS boolean
    LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, audit AS $$
    SELECT jsonb_typeof(p) = 'object' AND NOT EXISTS (
        SELECT 1 FROM jsonb_each(CASE jsonb_typeof(p) WHEN 'object' THEN p ELSE '{}' END) e
         WHERE e.key <> ALL (audit.retention_classes())
            OR e.value::text !~ '^[1-9][0-9]{1,4}$' OR e.value::text::integer < 31
            OR e.value::text::integer > 36500)
$$;

CREATE TABLE audit.retention_policies (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    version        integer     NOT NULL CHECK (version >= 1),
    status         text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    periods        jsonb       NOT NULL CHECK (audit.retention_periods_valid(periods)),
    basis_ar       text        NOT NULL CHECK (length(basis_ar) BETWEEN 1 AND 500),
    content_sha256 text        NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    editors        uuid[]      NOT NULL CHECK (cardinality(editors) >= 1),
    updated_at     timestamptz NOT NULL,
    approved_by    uuid,
    approved_at    timestamptz,
    PRIMARY KEY (tenant_id, version),
    UNIQUE (id),
    CHECK (num_nonnulls(approved_by, approved_at) = CASE status WHEN 'approved' THEN 2 ELSE 0 END),
    CHECK (approved_by IS NULL OR approved_by <> ALL (editors))
);
CREATE UNIQUE INDEX retention_policy_one_draft ON audit.retention_policies (tenant_id)
    WHERE status = 'draft';

CREATE TABLE audit.retention_holds (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    id                uuid        NOT NULL,
    -- بلا فئة: كل بيانات الجهة. بلا عنصر: الفئة كلها. و decision_log لسجل قرارات السياسة (0026).
    class             text        CHECK (class = 'decision_log'
                                         OR class = ANY (audit.retention_classes())),
    item_id           uuid,
    reason_ar         text        NOT NULL CHECK (length(reason_ar) BETWEEN 1 AND 500),
    placed_by         uuid        NOT NULL,
    placed_at         timestamptz NOT NULL,
    released_by       uuid,
    released_at       timestamptz,
    release_reason_ar text        CHECK (length(release_reason_ar) BETWEEN 1 AND 500),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    CHECK (item_id IS NULL OR (class IS NOT NULL AND class <> 'decision_log')),
    CHECK (num_nonnulls(released_by, released_at, release_reason_ar) IN (0, 3)),
    CHECK (released_by <> placed_by)
);
CREATE INDEX retention_holds_active ON audit.retention_holds (tenant_id, class)
    WHERE released_at IS NULL;

CREATE TABLE audit.retention_runs (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    order_seq      bigint      GENERATED ALWAYS AS IDENTITY,
    policy_version integer     NOT NULL,
    status         text        NOT NULL
        CHECK (status IN ('empty', 'previewed', 'replaced', 'changed', 'approved', 'stopped', 'done')),
    as_of          timestamptz NOT NULL,
    counts         jsonb       NOT NULL CHECK (jsonb_typeof(counts) = 'object'),
    item_count     integer     NOT NULL CHECK (item_count >= 0),
    items_sha256   text        NOT NULL CHECK (items_sha256 ~ '^[0-9a-f]{64}$'),
    requested_by   uuid        NOT NULL,
    approved_by    uuid,
    approved_at    timestamptz,
    deleted_count  integer     NOT NULL DEFAULT 0 CHECK (deleted_count BETWEEN 0 AND item_count),
    batches        integer     NOT NULL DEFAULT 0 CHECK (batches >= 0),
    stop_code      text        CHECK (stop_code ~ '^[a-z_]{1,50}$'),
    finished_at    timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, policy_version)
        REFERENCES audit.retention_policies (tenant_id, version),
    CHECK (approved_by <> requested_by),
    CHECK (num_nonnulls(approved_by, approved_at)
           = CASE WHEN status IN ('approved', 'stopped', 'done') THEN 2 ELSE 0 END),
    CHECK ((status = 'stopped') = (stop_code IS NOT NULL)),
    CHECK (status <> 'done' OR deleted_count = item_count),
    CHECK ((status = 'empty') = (item_count = 0))
);
CREATE UNIQUE INDEX retention_run_one_open ON audit.retention_runs (tenant_id)
    WHERE status IN ('previewed', 'approved');

CREATE TABLE audit.retention_items (
    tenant_id  uuid        NOT NULL,
    run_id     uuid        NOT NULL,
    position   integer     NOT NULL CHECK (position >= 1),
    class      text        NOT NULL CHECK (class = ANY (audit.retention_classes())),
    item_id    uuid        NOT NULL,
    deleted_at timestamptz,
    PRIMARY KEY (tenant_id, run_id, position),
    UNIQUE (tenant_id, run_id, class, item_id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES audit.retention_runs (tenant_id, id)
);

CREATE TABLE audit.retention_files (
    tenant_id  uuid        NOT NULL REFERENCES identity.tenants (id),
    sha256     text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    run_id     uuid        NOT NULL,
    queued_at  timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, sha256)
);

COMMENT ON TABLE audit.retention_policies IS
    'مدد الاحتفاظ للجهة بنسخ (C12، ADR-005)؛ فئة بلا مدة معتمدة لا يُحذف منها شيء.';
COMMENT ON TABLE audit.retention_holds IS
    'الحجز القانوني: ما يشمله لا يُحذف مهما كانت مدته، ولا يرفعه من وضعه.';
COMMENT ON TABLE audit.retention_runs IS
    'معاينة حذف ثم اعتمادها من غير طالبها ثم تنفيذها دفعات؛ تتوقف إن تغيّر ما عُوين.';
COMMENT ON TABLE audit.retention_items IS
    'معرّفات ما تشمله المعاينة، ووقت حذف كل منها. لا محتوى.';
COMMENT ON TABLE audit.retention_files IS
    'ملفات زال آخر سجل لها وتنتظر محوها من المخزن بأمر المشغّل.';

CREATE FUNCTION audit.retention_policy_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'a retention policy starts as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR OLD.status = 'approved' THEN
        RAISE EXCEPTION 'an approved retention policy does not change'
            USING ERRCODE = 'check_violation';
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.version) IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.version)
            OR NOT OLD.editors <@ NEW.editors THEN
        RAISE EXCEPTION 'the policy identity and its editors do not change'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'approved' AND (OLD.periods, OLD.basis_ar, OLD.content_sha256, OLD.editors)
            IS DISTINCT FROM (NEW.periods, NEW.basis_ar, NEW.content_sha256, NEW.editors) THEN
        RAISE EXCEPTION 'an approval does not carry an edit' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER retention_policy_guard BEFORE INSERT OR UPDATE OR DELETE ON audit.retention_policies
    FOR EACH ROW EXECUTE FUNCTION audit.retention_policy_guard();

CREATE FUNCTION audit.retention_hold_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.released_at IS NOT NULL THEN
            RAISE EXCEPTION 'a hold starts active' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR OLD.released_at IS NOT NULL OR NEW.released_at IS NULL THEN
        RAISE EXCEPTION 'a hold is released once and never removed' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER retention_hold_guard BEFORE INSERT OR UPDATE OR DELETE ON audit.retention_holds
    FOR EACH ROW EXECUTE FUNCTION audit.retention_hold_guard();

CREATE FUNCTION audit.retention_run_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status NOT IN ('empty', 'previewed') THEN
            RAISE EXCEPTION 'a run starts as a preview' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR (OLD.status, NEW.status) NOT IN (
            ('previewed', 'replaced'), ('previewed', 'changed'), ('previewed', 'approved'),
            ('approved', 'approved'), ('approved', 'stopped'), ('approved', 'done'))
        OR (OLD.status = 'approved' AND (OLD.approved_by, OLD.approved_at)
            IS DISTINCT FROM (NEW.approved_by, NEW.approved_at))
        OR NEW.deleted_count < OLD.deleted_count THEN
        RAISE EXCEPTION 'this change to a retention run is not allowed'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER retention_run_guard BEFORE INSERT OR UPDATE OR DELETE ON audit.retention_runs
    FOR EACH ROW EXECUTE FUNCTION audit.retention_run_guard();

-- عناصر المعاينة تُكتب معها، قبل اعتمادها فقط.
CREATE FUNCTION audit.retention_item_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.deleted_at IS NOT NULL OR NOT EXISTS (
            SELECT 1 FROM audit.retention_runs r
             WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.run_id AND r.status = 'previewed'
               AND NEW.position <= r.item_count) THEN
        RAISE EXCEPTION 'items are written with their preview' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER retention_item_guard BEFORE INSERT ON audit.retention_items
    FOR EACH ROW EXECUTE FUNCTION audit.retention_item_guard();

CREATE FUNCTION audit.retention_held(p_class text, p_item uuid) RETURNS boolean
    LANGUAGE sql STABLE SET search_path = pg_catalog, audit AS $$
    SELECT EXISTS (SELECT 1 FROM audit.retention_holds h
                    WHERE h.tenant_id = identity.current_tenant() AND h.released_at IS NULL
                      AND (h.class IS NULL OR h.class = p_class)
                      AND (h.item_id IS NULL OR h.item_id = p_item))
$$;

-- أدلة الجهة وأصل كل منها وعمقه: رسالة داخل رسالة لها مرفقاتها.
CREATE FUNCTION audit.retention_tree() RETURNS TABLE (item_id uuid, root_id uuid, depth integer)
    LANGUAGE sql STABLE SET search_path = pg_catalog, audit AS $$
    WITH RECURSIVE tree AS (
        SELECT i.id, i.id AS root, 0 AS depth FROM evidence.items i
         WHERE i.tenant_id = identity.current_tenant() AND i.parent_evidence_id IS NULL
        UNION ALL
        SELECT c.id, t.root, t.depth + 1 FROM evidence.items c JOIN tree t
            ON c.parent_evidence_id = t.id
         WHERE c.tenant_id = identity.current_tenant()
    ) SELECT t.id, t.root, t.depth FROM tree t
$$;

-- ما مضت مدته من فئة عند p_cutoff في الجهة الحالية. reason فارغ: يصلح للحذف في القاعدة، ويبقى فحص
-- الاستشهاد (بعضه مشفر) على الخدمة. aliases: ما يُذكر به العنصر في غيره.
CREATE FUNCTION audit.retention_due(p_class text, p_cutoff timestamptz)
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
    ELSE
        RAISE EXCEPTION 'unknown retention class' USING ERRCODE = 'invalid_parameter_value';
    END CASE;
END
$$;

-- يحذف صفوف ملفات زال آخر ما يشير إليها، من الأوراق إلى الأصل، ويصف بصمة ما لم يبق له صف.
CREATE FUNCTION audit.retention_drop_files(p_run uuid, p_files uuid[], p_now timestamptz)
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

-- الدفعة التالية من تشغيل معتمد. يعيد 'ok' أو سبب الرفض، ومع الرفض لا يُحذف شيء.
CREATE FUNCTION audit.retention_delete(p_run uuid, p_limit integer, p_now timestamptz)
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

-- الحجز يوقف محو سجل القرارات أيضاً (0026). ما عداه كما كان: أرضية 365 يوماً (Q-185).
CREATE OR REPLACE FUNCTION policy.decision_log_purge(p_retention_days integer)
    RETURNS bigint
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, policy
AS $$
DECLARE
    removed bigint;
BEGIN
    IF p_retention_days IS NULL OR p_retention_days < 365 THEN
        RAISE EXCEPTION 'مدة الاحتفاظ 365 يوماً على الأقل' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    PERFORM set_config('mansati.decision_log_purge', 'on', true);
    DELETE FROM policy.decision_log l
     WHERE l.decided_at < now() - make_interval(days => p_retention_days)
       AND NOT EXISTS (SELECT 1 FROM audit.retention_holds h
                        WHERE h.tenant_id = l.tenant_id AND h.released_at IS NULL
                          AND (h.class IS NULL OR h.class = 'decision_log'));
    GET DIAGNOSTICS removed = ROW_COUNT;
    PERFORM set_config('mansati.decision_log_purge', 'off', true);
    RETURN removed;
END
$$;

-- لأمر محو الملفات: معرّفات الجهات التي لها ملفات تنتظر، وحدها.
CREATE FUNCTION audit.retention_file_tenants() RETURNS SETOF uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, audit AS $$
    SELECT DISTINCT f.tenant_id FROM audit.retention_files f ORDER BY 1
$$;

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['retention_policies', 'retention_holds', 'retention_runs',
                                'retention_items', 'retention_files'] LOOP
        EXECUTE format('ALTER TABLE audit.%I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE audit.%I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY tenant_isolation ON audit.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', name);
        EXECUTE format('REVOKE ALL ON audit.%I FROM PUBLIC', name);
        EXECUTE format('GRANT SELECT ON audit.%I TO mansati_app', name);
    END LOOP;
END
$$;
GRANT INSERT ON audit.retention_policies, audit.retention_holds, audit.retention_runs,
    audit.retention_items TO mansati_app;
GRANT UPDATE (status, periods, basis_ar, content_sha256, editors, updated_at, approved_by,
              approved_at) ON audit.retention_policies TO mansati_app;
GRANT UPDATE (released_by, released_at, release_reason_ar) ON audit.retention_holds TO mansati_app;
GRANT UPDATE (status, approved_by, approved_at, stop_code, finished_at)
    ON audit.retention_runs TO mansati_app;
GRANT DELETE ON audit.retention_files TO mansati_app;
REVOKE ALL ON FUNCTION audit.retention_classes(), audit.retention_periods_valid(jsonb),
    audit.retention_held(text, uuid), audit.retention_tree(),
    audit.retention_due(text, timestamptz), audit.retention_drop_files(uuid, uuid[], timestamptz),
    audit.retention_delete(uuid, integer, timestamptz), audit.retention_file_tenants() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.retention_classes(), audit.retention_periods_valid(jsonb),
    audit.retention_held(text, uuid), audit.retention_tree(),
    audit.retention_due(text, timestamptz), audit.retention_delete(uuid, integer, timestamptz), audit.retention_file_tenants()
    TO mansati_app;
