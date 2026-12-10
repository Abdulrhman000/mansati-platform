-- 0020 (T-014b): لوحة مفاتيح القدرات لكل مستأجر (C15، G-04، DS-09.R011، DS-12.R014). تحت RLS مثل 0002.
-- الصف يقيّد القدرة ضمن حدود الباقة والرخصة (يتحقق منها التطبيق): التفعيل، ونمطه، وسقف توكنزها
-- الشهري، وقاعدة العتبة. غياب الصف = نمط الرخصة، مفعّلة، بسقف الباقة. لا حذف: التعطيل enabled = false.
CREATE SCHEMA IF NOT EXISTS policy;

CREATE TABLE policy.capability_settings (
    tenant_id           uuid        NOT NULL REFERENCES identity.tenants (id),
    name                text        NOT NULL CHECK (name ~ '^[a-z][a-z0-9_.]{2,80}$'),
    enabled             boolean     NOT NULL,
    activation          text        NOT NULL
                        CHECK (activation IN ('always', 'on_demand', 'scheduled', 'threshold')),
    monthly_token_cap   bigint      CHECK (monthly_token_cap IS NULL OR monthly_token_cap >= 0),
    threshold_metric    text        CHECK (threshold_metric ~ '^[a-z][a-z0-9_.]{2,80}$'),
    threshold_direction text        CHECK (threshold_direction IN ('above', 'below')),
    threshold_value     numeric,
    updated_by          uuid        NOT NULL,
    updated_at          timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, name),
    CHECK ((activation = 'threshold') = (threshold_metric IS NOT NULL)),
    CHECK ((threshold_metric IS NULL) = (threshold_direction IS NULL)
           AND (threshold_metric IS NULL) = (threshold_value IS NULL))
);

ALTER TABLE policy.capability_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE policy.capability_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON policy.capability_settings
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON SCHEMA policy FROM PUBLIC;
GRANT USAGE ON SCHEMA policy TO mansati_app;
REVOKE ALL ON policy.capability_settings FROM PUBLIC;
GRANT SELECT, INSERT ON policy.capability_settings TO mansati_app;
GRANT UPDATE (enabled, activation, monthly_token_cap, threshold_metric, threshold_direction,
              threshold_value, updated_by, updated_at) ON policy.capability_settings TO mansati_app;
