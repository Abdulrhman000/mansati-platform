-- 0018 (T-025c): جدول model_gateway.invocations على عقد model-invocation 1.1.0 (Q-81، Q-82؛ C9،
-- DS-05.R007، DS-11.R003). الأعمدة طابقت 1.1.0 منذ 0017؛ يتغير قيدان فقط:
--
-- 1. الحالة تقبل blocked_by_g2: منع الصياغة العربية عن نموذج غير معتمد في G2 يُسجَّل صفاً (P-09).
-- 2. department_id بصيغة uuid كما في العقد، للصفوف الجديدة (NOT VALID): الصفوف القديمة تبقى بقيمها.

ALTER TABLE model_gateway.invocations DROP CONSTRAINT invocations_status_check;
ALTER TABLE model_gateway.invocations ADD CONSTRAINT invocations_status_check
    CHECK (status IN ('success', 'error', 'timeout', 'blocked_by_classification', 'blocked_by_cap',
                      'blocked_by_g2'));

ALTER TABLE model_gateway.invocations ADD CONSTRAINT invocations_department_id_uuid
    CHECK (department_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
    NOT VALID;
