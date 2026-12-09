-- 0004: الدعوات (Q-17، T-006c). كل مستخدم جديد يُنشأ بلا كلمة مرور، ومعه دعوة لمرة واحدة يعيّن بها
-- كلمة المرور و MFA معاً. لا يُخزن إلا sha256 للرمز، والمدة من config/ (identity.invitation.ttl).

ALTER TABLE identity.users ALTER COLUMN password_hash DROP NOT NULL;

CREATE TABLE identity.invitations (
    tenant_id  uuid        NOT NULL,
    id         uuid        NOT NULL,
    user_id    uuid        NOT NULL,
    token_hash text        NOT NULL UNIQUE CHECK (token_hash ~ '^[a-f0-9]{64}$'),
    created_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    used_at    timestamptz,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id)
);

ALTER TABLE identity.invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.invitations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.invitations
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON identity.invitations FROM PUBLIC;
GRANT SELECT, INSERT ON identity.invitations TO mansati_app;
GRANT UPDATE (used_at) ON identity.invitations TO mansati_app;

-- مثل session_tenant (0003): يعيد معرّف المستأجر فقط لمن يملك رمز دعوة لم تُستخدم.
CREATE FUNCTION identity.invitation_tenant(invitation_token_hash text) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, identity
AS $$
    SELECT tenant_id FROM identity.invitations
     WHERE token_hash = invitation_token_hash AND used_at IS NULL
$$;
REVOKE ALL ON FUNCTION identity.invitation_tenant(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity.invitation_tenant(text) TO mansati_app;
