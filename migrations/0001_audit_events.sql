-- 0001: سجل التدقيق الإلحاقي بسلسلة تجزئة (C10، T-005، DS-11.R013).
-- يُطبَّق مرة واحدة عبر app/shared/migrate.py بدور المالك، داخل معاملة واحدة.
-- تعريف التجزئة والـ canonical JSON موثق في app/audit/README.md، ومطابق لـ app/audit/chain.py.

CREATE SCHEMA IF NOT EXISTS audit;

-- دور المجموعة الذي تتصل عبره api و worker (بلا دخول). مستخدم الدخول يُنشأ في migrate.py
-- من APP_DB_USER ويُمنح عضوية هذا الدور فقط.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mansati_app') THEN
        CREATE ROLE mansati_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

CREATE TABLE audit.events (
    tenant_id   uuid        NOT NULL,
    seq         bigint      NOT NULL CHECK (seq >= 1),
    id          uuid        NOT NULL UNIQUE,
    occurred_at timestamptz NOT NULL,
    actor       jsonb       NOT NULL CHECK (jsonb_typeof(actor) = 'object'),
    action      text        NOT NULL,
    resource    jsonb       NOT NULL CHECK (jsonb_typeof(resource) = 'object'),
    outcome     text        NOT NULL CHECK (outcome IN ('success', 'denied', 'failure')),
    details     jsonb       NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details) = 'object'),
    prev_hash   text        NOT NULL CHECK (prev_hash ~ '^[a-f0-9]{64}$'),
    hash        text        NOT NULL CHECK (hash ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY (tenant_id, seq)
);

COMMENT ON TABLE audit.events IS
    'سجل تدقيق إلحاقي فقط: hash = sha256(prev_hash || canonical_json(الحدث دون hash))، و seq بلا فجوات لكل مستأجر.';

-- canonical JSON: مفاتيح مرتبة بنقاط الترميز (COLLATE "C" = ترتيب بايتات UTF-8)، بلا مسافات،
-- نصوص بتهريب JSON القياسي دون تهريب غير ASCII، وأعداد صحيحة فقط.
CREATE FUNCTION audit.canonical_json(value jsonb) RETURNS text
    LANGUAGE plpgsql IMMUTABLE STRICT
AS $$
DECLARE
    result text;
BEGIN
    CASE jsonb_typeof(value)
        WHEN 'object' THEN
            SELECT '{' || coalesce(string_agg(
                       to_json(e.key)::text || ':' || audit.canonical_json(e.value),
                       ',' ORDER BY e.key COLLATE "C"), '') || '}'
              INTO result
              FROM jsonb_each(value) AS e;
        WHEN 'array' THEN
            SELECT '[' || coalesce(string_agg(audit.canonical_json(a.value), ',' ORDER BY a.ord), '') || ']'
              INTO result
              FROM jsonb_array_elements(value) WITH ORDINALITY AS a(value, ord);
        WHEN 'string' THEN
            result := to_json(value #>> '{}')::text;
        WHEN 'number' THEN
            result := value::text;
            IF result !~ '^-?(0|[1-9][0-9]*)$' THEN
                RAISE EXCEPTION 'canonical JSON يقبل الأعداد الصحيحة فقط: %', result
                    USING ERRCODE = 'check_violation';
            END IF;
        ELSE
            result := value::text;  -- true / false / null
    END CASE;
    RETURN result;
END
$$;

-- الحدث دون hash بالصيغة التي تُجزَّأ (الحقول العشرة نفسها في app/audit/chain.py: HASHED_FIELDS).
CREATE FUNCTION audit.event_document(e audit.events) RETURNS jsonb
    LANGUAGE sql STABLE
AS $$
    SELECT jsonb_build_object(
        'seq', e.seq,
        'id', e.id,
        'tenant_id', e.tenant_id,
        'occurred_at', to_char(e.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
        'actor', e.actor,
        'action', e.action,
        'resource', e.resource,
        'outcome', e.outcome,
        'details', e.details,
        'prev_hash', e.prev_hash
    )
$$;

CREATE FUNCTION audit.event_hash(e audit.events) RETURNS text
    LANGUAGE sql STABLE
AS $$
    SELECT encode(sha256(convert_to(e.prev_hash || audit.canonical_json(audit.event_document(e)), 'UTF8')), 'hex')
$$;

-- مفتاح القفل الاستشاري لسلسلة مستأجر واحد (ترتيب الكتابة).
CREATE FUNCTION audit.chain_lock_key(tenant uuid) RETURNS bigint
    LANGUAGE sql IMMUTABLE STRICT
AS $$
    SELECT hashtextextended('mansati.audit.events:' || tenant::text, 0)
$$;

-- كل INSERT، من الواجهة أو خارجها، يجب أن يمدّ السلسلة بالضبط: seq التالي، و prev_hash آخر hash،
-- و hash صحيح. القفل الاستشاري يرتّب الكتاب المتزامنين على المستأجر نفسه.
CREATE FUNCTION audit.events_check_insert() RETURNS trigger
    LANGUAGE plpgsql
AS $$
DECLARE
    last_seq  bigint;
    last_hash text;
BEGIN
    PERFORM pg_advisory_xact_lock(audit.chain_lock_key(NEW.tenant_id));
    SELECT seq, hash INTO last_seq, last_hash
      FROM audit.events
     WHERE tenant_id = NEW.tenant_id
     ORDER BY seq DESC
     LIMIT 1;
    IF NEW.seq IS DISTINCT FROM coalesce(last_seq, 0) + 1 THEN
        RAISE EXCEPTION 'سجل التدقيق: seq % غير متتالٍ (المتوقع %)', NEW.seq, coalesce(last_seq, 0) + 1
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.prev_hash IS DISTINCT FROM coalesce(last_hash, repeat('0', 64)) THEN
        RAISE EXCEPTION 'سجل التدقيق: prev_hash لا يطابق آخر حدث للمستأجر'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.hash IS DISTINCT FROM audit.event_hash(NEW) THEN
        RAISE EXCEPTION 'سجل التدقيق: hash غير صحيح للحدث %', NEW.seq
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE FUNCTION audit.events_reject_mutation() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'سجل التدقيق إلحاقي فقط: % ممنوع على audit.events', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END
$$;

CREATE TRIGGER events_check_insert
    BEFORE INSERT ON audit.events
    FOR EACH ROW EXECUTE FUNCTION audit.events_check_insert();

CREATE TRIGGER events_reject_update_delete
    BEFORE UPDATE OR DELETE ON audit.events
    FOR EACH ROW EXECUTE FUNCTION audit.events_reject_mutation();

CREATE TRIGGER events_reject_truncate
    BEFORE TRUNCATE ON audit.events
    FOR EACH STATEMENT EXECUTE FUNCTION audit.events_reject_mutation();

-- الصلاحيات: دور التطبيق يقرأ ويُلحق فقط. لا UPDATE ولا DELETE ولا TRUNCATE ولا تعديل بنية.
REVOKE ALL ON SCHEMA audit FROM PUBLIC;
GRANT USAGE ON SCHEMA audit TO mansati_app;

REVOKE ALL ON TABLE audit.events FROM PUBLIC;
GRANT SELECT, INSERT ON TABLE audit.events TO mansati_app;

REVOKE ALL ON FUNCTION audit.canonical_json(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.event_document(audit.events) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.event_hash(audit.events) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.chain_lock_key(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.events_check_insert() FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.events_reject_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.canonical_json(jsonb) TO mansati_app;
GRANT EXECUTE ON FUNCTION audit.event_document(audit.events) TO mansati_app;
GRANT EXECUTE ON FUNCTION audit.event_hash(audit.events) TO mansati_app;
GRANT EXECUTE ON FUNCTION audit.chain_lock_key(uuid) TO mansati_app;
