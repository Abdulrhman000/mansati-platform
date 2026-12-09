## المهمة
T-019b: الدخول الموحد بـ SAML 2.0، ومعه متابعات Q-42 و Q-44 و Q-49 من T-019a. يشمل:
- إعداد مزود SAML لكل مستأجر بجانب OIDC في الجدول نفسه، وواجهة إدارته؛
- AuthnRequest بربط HTTP-Redirect، والرد بربط HTTP-POST إلى ACS، والتحقق منه بفشل مغلق؛
- الربط بمستخدم قائم بلا إنشاء تلقائي (Q-17)، و MFA من `AuthnContextClassRef` وإلا TOTP محلي (Q-12)؛
- إجراء مستقل لإدارة المزودين (Q-42)، ودخول المدعو بـ SSO (Q-44)، وأحداث تدقيق إعداد المزود (Q-49).

**التقسيم (حجم):** أربعة التزامات على هذا الفرع نفسه، كل منها أقل من 400 سطر خارج الاختبارات والأقفال:

| الالتزام | المحتوى | الأسطر |
|---|---|---|
| **T-019b1** | هجرة 0010، وإعداد مزود SAML، و Q-42، و Q-49 | 341 |
| **T-019b2** | طبقة البروتوكول (`saml.py`) بـ `signxml`، والتبعيات، ومزود الاختبار المحلي | 330 |
| **T-019b3** | تدفق الدخول (البدء و ACS)، والربط، و MFA، و Q-44 للبروتوكولين | 358 |
| **T-019b4** | التوثيق، وجدول الحالة، وهذا الوصف | انظر `git show --stat` |

## معرّفات DS المتأثرة (إلزامي)
- **DS-11.R004:** SSO مؤسسي (SAML/OIDC) و MFA. المزود يُضبط لكل مستأجر، والتحقق بالمعايير لا بـ SDK مزود، و MFA يُستوفى من المزود أو محلياً.
- **DS-12.R004:** Enterprise Auth & SSO Adapter: ربط هوية المزود بالمستخدم في جدول مستقل تحت RLS، والجلسة تحمل مزودها وبروتوكوله.

## ما الذي تغيّر

### المزودون — `migrations/0010` و `sso_providers.py` و `sso_routes.py` (T-019b1)
- **عمود `protocol`** (`oidc` أو `saml`) ثابت بعد الإنشاء، وقيد واحد يجعل حقول كل بروتوكول إلزامية له وفارغة للآخر. أعمدة OIDC صارت تقبل NULL لمزود SAML.
- **حقول SAML:**
  - EntityID المزود (يُقارن حرفياً؛ قد يكون `urn:` لا `https://`)؛
  - رابط SSO (`https://` فقط)؛
  - شهادات التوقيع PEM، أكثر من واحدة للتدوير (حتى 5 في الواجهة)؛
  - EntityID مزود الخدمة، ورابط ACS (`https://` فقط)؛
  - سمة البريد اختيارياً.
- **الشهادات:** كل عنصر شهادة X.509 واحدة صالحة، تُوحَّد ويُحذف المكرر. الاستجابة تعرض بصماتها (`idp_certificate_fingerprints`، sha256) لا نصها.
- **Q-42:** الإجراء الجديد `sso.provider.manage` في مصفوفة `authorize()` لـ `system_admin`، والنقاط الثلاث تستعمله بدل `settings.manage`.
- **Q-49:** `sso.provider_created` و `sso.provider_updated` و `sso.provider_disabled` (عقد `audit-event` 1.4.0):
  - حدث واحد لكل استدعاء فيه تغيير فعلي؛ و `enabled: false` ← `_disabled`، وغيره ← `_updated`؛
  - `details = {"fields": [...]}` بأسماء الحقول المتغيرة وحدها: لا سر ولا نص شهادة. السر يُعد متغيراً كلما أُرسل (لا يُقارن)؛
  - تعديل بلا تغيير، أو مرفوض بالصلاحية، أو بقيمة غير صالحة ← لا حدث.
- **إبطال الجلسات عند التعطيل** يكتب `auth.session_revoked` بـ `method` بروتوكول المزود.

### البروتوكول — `app/identity/saml.py` (T-019b2)
- **المكتبة (Q-41): `signxml` 5.3.1 فوق `lxml` 6.1.3** (معهما `certifi` تبعية لـ `signxml`). اخترتها على البديلين لأنها:
  - لا تحتاج حزمة نظام: `lxml` و `cryptography` بعجلات جاهزة manylinux و musllinux، فصورة `python:3.12-alpine` الحالية لا تتغير، ولا `Dockerfile` معدَّل؛
  - `python3-saml` يحتاج ربط `xmlsec` (مكتبة C، ومشاكل توافق معروفة مع إصدار `libxml2` في `lxml`)، و `pysaml2` يحتاج البرنامج `xmlsec1` في الصورة؛
  - مكتبة توقيع XML وحدها، فسطح المراجعة أصغر؛ وتدفق SAML نفسه (بناء الطلب والتحقق من الشروط) قليل الأسطر، فكتبته؛
  - مكتوبة بأنواع (`py.typed`)، وصيانتها نشطة؛ والإصداران قبل حد `EXCLUDE_NEWER` في `lockfile.py`.
- **AuthnRequest:** `ID` عشوائي (160 بت)، و `Destination` و `AssertionConsumerServiceURL` و `ProtocolBinding` HTTP-POST، و `Issuer` مزود الخدمة؛ DEFLATE خام ثم Base64 في `SAMLRequest`، ومعه `RelayState`. بلا توقيع (لا مفتاح لمزود الخدمة).
- **XML محصّن:** `resolve_entities=False` و `no_network=True` و `load_dtd=False` وبلا `huge_tree`، وأي DOCTYPE ← `dtd_forbidden`؛ وحد 256KB للرد.
- **التوقيع:**
  - بشهادات المزود المضبوطة وحدها (شهادة في `KeyInfo` لا تُعتمد)، تُجرب بالترتيب للتدوير؛
  - `RSA-SHA256/384/512` و ملخص `SHA-256/384/512` وحدها؛ SHA-1 يُرفض قبل التحقق (`weak_algorithm`)؛
  - توقيع التأكيد إلزامي، إلا أن يكون الـ Response كله موقّعاً فيغطيه. إن وُجد التوقيعان يُتحقق من كليهما.
- **منع التغليف (Signature Wrapping):**
  - تأكيد واحد فقط في الوثيقة كلها، ابناً مباشراً للـ Response؛ و `EncryptedAssertion` مرفوض؛
  - التوقيع ابن مباشر للعنصر الموقّع (`location="./"`)، ومرجعه واحد هو معرّف ذلك العنصر نفسه (`signature_reference`)؛
  - بعد التحقق لا يُقرأ إلا العنصر الذي أعادته المكتبة من النص الموقّع بعد التقنين (`signed_xml`)، فلا تصل التعليقات المحقونة ولا العقد غير الموقّعة.
- **الشروط:**
  - Response: الحالة `Success`، و `Destination` = ACS (إلزامي)، و `InResponseTo` موجود ويطابق، و `Issuer` إن وُجد؛
  - التأكيد: `Issuer` = EntityID المزود، و `Conditions` إلزامي و `NotBefore`/`NotOnOrAfter` بسماحية `identity.sso.clock_skew`، وكل `AudienceRestriction` يحوي EntityID مزود الخدمة؛
  - `SubjectConfirmation` بطريقة bearer واحد على الأقل صالح: `Recipient` = ACS، و `InResponseTo` يطابق بصمة الطلب المخزنة، و `NotOnOrAfter` إلزامي؛
  - NameID غير فارغ وطوله حتى 255، و `AuthnStatement` إلزامي.
  - رد بلا `InResponseTo` (يبدأ من المزود) ← `unsolicited`.
- **MFA (Q-12):** `AuthnContextClassRef` من ثابت: ملف REFEDS (`https://refeds.org/profile/mfa`)، و `multipleauthn` من Microsoft، و `MobileTwoFactorContract` و `MobileTwoFactorUnregistered` و `TimeSyncToken` و `SmartcardPKI`.

### تدفق الدخول — `sso.py` و `auth_routes.py` (T-019b3)
- **`GET /auth/sso/{provider_id}/start?tenant=<slug>`** نفسها للبروتوكولين، بحسب المزود:
  - SAML: طلب في `identity.sso_login_states` لا يُخزن منه إلا sha256 لـ `RelayState` (في `state_hash`) ولمعرّف AuthnRequest (في `nonce_hash`) ولرمز ربط المتصفح، بمدة `identity.sso.state_ttl`، ولمرة واحدة؛
  - cookie الربط `__Host-mansati_saml` بـ `HttpOnly` و `Secure` و **`SameSite=None`**، لأن المزود يرسل الرد بـ POST من موقعه فلا يصل cookie بـ `Strict` أو `Lax`. cookie OIDC يبقى `Strict`.
- **`POST /auth/saml/acs`** (ربط HTTP-POST):
  - الجسم `application/x-www-form-urlencoded` يُقرأ بحد للحجم وبعدد حقول محدود (بلا مكتبة multipart)؛
  - يُستهلك الطلب أولاً بـ `RelayState`، ثم ربط المتصفح، والمدة، وتفعيل المزود، ثم `validate_response`؛ والمزود من الطلب المعلق لا من العميل؛
  - الرد دائماً 303 إلى `/sso/callback?saml=active|mfa_pending|failed`، بلا سبب؛ والنجاح يضع cookies الجلسة كما في `/auth/login`، ويزيل cookie الربط.
- **الربط (Q-17)** كما في OIDC: أول دخول بالبريد (من السمة المضبوطة، وإلا من NameID بصيغة `emailAddress`) في نطاق مسموح لمستخدم نشط ← `(provider_id, NameID)` في `identity.sso_identities`؛ وبعده NameID وحده. لا إنشاء تلقائي أبداً.
- **MFA:** `AuthnContext` متعدد العوامل ← جلسة نشطة؛ وإلا `mfa_pending` يكملها `/auth/mfa/verify`؛ ومن لا TOTP له لا جلسة (`mfa_required`).
- **Q-44 (للبروتوكولين):** المدعو (بلا كلمة مرور بعد):
  - بلا MFA من المزود ← لا جلسة، والسبب `invitation_pending` (كان `mfa_required` في OIDC)؛
  - مع MFA من المزود ← جلسة نشطة، وتُبطل دعوته المعلقة في المعاملة نفسها بحدث `user.invitation_revoked` و `details = {"count": n, "reason": "sso_login"}`. الدخول التالي لا يكتب حدثاً ثانياً.
- **مسار مشترك للبروتوكولين:** الاستهلاك وتدقيق الفشل، والإصدار، والربط. `state` من بروتوكول لا يُقبل في نقطة الآخر (`protocol_mismatch`). الجلسة تُعرّف `method = "saml"` من بروتوكول مزودها (`sessions.find`).

### التدقيق
- `auth.login_succeeded`: `method = "saml"` و `mfa_method = "idp_authn_context"` و `provider_id` و `linked`؛ وبعد TOTP `{"mfa_method": "totp", "method": "saml"}`.
- `auth.login_failed` بـ `method = "saml"` و `provider_id` والسبب، ومنها: `unsigned_assertion` و `bad_signature` و `weak_algorithm` و `signature_reference` و `assertion_count` و `encrypted_assertion` و `dtd_forbidden` و `bad_xml` و `invalid_issuer` و `invalid_audience` و `invalid_destination` و `invalid_recipient` و `invalid_in_response_to` و `unsolicited` و `expired` و `not_yet_valid` و `no_bearer` و `idp_status`، وأسباب الربط و MFA وربط المتصفح كما في OIDC.
- POST بلا `RelayState` صالح (ومنه الرد الذي يبدأ من المزود بلا طلب) لا يُكتب له حدث: لا مستأجر نكتب في سلسلته، مثل `state` مجهول في OIDC.

### التوثيق
- **`app/identity/README.md`:** تدفق SAML، والإدارة بـ `sso.provider.manage`، و Q-44، و Q-49. القيد 6 القديم (لا تدقيق لإعداد المزود) حُل، وحل محله قيد SAML (أدناه).
- **`05-builder-handoff.md`:** جدول الحالة فقط: T-019a مدموج (`6b35be3`)، و T-019b بانتظار المراجعة.

## معايير القبول المتأثرة (A1–A17)
- **A6 (العزل):** مزود مستأجر لا يُبدأ به الدخول باسم مستأجر آخر؛ مزود مستأجر يقبل نطاق مستأجر آخر لا يرى مستخدميه؛ طلبات الدخول والربط تحت RLS.
- **A9 (التبعيات):** `pip-audit` بلا ثغرات بعد إضافة `signxml` و `lxml` و `certifi`.
- **قبول T-019 (02 C1):** مزودا اختبار محليان بلا اتصال صادر (`tests/fake_idp.py` و `tests/fake_saml_idp.py`).

## الاختبارات
- [x] **الإجمالي مع PostgreSQL 16:** 1591 ناجحاً، والتغطية 99.27%. `saml.py` و `sso.py` و `sso_providers.py` و `sso_routes.py` و `auth_routes.py` و `sessions.py` و `invitations.py` بلا سطر غير مغطى.
- [x] **مزود SAML محلي (`tests/fake_saml_idp.py`):** مفتاح RSA وشهادة ذاتية التوقيع مولدان في الاختبار، يفك AuthnRequest من رابط HTTP-Redirect، ويصدر Response بتوقيع التأكيد أو الرد أو كليهما بـ `signxml`، مع تحكم بكل شرط. لا مفتاح خاص في المستودع.
- [x] **جديد (`tests/unit/test_saml.py`، بلا قاعدة):**
  - المسار السعيد بثلاثة أشكال للتوقيع، والبريد من السمة أو NameID، وسياق كلمة المرور ليس MFA، وذهاب AuthnRequest وإيابه؛
  - تأكيد غير موقّع، وتوقيع بمفتاح آخر (ومعه شهادته في `KeyInfo`)، ومحتوى معدل بعد التوقيع (تأكيد أو رد)؛
  - SHA-1 في التوقيع، وملخص SHA-1 معلن؛
  - التغليف: تأكيد غير موقّع محقون، وتأكيد موقّع منقول إلى `Extensions` مع تأكيد شرير يحمل توقيعه، وتوقيع منقول وحده، وتوقيع يرجع إلى عنصر داخلي، وتأكيد متداخل، و `EncryptedAssertion`؛
  - تدوير الشهادات (القديمة والجديدة مقبولتان، وغير المضبوطة مرفوضة)؛
  - 16 حالة شروط: `Issuer` و `Audience` و `Destination` (خاطئ أو مفقود) و `Recipient` و `InResponseTo` (مفقود أو مجهول، في الرد أو التأكيد) والحالة وطريقة التأكيد وانتهاء bearer والتأكيد (ومعه كسور سبعة أرقام) و `NotBefore` في المستقبل وزمن غير صالح؛
  - سماحية الساعة في الاتجاهين، والبنية الإلزامية، وترميز غير صالح، وحجم زائد، وجذر خاطئ؛
  - XXE بكيان خارجي، وتوسع كيانات، و DTD خارجي.
- [x] **جديد (`tests/integration/test_saml_pg.py`، عبر HTTP):**
  - الربط بالبريد ثم بـ NameID وحده، و `method = "saml"` في الجلسة والتدقيق، وسلسلة التدقيق سليمة؛ والبريد من سمة مضبوطة؛
  - MFA من `AuthnContext` ← نشطة، وبدونه ← `mfa_pending` ثم TOTP؛ وبعد إعادة تعيين MFA ← `mfa_required`؛
  - **17 حالة رفض** عبر HTTP بسببها المدقق: غير موقّع، ومزور، وتغليفان، و XXE، و SHA-1، و Issuer و Audience و Destination و Recipient خاطئة، ومنتهٍ (الشروط و bearer)، و NotBefore في المستقبل، و InResponseTo مجهول، وغير مطلوب، ونطاق غير مسموح، ومستخدم مجهول (لا يُنشأ)؛
  - إعادة تشغيل الرد نفسه (بـ `RelayState` نفسه، ثم مع طلب جديد ← `invalid_in_response_to`)، و POST بلا `RelayState` أو بلا `SAMLResponse` أو بـ JSON أو بحجم زائد أو بغير ASCII؛
  - العودة من متصفح آخر (بلا cookie الربط)، وطلب منتهٍ؛
  - مستخدم معطل أو مقفل، ومزود معطل (يبطل جلسات SAML بحدث واحد بـ `method = "saml"`، ويرفض طلباً بدأ قبله، ولا يبدأ جديداً)، وتدوير الشهادة عبر تعديل المزود؛
  - `state` لا يعبر بين البروتوكولين في الاتجاهين، والعزل بين المستأجرين.
- [x] **Q-44 للبروتوكولين:** `test_pending_invitee_needs_idp_mfa_which_revokes_the_invitation` (SAML) و `test_pending_invitee_needs_amr_mfa_which_revokes_the_invitation` (OIDC، بدل الاختبار القديم): لا جلسة بلا MFA، وحدث إبطال واحد بـ `reason = "sso_login"`، والرمز لا يُستعمل بعده.
- [x] **Q-42:** مصفوفة الصلاحيات القائمة (خمسة أدوار × ثلاث عمليات) مع الإجراء الجديد، و `authorize()` لكل دور، و `test_authorize.py` بالمصفوفة المتوقعة.
- [x] **Q-49:** تسلسل الأحداث لمزود SAML (إنشاء، وتعديل، وتعديل بلا تغيير، وتعطيل، وتعطيل مكرر، وإعادة تفعيل) ولمزود OIDC (تدوير السر)، كل حدث مرة واحدة، بلا سر ولا شهادة؛ ورفض الصلاحية والقيمة غير الصالحة بلا حدث.
- [x] **الفحوص:**
  - `lockfile.py verify`: نجح، والقفلان مولدان بـ `lockfile.py compile`.
  - `ruff check` و `ruff format --check` و `mypy`: نجحت.
  - `check_claims.py`: نجح.
  - `pip-audit -r requirements.lock --require-hashes --disable-pip`: لا ثغرات معروفة.
  - `build.py --check`: `errors=0`.
  - صورة api: `docker build` بلا تعديل على `Dockerfile`، و `import signxml, lxml` و `app.identity.saml` داخلها.

## التزام القواعد الصلبة (CLAUDE.md §3)
- [x] **مكتبة توقيع XML واحدة:** `signxml==5.3.1` و `lxml==6.1.3` بالبصمات في القفلين (و `certifi` متعدية)، تحت Q-41. لا SDK لمزود بعينه، ولا حزمة نظام.
- [x] **لا اتصال صادر جديد:** لا جلب Metadata؛ المتصفح ينقل الطلب والرد، والخادم لا يتصل بمزود SAML أبداً. `no_network=True` في المحلل.
- [x] **لا أسرار:** RelayState ومعرّف الطلب ورمز الربط بصمات فقط؛ الشهادات عامة؛ تفاصيل التدقيق أسماء حقول ومعرّفات وأسباب.
- [x] **الأرقام:** لا إعداد جديد. `identity.sso.state_ttl` و `identity.sso.clock_skew` مستعملان كما هما. الثوابت الجديدة ثوابت بروتوكول وأمن (انظر السؤال 6).
- [x] **لا تعديل على العقود** ولا المسارات المحمية: الأحداث من `audit-event` 1.4.0 القائم.

## افتراضات وأسئلة
1. **الحجم:** 1029 سطراً متغيراً خارج الاختبارات والأقفال والتوثيق، في ثلاثة التزامات كود (341 و 330 و 358)، كل منها أقل من 400؛ والتوثيق في الرابع. الاختبارات 1111 سطراً جديداً أو معدلاً.
2. **Q-41 والنص "SAML مع xmlsec":** القرار يذكر xmlsec، واخترت `signxml` (توقيع XML بـ `cryptography` و `lxml`، بلا xmlsec) لأنه البديل الوحيد بلا حزمة نظام، كما طلبت المهمة. **سؤال:** هل يُعدَّل نص Q-41 ليذكر `signxml`؟ وتُراجع المكتبتان في T-012.
3. **`[افتراض]` الرد بعد ACS:** 303 إلى `/sso/callback?saml=<active|mfa_pending|failed>`؛ الواجهة تقرأ رمز CSRF من cookie `__Host-mansati_csrf` (مقروء)، وتنتقل إلى `/auth/mfa/verify` إن كانت الحالة `mfa_pending`. **على T-011:** صفحة `/sso/callback` تعالج المعامل `saml` بجانب `code` و `state` لـ OIDC (Q-43). رابط ACS المضبوط في المزود نقطة الـ API، ويُفترض أن الواجهة والـ API على الأصل نفسه خلف nginx.
4. **`[افتراض]` cookie الربط بـ `SameSite=None`:** لازم لربط HTTP-POST من موقع المزود. الحماية من CSRF الدخول باقية لأن قيمته عشوائية ومربوطة بالطلب. cookies الجلسة تبقى `Strict`؛ وتُضبط في رد التنقل العلوي، والطلبات التالية من الواجهة نفسها.
5. **`[افتراض]` حدود SAML في V1.0:** لا `EncryptedAssertion` (يُرفض)، ولا توقيع AuthnRequest (لا مفتاح لمزود الخدمة)، ولا Single Logout، ولا استيراد Metadata (اختياري في المهمة، وتركته لصغر الإعداد اليدوي). شهادة المزود المنتهية ترفض التوقيع حتى تُحدَّث (فشل مغلق). **سؤال:** هل يلزم أي منها قبل GA؟
6. **`[افتراض]` ثوابت في الكود لا في `config/`** (مثل Q-46): أصناف `AuthnContext` المعتبرة MFA، والخوارزميات المسموحة، وحد 256KB للرد، وحد 5 شهادات في الواجهة. **سؤال:** هل يُنقل حد الحجم إلى `config/`؟
7. **`[افتراض]` Q-44:** "المدعو" = مستخدم بلا كلمة مرور بعد (`password_hash IS NULL`). الإبطال يشمل كل رموزه المفتوحة (`revoke_open` القائمة)، وفاعل الحدث المستخدم نفسه. سبب الرفض بلا MFA صار `invitation_pending` في OIDC أيضاً، ليميَّز من `mfa_required` (مستخدم قَبِل دعوته ثم أُعيد تعيين MFA له).
8. **`[افتراض]` Q-49:** `details` = `{"fields": [...]}` وحده، بلا البروتوكول. حدث واحد لكل استدعاء: `_disabled` إن صار `enabled` كاذباً ولو تغيرت معه حقول أخرى، وإلا `_updated`؛ وإعادة التفعيل `_updated`. تعديل بلا تغيير فعلي لا يكتب حدثاً.
9. **`[افتراض]` Q-42:** `settings.manage` باقٍ في المصفوفة لإعدادات أخرى قادمة؛ لم يعد يمنح إدارة المزودين.
10. **قيود معروفة (من T-019a):** طلبات الدخول المنتهية لا تُحذف آلياً بعد (مع C12/C13)؛ و POST بلا `RelayState` صالح لا يُدقَّق لأنه بلا مستأجر.
11. **لا تغيير مطلوب في مسار محمي أو عقد.**
12. **بيئة التحقق محلياً:** Python 3.12.16 في بيئة افتراضية خاصة بالفرع مثبتة من `requirements-dev.lock`، والقاعدة `postgres:16.16-alpine3.25` مؤقتة.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
