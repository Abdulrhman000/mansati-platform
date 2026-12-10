-- 0019 (T-013a): عمود الأحداث S5 (C18، DS-10.R003، DS-10.R007، DS-02.R005، DS-03.R025).
-- Outbox في معاملة الكتابة نفسها، ومستهلكات بمؤشر، وصندوق وارد لمنع الأثر المزدوج. لا وسيط رسائل
-- (CLAUDE.md §2): التوصيل مهام في طابور C13 (audit.jobs) بحجزه وإيجاره وتراجعه (app/audit/events/).
--
-- **الترتيب:** seq لكل مستأجر متتالٍ يُخصَّص تحت قفل سلسلة التدقيق نفسه (audit.chain_lock_key)،
-- والقفل باقٍ حتى نهاية المعاملة، فترتيب seq هو ترتيب الإثبات: لا يظهر الحدث n+1 قبل أن يُثبَّت n.
-- قفل واحد مشترك مع audit.events يمنع الجمود بين النشر وكتابة التدقيق في المعاملة نفسها.
-- **الحمولة مشفرة** بمفتاح بيانات المستأجر (DS-10.R031، Q-69)؛ الغلاف (النوع والتجميع والفاعل) صريح
-- للتوجيه والترتيب، ولا يحمل إلا معرّفات.

CREATE TABLE audit.domain_events (
    tenant_id      uuid        NOT NULL,
    seq            bigint      NOT NULL CHECK (seq >= 1),
    id             uuid        NOT NULL,
    event_type     text        NOT NULL CHECK (event_type ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    schema_version integer     NOT NULL CHECK (schema_version >= 1),
    aggregate_type text        NOT NULL CHECK (aggregate_type ~ '^[a-z][a-z0-9_]{0,49}$'),
    aggregate_id   text        NOT NULL CHECK (aggregate_id ~ '^[A-Za-z0-9_.:-]{1,100}$'),
    actor_type     text        NOT NULL CHECK (actor_type IN ('user', 'system', 'job', 'agent')),
    actor_id       text        NOT NULL CHECK (length(actor_id) BETWEEN 1 AND 200),
    causation_id   uuid,
    occurred_at    timestamptz NOT NULL,
    -- نسخة الصيغة (1) + nonce (12) + الوسم (16) على الأقل (0014)
    payload_enc    bytea       NOT NULL CHECK (length(payload_enc) >= 29),
    PRIMARY KEY (tenant_id, seq),
    UNIQUE (id)
);
CREATE INDEX domain_events_type_seq ON audit.domain_events (tenant_id, event_type, seq);

COMMENT ON TABLE audit.domain_events IS
    'Outbox عمود الأحداث (C18، S5): حدث لكل تغيير مهم، يُكتب في معاملة التغيير؛ لا تعديل ولا حذف.';

-- موضع كل مشترك في تيار المستأجر: آخر seq عالجه. يتقدم في معاملة المعالج نفسها.
CREATE TABLE audit.event_cursors (
    tenant_id  uuid        NOT NULL,
    subscriber text        NOT NULL CHECK (subscriber ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    position   bigint      NOT NULL DEFAULT 0 CHECK (position >= 0),
    updated_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, subscriber)
);

-- صندوق الوارد: حدث واحد يُعالَج مرة لكل مشترك (idempotency بمعرّف الحدث، DS-10.R010).
CREATE TABLE audit.event_inbox (
    tenant_id  uuid        NOT NULL,
    subscriber text        NOT NULL,
    event_id   uuid        NOT NULL REFERENCES audit.domain_events (id),
    seq        bigint      NOT NULL,
    handled_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, subscriber, event_id)
);

ALTER TABLE audit.domain_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.domain_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.domain_events
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

ALTER TABLE audit.event_cursors ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.event_cursors FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.event_cursors
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

ALTER TABLE audit.event_inbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.event_inbox FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit.event_inbox
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- المستأجرون الذين لديهم أحداث من الأنواع المطلوبة بعد موضع المشترك (معرّفات وأرقام فقط، كـ
-- jobs_claim): الموزع لا يعرف المستأجر قبلها. القراءة والتوصيل بعدها تحت RLS.
CREATE FUNCTION audit.domain_events_pending(p_subscriber text, p_types text[], p_limit integer)
    RETURNS TABLE (tenant_id uuid, cursor_position bigint, head_seq bigint)
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, audit
AS $$
    SELECT e.tenant_id, coalesce(c.position, 0), max(e.seq)
      FROM audit.domain_events e
      LEFT JOIN audit.event_cursors c
        ON c.tenant_id = e.tenant_id AND c.subscriber = p_subscriber
     WHERE e.event_type = ANY (p_types) AND e.seq > coalesce(c.position, 0)
     GROUP BY e.tenant_id, c.position
     ORDER BY e.tenant_id
     LIMIT p_limit
$$;

-- لا تعديل ولا حذف للأحداث ولا للوارد؛ المؤشر يتقدم فقط. التنظيف مع الاحتفاظ (C12).
REVOKE ALL ON audit.domain_events, audit.event_cursors, audit.event_inbox FROM PUBLIC;
GRANT SELECT, INSERT ON audit.domain_events TO mansati_app;
GRANT SELECT, INSERT ON audit.event_cursors TO mansati_app;
GRANT UPDATE (position, updated_at) ON audit.event_cursors TO mansati_app;
GRANT SELECT, INSERT ON audit.event_inbox TO mansati_app;
REVOKE ALL ON FUNCTION audit.domain_events_pending(text, text[], integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.domain_events_pending(text, text[], integer) TO mansati_app;
