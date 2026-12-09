# الهوية (`identity`، C1)

المستأجرون، والمستخدمون، والأدوار، وكلمات المرور (Argon2id)، و MFA (TOTP ورموز الاسترداد)، والجلسات، و CSRF، والدعوات.

## التدفقات
- **مستأجر جديد (Q-14):** `docker compose --profile bootstrap run --rm bootstrap --tenant-slug … --tenant-name … --admin-email … --admin-name …`
  - ينشئ المستأجر ومدير النظام الأول بحدث `tenant.created`.
  - يطبع رابط دعوة المدير مرة واحدة. لا كلمة مرور في المتغيرات.
- **مستخدم جديد (Q-17):** `POST /users` يعيد دعوة (رمز لمرة واحدة، مدته `identity.invitation.ttl`).
  - المدير لا يحدد كلمة مرور لغيره.
  - القبول: `POST /auth/invitation/begin` (سر TOTP)، ثم `POST /auth/invitation/accept` (كلمة المرور وأول رمز معاً).
- **الدخول:** `POST /auth/login`، ثم `POST /auth/mfa/verify` (أو `/auth/mfa/enroll` بعد إعادة تعيين MFA).
  - الناتج جلسة نشطة في cookie `__Host-mansati_session`، ورمز CSRF في `X-CSRF-Token`.
- **الجلسة للواجهة (Q-21):** `GET /auth/session`.
- **الإدارة:**
  - `PATCH /users/{id}` (الاسم والحالة).
  - `POST /users/{id}/mfa/reset`.
  - `POST /users/{id}/password` للمستخدم نفسه فقط.
  - تغيير الدور أو كلمة المرور، والتعطيل، وإعادة تعيين MFA: كلها تبطل كل جلسات المستخدم (`auth.session_revoked`).
- **عنوان العميل (Q-18):** `X-Forwarded-For` يُقبل فقط من `config/trusted_proxies.toml`، أي شبكة backend في Compose.

## القيود المعروفة
1. **سر TOTP غير مشفر على مستوى التطبيق (Q-16).**
   - يحميه RLS وصلاحيات الأعمدة فقط.
   - **غير مقبول للإنتاج (DS-11.R011)، فلا نشر خارج التطوير** حتى T-021 (التشفير على مستوى الحقل بمفتاح من KMS أو Vault، مع هجرة الأسرار القائمة).
2. **رابط الدعوة يُسلَّم يدوياً.** لا بريد صادر (لا اتصال صادر): يُعاد للمدير في الاستجابة، ومن `bootstrap` في المخرجات.
3. **دوال `SECURITY DEFINER` يملكها دور الهجرة (Q-19).**
   - المقصود: `tenant_by_slug` و `session_tenant` و `invitation_tenant`.
   - إن صار مالك الهجرات غير superuser، يُمنح BYPASSRLS لدور مخصص لهذه الدوال فقط.
4. **بعد إعادة تعيين MFA** يسجّل المستخدم TOTP جديداً بكلمة مروره عند دخوله التالي (`enroll_pending`).
