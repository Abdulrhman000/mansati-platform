-- 0076 (T-420، CR-006؛ DS-10.R003، DS-10.R007): المشروع والمهمة (السياق 27، work).
--   - work.projects و project_members: العضوية النشطة شرط لرؤية المشروع وما فيه، والتطبيق يفرضها.
--   - work.tasks: طلب بمالك بشري ومنفذ (إنسان أو وكيل). الحالات أربع من DS-10.R003:
--     created ثم assigned ثم completed، و cancelled من الأوليين. وما بينها (يعمل، يتحقق، فشل، معلق،
--     إعادة) حالات تشغيل لا مهمة: T-421 و T-437. و completed إغلاق مالك المهمة لها، لا اعتماد رسمي.
--   - work.task_dependencies: بين مهمتين في مشروع واحد. الدائرة تُرفض هنا، ولو من طلبين متزامنين.
--   - work.project_sources: مصادر المشروع. integration.sources تأتي مع T-410، فلا كتابة هنا قبلها:
--     هجرتها تضيف  FOREIGN KEY (tenant_id, source_id) REFERENCES integration.sources (tenant_id, id)
--     ومنحة INSERT معاً. الجدول فارغ حتى ذلك، فالمفتاح يُضاف بلا تنظيف.
--   - فئة احتفاظ projects_archived: مشروع مؤرشف مضت مدته يُحذف بمهامه كلها.
-- النصوص مشفرة بمفتاح الجهة. ولا DELETE لدور التطبيق على شيء هنا.

CREATE SCHEMA IF NOT EXISTS work;

CREATE TABLE work.projects (
    tenant_id   uuid        NOT NULL REFERENCES identity.tenants (id),
    id          uuid        NOT NULL,
    seq         bigint      GENERATED ALWAYS AS IDENTITY,
    status      text        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    -- يزيد مع كل كتابة في المشروع أو ما تحته: قفل الكتابات المتزامنة، ويكشف لقطة قديمة.
    revision    bigint      NOT NULL DEFAULT 1 CHECK (revision >= 1),
    name_enc    bytea       NOT NULL,
    goal_enc    bytea,
    created_by  uuid        NOT NULL,
    created_at  timestamptz NOT NULL,
    updated_at  timestamptz NOT NULL,
    archived_by uuid,
    archived_at timestamptz,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, created_by) REFERENCES identity.users (tenant_id, id),
    FOREIGN KEY (tenant_id, archived_by) REFERENCES identity.users (tenant_id, id),
    CHECK (num_nonnulls(archived_by, archived_at) = CASE status WHEN 'archived' THEN 2 ELSE 0 END)
);

CREATE TABLE work.project_members (
    tenant_id  uuid        NOT NULL,
    project_id uuid        NOT NULL,
    user_id    uuid        NOT NULL,
    role       text        NOT NULL CHECK (role IN ('owner', 'member')),
    added_by   uuid        NOT NULL,
    added_at   timestamptz NOT NULL,
    removed_by uuid,
    removed_at timestamptz,
    PRIMARY KEY (tenant_id, project_id, user_id),
    FOREIGN KEY (tenant_id, project_id) REFERENCES work.projects (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id),
    FOREIGN KEY (tenant_id, added_by) REFERENCES identity.users (tenant_id, id),
    FOREIGN KEY (tenant_id, removed_by) REFERENCES identity.users (tenant_id, id),
    CHECK (num_nonnulls(removed_by, removed_at) IN (0, 2))
);
CREATE INDEX project_members_of_user ON work.project_members (tenant_id, user_id, project_id)
    WHERE removed_at IS NULL;

CREATE TABLE work.tasks (
    tenant_id         uuid        NOT NULL,
    id                uuid        NOT NULL,
    project_id        uuid        NOT NULL,
    seq               bigint      GENERATED ALWAYS AS IDENTITY,
    status            text        NOT NULL DEFAULT 'created'
        CHECK (status IN ('created', 'assigned', 'completed', 'cancelled')),
    title_enc         bytea       NOT NULL,
    request_enc       bytea       NOT NULL,
    goal_enc          bytea,
    owner_id          uuid        NOT NULL,
    executor_kind     text        NOT NULL CHECK (executor_kind IN ('human', 'agent')),
    executor_user_id  uuid,
    -- بلا مفتاح أجنبي: الوكيل غير المنشور لا صف له في agents، ولقطته تأتي مع T-421.
    executor_agent_id uuid,
    created_by        uuid        NOT NULL,
    created_at        timestamptz NOT NULL,
    updated_at        timestamptz NOT NULL,
    assigned_by       uuid,
    assigned_at       timestamptz,
    closed_by         uuid,
    closed_at         timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, project_id, id),
    FOREIGN KEY (tenant_id, project_id) REFERENCES work.projects (tenant_id, id),
    FOREIGN KEY (tenant_id, project_id, owner_id)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    FOREIGN KEY (tenant_id, project_id, executor_user_id)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    FOREIGN KEY (tenant_id, project_id, created_by)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    FOREIGN KEY (tenant_id, project_id, assigned_by)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    FOREIGN KEY (tenant_id, project_id, closed_by)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    CHECK (CASE executor_kind WHEN 'human' THEN executor_agent_id ELSE executor_user_id END
           IS NULL),
    CHECK (status IN ('created', 'cancelled')
           OR num_nonnulls(executor_user_id, executor_agent_id) = 1),
    CHECK (num_nonnulls(assigned_by, assigned_at) IN (0, 2)),
    CHECK (CASE status WHEN 'created' THEN assigned_at IS NULL
                       WHEN 'cancelled' THEN true ELSE assigned_at IS NOT NULL END),
    CHECK (num_nonnulls(closed_by, closed_at)
           = CASE WHEN status IN ('completed', 'cancelled') THEN 2 ELSE 0 END)
);
CREATE INDEX tasks_by_project ON work.tasks (tenant_id, project_id, seq);

CREATE TABLE work.task_dependencies (
    tenant_id     uuid        NOT NULL,
    project_id    uuid        NOT NULL,
    task_id       uuid        NOT NULL,
    depends_on_id uuid        NOT NULL,
    created_by    uuid        NOT NULL,
    created_at    timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, task_id, depends_on_id),
    FOREIGN KEY (tenant_id, project_id, task_id) REFERENCES work.tasks (tenant_id, project_id, id),
    FOREIGN KEY (tenant_id, project_id, depends_on_id)
        REFERENCES work.tasks (tenant_id, project_id, id),
    FOREIGN KEY (tenant_id, project_id, created_by)
        REFERENCES work.project_members (tenant_id, project_id, user_id),
    CHECK (task_id <> depends_on_id)
);
CREATE INDEX task_dependencies_reverse
    ON work.task_dependencies (tenant_id, project_id, depends_on_id);

CREATE TABLE work.project_sources (
    tenant_id  uuid        NOT NULL,
    project_id uuid        NOT NULL,
    source_id  uuid        NOT NULL,
    added_by   uuid        NOT NULL,
    added_at   timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, project_id, source_id),
    FOREIGN KEY (tenant_id, project_id) REFERENCES work.projects (tenant_id, id),
    FOREIGN KEY (tenant_id, project_id, added_by)
        REFERENCES work.project_members (tenant_id, project_id, user_id)
);

COMMENT ON TABLE work.projects IS 'مشروع باسمه وهدفه المشفرين؛ لا يراه إلا أعضاؤه النشطون.';
COMMENT ON TABLE work.project_members IS 'أعضاء المشروع ودور كل منهم؛ الخارج يبقى صفه بتاريخ خروجه.';
COMMENT ON TABLE work.tasks IS
    'مهمة بطلبها المشفر ومالكها البشري ومنفذها. حالتها قرار إنسان، وحال العمل في التشغيل (T-421).';
COMMENT ON TABLE work.task_dependencies IS 'مهمة لا تُغلق منجزة قبل أخرى في المشروع نفسه؛ بلا دوائر.';
COMMENT ON TABLE work.project_sources IS 'مصادر المشروع؛ بلا كتابة حتى مفتاح جدول المصادر (T-410).';

-- كل كتابة في مشروع تمر من هنا: تقفل صفه وتثبت أنه مفتوح. وتحديث الصف (لا قفله وحده) يرد معاملة
-- REPEATABLE READ لقطتها أقدم من آخر كتابة، فلا تفحص الدائرة على لقطة قديمة.
CREATE FUNCTION work.touch_project(p_tenant uuid, p_project uuid) RETURNS void
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    UPDATE work.projects p SET revision = p.revision + 1
     WHERE p.tenant_id = p_tenant AND p.id = p_project AND p.status = 'active';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'work: the project is not open'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'project_not_open';
    END IF;
END
$$;

CREATE FUNCTION work.is_member(p_tenant uuid, p_project uuid, p_user uuid) RETURNS boolean
    LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT EXISTS (SELECT 1 FROM work.project_members m
                    WHERE m.tenant_id = p_tenant AND m.project_id = p_project
                      AND m.user_id = p_user AND m.removed_at IS NULL)
$$;

CREATE FUNCTION work.guard_project() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'active' THEN
            RAISE EXCEPTION 'work: a project starts open'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'project_transition';
        END IF;
        RETURN NEW;
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.created_by, OLD.created_at)
            IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.created_by, NEW.created_at)
       OR (OLD.status = 'archived' AND NEW.status = 'archived') THEN
        RAISE EXCEPTION 'work: an archived project and a project identity do not change'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'project_not_open';
    END IF;
    IF NEW.status = 'archived' AND EXISTS (
            SELECT 1 FROM work.tasks t WHERE t.tenant_id = NEW.tenant_id AND t.project_id = NEW.id
               AND t.status IN ('created', 'assigned')) THEN
        RAISE EXCEPTION 'work: a project with open tasks is not archived'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'project_has_open_tasks';
    END IF;
    IF NEW.status = 'archived'
       AND NOT work.is_member(NEW.tenant_id, NEW.id, NEW.archived_by) THEN
        RAISE EXCEPTION 'work: a member archives the project'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'not_a_member';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_project BEFORE INSERT OR UPDATE ON work.projects
    FOR EACH ROW EXECUTE FUNCTION work.guard_project();

CREATE FUNCTION work.guard_member() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    PERFORM work.touch_project(NEW.tenant_id, NEW.project_id);
    IF TG_OP = 'INSERT' THEN
        RETURN NEW;
    END IF;
    IF (OLD.tenant_id, OLD.project_id, OLD.user_id)
            IS DISTINCT FROM (NEW.tenant_id, NEW.project_id, NEW.user_id) THEN
        RAISE EXCEPTION 'work: a membership does not move' USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.role = 'owner' AND OLD.removed_at IS NULL
       AND (NEW.role <> 'owner' OR NEW.removed_at IS NOT NULL)
       AND NOT EXISTS (SELECT 1 FROM work.project_members m
                        WHERE m.tenant_id = NEW.tenant_id AND m.project_id = NEW.project_id
                          AND m.user_id <> NEW.user_id AND m.role = 'owner'
                          AND m.removed_at IS NULL) THEN
        RAISE EXCEPTION 'work: a project keeps an owner'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'last_owner';
    END IF;
    IF NEW.removed_at IS NOT NULL AND EXISTS (
            SELECT 1 FROM work.tasks t
             WHERE t.tenant_id = NEW.tenant_id AND t.project_id = NEW.project_id
               AND t.status IN ('created', 'assigned')
               AND NEW.user_id IN (t.owner_id, t.executor_user_id)) THEN
        RAISE EXCEPTION 'work: a member with open tasks stays'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'member_has_open_tasks';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_member BEFORE INSERT OR UPDATE ON work.project_members
    FOR EACH ROW EXECUTE FUNCTION work.guard_member();

CREATE FUNCTION work.guard_task() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    -- من نقل المهمة إلى هذه الحالة: إنسان عضو في المشروع، لا فاعل نظام.
    mover uuid := CASE NEW.status WHEN 'created' THEN NEW.created_by
                                  WHEN 'assigned' THEN NEW.assigned_by ELSE NEW.closed_by END;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'created' THEN
            RAISE EXCEPTION 'work: a task starts as created'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'task_transition';
        END IF;
    ELSE
        IF OLD.status <> NEW.status AND (OLD.status, NEW.status) NOT IN (
                ('created', 'assigned'), ('created', 'cancelled'),
                ('assigned', 'completed'), ('assigned', 'cancelled')) THEN
            RAISE EXCEPTION 'work: a task does not move from % to %', OLD.status, NEW.status
                USING ERRCODE = 'check_violation', CONSTRAINT = 'task_transition';
        END IF;
        IF OLD.status IN ('completed', 'cancelled')
           OR (OLD.tenant_id, OLD.id, OLD.project_id, OLD.created_by, OLD.created_at)
                IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.project_id, NEW.created_by,
                                  NEW.created_at)
           -- بعد التكليف لا يتغير ما كُلّف به: يبقى نقل الملكية وحده. والانتقال لا يحمل تعديلاً.
           OR ((OLD.status <> 'created' OR NEW.status <> 'created')
               AND (OLD.title_enc, OLD.request_enc, OLD.goal_enc, OLD.executor_kind,
                    OLD.executor_user_id, OLD.executor_agent_id)
                   IS DISTINCT FROM (NEW.title_enc, NEW.request_enc, NEW.goal_enc,
                                     NEW.executor_kind, NEW.executor_user_id,
                                     NEW.executor_agent_id))
           OR (OLD.status <> NEW.status AND OLD.owner_id <> NEW.owner_id)
           OR (OLD.assigned_at IS NOT NULL AND (OLD.assigned_by, OLD.assigned_at)
                IS DISTINCT FROM (NEW.assigned_by, NEW.assigned_at)) THEN
            RAISE EXCEPTION 'work: this part of the task no longer changes'
                USING ERRCODE = 'check_violation', CONSTRAINT = 'task_frozen';
        END IF;
    END IF;
    PERFORM work.touch_project(NEW.tenant_id, NEW.project_id);
    IF NOT work.is_member(NEW.tenant_id, NEW.project_id, mover)
       OR NOT work.is_member(NEW.tenant_id, NEW.project_id, NEW.owner_id)
       OR (NEW.executor_user_id IS NOT NULL AND NEW.status IN ('created', 'assigned')
           AND NOT work.is_member(NEW.tenant_id, NEW.project_id, NEW.executor_user_id)) THEN
        RAISE EXCEPTION 'work: the people of a task are members of its project'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'not_a_member';
    END IF;
    IF NEW.status = 'completed' AND EXISTS (
            SELECT 1 FROM work.task_dependencies d
              JOIN work.tasks t ON t.tenant_id = d.tenant_id AND t.id = d.depends_on_id
             WHERE d.tenant_id = NEW.tenant_id AND d.task_id = NEW.id
               AND t.status <> 'completed') THEN
        RAISE EXCEPTION 'work: a task is not completed before what it depends on'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'dependency_open';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_task BEFORE INSERT OR UPDATE ON work.tasks
    FOR EACH ROW EXECUTE FUNCTION work.guard_task();

CREATE FUNCTION work.require_open_task(p_tenant uuid, p_task uuid) RETURNS void
    LANGUAGE plpgsql STABLE SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM work.tasks t WHERE t.tenant_id = p_tenant AND t.id = p_task
                      AND t.status IN ('created', 'assigned')) THEN
        RAISE EXCEPTION 'work: the dependencies of a closed task do not change'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'task_frozen';
    END IF;
END
$$;

CREATE FUNCTION work.guard_dependency() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'work: a dependency does not change' USING ERRCODE = 'check_violation';
    END IF;
    PERFORM work.touch_project(NEW.tenant_id, NEW.project_id);
    PERFORM work.require_open_task(NEW.tenant_id, NEW.task_id);
    IF EXISTS (
        WITH RECURSIVE before AS (
            SELECT NEW.depends_on_id AS id
            UNION
            SELECT d.depends_on_id FROM work.task_dependencies d JOIN before b ON d.task_id = b.id
             WHERE d.tenant_id = NEW.tenant_id
        ) SELECT 1 FROM before b WHERE b.id = NEW.task_id) THEN
        RAISE EXCEPTION 'work: the dependency closes a circle'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'dependency_cycle';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_dependency BEFORE INSERT OR UPDATE ON work.task_dependencies
    FOR EACH ROW EXECUTE FUNCTION work.guard_dependency();

-- طريق إزالة تبعية، لمهمة مفتوحة وحدها. لا DELETE لدور التطبيق.
CREATE FUNCTION work.drop_dependency(p_task uuid, p_depends_on uuid) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    tenant  uuid := identity.current_tenant();
    project uuid;
BEGIN
    SELECT d.project_id INTO project FROM work.task_dependencies d
     WHERE d.tenant_id = tenant AND d.task_id = p_task AND d.depends_on_id = p_depends_on;
    IF NOT FOUND THEN
        RETURN false;
    END IF;
    PERFORM work.touch_project(tenant, project);
    PERFORM work.require_open_task(tenant, p_task);
    DELETE FROM work.task_dependencies d
     WHERE d.tenant_id = tenant AND d.task_id = p_task AND d.depends_on_id = p_depends_on;
    RETURN FOUND;
END
$$;

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['projects', 'project_members', 'tasks', 'task_dependencies',
                                'project_sources'] LOOP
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
GRANT USAGE ON SCHEMA work TO mansati_app;
GRANT INSERT ON work.projects, work.project_members, work.tasks, work.task_dependencies
    TO mansati_app;
GRANT UPDATE (status, revision, name_enc, goal_enc, updated_at, archived_by, archived_at)
    ON work.projects TO mansati_app;
GRANT UPDATE (role, added_by, added_at, removed_by, removed_at)
    ON work.project_members TO mansati_app;
GRANT UPDATE (status, title_enc, request_enc, goal_enc, owner_id, executor_kind, executor_user_id,
              executor_agent_id, updated_at, assigned_by, assigned_at, closed_by, closed_at)
    ON work.tasks TO mansati_app;
REVOKE ALL ON FUNCTION work.touch_project(uuid, uuid), work.is_member(uuid, uuid, uuid),
    work.require_open_task(uuid, uuid), work.drop_dependency(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION work.touch_project(uuid, uuid), work.is_member(uuid, uuid, uuid),
    work.require_open_task(uuid, uuid), work.drop_dependency(uuid, uuid) TO mansati_app;

-- الاحتفاظ: الدوال الثلاث كما في 0073، وفئة projects_archived مضافة.
CREATE OR REPLACE FUNCTION audit.retention_classes() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
    SELECT ARRAY['evidence_unapproved', 'drafts_unapproved', 'model_invocations', 'finished_jobs',
                 'domain_events', 'persona_versions', 'projects_archived']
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
    ELSE
        RAISE EXCEPTION 'unknown retention class' USING ERRCODE = 'invalid_parameter_value';
    END CASE;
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
