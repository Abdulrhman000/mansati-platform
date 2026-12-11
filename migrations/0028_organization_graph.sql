-- 0028 (T-101a): الرسم المؤسسي (C2، S6؛ organization-unit 1.1.0؛ DS-02.R008، DS-02.R001).
-- العقد: قطاع ← إدارة ← قسم (units)، ثم وظيفة (positions)، ثم شخص (people). والحواف:
--   - تسلسل الوحدات: units.parent_id.
--   - خط الرفع الإداري (reports_to): positions.reports_to_id.
--   - العضوية: positions.unit_id (الوظيفة في وحدتها)، و people.position_id (الشخص في وظيفته).
--   - الاعتماد والتزويد بين الوحدات (depends_on و provides_to، 02 C2): unit_links.
--
-- **داخل المستأجر:** كل مفتاح أجنبي مركب (tenant_id, id)، فلا تشير حافة إلى عقدة مستأجر آخر ولو
-- تجاوز الكود فحصه. المفاتيح مؤجلة إلى نهاية المعاملة: الاستيراد يكتب الدفعة كلها ثم تُفحص.
-- **لا دورات:** المستورد يرفض الدورة في الوحدات وخطوط الرفع (app/organization/graph.py) تحت قفل
-- استشاري لكل مستأجر؛ والقيود هنا تمنع الإشارة إلى النفس.
-- **لا حذف:** الاستيراد إضافة وتحديث بالرمز؛ دور التطبيق بلا DELETE، فلا تختفي عقدة يشير إليها
-- غيرها (RACI في T-102، وتسكين الوكلاء).
-- **source_file_id:** آخر ملف مستورد غيّر الصف (integration.imported_files)، مرجع منشأ لا مفتاح
-- أجنبي بين السياقين.

CREATE SCHEMA IF NOT EXISTS organization;

CREATE TABLE organization.units (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    code           text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    name_ar        text        NOT NULL CHECK (length(name_ar) BETWEEN 1 AND 200),
    name_en        text        CHECK (length(name_en) <= 200),
    level          text        NOT NULL CHECK (level IN ('sector', 'department', 'section')),
    parent_id      uuid,
    source_file_id uuid,
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, parent_id) REFERENCES organization.units (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    -- organization-unit: parent_id "null للقطاع فقط".
    CHECK ((parent_id IS NULL) = (level = 'sector')),
    CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE INDEX units_parent ON organization.units (tenant_id, parent_id);

CREATE TABLE organization.positions (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    id             uuid        NOT NULL,
    code           text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    title_ar       text        NOT NULL CHECK (length(title_ar) BETWEEN 1 AND 200),
    title_en       text        CHECK (length(title_en) <= 200),
    unit_id        uuid        NOT NULL,
    reports_to_id  uuid,
    source_file_id uuid,
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (tenant_id, reports_to_id) REFERENCES organization.positions (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK (reports_to_id IS NULL OR reports_to_id <> id)
);
CREATE INDEX positions_unit ON organization.positions (tenant_id, unit_id);
CREATE INDEX positions_reports_to ON organization.positions (tenant_id, reports_to_id);

-- person_profile (02 C2): الموقع والدور، ومستوى القيادة لاختيار السجل (C26). الاسم بيانات شخصية
-- صريحة كـ identity.users.display_name؛ لا بريد ولا هوية وطنية هنا.
CREATE TABLE organization.people (
    tenant_id        uuid        NOT NULL REFERENCES identity.tenants (id),
    id               uuid        NOT NULL,
    code             text        NOT NULL CHECK (code ~ '^[A-Za-z0-9._-]{1,40}$'),
    name_ar          text        NOT NULL CHECK (length(name_ar) BETWEEN 1 AND 200),
    name_en          text        CHECK (length(name_en) <= 200),
    position_id      uuid,
    leadership_level text
        CHECK (leadership_level IN ('top_leadership', 'department_head', 'executive_staff')),
    source_file_id   uuid,
    created_at       timestamptz NOT NULL,
    updated_at       timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, code),
    FOREIGN KEY (tenant_id, position_id) REFERENCES organization.positions (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX people_position ON organization.people (tenant_id, position_id);

CREATE TABLE organization.unit_links (
    tenant_id      uuid        NOT NULL REFERENCES identity.tenants (id),
    from_unit_id   uuid        NOT NULL,
    kind           text        NOT NULL CHECK (kind IN ('depends_on', 'provides_to')),
    to_unit_id     uuid        NOT NULL,
    source_file_id uuid,
    created_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, from_unit_id, kind, to_unit_id),
    FOREIGN KEY (tenant_id, from_unit_id) REFERENCES organization.units (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (tenant_id, to_unit_id) REFERENCES organization.units (tenant_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK (from_unit_id <> to_unit_id)
);

COMMENT ON TABLE organization.units IS 'وحدة تنظيمية (C2، organization-unit): قطاع أو إدارة أو قسم.';
COMMENT ON TABLE organization.positions IS 'وظيفة في وحدة، وخط رفعها الإداري (reports_to).';
COMMENT ON TABLE organization.people IS 'ملف الشخص (person_profile): وظيفته ومستواه القيادي.';
COMMENT ON TABLE organization.unit_links IS 'حافة بين وحدتين: depends_on أو provides_to (02 C2).';

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['units', 'positions', 'people', 'unit_links'] LOOP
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

GRANT USAGE ON SCHEMA organization TO mansati_app;
GRANT UPDATE (name_ar, name_en, level, parent_id, source_file_id, updated_at)
    ON organization.units TO mansati_app;
GRANT UPDATE (title_ar, title_en, unit_id, reports_to_id, source_file_id, updated_at)
    ON organization.positions TO mansati_app;
GRANT UPDATE (name_ar, name_en, position_id, leadership_level, source_file_id, updated_at)
    ON organization.people TO mansati_app;
