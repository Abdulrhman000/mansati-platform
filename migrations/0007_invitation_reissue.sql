-- 0007 (T-022): إعادة إصدار الدعوة (Q-23)، ورمز إعادة تسجيل MFA (Q-24) بآلية الدعوة نفسها بغرض
-- 'mfa_reset'. إصدار رمز جديد يبطل كل رمز سابق للمستخدم لم يُستخدم (revoked_at).
ALTER TABLE identity.invitations
    ADD COLUMN purpose    text NOT NULL DEFAULT 'invitation'
        CHECK (purpose IN ('invitation', 'mfa_reset')),
    ADD COLUMN revoked_at timestamptz;

GRANT UPDATE (revoked_at) ON identity.invitations TO mansati_app;

-- كما في 0004، ولا يعيد مستأجر رمز مبطل.
CREATE OR REPLACE FUNCTION identity.invitation_tenant(invitation_token_hash text) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, identity
AS $$
    SELECT tenant_id FROM identity.invitations
     WHERE token_hash = invitation_token_hash AND used_at IS NULL AND revoked_at IS NULL
$$;
