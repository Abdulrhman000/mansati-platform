-- 0022 (T-014-cont): نمط التفعيل ``lean`` بدل ``always`` (Q-129، عقد capability-entitlement 1.1.0).
-- ``always`` اسم مهجور: يُقرأ ``lean`` في التطبيق (رخص قديمة)، ولا يُخزن بعد هذه الهجرة.
ALTER TABLE policy.capability_settings DROP CONSTRAINT capability_settings_activation_check;
UPDATE policy.capability_settings SET activation = 'lean' WHERE activation = 'always';
ALTER TABLE policy.capability_settings
    ADD CONSTRAINT capability_settings_activation_check
        CHECK (activation IN ('lean', 'on_demand', 'scheduled', 'threshold'));
