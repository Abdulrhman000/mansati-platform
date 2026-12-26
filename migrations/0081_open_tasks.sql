-- 0081 (T-430، الشريحة 3): فهرس المهام المفتوحة لـ GET /tasks/mine، وهي قائمة عبر مشاريع القارئ
-- مرتبة بـ seq. جزئي: المغلقة أكثر المهام مع الزمن ولا تُقرأ هنا.
CREATE INDEX tasks_open ON work.tasks (tenant_id, seq) WHERE status IN ('created', 'assigned');
