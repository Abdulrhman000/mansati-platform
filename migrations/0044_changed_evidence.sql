-- 0044 (T-106-cont3): الدليل الذي تغيّر نص بنده لا يُحتسب حتى يُراجع (C4، C5؛ DS-06.R007؛ Q-298 البند 2).
--   - evidence.carry_suspends: هل يوقف صف النقل احتساب دليله؟ يُشتق من البندين المحفوظين في الصف (النسخة
--     المنشورة لا تتغير)، فلا عمود جديد ولا تعبئة، ويصح على ما وُسم قبل هذه الهجرة. تغيّر الوزن وحده
--     (وزن البند أو وزن متطلب من أدلته) يوسم ولا يوقف. كل حقل محتوى غير الوزن يوقف، ومنه ما يُضاف لاحقاً؛
--     وما تعذرت مقارنته يوقف (القراءة الأحوط).
--   - gap_engine.runs: سجل قرار ثانٍ لـ coverage.weighted حين يوجد دليل موقوف: النتيجة لو احتُسب.

CREATE FUNCTION evidence.requirements_unweighted(evidence jsonb) RETURNS jsonb
    LANGUAGE sql IMMUTABLE AS $$
    SELECT coalesce(jsonb_agg(e.value - 'id' - 'weight' ORDER BY e.ordinality), '[]')
    FROM jsonb_array_elements(evidence) WITH ORDINALITY e
$$;

CREATE FUNCTION evidence.carry_suspends(t uuid, outcome text, fields text[], old_node uuid,
                                        new_node uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT outcome = 'changed' AND (
        NOT fields <@ ARRAY['weight', 'evidence']
        OR ('evidence' = ANY(fields) AND coalesce((
            SELECT evidence.requirements_unweighted(a.evidence)
                   IS DISTINCT FROM evidence.requirements_unweighted(b.evidence)
            FROM framework.nodes a JOIN framework.nodes b ON b.tenant_id = a.tenant_id
            WHERE a.tenant_id = t AND a.id = old_node AND b.id = new_node), true)))
$$;
COMMENT ON FUNCTION evidence.carry_suspends(uuid, text, text[], uuid, uuid) IS
    'هل يوقف صف النقل احتساب دليله حتى يُراجع؟ تغيّر الوزن وحده لا يوقف (Q-298).';

ALTER TABLE gap_engine.runs
    ADD COLUMN coverage_with_suspended_record_id uuid,
    ADD FOREIGN KEY (tenant_id, coverage_with_suspended_record_id)
        REFERENCES engines.decision_records (tenant_id, id);
COMMENT ON COLUMN gap_engine.runs.coverage_with_suspended_record_id IS
    'التغطية لو احتُسب الدليل الموقوف؛ NULL حين لا موقوف وقت التشغيل.';
