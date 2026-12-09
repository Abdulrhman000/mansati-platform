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

## أسرار MFA (T-021)
- **سر TOTP مشفر على مستوى الحقل** (`mfa_secret_enc`، AES-256-GCM) بمفتاح بيانات المستأجر، والمفتاح مغلف بالمفتاح الرئيسي (`app/shared/crypto.py` و `app/shared/keyring.py`).
  - البيانات المرتبطة: المستأجر والعمود ومعرّف المستخدم، فلا يُفك السر إن نُسخ إلى صف أو مستأجر آخر.
  - لا عمود صريح بعد `migrations/0006`؛ الأسرار القائمة شُفِّرت في المعاملة نفسها.
- **رموز الاسترداد** تبقى sha256 فقط (لا تُشفَّر، فلا حاجة لاسترجاعها).
- **التدوير:** أضف نسخة مفتاح رئيسي، ثم `docker compose run --rm migrate python -m app.shared.keyring rotate` (بدور المالك).

## القيود المعروفة
1. **مزود المفتاح الرئيسي في الإنتاج غير منفذ بعد.**
   - `kms` و `vault` و `hsm` واجهات فقط (لا SDK ولا اتصال صادر)، و `local_file` يرفض الإقلاع في `production`.
   - فلا نشر إنتاجي حتى يُنفذ مزود خارجي في مهمة لاحقة.
2. **رابط الدعوة يُسلَّم يدوياً.** لا بريد صادر (لا اتصال صادر): يُعاد للمدير في الاستجابة، ومن `bootstrap` في المخرجات.
3. **دوال `SECURITY DEFINER` يملكها دور الهجرة (Q-19).**
   - المقصود: `tenant_by_slug` و `session_tenant` و `invitation_tenant`.
   - إن صار مالك الهجرات غير superuser، يُمنح BYPASSRLS لدور مخصص لهذه الدوال فقط.
4. **بعد إعادة تعيين MFA** يسجّل المستخدم TOTP جديداً بكلمة مروره عند دخوله التالي (`enroll_pending`).
5. **تدوير المفاتيح وإنشاء مفتاح البيانات بلا حدث تدقيق.** عقد `audit-event` 1.2.0 لا يحوي نوعاً لهما؛ يُقترح `key.data_key_created` و `key.rotated` في PR عقود مستقل. حتى ذلك يطبع أمر التدوير العدد، ويحمل كل مفتاح `created_at` و `rotated_at`.
6. **خطوة تشفير الأسرار القائمة وأمر التدوير يعملان بدور المالك** ويريان كل المستأجرين، أي بافتراض Q-19 (مالك superuser).
