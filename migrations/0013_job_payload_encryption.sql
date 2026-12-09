-- 0013 (T-024b): حمولة المهمة والجدول مشفرة بمفتاح بيانات المستأجر (DS-10.R031، Q-69).
--
-- AES-256-GCM بالمغلف كسر TOTP في 0005 (app/shared/keyring.py): نسخة الصيغة ثم nonce ثم النص المشفر
-- والوسم. البيانات المرتبطة: المستأجر والعمود (audit.jobs.payload أو audit.job_schedules.payload)
-- ومعرّف الصف، فلا يُفك نص منسوخ إلى مستأجر أو صف أو عمود آخر.
-- خطوة البيانات بعد هذه الهجرة تشفر الحمولات القائمة (Q-32)، و 0014 يحذف العمودين الصريحين.
-- مفتاح idempotency يبقى صريحاً (فريد لكل مستأجر)؛ لا يحمل بيانات حساسة (registry.py).
ALTER TABLE audit.jobs ADD COLUMN payload_enc bytea;
ALTER TABLE audit.job_schedules ADD COLUMN payload_enc bytea;
