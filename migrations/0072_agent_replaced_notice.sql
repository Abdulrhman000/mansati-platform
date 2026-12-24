-- 0072 (T-211-cont): سبب رابع لاقتراح الإيقاف ``agent_replaced`` (C24، C22؛ DS-09.R010، Q-347 البند 2).
--   - يُرفع حين يُنشر من المصنع وكيل بُني من دراسة على وكيل قائم. ``cause_ref`` معرّف المسودة المنشورة.
--   - اقتراح لمشرف الوكيل القديم وحده: لا إيقاف آلياً، ولا يُخفض به مستوى، ومرة واحدة لكل بديل.

ALTER TABLE maturity.notices DROP CONSTRAINT notices_cause_check;
ALTER TABLE maturity.notices ADD CONSTRAINT notices_cause_check CHECK (
    cause IN ('score_below_safety', 'handoff_ineffective', 'delegation_lapsed', 'agent_replaced'));
ALTER TABLE maturity.notices ADD CONSTRAINT notices_replaced_suspends
    CHECK (cause <> 'agent_replaced' OR proposal = 'suspend');
