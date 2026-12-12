-- 0034 (T-106a): سجل الأدلة (C4؛ DS-07.R011، DS-06.R007، DS-10.R032).
--   - items: دليل مربوط بعقدة من نسخة إطار **منشورة** (subcriterion_id) ومتطلبها، بمفتاح نطاق المعيار
--     criterion_key = '<رمز الإطار>:<رمز المعيار>' (Q-262). الملف مرجع إلى السجل المستورد (T-016)
--     ببصمته ونوعه من المحتوى وحجمه؛ العنوان والوصف مشفران (confidential). المرفق المستخرج من إيميل
--     دليل فرعي (parent_evidence_id) بدورة الاعتماد نفسها.
--   - kpi_series و kpi_values: سلسلة مؤشر يربطها بمعيار دليل من نوع kpi_series، وكل قيمة لها دليل
--     مصدر معتمد في المستأجر نفسه. القيم تُضاف ما دام دليل السلسلة مسودة، ثم تُقفل باعتماده.
--   - locks: قفل الأدلة قبل الصياغة (X-11) لمعيار وفترة (أو المعيار كله).
--
-- **القاعدة تفرض ما يفرضه الكود، ولو تجاوزه أحد:**
--   - لا حذف، ولا تعديل لمحتوى دليل: صلاحية التحديث على أعمدة الحالة وحدها.
--   - الانتقالات: draft ← submitted ← approved أو rejected، والمعتمد لا يتغير إلا بإحلال بديل معتمد
--     محله (superseded_by). لا إدراج إلا مسودة.
--   - approved و rejected بقرار بشري: decided_by غير الرافع وغير فاعل النظام (UUID الصفري)، وسبب
--     الرفض إلزامي.
--   - الفترة المقفلة: لا دليل جديد فيها ولا اعتماد، إلا بديل مصرَّح (replaces_id) لدليل معتمد في العقدة
--     نفسها، وإحلاله يكتبه الكود مع حدث التدقيق في المعاملة نفسها.
--   - قيمة المؤشر: مصدرها دليل ملف معتمد غير مُحَل، ولا تُضاف بعد إرسال دليل السلسلة.
-- كـ 0028 و 0032: مفاتيح مركبة داخل المستأجر، و RLS مفروض.

CREATE SCHEMA IF NOT EXISTS evidence;

CREATE TABLE evidence.kpi_series (
    tenant_id            uuid        NOT NULL REFERENCES identity.tenants (id),
    id                   uuid        NOT NULL,
    name_ar              text        NOT NULL CHECK (length(name_ar) BETWEEN 1 AND 300),
    unit                 text        NOT NULL CHECK (unit IN ('percent', 'count', 'days', 'hours',
        'currency', 'score', 'ratio')),
    direction            text        NOT NULL CHECK (direction IN ('higher_is_better',
        'lower_is_better')),
    target               text        CHECK (target ~ '^-?\d+(\.\d+)?$'),
    baseline_period      text        CHECK (baseline_period ~ '^\d{4}(-Q[1-4]|-H[12]|-\d{2})?$'),
    baseline_value       text        CHECK (baseline_value ~ '^-?\d+(\.\d+)?$'),
    baseline_evidence_id uuid,
    created_by           uuid        NOT NULL,
    created_at           timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    CHECK ((baseline_period IS NULL) = (baseline_value IS NULL)),
    CHECK ((baseline_value IS NULL) = (baseline_evidence_id IS NULL))
);

CREATE TABLE evidence.items (
    tenant_id           uuid        NOT NULL REFERENCES identity.tenants (id),
    id                  uuid        NOT NULL,
    kind                text        NOT NULL CHECK (kind IN ('file', 'kpi_series')),
    framework_id        uuid        NOT NULL,
    subcriterion_id     uuid        NOT NULL,
    criterion_key       text        NOT NULL CHECK (criterion_key ~ '^[A-Za-z0-9._-]{1,40}:[0-9A-Za-z.]{1,20}$'),
    requirement_id      uuid,
    unit_id             uuid,
    file_id             uuid,
    sha256              text        CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    media_type          text        CHECK (media_type IN ('application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        'text/csv', 'message/rfc822', 'application/vnd.ms-outlook', 'image/png', 'image/jpeg',
        'image/webp')),
    size_bytes          bigint      CHECK (size_bytes BETWEEN 1 AND 52428800),
    parent_evidence_id  uuid,
    kpi_series_id       uuid,
    -- نسخة الصيغة (1) + nonce (12) + الوسم (16) على الأقل (keyring)
    title_enc           bytea       NOT NULL CHECK (length(title_enc) >= 29),
    description_enc     bytea       CHECK (length(description_enc) >= 29),
    evidence_date       date,
    status              text        NOT NULL CHECK (status IN ('draft', 'submitted', 'approved',
        'rejected')),
    submitted_by        uuid        NOT NULL,
    submitted_at        timestamptz,
    decided_by          uuid,
    decided_at          timestamptz,
    rejection_reason_ar text        CHECK (length(btrim(rejection_reason_ar)) BETWEEN 1 AND 1000),
    replaces_id         uuid,
    superseded_by       uuid,
    created_at          timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    FOREIGN KEY (tenant_id, subcriterion_id) REFERENCES framework.nodes (tenant_id, id),
    FOREIGN KEY (tenant_id, unit_id) REFERENCES organization.units (tenant_id, id),
    FOREIGN KEY (tenant_id, file_id) REFERENCES integration.imported_files (tenant_id, id),
    FOREIGN KEY (tenant_id, kpi_series_id) REFERENCES evidence.kpi_series (tenant_id, id),
    FOREIGN KEY (tenant_id, parent_evidence_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, replaces_id) REFERENCES evidence.items (tenant_id, id),
    FOREIGN KEY (tenant_id, superseded_by) REFERENCES evidence.items (tenant_id, id),
    CHECK ((kind = 'file') = (file_id IS NOT NULL AND sha256 IS NOT NULL
                              AND media_type IS NOT NULL AND size_bytes IS NOT NULL)),
    CHECK ((kind = 'kpi_series') = (kpi_series_id IS NOT NULL)),
    CHECK (parent_evidence_id IS NULL OR (kind = 'file' AND replaces_id IS NULL)),
    CHECK ((status = 'draft') = (submitted_at IS NULL)),
    CHECK ((status IN ('approved', 'rejected')) = (decided_by IS NOT NULL AND decided_at IS NOT NULL)),
    CHECK (decided_by IS NULL OR (decided_by <> submitted_by
                                  AND decided_by <> '00000000-0000-0000-0000-000000000000')),
    CHECK ((status = 'rejected') = (rejection_reason_ar IS NOT NULL)),
    CHECK (superseded_by IS NULL OR status = 'approved'),
    CHECK (parent_evidence_id <> id AND replaces_id <> id AND superseded_by <> id)
);
CREATE UNIQUE INDEX items_one_per_series ON evidence.items (tenant_id, kpi_series_id)
    WHERE kpi_series_id IS NOT NULL;
CREATE INDEX items_criterion ON evidence.items (tenant_id, criterion_key);
CREATE INDEX items_node ON evidence.items (tenant_id, subcriterion_id);
CREATE INDEX items_parent ON evidence.items (tenant_id, parent_evidence_id)
    WHERE parent_evidence_id IS NOT NULL;

ALTER TABLE evidence.kpi_series ADD FOREIGN KEY (tenant_id, baseline_evidence_id)
    REFERENCES evidence.items (tenant_id, id);

CREATE TABLE evidence.kpi_values (
    tenant_id               uuid        NOT NULL REFERENCES identity.tenants (id),
    series_id               uuid        NOT NULL,
    period                  text        NOT NULL CHECK (period ~ '^\d{4}(-Q[1-4]|-H[12]|-\d{2})?$'),
    value                   text        NOT NULL CHECK (value ~ '^-?\d+(\.\d+)?$'),
    source_evidence_item_id uuid        NOT NULL,
    created_by              uuid        NOT NULL,
    created_at              timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, series_id, period),
    FOREIGN KEY (tenant_id, series_id) REFERENCES evidence.kpi_series (tenant_id, id),
    FOREIGN KEY (tenant_id, source_evidence_item_id) REFERENCES evidence.items (tenant_id, id)
);

CREATE TABLE evidence.locks (
    tenant_id     uuid        NOT NULL REFERENCES identity.tenants (id),
    id            uuid        NOT NULL,
    framework_id  uuid        NOT NULL,
    criterion_key text        NOT NULL,
    period        text        CHECK (period ~ '^\d{4}(-Q[1-4]|-H[12]|-\d{2})?$'),
    period_start  date,
    period_end    date,
    locked_by     uuid        NOT NULL CHECK (locked_by <> '00000000-0000-0000-0000-000000000000'),
    locked_at     timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (id),
    UNIQUE NULLS NOT DISTINCT (tenant_id, criterion_key, period),
    FOREIGN KEY (tenant_id, framework_id) REFERENCES framework.frameworks (tenant_id, id),
    CHECK ((period IS NULL) = (period_start IS NULL) AND (period IS NULL) = (period_end IS NULL)),
    CHECK (period_start <= period_end)
);

COMMENT ON TABLE evidence.items IS 'دليل بمعياره وحالته؛ المحتوى لا يتغير، والمعتمد لا يُستبدل إلا ببديل معتمد.';
COMMENT ON TABLE evidence.kpi_series IS 'سلسلة مؤشر؛ يربطها بمعيار دليل من نوع kpi_series.';
COMMENT ON TABLE evidence.kpi_values IS 'قيمة مؤشر لفترة، مصدرها دليل ملف معتمد.';
COMMENT ON TABLE evidence.locks IS 'قفل أدلة معيار لفترة (أو كله) قبل الصياغة (X-11).';

-- هل يقع الدليل في فترة مقفلة لمعياره؟ قفل بلا فترة يشمل أدلة المعيار كلها، وقفل بفترة يشمل ما تاريخه فيها.
CREATE FUNCTION evidence.locked(t uuid, key text, d date) RETURNS boolean
    LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM evidence.locks l
        WHERE l.tenant_id = t AND l.criterion_key = key
          AND (l.period IS NULL OR (d IS NOT NULL AND d BETWEEN l.period_start AND l.period_end))
    )
$$;

-- البديل المصرَّح: دليل يحمل replaces_id، أو مرفق مستخرج من دليل كذلك.
CREATE FUNCTION evidence.is_replacement(t uuid, replaces uuid, parent uuid) RETURNS boolean
    LANGUAGE sql STABLE AS $$
    SELECT replaces IS NOT NULL OR (parent IS NOT NULL AND EXISTS (
        SELECT 1 FROM evidence.items p
        WHERE p.tenant_id = t AND p.id = parent AND p.replaces_id IS NOT NULL
    ))
$$;

CREATE FUNCTION evidence.guard_item() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    replacement boolean := evidence.is_replacement(NEW.tenant_id, NEW.replaces_id,
                                                   NEW.parent_evidence_id);
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'evidence % must start as draft', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM framework.nodes n JOIN framework.versions v
              ON v.tenant_id = n.tenant_id AND v.id = n.version_id
            WHERE n.tenant_id = NEW.tenant_id AND n.id = NEW.subcriterion_id
              AND v.framework_id = NEW.framework_id AND v.status = 'published'
        ) THEN
            RAISE EXCEPTION 'evidence % must link a node of a published framework version', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NEW.replaces_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM evidence.items o
            WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.replaces_id
              AND o.status = 'approved' AND o.superseded_by IS NULL
              AND o.parent_evidence_id IS NULL AND o.subcriterion_id = NEW.subcriterion_id
        ) THEN
            RAISE EXCEPTION 'evidence % replaces no current approved evidence of its node', NEW.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NOT replacement AND evidence.locked(NEW.tenant_id, NEW.criterion_key, NEW.evidence_date)
        THEN
            RAISE EXCEPTION 'evidence period is locked: % (replace through an audited event)',
                NEW.criterion_key USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = NEW.status AND OLD.status = 'approved'
       AND OLD.superseded_by IS NULL AND NEW.superseded_by IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1 FROM evidence.items s
            WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.superseded_by AND s.status = 'approved'
              AND s.replaces_id IN (OLD.id, OLD.parent_evidence_id)
        ) THEN
            RAISE EXCEPTION 'evidence % can only be superseded by its approved replacement', OLD.id
                USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NOT ((OLD.status = 'draft' AND NEW.status = 'submitted')
            OR (OLD.status = 'submitted' AND NEW.status IN ('approved', 'rejected')))
       OR NEW.superseded_by IS DISTINCT FROM OLD.superseded_by THEN
        RAISE EXCEPTION 'evidence % cannot move from % to %', OLD.id, OLD.status, NEW.status
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.status = 'approved' AND NOT replacement
       AND evidence.locked(NEW.tenant_id, NEW.criterion_key, NEW.evidence_date) THEN
        RAISE EXCEPTION 'evidence period is locked: % (replace through an audited event)',
            NEW.criterion_key USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE FUNCTION evidence.guard_value() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM evidence.items i
        WHERE i.tenant_id = NEW.tenant_id AND i.kpi_series_id = NEW.series_id
          AND i.status <> 'draft'
    ) THEN
        RAISE EXCEPTION 'kpi series % is submitted; its values are fixed', NEW.series_id
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM evidence.items s
        WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.source_evidence_item_id
          AND s.kind = 'file' AND s.status = 'approved' AND s.superseded_by IS NULL
    ) THEN
        RAISE EXCEPTION 'kpi value source % is not approved file evidence',
            NEW.source_evidence_item_id USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE FUNCTION evidence.guard_baseline() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.baseline_evidence_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM evidence.items s
        WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.baseline_evidence_id
          AND s.kind = 'file' AND s.status = 'approved' AND s.superseded_by IS NULL
    ) THEN
        RAISE EXCEPTION 'kpi baseline source % is not approved file evidence',
            NEW.baseline_evidence_id USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER items_guard BEFORE INSERT OR UPDATE ON evidence.items
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_item();
CREATE TRIGGER values_guard BEFORE INSERT ON evidence.kpi_values
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_value();
CREATE TRIGGER baseline_guard BEFORE INSERT ON evidence.kpi_series
    FOR EACH ROW EXECUTE FUNCTION evidence.guard_baseline();

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['items', 'kpi_series', 'kpi_values', 'locks'] LOOP
        EXECUTE format('ALTER TABLE evidence.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE evidence.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON evidence.%I'
                       ' USING (tenant_id = identity.current_tenant())'
                       ' WITH CHECK (tenant_id = identity.current_tenant())', t);
        EXECUTE format('REVOKE ALL ON evidence.%I FROM PUBLIC', t);
        EXECUTE format('GRANT SELECT, INSERT ON evidence.%I TO mansati_app', t);
    END LOOP;
END
$$;

GRANT USAGE ON SCHEMA evidence TO mansati_app;
GRANT UPDATE (status, submitted_at, decided_by, decided_at, rejection_reason_ar, superseded_by)
    ON evidence.items TO mansati_app;
