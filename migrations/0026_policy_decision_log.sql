-- 0026 (T-018h): سجل قرارات السياسة policy_decision_log (C21، Q-179؛ DS-11.R010، DS-09.R011).
-- صف لكل قرار من authorize() و capability_check و quota_check (C21: كل رفض، وعينة القبول).
-- **بلا محتوى:** معرّفات ورموز وبصمة المدخل فقط؛ لا منح ولا سياق ولا نص (عقد policy-decision المقترح).
-- **تحت RLS** كبقية جداول المستأجر، و **إلحاقي:** دور التطبيق يقرأ ويُدرج فقط، والتعديل والتفريغ
-- ممنوعان على الجميع، والحذف لا يكون إلا بالاحتفاظ عبر policy.decision_log_purge (دالة المالك).

CREATE TABLE policy.decision_log (
    tenant_id       uuid        NOT NULL,
    seq             bigint      GENERATED ALWAYS AS IDENTITY,
    decided_at      timestamptz NOT NULL,
    subject_type    text        NOT NULL CHECK (subject_type IN ('user', 'system')),
    subject_id      text        NOT NULL CHECK (length(subject_id) BETWEEN 1 AND 100),
    action          text        NOT NULL CHECK (action ~ '^[a-z][a-z0-9_.]{0,99}$'),
    resource_type   text        NOT NULL CHECK (resource_type ~ '^[a-z][a-z0-9_.]{0,99}$'),
    resource_id     text        CHECK (length(resource_id) BETWEEN 1 AND 100),
    allowed         boolean     NOT NULL,
    reason_code     text        NOT NULL CHECK (reason_code ~ '^[a-z][a-z0-9_]{0,99}$'),
    bundle_revision text        CHECK (bundle_revision ~ '^[0-9]+\.[0-9]+\.[0-9]+$'),
    input_hash      text        NOT NULL CHECK (input_hash ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY (tenant_id, seq)
);
CREATE INDEX decision_log_time ON policy.decision_log (tenant_id, decided_at);
CREATE INDEX decision_log_retention ON policy.decision_log (decided_at);

COMMENT ON TABLE policy.decision_log IS
    'policy_decision_log (C21): قرار سياسة بمعرّفاته ورمز سببه وبصمة مدخله، بلا محتوى.';

ALTER TABLE policy.decision_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE policy.decision_log FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON policy.decision_log
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- إلحاقي: التعديل والتفريغ ممنوعان على الجميع، والحذف داخل دالة الاحتفاظ وحدها.
CREATE FUNCTION policy.decision_log_reject_mutation() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('mansati.decision_log_purge', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'سجل قرارات السياسة إلحاقي فقط: % ممنوع', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END
$$;

CREATE TRIGGER decision_log_reject_update_delete
    BEFORE UPDATE OR DELETE ON policy.decision_log
    FOR EACH ROW EXECUTE FUNCTION policy.decision_log_reject_mutation();

CREATE TRIGGER decision_log_reject_truncate
    BEFORE TRUNCATE ON policy.decision_log
    FOR EACH STATEMENT EXECUTE FUNCTION policy.decision_log_reject_mutation();

-- الاحتفاظ (policy.decision_log.retention_days في config/defaults.toml): يحذف ما مضت مدته من كل
-- المستأجرين ويعيد العدد فقط. المدة يوم على الأقل، فلا يمحو مستدعٍ السجل كله بمدة صفر.
CREATE FUNCTION policy.decision_log_purge(p_retention_days integer)
    RETURNS bigint
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, policy
AS $$
DECLARE
    removed bigint;
BEGIN
    -- أرضية في القاعدة لا يتجاوزها دور التطبيق (Q-185): لا يمحو تطبيق مخترق السجل باستدعاء قصير.
    -- تغييرها بترحيل بقرار المالك (O-12).
    IF p_retention_days IS NULL OR p_retention_days < 365 THEN
        RAISE EXCEPTION 'مدة الاحتفاظ 365 يوماً على الأقل' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    PERFORM set_config('mansati.decision_log_purge', 'on', true);
    DELETE FROM policy.decision_log
     WHERE decided_at < now() - make_interval(days => p_retention_days);
    GET DIAGNOSTICS removed = ROW_COUNT;
    PERFORM set_config('mansati.decision_log_purge', 'off', true);
    RETURN removed;
END
$$;

REVOKE ALL ON policy.decision_log FROM PUBLIC;
GRANT SELECT, INSERT ON policy.decision_log TO mansati_app;
REVOKE ALL ON FUNCTION policy.decision_log_purge(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION policy.decision_log_purge(integer) TO mansati_app;

-- فحص صحة OPA في العامل (T-018i): حدث policy.engine_unavailable في سجل تدقيق كل مستأجر، مرة لكل
-- نافذة تعذّر. معرّفات المستأجرين فقط (نمط Q-19)؛ الكتابة نفسها تحت RLS في معاملة كل مستأجر.
CREATE FUNCTION policy.tenant_ids()
    RETURNS SETOF uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, identity
AS $$
    SELECT t.id FROM identity.tenants t ORDER BY t.id
$$;

REVOKE ALL ON FUNCTION policy.tenant_ids() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION policy.tenant_ids() TO mansati_app;
