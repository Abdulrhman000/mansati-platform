-- 0003: MFA بـ TOTP، ورموز الاسترداد، والقفل التصاعدي، والجلسات (C1، T-006b).
-- كل جدول جديد بـ tenant_id وتحت RLS مثل 0002.

ALTER TABLE identity.users
    ADD COLUMN mfa_secret      text,
    ADD COLUMN mfa_enabled     boolean     NOT NULL DEFAULT false,
    ADD COLUMN mfa_last_step   bigint,
    ADD COLUMN failed_attempts integer     NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    ADD COLUMN locked_until    timestamptz,
    ADD CONSTRAINT users_mfa_enabled_has_secret CHECK (NOT mfa_enabled OR mfa_secret IS NOT NULL);

GRANT UPDATE (mfa_secret, mfa_enabled, mfa_last_step, failed_attempts, locked_until)
    ON identity.users TO mansati_app;

-- رموز الاسترداد: sha256 للرمز (عشوائي عالي الإنتروبيا)، ويُستهلك مرة واحدة (used_at).
CREATE TABLE identity.mfa_recovery_codes (
    tenant_id uuid        NOT NULL,
    user_id   uuid        NOT NULL,
    code_hash text        NOT NULL CHECK (code_hash ~ '^[a-f0-9]{64}$'),
    used_at   timestamptz,
    PRIMARY KEY (tenant_id, user_id, code_hash),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id)
);

-- الجلسة: رمز معتم عشوائي في cookie، ولا يُخزن إلا sha256 له. ومعه رمز CSRF مجزأ كذلك.
-- الحالات: enroll_pending (كلمة مرور صحيحة، يلزم تسجيل MFA)، mfa_pending (يلزم رمز MFA)، active.
CREATE TABLE identity.sessions (
    tenant_id      uuid        NOT NULL,
    id             uuid        NOT NULL,
    user_id        uuid        NOT NULL,
    token_hash     text        NOT NULL UNIQUE CHECK (token_hash ~ '^[a-f0-9]{64}$'),
    csrf_hash      text        NOT NULL CHECK (csrf_hash ~ '^[a-f0-9]{64}$'),
    state          text        NOT NULL CHECK (state IN ('enroll_pending', 'mfa_pending', 'active')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_seen_at   timestamptz NOT NULL DEFAULT now(),
    expires_at     timestamptz NOT NULL,
    revoked_at     timestamptz,
    revoked_reason text,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id)
);
CREATE INDEX sessions_user ON identity.sessions (tenant_id, user_id) WHERE revoked_at IS NULL;

ALTER TABLE identity.mfa_recovery_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.mfa_recovery_codes FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.mfa_recovery_codes
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

ALTER TABLE identity.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.sessions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.sessions
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON identity.mfa_recovery_codes, identity.sessions FROM PUBLIC;
GRANT SELECT, INSERT, DELETE ON identity.mfa_recovery_codes TO mansati_app;
GRANT UPDATE (used_at) ON identity.mfa_recovery_codes TO mansati_app;
GRANT SELECT, INSERT ON identity.sessions TO mansati_app;
GRANT UPDATE (token_hash, csrf_hash, state, last_seen_at, revoked_at, revoked_reason)
    ON identity.sessions TO mansati_app;

-- قبل معرفة المستأجر لا يمكن فتح tenant_scope. دالتان بصلاحية المالك (SECURITY DEFINER) تعيدان
-- معرّف المستأجر فقط، لمن يملك ما يثبت الحق فيه: الرمز المختصر للمستأجر عند الدخول، أو بصمة
-- رمز جلسة قائمة. كل ما بعدهما يجري داخل tenant_scope تحت RLS.
CREATE FUNCTION identity.tenant_by_slug(tenant_slug text) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, identity
AS $$
    SELECT id FROM identity.tenants WHERE slug = tenant_slug
$$;

CREATE FUNCTION identity.session_tenant(session_token_hash text) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, identity
AS $$
    SELECT tenant_id FROM identity.sessions
     WHERE token_hash = session_token_hash AND revoked_at IS NULL
$$;

REVOKE ALL ON FUNCTION identity.tenant_by_slug(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION identity.session_tenant(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity.tenant_by_slug(text) TO mansati_app;
GRANT EXECUTE ON FUNCTION identity.session_tenant(text) TO mansati_app;
