-- 0045 (T-101-cont3): صلاحية تعديل الهيكل على منحة إدارة (Q-298 البند 3؛ C2، C21؛ DS-02.R001).
--
-- عمود صريح بدل أن تحملها كل منحة نطاق إدارة. القيمة الافتراضية false للمنح القائمة والجديدة، فلا
-- منحة سابقة تحتفظ بتعديل الهيكل حتى يضيفه مدير النظام (POST /users/{id}/roles/structure).
-- القيد: على منحة إدارة وحدها، فلا تصير صلاحية على المستأجر كله.
ALTER TABLE identity.role_assignments
    ADD COLUMN manages_structure boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT role_assignments_structure_department
        CHECK (NOT manages_structure OR scope_kind = 'department');

GRANT UPDATE (manages_structure) ON identity.role_assignments TO mansati_app;
