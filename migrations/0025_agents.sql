-- 0025 (T-017a): سجل الوكلاء (C16، S9؛ agent-definition 1.0.1؛ DS-03.R015..R017، DS-09.R001).
-- صف لكل تعريف وكيل في المستأجر: الكود المؤسسي، والحزمة، والمهارات، والعدسة، والمحيط، والتسكين،
-- والمشرف البشري (إلزامي، طبقة الحوكمة الثالثة)، ومستوى النضج، والاستقلالية، والحالة.
--
-- **المشرف من المستأجر نفسه:** مفتاح أجنبي مركب إلى identity.users (tenant_id, id)، فلا يُسند
-- وكيل إلى مستخدم مستأجر آخر ولو تجاوز الكود فحصه. كون المشرف نشطاً يفحصه السجل (app/agents).
-- **النضج لا يكتبه السجل:** دور التطبيق لا يملك UPDATE على maturity_level و maturity_score؛ يغيّرهما
-- حدث PromotionApproved من C24 (T-208) بهجرة تمنحه ذلك. والاستقلالية لا تتجاوز النضج (قيد أدناه).
-- **V1.0:** العدسة front_office والمحيط dmz في V1.4 (وحدة نشر المحيط الأمامي)؛ القيود ترفضهما هنا.
-- **لا حذف:** التقاعد حالة (retired) لا حذف، فيبقى أثر الوكيل للتدقيق.

CREATE SCHEMA IF NOT EXISTS agents;

CREATE TABLE agents.agent_definitions (
    tenant_id            uuid        NOT NULL REFERENCES identity.tenants (id),
    id                   uuid        NOT NULL,
    code                 text        NOT NULL CHECK (code ~ '^[A-Z]{2,6}-[0-9]{3,6}$'),
    name_ar              text        NOT NULL CHECK (length(name_ar) BETWEEN 1 AND 200),
    goal_ar              text        CHECK (length(goal_ar) <= 2000),
    pack                 text        NOT NULL CHECK (pack ~ '^[a-z][a-z0-9_]{1,40}$'),
    skills               text[]      NOT NULL
        CHECK (cardinality(skills) >= 1 AND array_position(skills, NULL) IS NULL),
    lens                 text        NOT NULL CHECK (lens IN ('platform', 'micro', 'macro')),
    perimeter            text        NOT NULL CHECK (perimeter IN ('core')),
    placement            jsonb       CHECK (placement IS NULL OR jsonb_typeof(placement) = 'object'),
    supervisor_user_id   uuid        NOT NULL,
    maturity_level       text        NOT NULL DEFAULT 'L0'
        CHECK (maturity_level IN ('L0', 'L1', 'L2', 'L3', 'L4')),
    maturity_score       numeric     CHECK (maturity_score BETWEEN 0 AND 100),
    framework_refs       uuid[]      NOT NULL DEFAULT '{}'
        CHECK (array_position(framework_refs, NULL) IS NULL),
    autonomy_level       text        NOT NULL
        CHECK (autonomy_level IN ('L0', 'L1', 'L2', 'L3', 'L4')),
    autonomy_mandate_ref text        CHECK (length(autonomy_mandate_ref) >= 1),
    execution_mode       text        NOT NULL CHECK (execution_mode IN ('live', 'dry_run')),
    monthly_token_budget bigint      CHECK (monthly_token_budget >= 0),
    status               text        NOT NULL
        CHECK (status IN ('created', 'validated', 'deployed', 'suspended', 'retired')),
    version              integer     NOT NULL CHECK (version >= 1),
    created_at           timestamptz NOT NULL,
    updated_at           timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, supervisor_user_id) REFERENCES identity.users (tenant_id, id),
    -- الاستقلالية لا تتجاوز النضج (agent-definition: autonomy_level)، و L3/L4 بتفويض مكتوب.
    CHECK (autonomy_level <= maturity_level),
    CHECK (autonomy_level NOT IN ('L3', 'L4') OR autonomy_mandate_ref IS NOT NULL)
);
CREATE INDEX agent_definitions_status ON agents.agent_definitions (tenant_id, status);
CREATE INDEX agent_definitions_supervisor ON agents.agent_definitions (tenant_id, supervisor_user_id);

COMMENT ON TABLE agents.agent_definitions IS
    'تعريف وكيل (C16، S9): المهارات والعدسة والمشرف البشري والنضج والحالة؛ لا حذف، التقاعد حالة.';

ALTER TABLE agents.agent_definitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents.agent_definitions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agents.agent_definitions
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON agents.agent_definitions FROM PUBLIC;
GRANT USAGE ON SCHEMA agents TO mansati_app;
GRANT SELECT, INSERT ON agents.agent_definitions TO mansati_app;
GRANT UPDATE (status, supervisor_user_id, version, updated_at) ON agents.agent_definitions
    TO mansati_app;
