-- 0041 (T-111): الصياغة وآلة الحالات وسجل الادعاء (C6؛ CR-004 البندان 3 و 4؛ CLAUDE.md §3.1 و §3.4).
--   - drafting.drafts: المسودة بحالتها، وما كُتبت به (السجل وإصدار مصفوفته، ونسخة الإطار، والسوق وإصدار
--     القواعد). النص والملاحظات والإسناد، ولقطة سياق الطلب، مشفرة بمفتاح المستأجر.
--   - drafting.claims: سجل الادعاء، إلحاقي. الدرجة من سجل قرار claim.proof، والنصوص مشفرة.
--   - trigger يفرض آلة الحالات وفصل المهام في القاعدة نفسها: لا اعتماد إلا من awaiting_review، ومن إنسان
--     (لا معرّف فاعل النظام الصفري) لم يطلب المسودة ولم يحررها، ولمسودة غير مبطلة. والمعتمدة لا تتغير بعد
--     ذلك إلا بإبطالها.

CREATE SCHEMA IF NOT EXISTS drafting;

CREATE TABLE drafting.drafts (
    tenant_id               uuid        NOT NULL REFERENCES identity.tenants (id),
    id                      uuid        NOT NULL,
    framework_id            uuid        NOT NULL,
    framework_version_id    uuid        NOT NULL,
    node_id                 uuid        NOT NULL,
    node_code               text        NOT NULL CHECK (node_code ~ '^[0-9A-Za-z.]{1,20}$'),
    criterion_key           text        NOT NULL,
    status                  text        NOT NULL CHECK (status IN (
        'requested', 'generating', 'gate_failed', 'provenance_failed', 'awaiting_review',
        'changes_requested', 'approved')),
    revision                integer     NOT NULL DEFAULT 1 CHECK (revision >= 1),
    document_type           text        NOT NULL,
    register                text        NOT NULL,
    situation               text        NOT NULL,
    register_matrix_version integer     NOT NULL CHECK (register_matrix_version >= 1),
    market                  text        NOT NULL CHECK (market IN ('ae', 'sa')),
    ruleset_version         text,
    evidence_item_ids       uuid[]      NOT NULL,
    evidence_digest         text        CHECK (evidence_digest ~ '^[a-f0-9]{64}$'),
    model_invocation_id     uuid,
    requested_by            uuid        NOT NULL,
    editors                 uuid[]      NOT NULL DEFAULT '{}',
    reviewed_by             uuid,
    reviewed_at             timestamptz,
    review_decision         text        CHECK (review_decision IN ('approve', 'request_changes')),
    invalidated_at          timestamptz,
    pending_until           timestamptz,
    context_enc             bytea       NOT NULL,
    content_enc             bytea,
    created_at              timestamptz NOT NULL,
    updated_at              timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, framework_version_id) REFERENCES framework.versions (tenant_id, id),
    CHECK (status NOT IN ('awaiting_review', 'changes_requested', 'approved')
           OR (content_enc IS NOT NULL AND ruleset_version IS NOT NULL
               AND evidence_digest IS NOT NULL)),
    CHECK ((reviewed_by IS NULL) = (reviewed_at IS NULL)
           AND (reviewed_by IS NULL) = (review_decision IS NULL)),
    CHECK (status <> 'approved' OR review_decision = 'approve')
);
CREATE INDEX drafts_latest ON drafting.drafts (tenant_id, framework_id, node_code, created_at DESC, id);

CREATE TABLE drafting.claims (
    tenant_id          uuid        NOT NULL REFERENCES identity.tenants (id),
    id                 uuid        NOT NULL,
    draft_id           uuid        NOT NULL,
    ordinal            integer     NOT NULL CHECK (ordinal >= 1),
    proof_degree       text        CHECK (proof_degree IN (
        'exists', 'applied', 'effective', 'results', 'attributed_impact')),
    decision_record_id uuid        NOT NULL,
    evidence_item_ids  uuid[]      NOT NULL,
    entity_wide        boolean     NOT NULL,
    entity_covered     boolean     NOT NULL,
    scope_unit_ids     uuid[]      NOT NULL,
    content_enc        bytea       NOT NULL,
    created_at         timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE (tenant_id, draft_id, ordinal),
    FOREIGN KEY (tenant_id, draft_id) REFERENCES drafting.drafts (tenant_id, id),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id)
);

CREATE FUNCTION drafting.guard_draft() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    allowed text[];
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'requested' OR NEW.reviewed_by IS NOT NULL THEN
            RAISE EXCEPTION 'draft % must start as requested', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = 'approved' THEN
        IF to_jsonb(NEW) - 'invalidated_at' - 'updated_at'
           IS DISTINCT FROM to_jsonb(OLD) - 'invalidated_at' - 'updated_at'
           OR NEW.invalidated_at IS NULL THEN
            RAISE EXCEPTION 'draft % is approved and cannot change', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.requested_by <> OLD.requested_by OR NOT NEW.editors @> OLD.editors THEN
        RAISE EXCEPTION 'draft % authors cannot be removed', NEW.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    allowed := CASE OLD.status
        WHEN 'requested' THEN ARRAY['requested', 'generating', 'gate_failed']
        WHEN 'generating' THEN ARRAY['requested', 'generating', 'gate_failed', 'provenance_failed',
                                     'awaiting_review']
        WHEN 'awaiting_review' THEN ARRAY['gate_failed', 'provenance_failed', 'awaiting_review',
                                          'changes_requested', 'approved']
        ELSE ARRAY[OLD.status, 'gate_failed', 'provenance_failed', 'awaiting_review']
    END;
    IF NOT NEW.status = ANY (allowed) THEN
        RAISE EXCEPTION 'draft % cannot move from % to %', NEW.id, OLD.status, NEW.status
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.status = 'approved' AND (
        NEW.reviewed_by IS NULL
        OR NEW.reviewed_by = '00000000-0000-0000-0000-000000000000'
        OR NEW.reviewed_by = NEW.requested_by
        OR NEW.reviewed_by = ANY (NEW.editors)
        OR NEW.invalidated_at IS NOT NULL
        OR NEW.revision <> OLD.revision
        OR NEW.content_enc IS NULL
    ) THEN
        RAISE EXCEPTION 'draft % needs a human reviewer who neither requested nor edited it', NEW.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_draft BEFORE INSERT OR UPDATE ON drafting.drafts
    FOR EACH ROW EXECUTE FUNCTION drafting.guard_draft();

COMMENT ON TABLE drafting.drafts IS 'مسودات الصياغة (C6) وحالاتها؛ لا اعتماد إلا بقرار إنسان بفصل المهام.';
COMMENT ON TABLE drafting.claims IS 'سجل الادعاء (CR-004 البند 3): ادعاءات كل مسودة ودرجة إثباتها.';

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['drafts', 'claims'] LOOP
        EXECUTE format('ALTER TABLE drafting.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE drafting.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON drafting.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON drafting.%I FROM PUBLIC', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA drafting TO mansati_app;
GRANT SELECT, INSERT ON drafting.drafts TO mansati_app;
GRANT UPDATE (status, revision, market, ruleset_version, evidence_digest, model_invocation_id, editors,
              reviewed_by, reviewed_at, review_decision, invalidated_at, pending_until, content_enc,
              updated_at) ON drafting.drafts TO mansati_app;
GRANT SELECT, INSERT ON drafting.claims TO mansati_app;
