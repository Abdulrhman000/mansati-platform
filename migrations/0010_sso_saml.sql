-- 0010 (T-019b): مزودو SAML 2.0 بجانب OIDC في الجدول نفسه (DS-11.R004، DS-12.R004).
-- البروتوكول لا يتغير بعد الإنشاء. حقول كل بروتوكول إلزامية له وفارغة للآخر (قيد واحد).
ALTER TABLE identity.sso_providers
    ADD COLUMN protocol text NOT NULL DEFAULT 'oidc' CHECK (protocol IN ('oidc', 'saml')),
    ALTER COLUMN issuer DROP NOT NULL,
    ALTER COLUMN client_id DROP NOT NULL,
    ALTER COLUMN client_secret_enc DROP NOT NULL,
    ALTER COLUMN redirect_uri DROP NOT NULL,
    -- مُعرّف مزود الهوية (EntityID): URI قد لا يكون HTTPS (مثل urn:)، فيُقارن حرفياً.
    ADD COLUMN idp_entity_id text CHECK (length(idp_entity_id) BETWEEN 1 AND 500),
    ADD COLUMN sso_url text CHECK (sso_url ~ '^https://' AND length(sso_url) <= 500),
    -- شهادات توقيع المزود (PEM، عامة لا سرية)؛ أكثر من واحدة لتدوير المفاتيح.
    ADD COLUMN idp_certificates text[] CHECK (cardinality(idp_certificates) >= 1),
    ADD COLUMN sp_entity_id text CHECK (length(sp_entity_id) BETWEEN 1 AND 500),
    ADD COLUMN acs_url text CHECK (acs_url ~ '^https://' AND length(acs_url) <= 500),
    -- سمة البريد في التأكيد؛ إن غابت فالبريد من NameID بصيغة emailAddress.
    ADD COLUMN email_attribute text CHECK (length(email_attribute) BETWEEN 1 AND 200),
    ADD CONSTRAINT sso_providers_protocol_fields CHECK (
        (protocol = 'oidc'
         AND issuer IS NOT NULL AND client_id IS NOT NULL AND client_secret_enc IS NOT NULL
         AND redirect_uri IS NOT NULL
         AND idp_entity_id IS NULL AND sso_url IS NULL AND idp_certificates IS NULL
         AND sp_entity_id IS NULL AND acs_url IS NULL AND email_attribute IS NULL)
        OR
        (protocol = 'saml'
         AND idp_entity_id IS NOT NULL AND sso_url IS NOT NULL AND idp_certificates IS NOT NULL
         AND sp_entity_id IS NOT NULL AND acs_url IS NOT NULL
         AND issuer IS NULL AND client_id IS NULL AND client_secret_enc IS NULL
         AND redirect_uri IS NULL)
    );

GRANT UPDATE (idp_entity_id, sso_url, idp_certificates, sp_entity_id, acs_url, email_attribute)
    ON identity.sso_providers TO mansati_app;

-- طلب SAML المعلق يستعمل الجدول نفسه: state_hash لـ RelayState، و nonce_hash لمعرّف AuthnRequest
-- (يُطابق InResponseTo في التأكيد الموقّع)، ولا محقق PKCE.
ALTER TABLE identity.sso_login_states ALTER COLUMN verifier_enc DROP NOT NULL;
