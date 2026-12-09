-- 0008 (T-019a): مزودو OIDC لكل مستأجر (DS-11.R004، DS-12.R004). تحت RLS مثل 0002.
-- سر العميل لا يُخزن صريحاً: مشفر بمفتاح بيانات المستأجر (T-021، app/shared/keyring.py).
CREATE TABLE identity.sso_providers (
    tenant_id         uuid        NOT NULL REFERENCES identity.tenants (id),
    id                uuid        NOT NULL,
    name              text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    issuer            text        NOT NULL CHECK (issuer ~ '^https://' AND length(issuer) <= 500),
    client_id         text        NOT NULL CHECK (length(client_id) BETWEEN 1 AND 500),
    client_secret_enc bytea       NOT NULL,
    redirect_uri      text        NOT NULL CHECK (redirect_uri ~ '^https://' AND length(redirect_uri) <= 500),
    allowed_domains   text[]      NOT NULL CHECK (cardinality(allowed_domains) >= 1),
    enabled           boolean     NOT NULL DEFAULT true,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id)
);

ALTER TABLE identity.sso_providers ENABLE ROW LEVEL SECURITY;
ALTER TABLE identity.sso_providers FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON identity.sso_providers
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());

-- لا حذف: التعطيل (enabled = false) يوقف الدخول ويحفظ ربط الهويات للتدقيق.
REVOKE ALL ON identity.sso_providers FROM PUBLIC;
GRANT SELECT, INSERT ON identity.sso_providers TO mansati_app;
GRANT UPDATE (name, issuer, client_id, client_secret_enc, redirect_uri, allowed_domains, enabled,
              updated_at) ON identity.sso_providers TO mansati_app;
