-- 0030 (T-102b): الاختصاصات، وأدلة الإجراءات (SOP) وخطواتها، و RACI لكل خطوة، و task_class
-- (C2، S6؛ DS-02.R001 البنود 2 إلى 4، DS-02.R002، DS-02.R008).
--   - mandates: الاختصاص المعتمد لوحدة (organization-unit.mandates: الرمز والنص).
--   - sops: دليل إجراء برقمه (organization-unit.sop_refs)، لوحدة، وبوظيفة مالكة اختيارية.
--   - sop_steps: خطوة برقمها داخل الإجراء، باختصاص سارٍ إلزاماً ("لا خطوة دون رقم إجراء SOP
--     واختصاص تنظيمي سارٍ") وتصنيف task_class: scheduled أو approval_gated.
--   - raci_assignments: R و A و C و I لكل خطوة، صاحبها وظيفة (الوكيل يُسكَّن دوراً رقمياً في الهيكل،
--     DS-02.R002). اكتمال المصفوفة يفحصه المستورد (app/organization/duties.py) قبل أي كتابة.
--     needs_review: الهيكل تغيّر تحت الصف (DS-02.R001 البند 4)؛ يُمسح بإعادة استيراد RACI الخطوة.
--
-- كـ 0028: مفاتيح مركبة مؤجلة داخل المستأجر، و RLS، ولا حذف لعقدة. الاستثناء الوحيد: صفوف RACI
-- لخطوة يعاد استيراد مصفوفتها تُستبدل كاملة (لا شيء يشير إلى صف RACI).

CREATE TABLE organization.mandates (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    code           text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    unit_id        uuid        NOT NULL,
    text_ar        text        NOT NULL CHECK (length(text_ar) BETWEEN 1 AND 2000),
    source_file_id uuid,
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX mandates_unit ON organization.mandates (tenant_id, unit_id);

CREATE TABLE organization.sops (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    id                uuid        NOT NULL,
    code              text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    title_ar          text        NOT NULL CHECK (length(title_ar) BETWEEN 1 AND 200),
    unit_id           uuid        NOT NULL,
    owner_position_id uuid,
    source_file_id    uuid,
    created_at        timestamptz NOT NULL,
    updated_at        timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (tenant_id, owner_position_id) REFERENCES organization.positions (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX sops_unit ON organization.sops (tenant_id, unit_id);

CREATE TABLE organization.sop_steps (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    sop_id         uuid        NOT NULL,
    step_no        integer     NOT NULL CHECK (step_no BETWEEN 1 AND 999),
    title_ar       text        NOT NULL CHECK (length(title_ar) BETWEEN 1 AND 200),
    mandate_id     uuid        NOT NULL,
    task_class     text        NOT NULL CHECK (task_class IN ('scheduled', 'approval_gated')),
    source_file_id uuid,
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, sop_id, step_no),
    FOREIGN KEY (tenant_id, sop_id) REFERENCES organization.sops (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (tenant_id, mandate_id) REFERENCES organization.mandates (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE organization.raci_assignments (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    step_id        uuid        NOT NULL,
    role           text        NOT NULL CHECK (role IN ('R', 'A', 'C', 'I')),
    position_id    uuid        NOT NULL,
    needs_review   boolean     NOT NULL DEFAULT false,
    review_reason  text        CHECK (review_reason ~ '^[a-z][a-z_]{0,39}$'),
    review_since   timestamptz,
    source_file_id uuid,
    created_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, step_id, role, position_id),
    FOREIGN KEY (tenant_id, step_id) REFERENCES organization.sop_steps (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (tenant_id, position_id) REFERENCES organization.positions (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK (needs_review = (review_reason IS NOT NULL)),
    CHECK (needs_review = (review_since IS NOT NULL))
);
CREATE INDEX raci_position ON organization.raci_assignments (tenant_id, position_id);

COMMENT ON TABLE organization.mandates IS 'اختصاص معتمد لوحدة (C2 mandate).';
COMMENT ON TABLE organization.sops IS 'دليل إجراء تشغيلي (SOP) برقمه، لوحدة.';
COMMENT ON TABLE organization.sop_steps IS 'خطوة SOP باختصاصها وتصنيفها task_class.';
COMMENT ON TABLE organization.raci_assignments IS 'R/A/C/I لخطوة SOP، وعلم المراجعة بعد تغيّر الهيكل.';

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['mandates', 'sops', 'sop_steps', 'raci_assignments'] LOOP
        EXECUTE format('ALTER TABLE organization.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE organization.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON organization.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON organization.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON organization.%I TO mansati_app', t);
    END LOOP;
END
$$;

GRANT UPDATE (unit_id, text_ar, source_file_id, updated_at) ON organization.mandates TO mansati_app;
GRANT UPDATE (title_ar, unit_id, owner_position_id, source_file_id, updated_at)
    ON organization.sops TO mansati_app;
GRANT UPDATE (title_ar, mandate_id, task_class, source_file_id, updated_at)
    ON organization.sop_steps TO mansati_app;
GRANT UPDATE (needs_review, review_reason, review_since) ON organization.raci_assignments
    TO mansati_app;
GRANT DELETE ON organization.raci_assignments TO mansati_app;
