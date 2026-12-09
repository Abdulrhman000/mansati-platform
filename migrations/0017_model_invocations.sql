-- 0017 (T-009d): سجل استدعاءات بوابة النماذج (C9 §التسجيل، model-invocation 1.0.0؛ DS-10.R027،
-- DS-11.R003). صف لكل استدعاء أو منع، بلا نص الموجّه: بصمته sha256 وطوله والمحول والتوكنز والتكلفة.
--
-- إلحاقي: دور التطبيق يقرأ ويُدرج فقط. عزل المستأجرين بـ RLS كجداول 0002. يُستعمل أيضاً لحساب
-- المستهلك من سقوف التوكنز (app/model_gateway/invocations.py).
-- أعمدة إضافية على العقد (الإدارة، والقدرة، واسم المحول وفئته، والتكلفة، و max_tokens) لا تظهر في
-- وثيقة العقد؛ اقتراح model-invocation 1.1.0 في وصف PR الخاص بـ T-009.

CREATE SCHEMA IF NOT EXISTS model_gateway;

CREATE TABLE model_gateway.invocations (
    tenant_id           uuid          NOT NULL,
    id                  uuid          NOT NULL,
    task_type           text          NOT NULL CHECK (task_type ~ '^[a-z][a-z0-9_]{0,99}$'),
    adapter_name        text          NOT NULL CHECK (adapter_name ~ '^[a-z][a-z0-9_-]{0,49}$'),
    adapter_class       text          NOT NULL
        CHECK (adapter_class IN ('local', 'sovereign_private', 'hosted_public', 'mock')),
    model               text          NOT NULL CHECK (length(model) BETWEEN 1 AND 200),
    data_classification text          NOT NULL
        CHECK (data_classification IN ('public', 'internal', 'confidential', 'secret')),
    department_id       text          CHECK (length(department_id) BETWEEN 1 AND 100),
    capability          text          CHECK (length(capability) BETWEEN 1 AND 100),
    reasoning_effort    text          NOT NULL CHECK (reasoning_effort IN ('low', 'medium', 'high')),
    prompt_sha256       text          CHECK (prompt_sha256 ~ '^[a-f0-9]{64}$'),
    prompt_chars        integer       CHECK (prompt_chars >= 0),
    max_tokens          integer       NOT NULL CHECK (max_tokens >= 1),
    input_tokens        integer       CHECK (input_tokens >= 0),
    output_tokens       integer       CHECK (output_tokens >= 0),
    cost                numeric(18,6) CHECK (cost >= 0),
    currency            text          CHECK (currency ~ '^[A-Z]{3}$'),
    latency_ms          integer       CHECK (latency_ms >= 0),
    status              text          NOT NULL
        CHECK (status IN ('success', 'error', 'timeout', 'blocked_by_classification', 'blocked_by_cap')),
    error_code          text          CHECK (length(error_code) BETWEEN 1 AND 100),
    started_at          timestamptz   NOT NULL,
    finished_at         timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    -- CLAUDE.md §3.7 في القاعدة أيضاً: confidential فما فوق لا يُسجَّل استدعاءً لمحول مستضاف عام.
    CHECK (data_classification NOT IN ('confidential', 'secret')
           OR adapter_class IN ('local', 'sovereign_private')
           OR status = 'blocked_by_classification')
);
CREATE INDEX invocations_tenant_started ON model_gateway.invocations (tenant_id, started_at);

COMMENT ON TABLE model_gateway.invocations IS
    'سجل model_invocation (C9): بصمة الموجّه وطوله والمحول والتوكنز والتكلفة، بلا النص الكامل.';

ALTER TABLE model_gateway.invocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_gateway.invocations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON model_gateway.invocations
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON model_gateway.invocations FROM PUBLIC;
GRANT USAGE ON SCHEMA model_gateway TO mansati_app;
GRANT SELECT, INSERT ON model_gateway.invocations TO mansati_app;
