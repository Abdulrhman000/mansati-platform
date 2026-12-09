-- 0011 (T-007c): حالة الرخصة على مستوى التثبيت (C11، DS-12.R001، DS-12.R002).
-- جدولان على مستوى التثبيت لا المستأجر، فلا RLS: الرخصة تخص التثبيت كله، ولا بيانات مستأجر فيها.
CREATE SCHEMA IF NOT EXISTS commercial;

-- صف واحد: معرّف التثبيت (تُربط به الرخصة)، و last_seen_at لمنع إرجاع الساعة، وآخر حالة مسجلة
-- (كي يُدقَّق كل انتقال مرة واحدة ولو تعددت العمليات).
CREATE TABLE commercial.installation (
    singleton       boolean     PRIMARY KEY DEFAULT true CHECK (singleton),
    installation_id uuid        NOT NULL DEFAULT gen_random_uuid(),
    last_seen_at    timestamptz,
    last_state      text        CHECK (last_state IN
                        ('active', 'grace', 'expired', 'clock_rollback', 'invalid')),
    created_at      timestamptz NOT NULL DEFAULT now()
);
INSERT INTO commercial.installation DEFAULT VALUES;

-- last_seen_at يتقدم ولا يتراجع، ولو بدور التطبيق.
CREATE FUNCTION commercial.installation_forward_only() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.last_seen_at IS NOT NULL
       AND (NEW.last_seen_at IS NULL OR NEW.last_seen_at < OLD.last_seen_at) THEN
        RAISE EXCEPTION 'commercial.installation.last_seen_at لا يتراجع';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER installation_forward_only
    BEFORE UPDATE ON commercial.installation
    FOR EACH ROW EXECUTE FUNCTION commercial.installation_forward_only();

-- الرخص المثبتة إلحاقاً (التجديد يضيف صفاً)؛ الحالية آخرها. الرمز يُتحقق منه عند كل قراءة.
CREATE TABLE commercial.licenses (
    seq          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    license_id   uuid        NOT NULL,
    tenant_id    uuid        NOT NULL,
    token        text        NOT NULL CHECK (length(token) BETWEEN 1 AND 16384),
    installed_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON SCHEMA commercial FROM PUBLIC;
GRANT USAGE ON SCHEMA commercial TO mansati_app;
REVOKE ALL ON ALL TABLES IN SCHEMA commercial FROM PUBLIC;
GRANT SELECT ON commercial.installation TO mansati_app;
GRANT UPDATE (last_seen_at, last_state) ON commercial.installation TO mansati_app;
GRANT SELECT, INSERT ON commercial.licenses TO mansati_app;
REVOKE ALL ON FUNCTION commercial.installation_forward_only() FROM PUBLIC;
