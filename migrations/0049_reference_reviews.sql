-- 0049 (T-119): مراجعة المراجع كل ستة أشهر (C3؛ DS-06.R002، DS-06.R004؛ قرار المالك 2026-12-22).
--   - framework.reference_reviews: نتيجة تحقق سجلها إنسان: لا تغيير، أو طبعة جديدة برابط ناشرها.
--   - framework.reference_decisions: قرار إنسان آخر على الطبعة الجديدة. لا تسري طبعة بلا اعتماد.
--   إلحاقيان: لا تعديل ولا حذف. لا ملف دليل ولا نصه هنا، ولا كود يفتح الرابط.

CREATE TABLE framework.reference_reviews (
    tenant_id    uuid        NOT NULL REFERENCES identity.tenants (id),
    id           uuid        NOT NULL,
    seq          bigint      GENERATED ALWAYS AS IDENTITY,
    reference_id text        NOT NULL CHECK (reference_id ~ '^[a-z0-9][a-z0-9.-]{0,59}$'),
    base_edition text        CHECK (length(btrim(base_edition)) BETWEEN 1 AND 60),
    outcome      text        NOT NULL CHECK (outcome IN ('unchanged', 'new_edition')),
    edition      text        CHECK (length(btrim(edition)) BETWEEN 1 AND 60),
    source_url   text        CHECK (source_url ~ '^https://[^[:space:]<>"'']+$'
                                    AND length(source_url) <= 500),
    reviewed_by  uuid        NOT NULL,
    reviewed_at  timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, reviewed_by) REFERENCES identity.users (tenant_id, id),
    CONSTRAINT reference_review_new_edition CHECK (
        (outcome = 'new_edition') = (edition IS NOT NULL)
        AND (outcome = 'new_edition') = (source_url IS NOT NULL)
        AND edition IS DISTINCT FROM coalesce(base_edition, ''))
);
CREATE INDEX reference_reviews_by_reference
    ON framework.reference_reviews (tenant_id, reference_id, seq);
COMMENT ON TABLE framework.reference_reviews IS
    'نتيجة تحقق بشري من طبعة مرجع (إلحاقي)؛ الطبعة الجديدة لا تسري إلا بقرار إنسان آخر.';

CREATE TABLE framework.reference_decisions (
    tenant_id  uuid        NOT NULL REFERENCES identity.tenants (id),
    review_id  uuid        NOT NULL,
    decision   text        NOT NULL CHECK (decision IN ('approved', 'rejected')),
    reason     text        CHECK (length(btrim(reason)) BETWEEN 3 AND 500),
    decided_by uuid        NOT NULL,
    decided_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, review_id),
    FOREIGN KEY (tenant_id, review_id) REFERENCES framework.reference_reviews (tenant_id, id),
    FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.users (tenant_id, id),
    CONSTRAINT reference_rejection_reason CHECK (decision <> 'rejected' OR reason IS NOT NULL)
);
COMMENT ON TABLE framework.reference_decisions IS
    'قرار اعتماد طبعة جديدة أو رفضها، بيد غير من سجلها (إلحاقي).';

CREATE FUNCTION framework.guard_reference_decision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM framework.reference_reviews r
        WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.review_id
          AND r.outcome = 'new_edition' AND r.reviewed_by <> NEW.decided_by
    ) THEN
        RAISE EXCEPTION 'a new edition is decided by someone other than its reviewer'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER reference_decisions_guard BEFORE INSERT ON framework.reference_decisions
    FOR EACH ROW EXECUTE FUNCTION framework.guard_reference_decision();

ALTER TABLE framework.reference_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE framework.reference_reviews FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON framework.reference_reviews
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
ALTER TABLE framework.reference_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE framework.reference_decisions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON framework.reference_decisions
    USING (tenant_id = identity.current_tenant())
    WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON framework.reference_reviews, framework.reference_decisions FROM PUBLIC;
GRANT SELECT, INSERT ON framework.reference_reviews, framework.reference_decisions TO mansati_app;
