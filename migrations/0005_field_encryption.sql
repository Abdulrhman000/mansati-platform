-- 0005: التشفير على مستوى الحقل بالمغلف (T-021، DS-11.R010، DS-11.R011).
--
-- مفتاح بيانات واحد لكل مستأجر (AES-256)، لا يُخزن إلا مغلفاً بالمفتاح الرئيسي من مزود المفاتيح
-- (app/shared/crypto.py). master_key_id يحدد نسخة المفتاح الرئيسي التي غلفته، فيعيد أمر التدوير
-- تغليف ما سواها ويبقى القديم مقروءاً حتى ذلك (app/shared/keyring.py).
CREATE TABLE identity.tenant_data_keys (
    tenant_id     uuid        PRIMARY KEY REFERENCES identity.tenants (id),
    master_key_id text        NOT NULL CHECK (length(master_key_id) BETWEEN 1 AND 200),
    wrapped_key   bytea       NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    rotated_at    timestamptz
);

ALTER TABLE identity.tenant_data_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.tenant_data_keys FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.tenant_data_keys
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- التطبيق ينشئ مفتاح المستأجر عند أول حاجة ولا يعدله؛ التدوير بدور المالك وحده.
REVOKE ALL ON identity.tenant_data_keys FROM PUBLIC;
GRANT SELECT, INSERT ON identity.tenant_data_keys TO mansati_app;

-- سر TOTP مشفراً (AES-256-GCM): نسخة الصيغة ثم nonce ثم النص المشفر والوسم.
-- خطوة البيانات بعد هذه الهجرة تشفر الأسرار القائمة، و 0006 يحذف العمود الصريح.
ALTER TABLE identity.users ADD COLUMN mfa_secret_enc bytea;
GRANT UPDATE (mfa_secret_enc) ON identity.users TO mansati_app;
