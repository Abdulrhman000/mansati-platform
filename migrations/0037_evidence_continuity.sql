-- 0037 (T-106-cont): بقاء الأدلة مع نسخة الإطار التالية، وربط دليل قائم بمعيار آخر، وفك القفل
-- (C4، C24؛ DS-06.R007؛ Q-275 و Q-276 و Q-277).
--   - carries: لكل دليل ونسخة منشورة جديدة صف واحد: نُقل كما هو (carried)، أو نُقل وبنده تغيّر
--     (changed)، أو حُذف بنده (removed)، أو صار بنده تحت معيار آخر (moved). غير carried علم مراجعة
--     مفتوح حتى يؤكده إنسان. وهو أيضاً تاريخ الربط: البند والمتطلب قبل النقل وبعده.
--   - items.subcriterion_id و requirement_id يتغيران بالنقل وحده: إلى بند بالرمز نفسه في نسخة منشورة
--     أحدث من الإطار نفسه، وبصف carries مطابق في المعاملة نفسها. الحالة والقرار والمحتوى لا تتغير.
--   - items.linked_from_id: ربط جديد لدليل معتمد قائم بالملف نفسه (بصمته ومعرّفه)، بدورة اعتماد خاصة
--     به، ولا يعتمده رافع الأصل.
--   - locks.released_*: فك القفل بإنسان وسبب، والصف يبقى تاريخاً؛ القفل النشط وحده فريد.
--   - الدليل بلا تاريخ يقع في فترة يوم رفعه (UTC)، والمربوط في يوم رفع أصله.

-- --- الربط بدليل قائم (Q-276) ---
ALTER TABLE evidence.items
    ADD COLUMN linked_from_id uuid,
    ADD FOREIGN KEY (tenant_id, linked_from_id) REFERENCES evidence.items (tenant_id, id),
    ADD CHECK (linked_from_id IS NULL OR (kind = 'file' AND replaces_id IS NULL
                                          AND parent_evidence_id IS NULL AND linked_from_id <> id));
CREATE INDEX items_linked_from ON evidence.items (tenant_id, linked_from_id)
    WHERE linked_from_id IS NOT NULL;

-- --- النقل بين نسخ الإطار (Q-275) ---
CREATE TABLE evidence.carries (
    tenant_id           uuid        NOT NULL REFERENCES identity.tenants (id),
    evidence_id         uuid        NOT NULL,
    from_version_no     integer     NOT NULL CHECK (from_version_no >= 1),
    to_version_no       integer     NOT NULL,
    outcome             text        NOT NULL CHECK (outcome IN ('carried', 'changed', 'removed',
        'moved')),
    changed_fields      text[]      NOT NULL DEFAULT '{}',
    from_node_id        uuid        NOT NULL,
    to_node_id          uuid,
    from_requirement_id uuid,
    to_requirement_id   uuid,
    event_id            uuid        NOT NULL,
    carried_at          timestamptz NOT NULL,
    resolved_by         uuid        CHECK (resolved_by <> '00000000-0000-0000-0000-000000000000'),
    resolved_at         timestamptz,
    PRIMARY KEY (tenant_id, evidence_id, to_version_no),
    FOREIGN KEY (tenant_id, evidence_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, from_node_id) REFERENCES framework.nodes (tenant_id, id),
    FOREIGN KEY (tenant_id, to_node_id) REFERENCES framework.nodes (tenant_id, id),
    CHECK (to_version_no > from_version_no),
    CHECK ((outcome IN ('carried', 'changed')) = (to_node_id IS NOT NULL)),
    CHECK ((outcome = 'changed') = (cardinality(changed_fields) > 0)),
    CHECK ((resolved_by IS NULL) = (resolved_at IS NULL)),
    CHECK (outcome <> 'carried' OR resolved_at IS NULL)
);
CREATE INDEX carries_open ON evidence.carries (tenant_id, evidence_id)
    WHERE outcome <> 'carried' AND resolved_at IS NULL;
COMMENT ON TABLE evidence.carries IS
    'نقل ربط الدليل إلى نسخة إطار منشورة جديدة بالرمز، وعلم مراجعة ما تغيّر بنده أو حُذف.';

-- الحقول المتغيرة بين عقدتين من نسختين: كل أعمدة المحتوى (وما يُضاف إليها لاحقاً)، بلا المعرّفات ولا
-- أعمدة المراجعة والأوقات ولا ترتيب العرض (يتغير لكل ما بعد سطر حُذف). معرّفات متطلبات الأدلة جديدة في كل نسخة فلا تُقارن.
CREATE FUNCTION evidence.node_changes(t uuid, old_node uuid, new_node uuid) RETURNS text[]
    LANGUAGE sql STABLE AS $$
    WITH content AS (
        SELECT n.id, (to_jsonb(n) - ARRAY['tenant_id', 'id', 'version_id', 'evidence',
                'ordinal', 'llm_assisted', 'review_status', 'reviewed_by', 'reviewed_at', 'created_at',
                'updated_at'])
            || jsonb_build_object('evidence', (
                SELECT coalesce(jsonb_agg(e.value - 'id' ORDER BY e.ordinality), '[]')
                FROM jsonb_array_elements(n.evidence) WITH ORDINALITY e)) AS doc
        FROM framework.nodes n WHERE n.tenant_id = t AND n.id IN (old_node, new_node)
    )
    SELECT coalesce(array_agg(k.key ORDER BY k.key), '{}')
    FROM content a JOIN content b ON a.id = old_node AND b.id = new_node
    CROSS JOIN LATERAL jsonb_object_keys(b.doc) AS k(key)
    WHERE a.doc -> k.key IS DISTINCT FROM b.doc -> k.key
$$;

CREATE FUNCTION evidence.guard_carry() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.resolved_at IS NOT NULL THEN
            RAISE EXCEPTION 'evidence % review flag must start open', NEW.evidence_id
                USING ERRCODE = 'restrict_violation';
        END IF;
    ELSIF OLD.resolved_at IS NOT NULL OR NEW.resolved_at IS NULL THEN
        RAISE EXCEPTION 'evidence % review flag is resolved once', OLD.evidence_id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER carries_guard BEFORE INSERT OR UPDATE ON evidence.carries
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_carry();

-- --- القفل وفكه (Q-277) ---
ALTER TABLE evidence.locks
    ADD COLUMN released_by       uuid CHECK (released_by <> '00000000-0000-0000-0000-000000000000'),
    ADD COLUMN released_at       timestamptz,
    ADD COLUMN release_reason_ar text CHECK (length(btrim(release_reason_ar)) BETWEEN 1 AND 1000),
    ADD CHECK ((released_at IS NULL) = (released_by IS NULL)
               AND (released_at IS NULL) = (release_reason_ar IS NULL)),
    DROP CONSTRAINT locks_tenant_id_criterion_key_period_key;
CREATE UNIQUE INDEX locks_active ON evidence.locks (tenant_id, criterion_key, period)
    NULLS NOT DISTINCT WHERE released_at IS NULL;

CREATE FUNCTION evidence.guard_lock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.released_at IS NOT NULL OR NEW.released_at IS NULL THEN
        RAISE EXCEPTION 'evidence lock % is released once and never reopened', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER locks_guard BEFORE UPDATE ON evidence.locks
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_lock();

CREATE OR REPLACE FUNCTION evidence.locked(t uuid, key text, d date) RETURNS boolean
    LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM evidence.locks l
        WHERE l.tenant_id = t AND l.criterion_key = key AND l.released_at IS NULL
          AND (l.period IS NULL OR (d IS NOT NULL AND d BETWEEN l.period_start AND l.period_end))
    )
$$;

-- اليوم الذي يقع فيه الدليل للقفل: تاريخه، وإلا يوم رفعه (UTC)، والمربوط يوم رفع أصله.
CREATE FUNCTION evidence.lock_day(t uuid, d date, created timestamptz, linked_from uuid)
    RETURNS date LANGUAGE sql STABLE AS $$
    SELECT coalesce(d, (coalesce(
        (SELECT o.created_at FROM evidence.items o WHERE o.tenant_id = t AND o.id = linked_from),
        created) AT TIME ZONE 'UTC')::date)
$$;

-- كما في 0034 مع: يوم القفل، والربط بدليل قائم، ونقل البند بين نسختين.
CREATE OR REPLACE FUNCTION evidence.guard_item() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    replacement boolean := evidence.is_replacement(NEW.tenant_id, NEW.replaces_id,
                                                   NEW.parent_evidence_id);
    lock_day date := evidence.lock_day(NEW.tenant_id, NEW.evidence_date, NEW.created_at,
                                       NEW.linked_from_id);
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'evidence % must start as draft', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM framework.nodes n JOIN framework.versions v
              ON v.tenant_id = n.tenant_id AND v.id = n.version_id
            WHERE n.tenant_id = NEW.tenant_id AND n.id = NEW.subcriterion_id
              AND v.framework_id = NEW.framework_id AND v.status = 'published'
        ) THEN
            RAISE EXCEPTION 'evidence % must link a node of a published framework version', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NEW.replaces_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM evidence.items o
            WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.replaces_id
              AND o.status = 'approved' AND o.superseded_by IS NULL
              AND o.parent_evidence_id IS NULL AND o.subcriterion_id = NEW.subcriterion_id
        ) THEN
            RAISE EXCEPTION 'evidence % replaces no current approved evidence of its node', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NEW.linked_from_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM evidence.items o
            WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.linked_from_id
              AND o.status = 'approved' AND o.superseded_by IS NULL AND o.linked_from_id IS NULL
              AND o.file_id = NEW.file_id AND o.sha256 = NEW.sha256
        ) THEN
            RAISE EXCEPTION 'evidence % links no current approved evidence with its file', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NOT replacement AND evidence.locked(NEW.tenant_id, NEW.criterion_key, lock_day) THEN
            RAISE EXCEPTION 'evidence period is locked: % (replace through an audited event)',
                NEW.criterion_key USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.subcriterion_id <> OLD.subcriterion_id
       OR NEW.requirement_id IS DISTINCT FROM OLD.requirement_id THEN
        IF NEW.status <> OLD.status OR NEW.superseded_by IS DISTINCT FROM OLD.superseded_by
           OR OLD.status = 'rejected' OR OLD.superseded_by IS NOT NULL
           OR NOT EXISTS (
            SELECT 1 FROM evidence.carries c
              JOIN framework.nodes a ON a.tenant_id = c.tenant_id AND a.id = c.from_node_id
              JOIN framework.versions va ON va.tenant_id = a.tenant_id AND va.id = a.version_id
              JOIN framework.nodes b ON b.tenant_id = c.tenant_id AND b.id = c.to_node_id
              JOIN framework.versions vb ON vb.tenant_id = b.tenant_id AND vb.id = b.version_id
            WHERE c.tenant_id = NEW.tenant_id AND c.evidence_id = NEW.id
              AND c.from_node_id = OLD.subcriterion_id AND c.to_node_id = NEW.subcriterion_id
              AND c.to_requirement_id IS NOT DISTINCT FROM NEW.requirement_id
              AND a.code = b.code AND vb.status = 'published' AND vb.version_no > va.version_no
              AND va.framework_id = OLD.framework_id AND vb.framework_id = OLD.framework_id
              AND (NEW.requirement_id IS NULL
                   OR b.evidence @> jsonb_build_array(jsonb_build_object('id', NEW.requirement_id)))
        ) THEN
            RAISE EXCEPTION 'evidence % moves only to its node in a newer published version', OLD.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = NEW.status AND OLD.status = 'approved'
       AND OLD.superseded_by IS NULL AND NEW.superseded_by IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1 FROM evidence.items s
            WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.superseded_by AND s.status = 'approved'
              AND s.replaces_id IN (OLD.id, OLD.parent_evidence_id)
        ) THEN
            RAISE EXCEPTION 'evidence % can only be superseded by its approved replacement', OLD.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NOT ((OLD.status = 'draft' AND NEW.status = 'submitted')
            OR (OLD.status = 'submitted' AND NEW.status IN ('approved', 'rejected')))
       OR NEW.superseded_by IS DISTINCT FROM OLD.superseded_by THEN
        RAISE EXCEPTION 'evidence % cannot move from % to %', OLD.id, OLD.status, NEW.status
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.status = 'approved' AND NOT replacement
       AND evidence.locked(NEW.tenant_id, NEW.criterion_key, lock_day) THEN
        RAISE EXCEPTION 'evidence period is locked: % (replace through an audited event)',
            NEW.criterion_key USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.status = 'approved' AND NEW.linked_from_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM evidence.items o
        WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.linked_from_id
          AND o.status = 'approved' AND o.superseded_by IS NULL
          AND o.submitted_by <> NEW.decided_by
    ) THEN
        RAISE EXCEPTION 'evidence % needs a current source and a decider other than its uploader',
            NEW.id USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

ALTER TABLE evidence.carries ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence.carries FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON evidence.carries
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON evidence.carries FROM PUBLIC;
GRANT SELECT, INSERT ON evidence.carries TO mansati_app;
GRANT UPDATE (resolved_by, resolved_at) ON evidence.carries TO mansati_app;
GRANT UPDATE (subcriterion_id, requirement_id) ON evidence.items TO mansati_app;
GRANT UPDATE (released_by, released_at, release_reason_ar) ON evidence.locks TO mansati_app;
