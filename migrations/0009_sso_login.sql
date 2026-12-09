-- 0009 (T-019a): دخول OIDC. كل جدول تحت RLS مثل 0002.

-- ربط هوية المزود بمستخدم قائم (لا إنشاء تلقائي، Q-17): مرة بالبريد الموثق، ثم بـ (المزود، sub) وحده.
-- المستخدم يرتبط بهوية واحدة لكل مزود، فلا يُربط sub ثانٍ بالبريد نفسه.
CREATE TABLE identity.sso_identities (
    tenant_id   uuid        NOT NULL,
    provider_id uuid        NOT NULL,
    subject     text        NOT NULL CHECK (length(subject) BETWEEN 1 AND 255),
    user_id     uuid        NOT NULL,
    linked_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, provider_id, subject),
    UNIQUE (tenant_id, provider_id, user_id),
    FOREIGN KEY (tenant_id, provider_id) REFERENCES identity.sso_providers (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES identity.users (tenant_id, id)
);

-- طلب دخول معلق: لا يُخزن إلا sha256 لـ state و nonce ورمز ربط المتصفح، ومحقق PKCE مشفر
-- (T-021). يُستهلك مرة واحدة (used_at) ولو فشل الدخول بعده.
CREATE TABLE identity.sso_login_states (
    tenant_id    uuid        NOT NULL,
    id           uuid        NOT NULL,
    provider_id  uuid        NOT NULL,
    state_hash   text        NOT NULL UNIQUE CHECK (state_hash ~ '^[a-f0-9]{64}$'),
    nonce_hash   text        NOT NULL CHECK (nonce_hash ~ '^[a-f0-9]{64}$'),
    binding_hash text        NOT NULL CHECK (binding_hash ~ '^[a-f0-9]{64}$'),
    verifier_enc bytea       NOT NULL,
    created_at   timestamptz NOT NULL,
    expires_at   timestamptz NOT NULL,
    used_at      timestamptz,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, provider_id) REFERENCES identity.sso_providers (tenant_id, id)
);

-- مزود الجلسة إن بدأت بـ OIDC: للتدقيق (method) ولإبطال جلساته عند تعطيله.
ALTER TABLE identity.sessions ADD COLUMN sso_provider_id uuid,
    ADD FOREIGN KEY (tenant_id, sso_provider_id) REFERENCES identity.sso_providers (tenant_id, id);

ALTER TABLE identity.sso_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.sso_identities FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.sso_identities
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

ALTER TABLE identity.sso_login_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.sso_login_states FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.sso_login_states
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

REVOKE ALL ON identity.sso_identities, identity.sso_login_states FROM PUBLIC;
GRANT SELECT, INSERT ON identity.sso_identities TO mansati_app;
GRANT SELECT, INSERT ON identity.sso_login_states TO mansati_app;
GRANT UPDATE (used_at) ON identity.sso_login_states TO mansati_app;

-- مثل session_tenant (0003): المستأجر وحده لمن يحمل state لم يُستهلك.
CREATE FUNCTION identity.sso_state_tenant(sso_state_hash text) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, identity
AS $$
    SELECT tenant_id FROM identity.sso_login_states
     WHERE state_hash = sso_state_hash AND used_at IS NULL
$$;
REVOKE ALL ON FUNCTION identity.sso_state_tenant(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity.sso_state_tenant(text) TO mansati_app;
