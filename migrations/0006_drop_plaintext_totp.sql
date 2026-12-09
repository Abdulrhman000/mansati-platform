-- 0006: حذف سر TOTP الصريح (T-021، Q-16). يسبقه في المعاملة نفسها تشفير الأسرار القائمة
-- (خطوة البيانات 0005 في app/shared/migrate.py). أي سر صريح لم يُشفَّر يُفشل الهجرة كلها.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM identity.users WHERE mfa_secret IS NOT NULL AND mfa_secret_enc IS NULL) THEN
        RAISE EXCEPTION 'سر TOTP صريح لم يُشفَّر؛ لا حذف للعمود';
    END IF;
END
$$;

ALTER TABLE identity.users DROP CONSTRAINT users_mfa_enabled_has_secret;
ALTER TABLE identity.users DROP COLUMN mfa_secret;
ALTER TABLE identity.users
    ADD CONSTRAINT users_mfa_enabled_has_secret CHECK (NOT mfa_enabled OR mfa_secret_enc IS NOT NULL);
