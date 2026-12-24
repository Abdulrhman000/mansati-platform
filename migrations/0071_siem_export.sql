-- 0071 (T-210، CR-003): تصدير أحداث التدقيق إلى SIEM الجهة (C10، C13؛ DS-11.R013).
--   - audit.siem_destinations: وجهة الجهة بنسخ. يعتمدها غير من حررها: الوجهة تستقبل السجل كاملاً.
--   - audit.siem_state: موضع التصدير وحال القاطع. الطابور هو السلسلة نفسها، فلا نسخة ثانية منها.
-- القاعدة تفرض مع الخدمة: لا تصدير إلى نسخة غير معتمدة، والموضع لا يرجع إلا بجيل جديد.

CREATE TABLE audit.siem_destinations (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    id                 uuid        NOT NULL,
    version            integer     NOT NULL CHECK (version >= 1),
    status             text        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
    host               text        NOT NULL CHECK (length(host) BETWEEN 1 AND 253),
    port               integer     NOT NULL CHECK (port BETWEEN 1 AND 65535),
    trust_anchors      text        NOT NULL CHECK (length(trust_anchors) BETWEEN 1 AND 100000),
    client_certificate text        CHECK (length(client_certificate) BETWEEN 1 AND 100000),
    -- نسخة الصيغة (1) + nonce (12) + الوسم (16) على الأقل (0014)
    client_key_enc     bytea       CHECK (length(client_key_enc) >= 29),
    confirm_close      boolean     NOT NULL,
    replay             boolean     NOT NULL,
    content_sha256     text        NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    editors            uuid[]      NOT NULL CHECK (cardinality(editors) >= 1),
    updated_at         timestamptz NOT NULL,
    approved_by        uuid,
    approved_at        timestamptz,
    PRIMARY KEY (tenant_id, version),
    UNIQUE (id),
    CHECK ((client_certificate IS NULL) = (client_key_enc IS NULL)),
    CHECK (num_nonnulls(approved_by, approved_at) = CASE status WHEN 'approved' THEN 2 ELSE 0 END),
    CHECK (approved_by IS NULL OR approved_by <> ALL (editors))
);
CREATE UNIQUE INDEX siem_destination_one_draft ON audit.siem_destinations (tenant_id)
    WHERE status = 'draft';

CREATE TABLE audit.siem_state (
    tenant_id           uuid        PRIMARY KEY REFERENCES identity.tenants (id),
    version             integer     NOT NULL,
    enabled             boolean     NOT NULL,
    epoch               bigint      NOT NULL DEFAULT 1 CHECK (epoch >= 1),
    position            bigint      NOT NULL CHECK (position >= 0),
    attempt_no          bigint      NOT NULL DEFAULT 0 CHECK (attempt_no >= 0),
    failures            integer     NOT NULL DEFAULT 0 CHECK (failures >= 0),
    circuit_open        boolean     NOT NULL DEFAULT false,
    next_attempt_at     timestamptz,
    failing_since       timestamptz,
    failure_reported_at timestamptz,
    last_delivered_at   timestamptz,
    last_error_code     text        CHECK (last_error_code ~ '^[a-z_]{1,50}$'),
    last_error_at       timestamptz,
    unreported_from     bigint,
    unreported_count    bigint      NOT NULL DEFAULT 0 CHECK (unreported_count >= 0),
    unreported_failures bigint      NOT NULL DEFAULT 0 CHECK (unreported_failures >= 0),
    reported_at         timestamptz,
    FOREIGN KEY (tenant_id, version) REFERENCES audit.siem_destinations (tenant_id, version)
);

COMMENT ON TABLE audit.siem_destinations IS
    'وجهة SIEM للجهة بنسخ (CR-003)؛ لا اتصال قبل اعتماد نسخة، والمعتمدة لا تتغير.';
COMMENT ON COLUMN audit.siem_destinations.client_key_enc IS
    'مفتاح شهادة العميل مشفراً بمفتاح بيانات المستأجر؛ لا يعاد ولا يُسجل.';
COMMENT ON COLUMN audit.siem_destinations.confirm_close IS
    'لا يتقدم الموضع إلا إن أغلق المستقبل جلسة TLS إغلاقاً صحيحاً بعد آخر رسالة.';
COMMENT ON TABLE audit.siem_state IS
    'موضع آخر حدث أُرسل في سلسلة المستأجر، وحال القاطع، وما لم يُسجل بعد في التدقيق.';
COMMENT ON COLUMN audit.siem_state.epoch IS 'جيل الموضع: يزيد مع كل اعتماد، فلا تقدّم مهمة قديمة موضعاً جديداً.';

CREATE FUNCTION audit.siem_destination_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'a destination starts as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR OLD.status = 'approved' THEN
        RAISE EXCEPTION 'an approved destination does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.version) IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.version)
            OR NOT OLD.editors <@ NEW.editors THEN
        RAISE EXCEPTION 'the destination identity and its editors do not change'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'approved' AND
            (OLD.host, OLD.port, OLD.trust_anchors, OLD.client_certificate, OLD.client_key_enc,
             OLD.confirm_close, OLD.replay, OLD.content_sha256, OLD.editors)
            IS DISTINCT FROM
            (NEW.host, NEW.port, NEW.trust_anchors, NEW.client_certificate, NEW.client_key_enc,
             NEW.confirm_close, NEW.replay, NEW.content_sha256, NEW.editors) THEN
        RAISE EXCEPTION 'an approval does not carry an edit' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER siem_destination_guard BEFORE INSERT OR UPDATE OR DELETE ON audit.siem_destinations
    FOR EACH ROW EXECUTE FUNCTION audit.siem_destination_guard();

CREATE FUNCTION audit.siem_state_guard() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM audit.siem_destinations d WHERE d.tenant_id = NEW.tenant_id
                      AND d.version = NEW.version AND d.status = 'approved') THEN
        RAISE EXCEPTION 'the export needs an approved destination' USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'UPDATE' AND (NEW.epoch < OLD.epoch
            OR (NEW.epoch = OLD.epoch
                AND (NEW.position < OLD.position OR NEW.version <> OLD.version))) THEN
        RAISE EXCEPTION 'the export position goes back only with a new epoch'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER siem_state_guard BEFORE INSERT OR UPDATE ON audit.siem_state
    FOR EACH ROW EXECUTE FUNCTION audit.siem_state_guard();

ALTER TABLE audit.siem_destinations ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.siem_destinations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.siem_destinations
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
ALTER TABLE audit.siem_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.siem_state FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.siem_state
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- من له عمل الآن (معرّفات وحدها، كـ jobs_claim): حدث ينتظر، أو تقرير تسليم حان. حدثا التصدير
-- نفسه (p_own) لا يطلقان إرسالاً، وإلا ولّد كل إرسال إرسالاً.
CREATE FUNCTION audit.siem_due(
    p_now timestamptz, p_report_before timestamptz, p_own text[], p_limit integer
) RETURNS TABLE (tenant_id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, audit
AS $$
    SELECT s.tenant_id FROM audit.siem_state s
     WHERE s.enabled AND (s.next_attempt_at IS NULL OR s.next_attempt_at <= p_now)
       AND (EXISTS (SELECT 1 FROM audit.events e
                     WHERE e.tenant_id = s.tenant_id AND e.seq > s.position
                       AND e.action <> ALL (p_own))
            OR (s.unreported_count > 0
                AND (s.reported_at IS NULL OR s.reported_at <= p_report_before)))
     ORDER BY s.next_attempt_at NULLS FIRST, s.tenant_id
     LIMIT p_limit
$$;

REVOKE ALL ON audit.siem_destinations, audit.siem_state FROM PUBLIC;
GRANT SELECT, INSERT ON audit.siem_destinations, audit.siem_state TO mansati_app;
GRANT UPDATE (status, host, port, trust_anchors, client_certificate, client_key_enc, confirm_close,
              replay, content_sha256, editors, updated_at, approved_by, approved_at)
    ON audit.siem_destinations TO mansati_app;
GRANT UPDATE (version, enabled, epoch, position, attempt_no, failures, circuit_open,
              next_attempt_at, failing_since, failure_reported_at, last_delivered_at,
              last_error_code, last_error_at, unreported_from, unreported_count,
              unreported_failures, reported_at) ON audit.siem_state TO mansati_app;
REVOKE ALL ON FUNCTION audit.siem_due(timestamptz, timestamptz, text[], integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.siem_due(timestamptz, timestamptz, text[], integer) TO mansati_app;
