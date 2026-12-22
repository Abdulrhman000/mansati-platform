# الهوية (`identity`، C1)

المستأجرون، والمستخدمون، والأدوار، وكلمات المرور (Argon2id)، و MFA (TOTP ورموز الاسترداد)، والجلسات، و CSRF، والدعوات.

## التدفقات
- **مستأجر جديد (Q-14):** `docker compose --profile bootstrap run --rm bootstrap --tenant-slug … --tenant-name … --admin-email … --admin-name …`
  - ينشئ المستأجر ومدير النظام الأول بحدث `tenant.created`.
  - يطبع رابط دعوة المدير مرة واحدة. لا كلمة مرور في المتغيرات.
- **مستخدم جديد (Q-17):** `POST /users` يعيد دعوة (رمز لمرة واحدة، مدته `identity.invitation.ttl`).
  - المدير لا يحدد كلمة مرور لغيره.
  - القبول: `POST /auth/invitation/begin` (سر TOTP)، ثم `POST /auth/invitation/accept` (كلمة المرور وأول رمز معاً).
- **الدخول:** `POST /auth/login`، ثم `POST /auth/mfa/verify`. مستخدم بلا MFA مفعّل لا يُصدر له الدخول جلسة.
  - الناتج جلسة نشطة في cookie `__Host-mansati_session`، ورمز CSRF في `X-CSRF-Token`.
- **الدخول بـ OIDC (T-019a، `sso.py` و `oidc.py`):** `GET /auth/sso/{provider_id}/start?tenant=…` يعيد رابط المزود ويضع cookie ربط المتصفح `__Host-mansati_sso`؛ وصفحة العودة في الواجهة ترسل `code` و `state` إلى `POST /auth/sso/{provider_id}/callback`.
  - Authorization Code مع PKCE (S256) و `state` و `nonce`: لا يُخزن إلا sha256 لها، ومحقق PKCE مشفر، والطلب لمرة واحدة بمدة `identity.sso.state_ttl`.
  - رمز الهوية بـ RS256 أو ES256 وحدهما (`joserfc`، Q-41)، ثم `iss` و `aud` و `azp` و `exp`/`iat` بسماحية `identity.sso.clock_skew` و `nonce`. الاكتشاف و JWKS بذاكرة مؤقتة (`identity.sso.metadata_cache_ttl`)، ومفتاح مجهول يعيد جلب JWKS مرة.
  - **لا إنشاء تلقائي (Q-17):** أول دخول يربط (المزود، `sub`) بمستخدم نشط بالبريد نفسه إن كان `email_verified` صحيحاً ونطاقه مسموحاً؛ وبعده (المزود، `sub`) وحده.
  - **MFA (Q-12):** `amr` بعامل ثانٍ ← جلسة نشطة؛ وإلا `mfa_pending` تكملها `/auth/mfa/verify`؛ ومن لا TOTP له لا جلسة.
  - التدقيق: `auth.login_succeeded` و `auth.login_failed` (بالسبب) و `auth.session_revoked` (تعطيل المزود) مع `details.method = "oidc"`.
- **الدخول بـ SAML 2.0 (T-019b، `sso.py` و `saml.py`):** نقطة البدء نفسها تعيد رابط المزود (AuthnRequest بربط HTTP-Redirect و `RelayState`) وتضع cookie الربط `__Host-mansati_saml` (`SameSite=None`، لأن المزود يرسل بـ POST من موقعه)؛ ثم `POST /auth/saml/acs` (ربط HTTP-POST) يعيد التوجيه إلى `/sso/callback?saml=<active|mfa_pending|failed>`.
  - بدء من مزود الخدمة وحده: معرّف الطلب مخزن sha256 لمرة واحدة بمدة `identity.sso.state_ttl` ويُطابق `InResponseTo`؛ والرد بلا `InResponseTo` مرفوض.
  - `signxml` فوق `lxml` (Q-41): XML بلا DTD ولا كيانات ولا شبكة؛ توقيع التأكيد إلزامي (أو توقيع الـ Response الذي يغطيه) بشهادات المزود المضبوطة وحدها، RSA-SHA256 فأقوى؛ ومنع التغليف بتأكيد واحد ولا يُقرأ إلا العنصر الموقّع.
  - `Issuer` و `Audience` و `Destination`/`Recipient` و `NotBefore`/`NotOnOrAfter` بسماحية `identity.sso.clock_skew`، و `SubjectConfirmation` بطريقة bearer.
  - الربط كما في OIDC بـ NameID، والبريد من سمة مضبوطة أو NameID بصيغة emailAddress. MFA من `AuthnContextClassRef` (ملف REFEDS MFA والأصناف الشائعة)، وإلا TOTP المحلي.
- **المدعو قبل قبول دعوته (Q-44):** يدخل بـ SSO فقط إن أثبت المزود MFA، فتُبطل دعوته (`user.invitation_revoked` و `details.reason = "sso_login"`)؛ وإلا لا جلسة.
- **الجلسة للواجهة (Q-21):** `GET /auth/session`.
- **الإدارة:**
  - `PATCH /users/{id}` (الاسم والحالة).
  - `POST /users/{id}/mfa/reset` (Q-24): يعيد **رمز إعادة تسجيل** لمرة واحدة، مدته `identity.mfa_reset.ttl` (Q-35) ورابطه `/mfa-reset#<token>`، والاستجابة تحمل `purpose` (Q-37). المستخدم يفتحه بـ `POST /auth/mfa/reenroll/begin` (سر TOTP)، ثم `POST /auth/mfa/reenroll` (الرمز وكلمة مروره الحالية وأول رمز TOTP معاً). لا تسجيل بكلمة المرور وحدها.
  - `POST /users/{id}/invitation` (Q-23): يمحو كلمة المرور و MFA ورموز الاسترداد، ويبطل الجلسات والرموز السابقة، ويعيد دعوة جديدة مرة واحدة. لا يعيد المدير إصدار دعوته لنفسه.
  - `POST /users/{id}/password` للمستخدم نفسه فقط.
  - `POST /users/{id}/roles/structure` (Q-298 البند 3): يضيف صلاحية تعديل الهيكل (`org.manage`) إلى منحة إدارة قائمة أو يسحبها (`allowed`). لا تأتي مع أي منحة، ولا تُضاف على وحدة غير نشطة، ويظهر وضعها في `roles[].manages_structure`.
  - تغيير الدور أو كلمة المرور، والتعطيل، وإعادة تعيين MFA، وإعادة الإصدار: كلها تبطل كل جلسات المستخدم (`auth.session_revoked`).
- **مزودو SSO (T-019a و T-019b):** `GET/POST /sso/providers` و `PATCH /sso/providers/{id}` (ومنه التعطيل `enabled: false`) بإجراء `sso.provider.manage` لمدير النظام (Q-42).
  - لكل مستأجر تحت RLS، والبروتوكول (`oidc` أو `saml`) ثابت بعد الإنشاء. OIDC: المُصدِر، و `client_id`، ورابط العودة. SAML: EntityID المزود، ورابط SSO، وشهادات التوقيع (أكثر من واحدة للتدوير)، و EntityID مزود الخدمة، ورابط ACS، وسمة البريد اختيارياً. ومعهما نطاقات البريد المسموحة والتفعيل.
  - سر العميل مشفر بمفتاح بيانات المستأجر (T-021) مرتبطاً بصف المزود، ولا يظهر في أي استجابة؛ والشهادات تُعرض بصماتها (sha256) لا نصها.
  - التدقيق (Q-49): `sso.provider_created` و `sso.provider_updated` و `sso.provider_disabled` مرة لكل تغيير فعلي، و `details.fields` أسماء الحقول وحدها.
- **الرموز لمرة واحدة (T-022):** الدعوة ورمز إعادة التسجيل جدول واحد (`identity.invitations`) بعمود `purpose` (`invitation` أو `mfa_reset`)، فلا يصلح أحدهما مكان الآخر. إصدار أي رمز يبطل كل رمز سابق للمستخدم لم يُستخدم (`user.invitation_revoked`)، والإصدار والقبول يُسجَّلان (`user.invitation_issued` و `user.invitation_accepted`).
- **عنوان العميل (Q-18):** `X-Forwarded-For` يُقبل فقط من `config/trusted_proxies.toml`، أي شبكة backend في Compose.

## أسرار MFA (T-021)
- **سر TOTP مشفر على مستوى الحقل** (`mfa_secret_enc`، AES-256-GCM) بمفتاح بيانات المستأجر، والمفتاح مغلف بالمفتاح الرئيسي (`app/shared/crypto.py` و `app/shared/keyring.py`).
  - البيانات المرتبطة: المستأجر والعمود ومعرّف المستخدم، فلا يُفك السر إن نُسخ إلى صف أو مستأجر آخر.
  - لا عمود صريح بعد `migrations/0006`؛ الأسرار القائمة شُفِّرت في المعاملة نفسها.
- **رموز الاسترداد** تبقى sha256 فقط (لا تُشفَّر، فلا حاجة لاسترجاعها).
- **التدوير:** أضف نسخة مفتاح رئيسي، ثم `docker compose run --rm migrate python -m app.shared.keyring rotate` (بدور المالك).
- **التدقيق (Q-30):** إنشاء مفتاح المستأجر يكتب `key.data_key_created`، والتدوير يكتب `key.rotated` لكل مستأجر أُعيد تغليف مفتاحه، في سلسلة ذلك المستأجر.

## القيود المعروفة
1. **مزود المفتاح الرئيسي في الإنتاج غير منفذ بعد.**
   - `kms` و `vault` و `hsm` واجهات فقط (لا SDK ولا اتصال صادر)، و `local_file` يرفض الإقلاع في `production`.
   - فلا نشر إنتاجي حتى يُنفذ مزود خارجي في مهمة لاحقة.
2. **رابط الدعوة يُسلَّم يدوياً.** لا بريد صادر (لا اتصال صادر): يُعاد للمدير في الاستجابة، ومن `bootstrap` في المخرجات.
3. **دوال `SECURITY DEFINER` يملكها دور الهجرة (Q-19).**
   - المقصود: `tenant_by_slug` و `session_tenant` و `invitation_tenant` و `sso_state_tenant`.
   - إن صار مالك الهجرات غير superuser، يُمنح BYPASSRLS لدور مخصص لهذه الدوال فقط.
4. **رمز إعادة التسجيل يُسلَّم يدوياً** كرابط الدعوة (لا بريد صادر).
5. **خطوة تشفير الأسرار القائمة وأمر التدوير يعملان بدور المالك** ويريان كل المستأجرين، أي بافتراض Q-19 (مالك superuser).
6. **SAML بلا تشفير تأكيد ولا توقيع AuthnRequest ولا Single Logout:** `EncryptedAssertion` يُرفض؛ ولا مفتاح لمزود الخدمة. وشهادة المزود المنتهية ترفض التوقيع (فشل مغلق) حتى تُحدَّث.
7. **طلبات الدخول المنتهية (`identity.sso_login_states`) لا تُحذف آلياً بعد:** تُنظف مع مهام الاحتفاظ (C12/C13).
8. **الاتصال بمزود الهوية** صادر بطبيعته (DS-11.R004): إلى مُصدِر يضبطه مدير المستأجر، HTTPS فقط وبلا تحويل.
