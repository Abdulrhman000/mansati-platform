-- 0053 (T-112): نقد الناقد التحريري العربي (C7؛ DS-05.R003، DS-10.R018؛ CLAUDE.md §3.2 و §3.3).
--   - drafting.critiques: تمريرة نقد واحدة لكل نسخة من المسودة، وحالتها، وملاحظاتها مشفرة بمفتاح المستأجر.
--     ملاحظات لإنسان: لا عمود فيها يغيّر نص المسودة ولا حالتها، ولا شيء في drafting.drafts يعتمد عليها.
--   - trigger: تبدأ requested، وتنتهي مرة واحدة (completed أو failed)، ولا تتغير بعد نهايتها.

CREATE TABLE drafting.critiques (
    tenant_id           uuid        NOT NULL REFERENCES identity.tenants (id),
    id                  uuid        NOT NULL,
    draft_id            uuid        NOT NULL,
    revision            integer     NOT NULL CHECK (revision >= 1),
    status              text        NOT NULL CHECK (status IN ('requested', 'completed', 'failed')),
    critic_version      integer     NOT NULL CHECK (critic_version >= 1),
    code                text        CHECK (code ~ '^[a-z][a-z0-9_]{1,59}$'),
    dropped_notes       integer     NOT NULL DEFAULT 0 CHECK (dropped_notes >= 0),
    model_invocation_id uuid,
    pending_until       timestamptz,
    content_enc         bytea,
    created_at          timestamptz NOT NULL,
    finished_at         timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, draft_id, revision),
    FOREIGN KEY (tenant_id, draft_id) REFERENCES drafting.drafts (tenant_id, id),
    CHECK ((status = 'requested') = (finished_at IS NULL)),
    CHECK ((status = 'completed') = (content_enc IS NOT NULL)),
    CHECK ((status = 'failed') = (code IS NOT NULL)),
    CHECK (status <> 'completed' OR model_invocation_id IS NOT NULL)
);

CREATE FUNCTION drafting.guard_critique() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'requested' THEN
            RAISE EXCEPTION 'critique % must start as requested', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
    ELSIF OLD.status <> 'requested' THEN
        RAISE EXCEPTION 'critique % is finished and cannot change', NEW.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_critique BEFORE INSERT OR UPDATE ON drafting.critiques
    FOR EACH ROW EXECUTE FUNCTION drafting.guard_critique();

COMMENT ON TABLE drafting.critiques IS
    'ملاحظات الناقد التحريري (C7) على نسخة من مسودة؛ llm_assisted ويقرر فيها إنسان.';

ALTER TABLE drafting.critiques ENABLE ROW LEVEL SECURITY;
ALTER TABLE drafting.critiques FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON drafting.critiques
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON drafting.critiques FROM PUBLIC;
GRANT SELECT, INSERT ON drafting.critiques TO mansati_app;
GRANT UPDATE (status, code, dropped_notes, model_invocation_id, pending_until, content_enc,
              finished_at) ON drafting.critiques TO mansati_app;
