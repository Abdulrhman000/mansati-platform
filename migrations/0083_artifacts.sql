-- 0083 (T-426، CR-006): مخرج التشغيل ونسخه (السياق 27، work).
--   - work.artifacts: مخرج كتبه تشغيل. نوع التشغيل جزء من مفتاحه، وتأخذه القاعدة من التشغيل.
--   - work.artifact_blocks: محتوى كتلة ببصمته، مشفراً. كتلة تغيرت صف جديد بالمعرّف نفسه، وما لم
--     يتغير لا يُكتب ثانية. والمراجع والسند بلا تشفير ليُفرضا هنا، وموضع المرجع مشفر مع المحتوى.
--   - work.artifact_versions: نسخة بترتيب كتلها. يعطي الكاتب المعرّف والبصمة، وتكتب القاعدة نوع كل
--     كتلة وما جرى لها منذ النسخة السابقة: new أو unchanged أو changed، و dropped لما خرج.
-- لا صف هنا يتغير بعد كتابته، ولا يُحذف إلا مع تشغيله، فدوال الاحتفاظ لم تُستبدل.

-- نوع التشغيل. لا نوع إلا trial حتى T-422، وهي تستبدل هذه الدالة لتقرأ عمودها في work.runs.
CREATE FUNCTION work.run_kind(p_tenant uuid, p_run uuid) RETURNS text
    LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT 'trial'::text FROM work.runs r WHERE r.tenant_id = p_tenant AND r.id = p_run
$$;

CREATE TABLE work.artifacts (
    tenant_id  uuid        NOT NULL,
    run_kind   text        NOT NULL CHECK (run_kind IN ('trial')),
    id         uuid        NOT NULL,
    run_id     uuid        NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, run_kind, id),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES work.runs (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX artifacts_of_run ON work.artifacts (tenant_id, run_id);

CREATE TABLE work.artifact_blocks (
    tenant_id   uuid  NOT NULL,
    run_kind    text  NOT NULL,
    artifact_id uuid  NOT NULL,
    -- معرّف الكتلة، ثابت بين النسخ. و id معرّف هذا المحتوى وحده، وبه يُشفر.
    block_id    uuid  NOT NULL,
    sha256      text  NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    id          uuid  NOT NULL,
    type        text  NOT NULL
        CONSTRAINT artifact_block_type CHECK (type IN ('paragraph', 'table', 'finding', 'gap')),
    basis       text  CHECK (basis IN ('source', 'assumption', 'missing_evidence')),
    refs        jsonb NOT NULL DEFAULT '[]' CHECK (work.references_valid(refs)),
    content_enc bytea NOT NULL,
    PRIMARY KEY (tenant_id, artifact_id, block_id, sha256),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, run_kind, artifact_id)
        REFERENCES work.artifacts (tenant_id, run_kind, id) ON DELETE CASCADE,
    -- لا حكم بلا مصدر ولا وسم.
    CONSTRAINT artifact_finding_basis CHECK (
        (type = 'finding') = (basis IS NOT NULL)
        AND (basis IS DISTINCT FROM 'source' OR refs <> '[]'::jsonb))
);

CREATE TABLE work.artifact_versions (
    tenant_id     uuid        NOT NULL,
    run_kind      text        NOT NULL,
    artifact_id   uuid        NOT NULL,
    version       integer     NOT NULL CHECK (version >= 1),
    -- مفتاح أثر الخطوة (ctx.effect_key): محاولة ثانية بالمفتاح نفسه لا تكتب نسخة ثانية.
    id            uuid        NOT NULL,
    step_id       uuid        NOT NULL,
    status        text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    title_enc     bytea       NOT NULL,
    -- بصمة العنوان والكتل بترتيبها.
    sha256        text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    blocks        jsonb       NOT NULL,
    restored_from integer,
    created_at    timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, artifact_id, version),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, run_kind, artifact_id)
        REFERENCES work.artifacts (tenant_id, run_kind, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, step_id) REFERENCES work.steps (tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, artifact_id, restored_from)
        REFERENCES work.artifact_versions (tenant_id, artifact_id, version),
    CONSTRAINT artifact_trial_never_approved CHECK (status <> 'approved' OR run_kind <> 'trial')
);
CREATE INDEX artifact_versions_of_step ON work.artifact_versions (tenant_id, step_id);

COMMENT ON TABLE work.artifacts IS
    'مخرج كتبه تشغيل، ونوع التشغيل جزء من مفتاحه. نصه في كتله وعنوانه في نسخه.';
COMMENT ON TABLE work.artifact_blocks IS
    'محتوى كتلة مشفراً ببصمته؛ النسخ تذكره بمعرّف الكتلة والبصمة.';
COMMENT ON TABLE work.artifact_versions IS
    'نسخة من المخرج لا تتغير: كتلها بترتيبها، وما جرى لكل منها منذ النسخة السابقة.';

CREATE FUNCTION work.guard_artifact_frozen() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'work: an artifact and its versions do not change'
        USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_frozen';
END
$$;

-- النوع من التشغيل. قيمة كتبها غيره تُرفض ولا تُستبدل بصمت.
CREATE FUNCTION work.guard_artifact() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    kind text;
BEGIN
    IF TG_TABLE_NAME = 'artifacts' THEN
        kind := work.run_kind(NEW.tenant_id, NEW.run_id);
    ELSE
        SELECT a.run_kind INTO kind FROM work.artifacts a
         WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.artifact_id;
        IF EXISTS (SELECT 1 FROM work.artifact_blocks b
                    WHERE b.tenant_id = NEW.tenant_id AND b.artifact_id = NEW.artifact_id
                      AND b.block_id = NEW.block_id AND b.type <> NEW.type) THEN
            RAISE EXCEPTION 'work: a block keeps its type'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_block_type';
        END IF;
    END IF;
    IF NEW.run_kind IS DISTINCT FROM kind AND NEW.run_kind IS NOT NULL THEN
        RAISE EXCEPTION 'work: the kind of an artifact is the kind of its run'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_run_kind';
    END IF;
    NEW.run_kind := kind;
    RETURN NEW;
END
$$;

CREATE FUNCTION work.guard_artifact_version() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    run     work.runs%ROWTYPE;
    kind    text;
    before  jsonb;
    given   integer;
    matched integer;
    live    jsonb;
    gone    jsonb;
BEGIN
    SELECT r.* INTO run FROM work.runs r JOIN work.steps s
        ON s.tenant_id = r.tenant_id AND s.run_id = r.id
     WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.step_id;
    -- تكتبها الخطوة الجارية وحدها، لمخرج من تشغيل للمهمة نفسها.
    IF run.status IS DISTINCT FROM 'running' OR NEW.step_id IS DISTINCT FROM (
            SELECT s.id FROM work.steps s WHERE s.tenant_id = NEW.tenant_id AND s.run_id = run.id
               AND s.status = 'pending' ORDER BY s.position LIMIT 1)
       OR NOT EXISTS (SELECT 1 FROM work.artifacts a JOIN work.runs r
                        ON r.tenant_id = a.tenant_id AND r.id = a.run_id
                       WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.artifact_id
                         AND r.task_id = run.task_id) THEN
        RAISE EXCEPTION 'work: the current step of a run writes an artifact of its task'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_step';
    END IF;
    kind := work.run_kind(NEW.tenant_id, run.id);
    IF NEW.run_kind IS NOT NULL AND NEW.run_kind <> kind THEN
        RAISE EXCEPTION 'work: the kind of an artifact is the kind of its run'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_run_kind';
    END IF;
    NEW.run_kind := kind;  -- نوع يخالف نوع المخرج يرده المفتاح الأجنبي
    IF NEW.version <> 1 + coalesce((SELECT max(v.version) FROM work.artifact_versions v
            WHERE v.tenant_id = NEW.tenant_id AND v.artifact_id = NEW.artifact_id), 0)
       OR (NEW.restored_from IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM work.artifact_versions v WHERE v.tenant_id = NEW.tenant_id
               AND v.artifact_id = NEW.artifact_id AND v.version = NEW.restored_from
               AND v.sha256 = NEW.sha256)) THEN
        RAISE EXCEPTION 'work: a version follows the last one, and a restored one has its content'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_version_order';
    END IF;
    SELECT v.blocks INTO before FROM work.artifact_versions v WHERE v.tenant_id = NEW.tenant_id
       AND v.artifact_id = NEW.artifact_id AND v.version = NEW.version - 1;

    SELECT count(*), count(DISTINCT b.block_id), jsonb_agg(jsonb_build_object(
               'id', b.block_id, 'type', b.type, 'sha256', b.sha256, 'change',
               CASE WHEN o.sha IS NULL THEN 'new' WHEN o.sha = b.sha256 THEN 'unchanged'
                    ELSE 'changed' END) ORDER BY g.place)
      INTO given, matched, live
      FROM jsonb_array_elements(NEW.blocks) WITH ORDINALITY g (item, place)
      LEFT JOIN work.artifact_blocks b ON b.tenant_id = NEW.tenant_id
           AND b.artifact_id = NEW.artifact_id AND b.block_id = (g.item ->> 'id')::uuid
           AND b.sha256 = g.item ->> 'sha256'
      LEFT JOIN (SELECT (e ->> 'id')::uuid AS id, e ->> 'sha256' AS sha
                   FROM jsonb_array_elements(before) e WHERE e ->> 'change' <> 'dropped') o
           ON o.id = b.block_id;
    IF given = 0 OR given <> matched THEN
        RAISE EXCEPTION 'work: a version lists written blocks, each once'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'artifact_blocks_listed';
    END IF;
    SELECT jsonb_agg(e || '{"change": "dropped"}'::jsonb ORDER BY n) INTO gone
      FROM jsonb_array_elements(before) WITH ORDINALITY x (e, n)
     WHERE e ->> 'change' <> 'dropped' AND NOT EXISTS (
           SELECT 1 FROM jsonb_array_elements(live) l WHERE l ->> 'id' = e ->> 'id');
    NEW.blocks := live || coalesce(gone, '[]'::jsonb);
    RETURN NEW;
END
$$;

CREATE TRIGGER guard_artifact BEFORE INSERT ON work.artifacts
    FOR EACH ROW EXECUTE FUNCTION work.guard_artifact();
CREATE TRIGGER guard_artifact BEFORE INSERT ON work.artifact_blocks
    FOR EACH ROW EXECUTE FUNCTION work.guard_artifact();
CREATE TRIGGER guard_artifact BEFORE INSERT ON work.artifact_versions
    FOR EACH ROW EXECUTE FUNCTION work.guard_artifact_version();

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['artifacts', 'artifact_blocks', 'artifact_versions'] LOOP
        EXECUTE format('CREATE TRIGGER guard_frozen BEFORE UPDATE OR DELETE ON work.%I'
                       ' FOR EACH ROW EXECUTE FUNCTION work.guard_artifact_frozen()', name);
        EXECUTE format('ALTER TABLE work.%I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE work.%I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY tenant_isolation ON work.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', name);
        EXECUTE format('REVOKE ALL ON work.%I FROM PUBLIC', name);
        EXECUTE format('GRANT SELECT ON work.%I TO mansati_app', name);
    END LOOP;
END
$$;
-- run_kind و status خارج المنحة: لا يسميهما دور التطبيق أصلاً.
GRANT INSERT (tenant_id, id, run_id, created_at) ON work.artifacts TO mansati_app;
GRANT INSERT (tenant_id, artifact_id, block_id, sha256, id, type, basis, refs, content_enc)
    ON work.artifact_blocks TO mansati_app;
GRANT INSERT (tenant_id, artifact_id, version, id, step_id, title_enc, sha256, blocks,
              restored_from, created_at) ON work.artifact_versions TO mansati_app;
REVOKE ALL ON FUNCTION work.run_kind(uuid, uuid), work.guard_artifact_frozen(),
    work.guard_artifact(), work.guard_artifact_version() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION work.run_kind(uuid, uuid) TO mansati_app;
