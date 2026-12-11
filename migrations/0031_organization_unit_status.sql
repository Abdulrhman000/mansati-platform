-- 0031 (T-101-cont): حالة الوحدة وحذف الخطوة (C2؛ Q-237، Q-249؛ DS-02.R001، DS-02.R008).
--   - units.status: active أو inactive. الوحدة المنحلة تُعطَّل بالاستيراد ولا تُحذف (Q-237)، فتبقى
--     مراجع RACI والتسكين إليها سليمة. القراءة النشطة تستبعدها ووظائفها ما لم يُطلب غير ذلك.
--     الحقل في العقد مقترح (organization-unit 1.3.0)؛ الوثيقة لا تحمله حتى يضمه العقد.
--   - sop_steps: DELETE لدور التطبيق، لأن POST /org/sops يستبدل خطوات الإجراء (Q-248)، والخطوة
--     المحذوفة تُحذف معها صفوف RACI الخاصة بها (لا شيء غيرها يشير إلى الخطوة) وتوسَم بقية خطوات
--     الإجراء للمراجعة (step_removed، Q-249). الوحدات والوظائف والأشخاص يبقون بلا DELETE.

ALTER TABLE organization.units
    ADD COLUMN status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive'));

COMMENT ON COLUMN organization.units.status IS 'active أو inactive (Q-237): المنحلة لا تُحذف.';

GRANT UPDATE (status) ON organization.units TO mansati_app;
GRANT DELETE ON organization.sop_steps TO mansati_app;
