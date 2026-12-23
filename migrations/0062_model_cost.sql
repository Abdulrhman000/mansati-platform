-- 0062 (T-205-cost، Q-332): تكلفة تشغيل النماذج والوفر الصافي (C31، C9؛ DS-07.R003).
--   - invocations.agent_id و procedure_id: صلة الاستدعاء بمن شُغّل لأجله، يكتبها من يعرفها لحظة
--     الاستدعاء. السابق يبقى بلا صلة: دور التطبيق لا يعدّل صفاً، فلا تُخمَّن له صلة لاحقاً. بلا مفتاح
--     أجنبي: الاستدعاء وقع وكلّف، فلا يضيع سجله بسبب صلة.
--   - reference_values: مرجعان جديدان بالنمط نفسه (مصدر، ودليل، وتاريخ سريان، واعتماد غير من سجل):
--     تكلفة تشغيل النموذج المحلي لكل مليون توكن، وسعر الصرف لزوج عملتين. لا صف افتراضي.
--   - net_savings: الوفر الصافي لقيد معتمد بسجل قراره. إلحاقي: الأحدث برقم القاعدة هو الحالي.

ALTER TABLE model_gateway.invocations
    ADD COLUMN agent_id uuid,
    ADD COLUMN procedure_id uuid;
CREATE INDEX invocations_agent ON model_gateway.invocations (tenant_id, agent_id, started_at)
    WHERE agent_id IS NOT NULL;
CREATE INDEX invocations_procedure ON model_gateway.invocations (tenant_id, procedure_id, started_at)
    WHERE procedure_id IS NOT NULL;
COMMENT ON COLUMN model_gateway.invocations.agent_id IS
    'الوكيل الذي شُغّل النموذج باسمه إن عرفه المستدعي؛ NULL = غير مربوط، ولا يُخمَّن.';
COMMENT ON COLUMN model_gateway.invocations.procedure_id IS
    'الإجراء الذي شُغّل النموذج لأجله إن عرفه المستدعي؛ NULL = غير مربوط، ولا يُوزَّع بتقدير.';

-- النوع بلا خانات ثابتة لسعر الصرف وتكلفة المليون توكن؛ والمبالغ السابقة بخانتين كما كانت.
ALTER TABLE measurement.reference_values
    ALTER COLUMN value TYPE numeric,
    DROP CONSTRAINT reference_values_kind_check,
    DROP CONSTRAINT reference_values_check1,
    ADD CONSTRAINT reference_values_kind_check CHECK (
        kind IN ('hour_cost', 'regional_median', 'local_model_cost', 'exchange_rate')),
    ADD CONSTRAINT reference_values_tolerance CHECK (
        (kind = 'regional_median') = (tolerance IS NOT NULL)),
    ADD CONSTRAINT reference_values_places CHECK (
        value < 1e15 AND CASE WHEN kind IN ('hour_cost', 'regional_median') THEN scale(value) = 2
                              ELSE scale(value) <= 6 END),
    ADD CONSTRAINT reference_values_model_key CHECK (
        (kind = 'local_model_cost') = (key = 'local_model_cost')),
    -- سعر الصرف: المفتاح usd_xts يعني كم من currency (الثانية) يساوي وحدة من الأولى.
    ADD CONSTRAINT reference_values_pair CHECK (
        kind <> 'exchange_rate' OR (key ~ '^[a-z]{3}_[a-z]{3}$'
            AND right(key, 3) = lower(currency) AND left(key, 3) <> right(key, 3)));

CREATE TABLE measurement.net_savings (
    tenant_id          uuid          NOT NULL REFERENCES identity.tenants (id),
    seq                bigint        GENERATED ALWAYS AS IDENTITY,
    entry_id           uuid          NOT NULL,
    model_cost         numeric(24,2) NOT NULL CHECK (model_cost >= 0),
    amount             numeric(24,2) NOT NULL,
    currency           text          NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    decision_record_id uuid          NOT NULL,
    created_by         uuid          NOT NULL,
    created_at         timestamptz   NOT NULL,
    PRIMARY KEY (tenant_id, seq),
    FOREIGN KEY (tenant_id, entry_id) REFERENCES measurement.roi_entries (tenant_id, id),
    FOREIGN KEY (tenant_id, decision_record_id) REFERENCES engines.decision_records (tenant_id, id)
);
CREATE INDEX net_savings_latest ON measurement.net_savings (tenant_id, entry_id, seq DESC);
COMMENT ON TABLE measurement.net_savings IS
    'الوفر المباشر المعتمد بعد خصم تكلفة تشغيل النماذج، بسجل قراره؛ الأحدث هو الحالي.';

-- الصافي من قيد وفر مباشر معتمد بمبلغ، وهو مبلغه نفسه ناقص التكلفة، ولو كُتب من غير الخدمة.
CREATE FUNCTION measurement.net_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM measurement.roi_entries e
                   WHERE e.tenant_id = NEW.tenant_id AND e.id = NEW.entry_id
                     AND e.kind = 'direct_saving' AND e.status = 'approved'
                     AND e.currency = NEW.currency
                     AND e.amount - NEW.model_cost = NEW.amount) THEN
        RAISE EXCEPTION 'a net saving comes from an approved direct saving'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER net_guard BEFORE INSERT ON measurement.net_savings
    FOR EACH ROW EXECUTE FUNCTION measurement.net_guard();
CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON measurement.net_savings
    FOR EACH ROW EXECUTE FUNCTION measurement.append_only();
CREATE TRIGGER no_truncate BEFORE TRUNCATE ON measurement.net_savings
    FOR EACH STATEMENT EXECUTE FUNCTION measurement.append_only();
ALTER TABLE measurement.net_savings ENABLE ROW LEVEL SECURITY;
ALTER TABLE measurement.net_savings FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON measurement.net_savings
    USING (tenant_id = identity.current_tenant()) WITH CHECK (tenant_id = identity.current_tenant());
REVOKE ALL ON measurement.net_savings FROM PUBLIC;
GRANT SELECT, INSERT ON measurement.net_savings TO mansati_app;
