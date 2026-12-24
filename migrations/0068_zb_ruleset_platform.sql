-- 0068 (T-203-cont، Q-342 البند 4): نسخة المنصة التي بُنيت عليها قواعد الجهة، وألا تسري نسخة بلا
-- اعتماد إنسان ولو كُتبت من غير الخدمة (C25، DS-04.R006).
--   - platform_version: ليُعرف أن للمنصة نسخة أحدث، وما غيّرته الجهة بيدها. بلا قيمة لما قبلها.
--   - النسخة تبدأ مسودة دائماً: 0055 حرس التعديل، ولم يحرس إدخال نسخة معتمدة من أول كتابة.
--   - الاعتماد لا يحمل تعديلاً: المحتوى نفسه يُقارن، لا بصمته وحدها.

ALTER TABLE zero_bureaucracy.rulesets
    ADD COLUMN platform_version integer CHECK (platform_version >= 1);
COMMENT ON COLUMN zero_bureaucracy.rulesets.platform_version IS
    'رقم نسخة المنصة التي بُنيت عليها هذه النسخة؛ بلا قيمة إن لم يُسجل.';
GRANT UPDATE (platform_version) ON zero_bureaucracy.rulesets TO mansati_app;

CREATE OR REPLACE FUNCTION zero_bureaucracy.ruleset_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'a ruleset starts as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = 'approved' OR TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'an approved ruleset does not change' USING ERRCODE = 'check_violation';
    END IF;
    IF (OLD.tenant_id, OLD.id, OLD.version) IS DISTINCT FROM (NEW.tenant_id, NEW.id, NEW.version)
            OR NOT OLD.editors <@ NEW.editors
            OR (NEW.status = 'approved'
                AND (NEW.content_sha256, NEW.content, NEW.platform_version)
                    IS DISTINCT FROM (OLD.content_sha256, OLD.content, OLD.platform_version)) THEN
        RAISE EXCEPTION 'the ruleset identity and its editors do not change'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
DROP TRIGGER ruleset_guard ON zero_bureaucracy.rulesets;
CREATE TRIGGER ruleset_guard BEFORE INSERT OR UPDATE OR DELETE ON zero_bureaucracy.rulesets
    FOR EACH ROW EXECUTE FUNCTION zero_bureaucracy.ruleset_guard();
