# 02 — مواصفات المكونات

**هيكل الملف:**
- **القسم أ:** مكونات V1.0 مرتبة بالركائز الخمس، بمواصفات قابلة للبناء. تشمل النواة (C0–C19) والمكونات الجديدة (C21–C31 و C35 و C37).
- **القسم ب:** مكونات الإصدارات اللاحقة (C32–C34، C36، C38، وحزم V1.1–V2.0).

**المراجع:**
- رموز البنود (`X-07`، `P-07`…) من [سجل المساءلة](00-scope-accountability-ledger.md).
- رموز المنافذ (`S1`–`S14`) من §3 في السجل.
- **المتطلبات العميقة** (`DS-xx.Rnnn`) من [`deep-specs/`](deep-specs/README.md).

**قاعدة إلزامية (P-14):**
- كل مكوّن يحمل سطر "المتطلبات العميقة" المولَّد من [مصفوفة التتبع](deep-specs/98-traceability.md).
- كل PR يمس مكوّناً يذكر معرّفات DS التي ينفذها.
- متطلبات "كل المكونات" (`ALL`) تنطبق على الجميع:
  - DS-01.R001: فصل الذكاء عن التنفيذ.
  - DS-01.R010: دستور قابل للضبط.
  - DS-01.R011: التعريف.

**دستور الأرقام (P-01):**
- كل رقم في هذا الملف (حدود، ومهل، وعتبات، وأحجام) قيمة افتراضية `[تقدير]` تُقرأ من إعداد، لا ثابت في الكود.
- يُعدَّل كل رقم بالإعداد على مستوى المستأجر أو الباقة أو الإطار، ويُعاير بالقياس.

# القسم أ: مكونات V1.0

## متطلبات غير وظيفية عامة
| البند | القيمة الافتراضية |
|---|---|
| زمن استجابة API لغير الصياغة | p95 ≤ 500ms لـ 50 مستخدماً متزامناً لكل مستأجر `[تقدير]` |
| الصياغة والمحركات الثقيلة | غير متزامنة عبر طابور المهام. A3 ≤ 10 دقائق للمعيار الفرعي |
| التوفر | SaaS: 99.5% شهرياً `[هدف]`. المحلي والسيادي: حسب عتاد الجهة |
| النسخ الاحتياطي | يومي مشفر داخل الدولة. RPO ≤ 24 س و RTO ≤ 8 س (A10) |
| السجلات التقنية | JSON مُهيكل بلا محتوى أدلة، يُحتفظ به 30 يوماً |
| اللغة | العربية أولاً، RTL، عزل BiDi، وأرقام بتنسيق المستأجر |
| الاتصال الصادر | بوابة النماذج المُعدَّة فقط، ومحول Marketplace من مستوى التجارة فقط (مجاميع، بلا بيانات مستأجر) |
| تعدد المستأجرين | عزل بمخطط لكل مستأجر و `tenant_id` في كل صف، مع اختبار تسرب عابر للمستأجرين في CI |

---

## النواة

### C0. `deploy`: النشر والتغليف
- **الغرض:** تغليف واحد لثلاثة أنماط نشر:
  1. **SaaS متعدد المستأجرين:** AWS، باقة Core.
  2. **VPC مخصص:** باقة Gov.
  3. **محلي أو معزول:** باقة Sovereign.
- **التنفيذ:**
  - صور حاويات موقعة (Cosign)، و SBOM، وفحص CVE.
  - Helm chart و CloudFormation لـ Marketplace، و Docker Compose للتطوير والمحلي الصغير.
  - قيم Helm تحدد الصور المسموح سحبها لكل باقة (M51).
  - الوحدات الجوهرية مجمّعة (Nuitka/Cython)، والصور في ECR الخاص بـ Marketplace (M-03).
- **القبول:**
  - نشر نظيف في الأنماط الثلاثة من المصدر نفسه.
  - التحقق من التوقيع قبل التشغيل.
  - صفر ثغرات حرجة أو عالية (A9).
  - اجتياز مراجعة FTR.
- **المتطلبات العميقة:** [DS-10.R008](deep-specs/DS-10-technical-kernel.md#ds-10r008)، [DS-10.R012](deep-specs/DS-10-technical-kernel.md#ds-10r012)، [DS-11.R005](deep-specs/DS-11-cyber-compliance.md#ds-11r005)، [DS-12.R003](deep-specs/DS-12-commercial-marketplace.md#ds-12r003)، [DS-11.R007](deep-specs/DS-11-cyber-compliance.md#ds-11r007)، [DS-11.R008](deep-specs/DS-11-cyber-compliance.md#ds-11r008)، [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009)، [DS-11.R011](deep-specs/DS-11-cyber-compliance.md#ds-11r011)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012)، [DS-11.R014](deep-specs/DS-11-cyber-compliance.md#ds-11r014)، [DS-11.R015](deep-specs/DS-11-cyber-compliance.md#ds-11r015)، [DS-11.R016](deep-specs/DS-11-cyber-compliance.md#ds-11r016)، [DS-12.R011](deep-specs/DS-12-commercial-marketplace.md#ds-12r011)، [DS-11.R018](deep-specs/DS-11-cyber-compliance.md#ds-11r018)

### C1. `identity`: الهوية والمستأجرون
- **الغرض:** الدخول، و SSO، و MFA، والأدوار، والنطاقات، والجلسات، والمستأجرون.
- **الواجهات:**
  - `POST /auth/login` → تحدٍّ MFA (TOTP أو WebAuthn).
  - `POST /auth/mfa` → جلسة (Cookie HttpOnly، Secure، SameSite=Strict).
  - `GET /auth/sso/{idp}/start` و `POST /auth/sso/{idp}/callback`: SAML 2.0 و OIDC خلف واجهة `IdentityProvider` (C-05).
  - `POST /auth/logout`.
  - `GET/POST/PATCH /users` و `POST /users/{id}/roles`.
  - داخلياً: `current_tenant()` من الجلسة، ولا يُقبل `tenant_id` من العميل.
- **الأمن:**
  - Argon2id.
  - قفل بعد 5 محاولات `[تقدير]`.
  - جلسة خاملة 30 دقيقة ومطلقة 8 ساعات `[تقدير]`.
  - إبطال الجلسات عند تغيير الدور.
  - **MFA إلزامي لكل المستخدمين** (DS-11.R010، والنص الخام M47.L008 يحكم). مستخدم SSO يستوفيه من مزود الهوية إن أثبتت المطالبة (`amr` أو `AuthnContext`) عاملاً ثانياً، وإلا يُطلب TOTP محلياً. لا إعداد يعفي أي دور.
- **أنماط الفشل:** القاعدة أو مزود الهوية غير متاح → رفض (فشل مغلق).
- **القبول:**
  - A6.
  - اختبارات القفل والجلسة و SSO بمزودَي اختبار.
  - اختبار عدم التسرب بين مستأجرين.
- **المتطلبات العميقة:** [DS-11.R001](deep-specs/DS-11-cyber-compliance.md#ds-11r001)، [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003)، [DS-11.R004](deep-specs/DS-11-cyber-compliance.md#ds-11r004)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009)، [DS-11.R010](deep-specs/DS-11-cyber-compliance.md#ds-11r010)

### C9. `model_gateway`: بوابة النماذج
- **الواجهة الداخلية:** `generate(task_type, messages, max_tokens, data_classification, register) -> GenerationResult`.
- **فئات المحولات:**
  - `local`: OpenAI-compatible.
  - `sovereign_private`: نقطة خاصة داخل الدولة يعتمدها المستأجر صراحة، باتفاقية معالجة بيانات.
  - `hosted_public`
  - `mock`
- **الإعداد:** `config/model-routing.yaml`، لكل `task_type`:
  - سلسلة `fallback_chain`.
  - المهلة.
  - `reasoning_effort`.
  - علامة `g2_certified` لكل محول ونموذج.
- **قواعد قبل الاستدعاء:**
  1. **التصنيف:** `confidential` فما فوق ← `local` أو `sovereign_private` فقط.
  2. **الصياغة العربية:** لا يُوجَّه إليها محول بلا `g2_certified=true` (P-09).
  3. **سقوف التوكنز:** للمستأجر والإدارة والقدرة. عند التجاوز يُرفض الاستدعاء ويُطلق `TokenCapReached`.
- **المرونة:** قاطع دائرة لكل محول (عتبة أخطاء ونافذة قابلتان للضبط)، ثم التدرج: المحول التالي ← الوضع الحتمي فقط. عند التدرج يظهر للمستخدم: "الصياغة معلقة" (A8، G-10).
- **التسجيل:** `model_invocation` بـ `prompt_sha256` والطول والمحول والتوكنز والتكلفة، دون النص الكامل.
- **القبول:**
  - اختبار التوجيه حسب التصنيف.
  - اختبار منع غير المعتمد في G2.
  - اختبار القاطع.
  - A7 و A8.
- **المتطلبات العميقة:** [DS-10.R002](deep-specs/DS-10-technical-kernel.md#ds-10r002)، [DS-10.R009](deep-specs/DS-10-technical-kernel.md#ds-10r009)، [DS-10.R014](deep-specs/DS-10-technical-kernel.md#ds-10r014)، [DS-11.R002](deep-specs/DS-11-cyber-compliance.md#ds-11r002)، [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003)، [DS-10.R027](deep-specs/DS-10-technical-kernel.md#ds-10r027)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012)، [DS-10.R031](deep-specs/DS-10-technical-kernel.md#ds-10r031)، [DS-05.R007](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r007)

### C10. `audit`: سجل التدقيق
- **الحساب:** `hash = sha256(prev_hash || canonical_json(event_without_hash))`، بقفل استشاري لضمان الترتيب.
- **الفاعلون:** `user` و `system` و `job` و `agent` (بـ `agent_id` ومشرفه).
- **الواجهات:**
  - `GET /audit`
  - `POST /audit/verify`
  - `GET /audit/export` (JSON Lines)
  - `GET /audit/siem` و `PUT /audit/siem/destination` و `POST /audit/siem/{approve,resume,stop}`: تصدير كل حدث إلى SIEM الجهة برسالة CEF على Syslog-TLS (CR-003، T-210). التسليم مرة على الأقل بمعرّف ثابت، والوجهة يعتمدها غير من حررها.
- **الصلاحيات:** مستخدم التطبيق لا يملك `UPDATE` ولا `DELETE`.
- **القبول:** التعديل اليدوي يُكتشف بموضعه.
- **المتطلبات العميقة:** [DS-11.R001](deep-specs/DS-11-cyber-compliance.md#ds-11r001)، [DS-10.R016](deep-specs/DS-10-technical-kernel.md#ds-10r016)، [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003)، [DS-11.R006](deep-specs/DS-11-cyber-compliance.md#ds-11r006)، [DS-01.R008](deep-specs/DS-01-identity-principles.md#ds-01r008)، [DS-11.R013](deep-specs/DS-11-cyber-compliance.md#ds-11r013)، [DS-11.R017](deep-specs/DS-11-cyber-compliance.md#ds-11r017)، [DS-11.R018](deep-specs/DS-11-cyber-compliance.md#ds-11r018)

### C11. `licensing`: الرخصة
- **الغرض:** التحقق من الرخصة الموقعة Ed25519 (ADR-001) عند الإقلاع وكل ساعة.
- **المصدر حسب نمط النشر:**
  - **SaaS:** الحقول تأتي من استحقاق Marketplace عبر C28.
  - **السيادي والمحلي:** رخصة دون اتصال.
- **السلوك:**
  - توقيع غير صالح ← لا إقلاع.
  - انتهاء ضمن مهلة السماح ← تنبيه.
  - بعد المهلة ← **إنفاذ متدرج**: قراءة وتدقيق وتصدير، دون احتجاز البيانات.
  - رجوع الساعة ← قراءة فقط.
- **القبول:** اختبارات الحالات الأربع، والتبديل بين المصدرين.
- **المتطلبات العميقة:** [DS-12.R001](deep-specs/DS-12-commercial-marketplace.md#ds-12r001)، [DS-12.R002](deep-specs/DS-12-commercial-marketplace.md#ds-12r002)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-03.R004](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r004)، [DS-03.R006](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006)، [DS-12.R007](deep-specs/DS-12-commercial-marketplace.md#ds-12r007)، [DS-12.R011](deep-specs/DS-12-commercial-marketplace.md#ds-12r011)، [DS-12.R012](deep-specs/DS-12-commercial-marketplace.md#ds-12r012)، [DS-12.R013](deep-specs/DS-12-commercial-marketplace.md#ds-12r013)، [DS-12.R018](deep-specs/DS-12-commercial-marketplace.md#ds-12r018)

### C12. `retention` و `tenant_export`
- **الغرض:**
  - جدول ADR-005 يومياً.
  - تصدير المستأجر كاملاً.
  - حذف المستأجر عند إلغاء الاشتراك بعد مهلة قابلة للضبط، مع شهادة حذف.
- **المبني (T-213، الجزء الأول):** النسخ الاحتياطي المشفر والاستعادة إلى قاعدة فارغة والتحقق بعدها، في `app/audit/backup/` (دليل التشغيل في `README.md` هناك). النسخة لا تُستعاد بلا المفتاح الرئيسي. التصدير وحذف الجهة لم يُبنيا بعد.
- **المبني (T-213-cont، الجزء الثاني):** طلب تصدير الجهة أو حذفها باعتماد شخصين، وتصدير كامل بصيغ مفتوحة ببيان موقع وأداة فحص تعمل دون المنصة، وحذف بشهادة موقعة تذكر ما عُدّ وما بقي، في `app/audit/tenant_exit/`. لا يعمل أي منهما على تثبيت حقيقي قبل قرار المالك بحماية ملف التصدير ومدة النافذة. سجل التدقيق لا يُحذف.
- **المبني (T-213-cont، الجزء الأول):** مدد احتفاظ لكل جهة يعتمدها شخصان، ومعاينة بأعداد وأسباب، وحذف دفعات بعد اعتماد غير الطالب، وحجز قانوني، ومنع حذف ما يذكره سجل آخر، في `app/audit/retention/`. لا مدة افتراضية. وأمر `prune` للنسخ القديمة لا يحذف قبل قرار بالمدة.
- **المتطلبات العميقة:** [DS-11.R005](deep-specs/DS-11-cyber-compliance.md#ds-11r005)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009)، [DS-03.R021](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r021)، [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006)

### C13. `jobs`: طابور المهام والجدولة
- **التنفيذ:** جدول `jobs` مع `FOR UPDATE SKIP LOCKED`، وجدولة دائمة (cron مخزن) تصمد بعد إعادة التشغيل (K-12).
- **الطابور الآمن:** تخزين وإعادة إرسال للموصلات المتعطلة (F-11 للمكتب الخلفي).
- **تصدير SIEM:** المهمة `audit.siem_deliver` تقرأ سلسلة التدقيق من موضع محفوظ، وفشل الوجهة حال لها تراجعها وقاطعها، فلا يستنفد محاولات المهمة (CR-003، T-210).
- **القبول:**
  - لا تنفيذ مزدوج، و**حجز مهمة واحدة بالضبط لكل استدعاء** أياً كانت خطة المخطِّط (المرشح في CTE بـ `MATERIALIZED`؛ الترحيل 0027، Q-214).
  - احترام حد المحاولات.
  - استئناف الجدولة بعد إعادة التشغيل.
- **المتطلبات العميقة:** [DS-10.R003](deep-specs/DS-10-technical-kernel.md#ds-10r003)، [DS-10.R004](deep-specs/DS-10-technical-kernel.md#ds-10r004)، [DS-10.R007](deep-specs/DS-10-technical-kernel.md#ds-10r007)، [DS-10.R010](deep-specs/DS-10-technical-kernel.md#ds-10r010)، [DS-10.R020](deep-specs/DS-10-technical-kernel.md#ds-10r020)، [DS-10.R027](deep-specs/DS-10-technical-kernel.md#ds-10r027)، [DS-10.R031](deep-specs/DS-10-technical-kernel.md#ds-10r031)

### C15. `capability`: سجل القدرات والباقات (S1)
- **الواجهات الداخلية:**
  - `capability_check(name)`
  - `quota_check(kind, amount)`
  - `GET /admin/capabilities`
  - `PATCH /admin/capabilities/{name}`: لوحة المفاتيح لمدير النظام، ضمن حدود الباقة.
- **كتالوج الباقات:** بيانات موقعة في `config/tiers/*.yaml`، لكل باقة:
  - `max_active_agents`.
  - `enabled_packs`.
  - `connectors`.
  - `deployment`.
  - `features`.
  - `token_budget`.
  - القيم الافتراضية من M51 (15 / 50 / غير محدود) **قابلة للتعديل**.
- **أنماط التفعيل:**
  - `lean`: افتراضي.
  - `on_demand`.
  - `scheduled`.
  - `threshold`: محرك حتمي يطلقه عند تجاوز عتبة (G-04).
- **قواعد:**
  - القدرة غير المذكورة ← `Denied`.
  - تجاوز السقف ← رفض بزر "ترقية الباقة".
  - **الباقة تحد العدد والنطاق، لا جودة الوكيل.**
- **القبول:** اختبار لكل حد في كل باقة، واختبار التفعيل بالعتبة.
- **العقد:** [capability-entitlement](03-data-contracts/capability-entitlement.schema.json)، ويُوسَّع بـ `tier_catalog_version`.
- **المتطلبات العميقة:** [DS-11.R001](deep-specs/DS-11-cyber-compliance.md#ds-11r001)، [DS-07.R001](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r001)، [DS-12.R005](deep-specs/DS-12-commercial-marketplace.md#ds-12r005)، [DS-12.R007](deep-specs/DS-12-commercial-marketplace.md#ds-12r007)، [DS-12.R014](deep-specs/DS-12-commercial-marketplace.md#ds-12r014)، [DS-12.R015](deep-specs/DS-12-commercial-marketplace.md#ds-12r015)، [DS-03.R013](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r013)، [DS-03.R015](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r015)، [DS-03.R016](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r016)، [DS-03.R017](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r017)، [DS-03.R020](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r020)، [DS-03.R023](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r023)، [DS-13.R007](deep-specs/DS-13-front-office.md#ds-13r007)، [DS-09.R011](deep-specs/DS-09-governance-maturity.md#ds-09r011)، [DS-03.R027](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r027)

### C16. `agents`: سجل الوكلاء ومحمّل المهارات (S2، S9)
- **الواجهات:**
  - `GET /agents`
  - `POST /agents/{id}/deploy|suspend|retire`
  - `PATCH /agents/{id}/supervisor`
  - داخلياً: `load_skills()` و `resolve_stage(stage)`
- **تعريف الوكيل:** يضيف الحقول التالية:
  - `lens: micro|macro`.
  - `placement`: عقدة في الرسم المؤسسي.
  - `supervisor_user_id`: إلزامي، طبقة الحوكمة الثالثة.
  - `maturity_level`.
  - `framework_refs`.
- **حوكمة المهارات (G-03):** يرفض المحمّل الإقلاع في الحالات التالية:
  1. **R1:** مدخل يتيم، أو مخرج لا يستهلكه أحد ولا يصب في مخرج نهائي.
  2. **R2:** مهارتان بالدور نفسه، أو مهارة `deterministic` بلا `engine_ref`، أو `llm_assisted` بأدوات أو بلا اعتماد بشري.
  3. **R3:** تفعيل خارج المرحلة.
  4. **الاستحقاق:** `requires_capability` غير مستحقة.
  5. **النضج:** `autonomy_max` فوق `maturity_level` المعتمد.
- **قاعدة:** المستوى لا يتغير إلا بحدث `PromotionApproved` من C24.
- **القبول:** اختبار رفض لكل قاعدة، واختبار تحميل ناجح لفرق V1.0.
- **المتطلبات العميقة:** [DS-10.R001](deep-specs/DS-10-technical-kernel.md#ds-10r001)، [DS-10.R005](deep-specs/DS-10-technical-kernel.md#ds-10r005)، [DS-09.R001](deep-specs/DS-09-governance-maturity.md#ds-09r001)، [DS-10.R013](deep-specs/DS-10-technical-kernel.md#ds-10r013)، [DS-10.R017](deep-specs/DS-10-technical-kernel.md#ds-10r017)، [DS-09.R002](deep-specs/DS-09-governance-maturity.md#ds-09r002)، [DS-10.R020](deep-specs/DS-10-technical-kernel.md#ds-10r020)، [DS-09.R003](deep-specs/DS-09-governance-maturity.md#ds-09r003)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R004](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r004)، [DS-03.R005](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r005)، [DS-11.R008](deep-specs/DS-11-cyber-compliance.md#ds-11r008)، [DS-02.R002](deep-specs/DS-02-org-consciousness.md#ds-02r002)، [DS-09.R005](deep-specs/DS-09-governance-maturity.md#ds-09r005)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012)، [DS-03.R019](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r019)، [DS-03.R022](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r022)، [DS-13.R005](deep-specs/DS-13-front-office.md#ds-13r005)، [DS-03.R028](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r028)

### C17. `engines`: مركز المحركات الحتمية (S4)
- **الواجهة:** `run(engine_id, inputs, triggered_by) -> DecisionRecord`، مع `input_hash` و `output_hash` والتحقق من المخطط.
- **محركات V1.0:**

  | المحرك | التقنية | يخدم |
  |---|---|---|
  | `coverage.weighted` | Decimal | C5 |
  | `maturity.rubric` | — | RADAR/ADLI |
  | `schedule.cpsat` | OR-Tools | دورة التميز، والمسار الحرج، و"ماذا لو" |
  | `graph.value_chain` و `graph.cascade` و `graph.capability_gap` و `graph.dependency` | NetworkX | سلسلة القيمة، والأثر، ورادار الفجوات، والترابط |
  | `triage.mcda` | pymcdm/SciPy: TOPSIS و AHP و PROMETHEE | تصفير البيروقراطية |
  | `analytics.query` | DuckDB/Polars | التحليلات |
  | `drift.detect` | Statsmodels/ruptures | كشف الانحراف |
  | `fsm.sla` | Transitions | SLA |
  | `risk.fmea` و `risk.montecarlo` | FMEA ومونت كارلو | المخاطر |
  | `attribution.shapley` | قيمة شابلي | منع الازدواج |
  | `benchmark.gap` | — | المقارنات المعيارية |
  | `text.bidi_sanitize` | python-bidi | البوابة الحتمية |
  | `provenance.numeric_match` | — | مطابقة الأرقام |

- **قاعدة:** لا رقم يدخل الصياغة إلا من `decision_record` أو مؤشر معتمد.
- **ميزانية الأداء:** كل محرك يعلن حداً زمنياً وحجم مدخل أقصى، وما فوقه يُرفض أو يُجزأ.
- **القبول:** A2 على كل محرك، وتكرار المدخل نفسه يعطي `output_hash` مطابقاً.
- **المتطلبات العميقة:** [DS-10.R004](deep-specs/DS-10-technical-kernel.md#ds-10r004)، [DS-10.R023](deep-specs/DS-10-technical-kernel.md#ds-10r023)، [DS-01.R004](deep-specs/DS-01-identity-principles.md#ds-01r004)، [DS-01.R005](deep-specs/DS-01-identity-principles.md#ds-01r005)، [DS-04.R004](deep-specs/DS-04-zero-bureaucracy.md#ds-04r004)، [DS-01.R006](deep-specs/DS-01-identity-principles.md#ds-01r006)، [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003)، [DS-03.R011](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r011)، [DS-06.R009](deep-specs/DS-06-framework-packs.md#ds-06r009)، [DS-02.R003](deep-specs/DS-02-org-consciousness.md#ds-02r003)، [DS-02.R005](deep-specs/DS-02-org-consciousness.md#ds-02r005)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-01.R008](deep-specs/DS-01-identity-principles.md#ds-01r008)، [DS-09.R006](deep-specs/DS-09-governance-maturity.md#ds-09r006)، [DS-09.R007](deep-specs/DS-09-governance-maturity.md#ds-09r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028)، [DS-07.R007](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r007)، [DS-03.R014](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r014)، [DS-03.R025](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r025)، [DS-09.R009](deep-specs/DS-09-governance-maturity.md#ds-09r009)، [DS-03.R026](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r026)

### C18. `events`: عمود الأحداث (S5)
- **التنفيذ:** Outbox، ومستهلكات بمؤشر.
- **مستهلكات V1.0:**
  - C23: رادارات الاستباقية.
  - C24: البحث والتطوير والنضج.
  - C30: غرفة القيادة.
  - C31: القياس.
  - C25: مصادر الاحتكاك.
  - مؤشرات المنتج (M-15).
- **القبول:** لا حدث بلا معاملة، ولا معاملة تُفقد حدثها.
- **المتطلبات العميقة:** [DS-10.R003](deep-specs/DS-10-technical-kernel.md#ds-10r003)، [DS-10.R007](deep-specs/DS-10-technical-kernel.md#ds-10r007)، [DS-10.R010](deep-specs/DS-10-technical-kernel.md#ds-10r010)، [DS-10.R013](deep-specs/DS-10-technical-kernel.md#ds-10r013)، [DS-10.R016](deep-specs/DS-10-technical-kernel.md#ds-10r016)، [DS-02.R005](deep-specs/DS-02-org-consciousness.md#ds-02r005)، [DS-02.R006](deep-specs/DS-02-org-consciousness.md#ds-02r006)، [DS-03.R025](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r025)

### C19. `connectors`: منفذ الموصلات (S11)
- **موصلات V1.0:**
  - `file_import`: CSV و XLSX و PDF و DOCX و PPTX.
  - `local_folder`: قائمة مجلدات بيضاء يحددها المستخدم، قراءة فقط، فهرسة وتصنيف في الخلفية، وكل وصول مُدقَّق (G-25).
    - **سجل التغطية (T-411، P-25):** لكل ملف في الجرد حالة واحدة من ست (قُرئ، جزئي، تعذر، مكرر، مستبعد، ينتظر) وسبب ثابت، في `integration.file_processing`. القاعدة تكتب الصف في معاملة صف الجرد وتحسب حالته، فلا ملف بلا حالة، ومجموع الحالات يساوي الجرد.
    - المستخرج يبلّغ حروف كل صفحة ولا يعلن حالة. ملف بلا حرف واحد لا يصير «قُرئ». ونسخة أحدث من المستخرج تعيد فتح ما تعذر عليه وحده.
    - التكرار بصمة محتوى داخل المصدر الواحد، وواحد فقط يُحسب. والاستبعاد بقرار شخص وسبب مكتوب، ويبقى على نسخ الملف التالية.
    - **الأرشيفات (T-413، P-26):** ZIP وحده يُفتح، وكل ملف فيه صف يشير إلى أرشيفه ويمر بفحوص الاستيراد نفسها. الأرشيف المفتوح حاوية لا تُعد، وما لم يُفتح (تالف أو ضار أو RAR أو 7z أو أعمق من الحد) ملف واحد بسببه. والحدود على ما فُك فعلاً، ولا شيء يُفك إلى القرص.
    - لما يُحفظ من المصدر الواحد حد، وما بعده يُرفض ملفاً ملفاً. وصيغ Office القديمة تُسمّى بسبب وخطوة ولا تُحوَّل.
  - `rest_read`: OpenAPI للقراءة، بسر في المخزن.
- **الاستيعاب الجنائي (G-24):** لكل ملف مستورد:
  - تصنيف `draft`/`final`.
  - كشف النسخ المتعارضة.
  - نزع البيانات الشخصية قبل أي استخلاص لمهارة.
- **قاعدة:** لا سر بنص صريح. النص المستورد بيانات لا أوامر (حماية حقن).
- **المتطلبات العميقة:** [DS-10.R004](deep-specs/DS-10-technical-kernel.md#ds-10r004)، [DS-10.R011](deep-specs/DS-10-technical-kernel.md#ds-10r011)، [DS-11.R002](deep-specs/DS-11-cyber-compliance.md#ds-11r002)، [DS-10.R019](deep-specs/DS-10-technical-kernel.md#ds-10r019)، [DS-10.R021](deep-specs/DS-10-technical-kernel.md#ds-10r021)، [DS-10.R022](deep-specs/DS-10-technical-kernel.md#ds-10r022)، [DS-10.R023](deep-specs/DS-10-technical-kernel.md#ds-10r023)، [DS-10.R026](deep-specs/DS-10-technical-kernel.md#ds-10r026)، [DS-11.R006](deep-specs/DS-11-cyber-compliance.md#ds-11r006)، [DS-11.R007](deep-specs/DS-11-cyber-compliance.md#ds-11r007)، [DS-03.R021](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r021)، [DS-10.R029](deep-specs/DS-10-technical-kernel.md#ds-10r029)، [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006)، [DS-10.R030](deep-specs/DS-10-technical-kernel.md#ds-10r030)، [DS-10.R031](deep-specs/DS-10-technical-kernel.md#ds-10r031)

### C21. `policy`: نقطة القرار بـ OPA (S10)
- **الغرض:** `authorize(subject, action, resource, context)` منفذة بـ **OPA/Rego** في V1.0.
- **حزم السياسات الموقعة:**
  - RBAC.
  - النطاق.
  - الباقات.
  - سقوف التوكنز.
  - قاعدة منع الازدواج في العائد.
  - قواعد الاعتماد البشري.
  - طبقات الحوكمة الأربع.
- **النشر:** OPA كعملية جانبية (sidecar)، أو مكتبة WASM مدمجة في المحلي.
- **سجل القرارات:** `policy_decision_log` لكل قرار رفض، ولعينة قابلة للضبط من قرارات القبول.
- **أنماط الفشل:** OPA غير متاح ← رفض (فشل مغلق) وحدث تنبيه.
- **القبول:**
  - مصفوفة (دور × عملية × نطاق) كاملة.
  - اختبارات Rego للحزم.
  - زمن القرار p95 ≤ 10ms `[تقدير]`.
- **المتطلبات العميقة:** [DS-11.R001](deep-specs/DS-11-cyber-compliance.md#ds-11r001)، [DS-09.R001](deep-specs/DS-09-governance-maturity.md#ds-09r001)، [DS-01.R004](deep-specs/DS-01-identity-principles.md#ds-01r004)، [DS-01.R006](deep-specs/DS-01-identity-principles.md#ds-01r006)، [DS-02.R001](deep-specs/DS-02-org-consciousness.md#ds-02r001)، [DS-02.R002](deep-specs/DS-02-org-consciousness.md#ds-02r002)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-11.R010](deep-specs/DS-11-cyber-compliance.md#ds-11r010)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012)، [DS-12.R014](deep-specs/DS-12-commercial-marketplace.md#ds-12r014)، [DS-11.R017](deep-specs/DS-11-cyber-compliance.md#ds-11r017)، [DS-07.R008](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r008)، [DS-13.R002](deep-specs/DS-13-front-office.md#ds-13r002)، [DS-11.R018](deep-specs/DS-11-cyber-compliance.md#ds-11r018)، [DS-09.R010](deep-specs/DS-09-governance-maturity.md#ds-09r010)، [DS-13.R010](deep-specs/DS-13-front-office.md#ds-13r010)، [DS-09.R011](deep-specs/DS-09-governance-maturity.md#ds-09r011)، [DS-09.R012](deep-specs/DS-09-governance-maturity.md#ds-09r012)

### C14. `web`: الواجهة
- **التقنية:** React + TypeScript، RTL، و WCAG 2.1 AA.
- **الشاشات:** الدخول؛ معالج الإعداد (C29)؛ الهيكل والرسم المؤسسي (C2)؛ الأطر (C3)؛ الأدلة والمؤشرات (C4)؛ الفجوات والجاهزية (C5)؛ الاستوديو (C22)؛ صندوق المقترحات والاعتماد (C23/C24)؛ تصفير البيروقراطية (C25)؛ المسودات والتقارير (C6/C27)؛ غرفة القيادة (C30)؛ الإدارة والقدرات والتدقيق.
- **القبول:** سيناريوهات القبول A1–A16 تُنفذ كاملة من الواجهة.
- **المتطلبات العميقة:** [DS-10.R013](deep-specs/DS-10-technical-kernel.md#ds-10r013)، [DS-12.R006](deep-specs/DS-12-commercial-marketplace.md#ds-12r006)، [DS-08.R001](deep-specs/DS-08-cockpit-ui.md#ds-08r001)، [DS-09.R012](deep-specs/DS-09-governance-maturity.md#ds-09r012)

---

## الركيزة 1: الوعي المؤسسي

### C2. `organization`: الرسم المؤسسي والاختصاصات (S6)
- **الغرض:** تمثيل الجهة كرسم يقرؤه كل وكيل.
  - **العقد:** قطاع ← إدارة ← قسم ← وظيفة ← شخص ← وكيل.
  - **الحواف:** `reports_to` و `depends_on` و `provides_to`.
- **الكيانات:**
  - `org_unit`
  - `position`
  - `person_profile`: الموقع والدور، ومستوى القيادة لاختيار السجل.
  - `mandate`: الاختصاص.
  - `sop`
  - `sop_step`
  - `raci_assignment`: لكل خطوة.
  - `task_class`: `scheduled` أو `approval_gated`.
  - `executive_persona`: الملف القيادي.
  - `lexicon_entry`: القاموس المؤسسي.
  - `handover_pack`
  - `lesson`: الدروس المستفادة وملاحظات المقيمين السابقين.
- **الواجهات:**
  - `POST /org/import` (CSV أو XLSX، كل شيء أو لا شيء، أخطاء بالعربية بأرقام الأسطر).
  - `GET /org/graph`.
  - `POST /org/mandates` و `POST /org/sops` و `POST /org/sops/{id}/raci`.
  - `POST /org/handover/{position_id}`: يولّد الحقيبة.
  - `GET /org/lessons?similar_to=`.
- **القواعد:**
  - كل خطوة SOP لها R واحد بالضبط، وA واحد على الأقل.
  - المهمة `approval_gated` لا تُنفذ بلا حدث اعتماد من A.
  - حقيبة التسليم حتمية من الرسم والسجل: المهام المفتوحة، والقرارات المعلقة، وجهات الاتصال، والدروس.
  - تنبيه تشابه مبادرة سابقة متعثرة يعرض الأسباب والمصدر.
- **وسيط SLA للتدفقات الداخلية (G-11):** آلة حالات (Transitions) لكل طلب بين إدارتين، مع تصعيد حسب RACI عند تجاوز المهلة القابلة للضبط.
- **القبول:**
  - استيراد 500 وحدة في < 10 ثوانٍ `[تقدير]`.
  - رفض RACI ناقص.
  - توليد حقيبة تسليم صحيحة لحالة اختبار.
  - تنبيه الدرس عند التشابه.
- **المتطلبات العميقة:** [DS-05.R001](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r001)، [DS-02.R001](deep-specs/DS-02-org-consciousness.md#ds-02r001)، [DS-02.R002](deep-specs/DS-02-org-consciousness.md#ds-02r002)، [DS-06.R009](deep-specs/DS-06-framework-packs.md#ds-06r009)، [DS-02.R004](deep-specs/DS-02-org-consciousness.md#ds-02r004)، [DS-02.R005](deep-specs/DS-02-org-consciousness.md#ds-02r005)، [DS-05.R005](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r005)، [DS-08.R004](deep-specs/DS-08-cockpit-ui.md#ds-08r004)، [DS-02.R006](deep-specs/DS-02-org-consciousness.md#ds-02r006)، [DS-09.R007](deep-specs/DS-09-governance-maturity.md#ds-09r007)، [DS-02.R007](deep-specs/DS-02-org-consciousness.md#ds-02r007)، [DS-02.R008](deep-specs/DS-02-org-consciousness.md#ds-02r008)

### C35. `reconciliation`: مطابقة الحقائق بين الإدارات
- **الغرض:** كشف تضارب الأرقام والقرارات بين ملفات الإدارات المرفوعة (G-07)، عبر DuckDB.
- **المخرجات:** قائمة تعارضات (الحقل، والمصادر، والقيم، والأحدث المعتمد) ← صندوق الاعتماد. لا تصحيح آلي.
- **القبول:** مجموعة اختبار بتعارضات مزروعة تُكتشف كاملة.
- **المتطلبات العميقة:** [DS-02.R003](deep-specs/DS-02-org-consciousness.md#ds-02r003)

---

## الركيزة 2: العقل الاستشاري ومصنع الوكلاء

### C3. `framework`: محرك الأطر (S3)
- **الغرض:** استيعاب **أي إطار** كبيانات، وتفكيكه.
- **`framework_type`:**
  - `award`
  - `internal_award`
  - `star_rating`
  - `zero_bureaucracy`
  - `iso_standard`: يخزن رقم البند لا نصه المحمي.
  - `methodology`
  - `custom`
- **البنية:** محور ← معيار ← معيار فرعي ← متطلب ← نوع دليل ← مسطرة تقييم (مستويات وأوصاف) ← أوزان ← فترات نتائج.
- **الواجهات:**
  - `POST /frameworks` و `POST /frameworks/{id}/criteria` و `PATCH /criteria/{id}`.
  - `POST /frameworks/import`: من XLSX بقالب، أو من وثيقة عبر استخراج `llm_assisted` يُراجع بنداً ببند.
  - `POST /frameworks/{id}/publish`: نسخة مقفلة موقعة.
  - `GET /frameworks/{id}/diff?from=&to=`: فروق النسخ، وتغذي C24.
- **القواعد:**
  - مجموع الأوزان = 100 لكل مستوى (حتمي).
  - المنشور غير قابل للتعديل.
  - المستخرج آلياً `draft` حتى المراجعة.
- **حزم مرجعية في V1.0:**
  - إطار العميل الأول.
  - ISO 9001 (البنود 4–10).
  - قالب الجوائز الداخلية.
  - قالب تصنيف النجوم.
  - أنطولوجيا المجال المغلقة (G-23).
- **القبول:**
  - إدخال إطار جديد كامل بلا كود.
  - رفض أوزان خاطئة.
  - فرق صحيح بين نسختين.
- **المتطلبات العميقة:** [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002)، [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003)، [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004)، [DS-06.R005](deep-specs/DS-06-framework-packs.md#ds-06r005)، [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006)، [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007)، [DS-03.R020](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r020)، [DS-03.R027](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r027)

### C4. `evidence`: سجل الأدلة
- **الواجهات:**
  - `POST /evidence` (ملف + `requirement_id` + وصف) ← `draft`.
  - `submit`، و `approve`، و `reject` (سبب إلزامي).
  - `GET /evidence`.
  - `POST /kpi-series` و `/values` (كل قيمة بـ `source_evidence_item_id`) و `/import`.
  - **قائمة جاهزية اليوم الأول وقفل الأدلة (X-11):** دليل الفترة المقفلة لا يُستبدل إلا بحدث مُدقَّق.
- **التخزين:** `files/<tenant_id>/<sha256[0:2]>/<sha256>` مشفراً لكل مستأجر (Q-153)، وفحص النوع من المحتوى، وحد حجم قابل للضبط.
- **الصيغ المقبولة (D02):** المستندات والجداول، و **الإيميلات المحفوظة `EML` و `MSG`**، و **الصور `PNG` و `JPG` و `WEBP`**، كلها مرفقات أدلة معتمدة منذ V1.0:
  - النوع يُفحص من المحتوى لا من الامتداد، وكل ملف يُحفظ ببصمة `sha256`.
  - **بيانات وصفية حتمية:** للإيميل المرسل والمستلمون والتاريخ والموضوع وقائمة المرفقات، ومرفقاته تُستخرج أدلة فرعية مرتبطة بالأصل (`parent_evidence_id`). للصورة الأبعاد وتاريخ الالتقاط إن وُجد.
  - الربط بالمعيار ودورة الاعتماد نفسها. **لا OCR آلي في V1.0** (OCR المحلي في V1.2)؛ النص المرافق يُدخله الرافع.
- **الأحجام الكبيرة (Code-to-Data):** 1000+ دليل للمعيار الواحد، والمجلدات الضخمة عبر `local_folder` (T-212)، تُفهرس بياناتها الوصفية في DuckDB/Polars، ومحرك التغطية يحسب على الفهرس. **الملفات الخام لا تدخل سياق النموذج أبداً.**
- **القواعد:**
  - الرافع لا يعتمد.
  - المساهم لا يرى إلا نطاقه.
  - المصدر غير المعتمد لا يدخل الحساب.
- **القبول:** A6، وتطابق `sha256`.
- **المتطلبات العميقة:** [DS-10.R005](deep-specs/DS-10-technical-kernel.md#ds-10r005)، [DS-10.R015](deep-specs/DS-10-technical-kernel.md#ds-10r015)، [DS-02.R003](deep-specs/DS-02-org-consciousness.md#ds-02r003)، [DS-02.R007](deep-specs/DS-02-org-consciousness.md#ds-02r007)، [DS-03.R021](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r021)، [DS-07.R011](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r011)، [DS-10.R032](deep-specs/DS-10-technical-kernel.md#ds-10r032)

### C5. `gap_engine`: الجاهزية والفجوات
- **الغرض:** محرك الفجوات الوحيد. يقارن As-Is بـ To-Be من **مصادر إشارات** مسجلة، وكل نتيجة `decision_record`.
- **مصادر V1.0:**
  - `framework_evidence`: التغطية الموزونة (الخوارزمية أدناه).
  - `maturity_rubric`: RADAR/ADLI.
  - `benchmark`: داخلية وتنافسية وريادية.
  - `capability_radar`: السلسلة الكاملة المطلوبة مقابل المغطاة.
  - `standard_diff`
  - `risk_fmea`
  - `kpi_target`: الفجوة الرقمية وسببها الجذري.
- **خوارزمية التغطية:**
  1. لقطة مدخلات مرتبة حتمياً.
  2. `coverage = Σ(وزن × استيفاء) / Σ(أوزان)`.
  3. التجميع بالأوزان.
  4. `Decimal` بأربع خانات، والتقريب نصف للأعلى.
  5. التجزئة: `input_hash` و `output_hash`.
- **أنواع الفجوات:** `missing_evidence`، و `unapproved_evidence`، و `incomplete_results_period`، و `kpi_without_baseline`، و `maturity_below_target`، و `capability_missing`، و `risk_above_threshold`.
- **القبول:** A2، وحالات حدية لكل مصدر.
- **المتطلبات العميقة:** [DS-10.R006](deep-specs/DS-10-technical-kernel.md#ds-10r006)، [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004)، [DS-06.R005](deep-specs/DS-06-framework-packs.md#ds-06r005)، [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006)، [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007)، [DS-03.R018](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r018)، [DS-03.R026](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r026)

### C22. `studio`: مصنع الوكلاء
- **الغرض:** توليد الاستشاري المؤسسي والمتخصصين محدودي النطاق.
- **مسارات الإدخال:**
  1. **هدف ← وكيل (G-30):** نص هدف، ثم مستكشف موجّه بأسئلة مخطط المجال، ثم ميثاق (G-27).
  2. **المعماري العميق متعدد الزوايا (G-29):** 5 مراجعين، وخطتان، و 3 أسئلة للمالك.
  3. **مواصفة وكيل** من C25، بمسار التحويل لوكيل.
  4. **مقترح ترقية** من C24.
- **خط الإنتاج:**
  1. Manifest مسودة.
  2. فحوص R1–R3.
  3. تشغيل جاف (`execution_mode: dry_run`) على بيانات تاريخية أو اصطناعية.
  4. تقرير شبكة 80/15/5 (G-28):
     - **80%:** الحالات المغطاة آلياً.
     - **15%:** الحالات التي تحتاج مراجعة.
     - **5%:** الحالات التي تُصعَّد.
  5. توقيع.
  6. اعتماد المشرف والإدارة.
  7. C16.
- **قالب الاستشاري المؤسسي:** دراسة معيارية للإطار والجهة. يأخذ كمدخلات الرسم المؤسسي والإطار ونتائج C5، ويخرج خطة فرقة: أي متخصصين، ولأي وحدات، وبأي مهارات.
- **القواعد:**
  - لا Manifest يُفعَّل بلا توقيع واعتماد.
  - المصنع لا يعدّل وكيلاً قائماً، بل يُصدر نسخة جديدة.
- **العقد الجديد:** `agent-charter` و `agent-spec-draft`.
- **القبول:**
  - توليد فرقة لإطار اختبار.
  - رفض مسودة يتيمة.
  - تشغيل جاف بتقرير.
- **المتطلبات العميقة:** [DS-10.R001](deep-specs/DS-10-technical-kernel.md#ds-10r001)، [DS-03.R001](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r001)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R003](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r003)، [DS-03.R006](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006)، [DS-01.R005](deep-specs/DS-01-identity-principles.md#ds-01r005)، [DS-03.R007](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r007)، [DS-03.R008](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r008)، [DS-03.R009](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r009)، [DS-03.R010](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r010)، [DS-04.R001](deep-specs/DS-04-zero-bureaucracy.md#ds-04r001)، [DS-04.R003](deep-specs/DS-04-zero-bureaucracy.md#ds-04r003)، [DS-04.R005](deep-specs/DS-04-zero-bureaucracy.md#ds-04r005)، [DS-09.R004](deep-specs/DS-09-governance-maturity.md#ds-09r004)، [DS-03.R015](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r015)، [DS-03.R016](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r016)، [DS-09.R010](deep-specs/DS-09-governance-maturity.md#ds-09r010)، [DS-03.R028](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r028)، [DS-04.R006](deep-specs/DS-04-zero-bureaucracy.md#ds-04r006)

### C23. `advisor`: العقل الاستشاري الحي
- **الغرض:** تشغيل الوكلاء بعدستيهما، وحمضهم الاستباقي.
- **العدسات:**
  - `micro`: داخل الوحدة.
  - `macro`: فوق الوحدات.
  - صندوق الأدوات المشترك +20 كتالوج مهارات بيانات (G-22).
- **المهارات المخضرمة:** `skill-value-chain`، و `skill-benchmarking`، و `skill-proactive-scenarios`، و `skill-core-issue-sensing`، و `skill-institutional-innovation`. تُحمَّل عند الطلب، والخوارزمية أولاً.
- **المستهلكات الاستباقية (من C18):**
  - رادار الفجوات (G-20).
  - استشعار القضايا (G-06).
  - الإنذار المبكر والمقيّم الداخلي (X-12).
  - دورة التميز السنوية بـ CP-SAT (X-13).
  - الفجوات والمخاطر (G-26).
- **المخرجات:** **مقترحات** (`proposal`) في صندوق الاعتماد، بالدليل والمحرك والسجل المقترح. لا تنفيذ دون اعتماد.
- **التنسيق:** المتخصص والاستشاري يتبادلان جداول (DuckDB) وأحداثاً، لا محادثة.
- **القبول:**
  - إنذار فجوة مزروعة.
  - خطة سنوية صالحة بقيود.
  - لا مقترح بلا `decision_record`.
- **المتطلبات العميقة:** [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003)، [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004)، [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007)، [DS-03.R011](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r011)، [DS-06.R009](deep-specs/DS-06-framework-packs.md#ds-06r009)، [DS-03.R013](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r013)، [DS-03.R014](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r014)، [DS-03.R017](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r017)، [DS-03.R018](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r018)، [DS-03.R019](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r019)، [DS-03.R022](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r022)، [DS-03.R023](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r023)، [DS-03.R024](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r024)، [DS-03.R025](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r025)، [DS-03.R026](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r026)، [DS-07.R010](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r010)، [DS-03.R029](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r029)

---

## الركيزة 3: تصفير البيروقراطية

### C25. `zero_bureaucracy`: محرك تصفير البيروقراطية المولّد للوكلاء
- **الغرض:** تفكيك الإجراءات إلى مسارات قرار حتمية، وتوليد مواصفات الوكلاء.
- **الكيانات:** `procedure`، و `procedure_step` (النوع، والزمن، والمستندات، والموافقات، والتكرار، والبيانات المطلوبة، ومصدرها، ووسم الثقة)، و `triage_decision`، و `agent_spec_draft`، و `zb_ruleset`.
  - **خط الأساس (T-201، Q-328):** نسخ `procedure_versions` مجمّدة لا تتغير، وكل رقم في `procedure_figures` بأساسه وثقته ومصدره. الإجراء ودليله (`organization-sop`) برقم واحد، والأسماء تُقرأ من الدليل. العقد: `procedure`.
- **الخطوات:**
  1. **التفكيك:** من نموذج، أو XLSX، أو مراقب ظلي بمدة قابلة للضبط (B-06). وعند غياب البيانات تقدير بالوكالة بوسم ثقة (B-05).
  2. **القواعد الحتمية لكل خطوة:** `zb_ruleset` (بيانات) تقترح المسار. المسارات الثمانية (T-200، بترتيب سلّم العلاج):
     - `eliminate`: الحذف.
     - `merge`: الدمج.
     - `simplify`: التبسيط.
     - `replace`: الاستبدال.
     - `zero_input`: الإدخال الصفري (البيان من مصدره عبر وسيط الأدلة؛ داخلي في V1.0، والربط الحي في V1.2).
     - `proactive`: الخدمة الاستباقية (حدث حياة، بسند قانوني مسجل ومالك مسمى).
     - `automate_deterministic`: الأتمتة الحتمية.
     - `agentic_handoff`: التحويل لوكيل.
  3. **الترتيب:** `triage.mcda` بأوزان قابلة للضبط (الأثر، والجهد، والمخاطر، والاعتمادية التنظيمية). الناتج مصفوفة الأولويات ومخطط التحول (B-07).
  4. **عند `agentic_handoff`:** توليد `agent_spec_draft`، أي الهدف، والنطاق، والمدخلات والمخرجات، والمهارات المطلوبة، والوحدة، والمشرف المقترح، ومؤشرات النجاح. ثم الإرسال إلى C22.
- **مستورد أداة Excel:** `POST /zb/import-tool`. يقرأ أوراق المعايير والأوزان والقواعد من أداة المالك، ويحولها إلى `zb_ruleset` بنسخة، ويعرض الفروقات للمراجعة. التطوير لاحقاً يتم بالإعداد.
- **الواجهات:**
  - `POST /zb/procedures`
  - `POST /zb/procedures/{id}/triage`
  - `GET /zb/rulesets/review` و `GET|POST /zb/rulesets/platform` (T-203-cont: ما يقرؤه المعتمد، ونسخة منصة أحدث تؤخذ مسودة)
  - `GET /zb/portfolio`
  - `POST /zb/decisions/{id}/approve`
- **القواعد:**
  - كل قرار `decision_record`.
  - الحذف والدمج لا يُطبقان بلا اعتماد A في RACI.
  - الأثر المتوقع يُسجل في C31 كخط أساس.
- **القبول:**
  - إجراء اختبار بخطوات تغطي المسارات الثمانية.
  - استيراد ملف Excel نموذجي بلا فقد قواعد.
  - مواصفة وكيل صالحة تعبر فحوص C22.
- **المتطلبات العميقة:** [DS-04.R001](deep-specs/DS-04-zero-bureaucracy.md#ds-04r001)، [DS-04.R002](deep-specs/DS-04-zero-bureaucracy.md#ds-04r002)، [DS-04.R003](deep-specs/DS-04-zero-bureaucracy.md#ds-04r003)، [DS-04.R004](deep-specs/DS-04-zero-bureaucracy.md#ds-04r004)، [DS-04.R005](deep-specs/DS-04-zero-bureaucracy.md#ds-04r005)، [DS-09.R004](deep-specs/DS-09-governance-maturity.md#ds-09r004)، [DS-06.R001](deep-specs/DS-06-framework-packs.md#ds-06r001)، [DS-05.R004](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r004)، [DS-13.R003](deep-specs/DS-13-front-office.md#ds-13r003)، [DS-13.R012](deep-specs/DS-13-front-office.md#ds-13r012)، [DS-04.R006](deep-specs/DS-04-zero-bureaucracy.md#ds-04r006)

---

## الركيزة 4: العربية الأصيلة والأنسنة والتقارير

### C6. `drafting`: الصياغة وخط المعالجة (S14)
- **الواجهات:**
  - `POST /drafts` (`target`، `register`) ← مهمة.
  - `GET /drafts/{id}`.
  - `POST /drafts/{id}/review`.
  - `PATCH /drafts/{id}/text`: التحرير يعيد البوابات.
- **آلة الحالات:** `requested → generating → gate_failed | provenance_failed | awaiting_review → changes_requested | approved`. لا تصل الحالة إلى `approved` إلا بقرار بشري ضمن النطاق.
- **السياق:**
  - هيكل JSON من المحركات.
  - أدلة معتمدة فقط.
  - السجل من C26.
  - المحتوى غير الموثوق محاط بحدود.
- **الإسناد:** `[[EV:<id>]]` و `[[DR:<decision_id>]]`، ويُحوَّلان إلى حواشٍ.
- **القبول:** A1، و A3، و A4، و A8.
- **المتطلبات العميقة:** [DS-10.R017](deep-specs/DS-10-technical-kernel.md#ds-10r017)، [DS-10.R018](deep-specs/DS-10-technical-kernel.md#ds-10r018)، [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002)، [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004)، [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006)، [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007)، [DS-03.R014](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r014)

### C7. `text_gate` و `provenance_check`: البوابات
- **البوابة الحتمية:**
  - BiDi.
  - الأقواس.
  - الأرقام المختلطة.
  - العبارات المحظورة والمبالغة (قائمة يكتبها المالك).
  - الادعاءات المطلقة.
- **الناقد التحريري العربي (L-03):** `llm_assisted` بمحول `g2_certified`. يُخرج ملاحظات لا تعديلاً مباشراً.
- **المدقق الرقمي:** كل رقم موسوم بمصدر معتمد، وقيمته مطابقة بعد التطبيع.
- **حماية الحقن:** النص المستورد بيانات.
- **القبول:** 100 فقرة بأرقام مختلقة → صفر تمرير `[هدف]`.
- **المتطلبات العميقة:** [DS-10.R006](deep-specs/DS-10-technical-kernel.md#ds-10r006)، [DS-11.R002](deep-specs/DS-11-cyber-compliance.md#ds-11r002)، [DS-10.R018](deep-specs/DS-10-technical-kernel.md#ds-10r018)، [DS-01.R004](deep-specs/DS-01-identity-principles.md#ds-01r004)، [DS-01.R005](deep-specs/DS-01-identity-principles.md#ds-01r005)، [DS-05.R002](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r002)، [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012)، [DS-13.R010](deep-specs/DS-13-front-office.md#ds-13r010)، [DS-05.R007](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r007)

### C26. `register`: الأنسنة والسجل التكيفي
- **الغرض:** اختيار السجل آلياً، وأنسنة المخرج.
- **المصفوفة `register_matrix`:** بيانات قابلة للضبط لكل مستأجر.
  - **مدخلاتها:**
    - `audience_level` من الرسم المؤسسي: `top_leadership` أو `department_head` أو `executive_staff` أو `customer`.
    - `role`.
    - `situation`: `achievement` أو `early_warning` أو `request` أو `escalation`.
  - **مخرجاتها:** ملف سجل يحدد مستوى الرسمية، وطول الجمل، والمصطلحات، والمقدمة، والختام، ونبرة الإنذار.
- **الملف القيادي والقاموس (G-12):**
  - العبارات المفضلة والممنوعة.
  - المصطلحات المؤسسية.
- **بطاقات تبرير القرار (G-08):** "لماذا؟" بلغة الموظف لكل مقترح يمسه.
- **إزالة أنماط النص الآلي (L-05):** قائمة أنماط، وناقد.
- **القبول:**
  - المخرج نفسه بأربعة سجلات يمر بمراجعة لغوية بشرية بعينة (G2).
  - اختيار السجل الصحيح من الرسم في 100% من حالات الاختبار الحتمية.
- **المتطلبات العميقة:** [DS-05.R001](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r001)، [DS-05.R002](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r002)، [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003)، [DS-05.R004](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r004)، [DS-05.R005](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r005)، [DS-13.R005](deep-specs/DS-13-front-office.md#ds-13r005)، [DS-13.R011](deep-specs/DS-13-front-office.md#ds-13r011)، [DS-05.R006](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r006)

### C27. `reports`: التقارير المميزة وهندسة الإقناع
- **قوالب التقارير بيانات موقعة:** `report_template`، أقسامها:
  - تسلسل الحجة: السياق ← الفجوة ← الدليل ← التوصية ← الأثر.
  - إبراز المؤشرات والفجوات.
  - درج الإثبات: الادعاء ← الرقم ← المحرك ← الدليل.
  - حواشي الأدلة.
  - الملخص التنفيذي حسب السجل.
- **قوالب V1.0:**
  - تقرير القيادة الشهري.
  - ملف الترشح وملحقه.
  - تقرير الإنذار المبكر.
  - شهادة العائد الموثقة.
  - ملخص الوفر الربعي.
  - تقرير محفظة تصفير البيروقراطية.
- **القبول:** كل رقم في التقرير له حاشية مصدر (A1)، ودرج الإثبات قابل للتتبع حتى `decision_record`.
- **المتطلبات العميقة:** [DS-07.R004](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r004)، [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002)، [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003)، [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004)، [DS-05.R004](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r004)، [DS-02.R004](deep-specs/DS-02-org-consciousness.md#ds-02r004)، [DS-07.R005](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r005)، [DS-05.R008](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r008)

### C8. `export`: التصدير
- **الصيغ:** DOCX و PDF و XLSX، بخطوط عربية مضمنة و RTL، وملحق أدلة بـ `sha256`.
- **التنفيذ:** `python-docx`، و LibreOffice headless للـ PDF `[افتراض]`، و `openpyxl` بمعادلات.
- **القبول:** A1 على الملف المُصدَّر، وفتحه في Word و LibreOffice.
- **المتطلبات العميقة:** [DS-10.R019](deep-specs/DS-10-technical-kernel.md#ds-10r019)، [DS-12.R006](deep-specs/DS-12-commercial-marketplace.md#ds-12r006)، [DS-10.R021](deep-specs/DS-10-technical-kernel.md#ds-10r021)، [DS-07.R003](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r003)، [DS-07.R004](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r004)

---

## الركيزة 5: مستوى التجارة

### C28. `marketplace`: محول AWS Marketplace
- **الغرض:** شرط الإطلاق (P-11)، في محيط `commercial` معزول عن بيانات المستأجر.
- **الواجهات:**
  - **`POST /marketplace/register`:** صفحة التسجيل.
    1. تستقبل `x-amzn-marketplace-token`.
    2. تستدعي `ResolveCustomer`، فتحصل على `CustomerIdentifier` و `ProductCode` و `CustomerAWSAccountId`.
    3. تستدعي `GetEntitlements` للعقود.
    4. تُنشئ طلب تأهيل إلى C29.
  - **مستهلك SNS/SQS للأحداث:** `subscribe-success`، و `subscribe-fail`، و `unsubscribe-pending`، و `unsubscribe-success`، و `entitlement-updated`.
  - **`metering.flush`:** مهمة كل ساعة تجمع الاستخدام وترسله عبر `BatchMeterUsage`:
    - **ما يُرسل:** مجاميع الأبعاد فقط، مثل الوكلاء النشطين والحزم المفعلة.
    - **إعادة الإرسال:** idempotent بالطابع الزمني.
- **CPPO والعروض الخاصة:** المنتج يقرأ مدة العقد ودورة الفوترة من الاستحقاق، ولا يفترض الشهري.
- **الأبعاد:** تُعرَّف في كتالوج الباقات وتطابق إعداد القائمة.
- **القواعد:**
  - لا بيانات مستأجر تخرج.
  - فشل القياس يُطابَر ويُعاد إرساله.
  - الاستحقاق الملغى ← إنفاذ متدرج عبر C11.
- **القبول:** دورة كاملة في بيئة اختبار البائع: اشتراك ← تأهيل ← قياس ← تحديث ← إلغاء.
- **المتطلبات العميقة:** [DS-12.R003](deep-specs/DS-12-commercial-marketplace.md#ds-12r003)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-12.R005](deep-specs/DS-12-commercial-marketplace.md#ds-12r005)، [DS-12.R007](deep-specs/DS-12-commercial-marketplace.md#ds-12r007)، [DS-12.R010](deep-specs/DS-12-commercial-marketplace.md#ds-12r010)، [DS-12.R012](deep-specs/DS-12-commercial-marketplace.md#ds-12r012)، [DS-12.R013](deep-specs/DS-12-commercial-marketplace.md#ds-12r013)، [DS-12.R014](deep-specs/DS-12-commercial-marketplace.md#ds-12r014)، [DS-12.R016](deep-specs/DS-12-commercial-marketplace.md#ds-12r016)، [DS-12.R018](deep-specs/DS-12-commercial-marketplace.md#ds-12r018)

### C29. `provisioning`: التأهيل الذاتي للمستأجر
- **المسار:**
  1. طلب تأهيل.
  2. إنشاء المستأجر والمخطط والمفاتيح.
  3. ربط الباقة والاستحقاق.
  4. دعوة أول مدير (SSO أو بريد).
  5. معالج الإعداد: الهيكل ← الإطار ← الأدلة ← أول فرقة من المصنع.
- **أنماط النشر:**
  - SaaS: تلقائي بالكامل.
  - Gov (VPC مخصص): قالب CloudFormation يُطلق في حساب العميل.
  - Sovereign: حزمة نشر ورخصة دون اتصال.
- **مستأجرات العرض (C37):** بنقرة، بالنماذج الاصطناعية الثلاثة.
- **القبول:** من التسجيل إلى أول دخول في ≤ 15 دقيقة `[هدف]`، و idempotent عند إعادة الطلب.
- **المتطلبات العميقة:** [DS-12.R002](deep-specs/DS-12-commercial-marketplace.md#ds-12r002)، [DS-12.R014](deep-specs/DS-12-commercial-marketplace.md#ds-12r014)، [DS-12.R018](deep-specs/DS-12-commercial-marketplace.md#ds-12r018)

### C37. `demo`: بيئة العرض الاصطناعية
- **الغرض:** مستأجر عرض معزول ببيانات اصطناعية (وزارة، وبلدية، وبنك)، فيه هيكل وعمليات ومعايير وأدلة.
- **الاستخدامات:** الديمو، والفيديوهات الثلاثة (M49)، والتدريب.
- **قاعدة:** لا اتصال ببيانات أي مستأجر حقيقي.
- **المتطلبات العميقة:** [DS-12.R009](deep-specs/DS-12-commercial-marketplace.md#ds-12r009)، [DS-12.R017](deep-specs/DS-12-commercial-marketplace.md#ds-12r017)

### C39. `work`: المشروع والمهمة والتشغيل
- **الغرض:** مشروع بهدفه وأعضائه، ومهام بطلبها ومالكها البشري ومنفذها (إنسان أو وكيل) وتبعياتها (السياق 27، CR-006).
- **القواعد:** لا يرى المشروع إلا أعضاؤه النشطون، ولا تكفي منحة على الجهة كلها. الحالات والدوائر تحكمها القاعدة. `completed` إغلاق مالك المهمة لها، لا اعتماد رسمي لمخرج. ولا يعرف السياق أي تخصص.
- **التشغيل (T-421):** سجل فوق الطابور، كل خطوة مهمة واحدة. حالاته `running` و `waiting`، ثم `succeeded` أو `failed` أو `stopped`، والمنتهي لا يتغير، وللمهمة تشغيل قائم واحد. يعمل بصلاحية من بدأه، وتُفحص قبل كل خطوة.
- **الإيقاف والإلغاء (T-437):** الخطوة الجارية تكمل ولا تبدأ بعدها خطوة، والإلغاء لا يتراجع عما تم. متاحان في كل حالة رخصة. وإن تعذّر قرار السياسة رُفضا، ولا تبدأ خطوة لأن قرارها متعذر أيضاً.
- **انتظار إنسان:** سؤال خطوة وجوابه مشفران في صف، بلا إيجار ولا معاملة. الجواب واحد ويستأنف مرة، والتأخر حدث تذكير لا إلغاء. ثم تُنفذ الخطوة من أولها ومعها الجواب.
- **الاستئناف:** بفحص الخطوة نفسه، ومهمة واحدة بدور جديد، ومهام الأدوار السابقة لا تنفذ شيئاً.
- **الأثر مرة واحدة:** ما تكتبه الخطوة في القاعدة يثبت مع نتيجتها أو يتراجع معها. وما يقع خارجها يحمل مفتاحاً ثابتاً (`ctx.effect_key`)، ويقع مرة إن رفض متلقيه مفتاحاً سبق.
- **لقطة الوكيل:** كل ما حدد عمله، كاملاً ومشفراً ومعنوناً ببصمته، ومحتواها في عقد `run`. جزء غائب يرفض البدء باسمه. وتُؤخذ من المسودة غير المنشورة كما هي.
- **المستوى الفعلي:** أدنى المطلوب واستقلالية الوكيل ونضجه وسقف كل مهارة. فوق `L2` يُرفض قبل لقطة أو مهمة.
- **ما يفعله المستوى (T-435، ADR-004):** `L0` يعرض حقائق، و `L1` يقترح والإنسان ينفذ، و `L2` يجهز المخرج كاملاً وينتظر اعتماد إنسان. تعلن كل خطوة أدنى مستوى تعمل به، وخطوة لا تعلنه لا تُسجل، وخطوة نموذج لا تكون `L0`. ولا تنقص الحاجة على طول المسار. وما فوق مستوى التشغيل يُترك `skipped` ولا يُنفذ، والقاعدة تفرض ذلك، وتقصر كتابة المخرج على خطوة `L2`.
- **سقوط المستوى أثناء العمل:** يُقرأ سقف الوكيل من جديد قبل كل خطوة. إن انخفض عما بدأ به التشغيل، أو سقط تفويضه، أو تعذّرت قراءته، انتهى التشغيل `failed` بسببه، وبقي ما تم. والخطوة الجارية تكمل. ورفع المستوى لا يوسع تشغيلاً قائماً.
- **لا أثر خارج المنصة:** لا مستوى من الثلاثة يأذن بإرسال، ولا خطوة تعلنه. انتظار الاعتماد حال المخرج (`draft`) لا حال التشغيل.
- **منفذ المسارات:** اسم وإصدار وخطوات تُسجل من خارج السياق (`app/work/pipelines.py`).
- **المخرج ونسخه (T-426):** كتل بمعرّفات ثابتة (فقرة، وجدول، وحكم، ونقص)، بلا صيغة ملف، بعقد `artifact`. النسخة لا تتغير، والرجوع نسخة جديدة بالمحتوى السابق. وتكتب القاعدة لكل كتلة بصمتها وحالها منذ النسخة السابقة. تكتبه الخطوة الجارية، ونسخة واحدة لكل مفتاح أثر.
- **الحكم في المخرج:** بمصادر مذكورة ببصماتها، أو بوسم صريح: افتراض، أو دليل غائب. ولا يُحفظ حكم بلا أحدهما.
- **نوع التشغيل في المخرج:** جزء من مفتاحه، وتأخذه القاعدة من التشغيل. لا نوع إلا `trial` حتى T-422، ومخرج `trial` لا تقبل القاعدة اعتماده.
- **خارجه:** ربط الحكم بمقطعه وعرضه (T-446)، والتوازي بين الخطوات (T-480)، ونوع التجربة (T-422)، والمسارات نفسها (T-423، T-425).
- **المتطلبات العميقة:** [DS-10.R003](deep-specs/DS-10-technical-kernel.md#ds-10r003)، [DS-10.R007](deep-specs/DS-10-technical-kernel.md#ds-10r007)

### C31. `measurement`: دفتر القياس والعائد (S13)
- **الكيانات:** `kpi_series`، و `roi_entry`، و `baseline`، و `attribution`.
- **القواعد:**
  - **تجنب التكلفة:** الوسيط الإقليمي المحافظ ± نطاق سماحية قابل للضبط (افتراضياً ±10%)، مع مصدر الوسيط.
  - **الاحتساب:** بعد اعتماد المخرج فقط.
  - **الوفر المباشر:** (خط الأساس − الفعلي) × تكلفة الساعة من لوائح الجهة.
  - **الأثر المتتابع:** `graph.cascade` بمستوى ثقة، ولا يُضاف إلى الرقم المعتمد إلا باعتماد.
  - **منع الازدواج:** `attribution.shapley` + قاعدة OPA.
- **المخرجات:**
  - بطاقات الإفصاح التدريجي.
  - درج الإثبات.
  - شهادة العائد.
  - الملخص الربعي.
  - حزمة أدلة التميز قبل/بعد (X-18).
- **القبول:** إعادة الحساب تعطي التجزئة نفسها، ورفض الازدواج في حالة اختبار.
- **المتطلبات العميقة:** [DS-07.R001](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r001)، [DS-07.R002](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r002)، [DS-07.R003](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r003)، [DS-07.R004](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r004)، [DS-07.R005](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r005)، [DS-08.R007](deep-specs/DS-08-cockpit-ui.md#ds-08r007)، [DS-07.R006](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r006)، [DS-07.R007](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r007)، [DS-07.R008](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r008)، [DS-07.R009](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r009)، [DS-07.R010](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r010)

---

## الحوكمة والقيادة

### C24. `maturity`: بوابة النضج والترقية والبحث والتطوير
- **بطاقة أداء الأسطول:** لكل وكيل خمسة أبعاد:
  - الدقة: نسبة القبول من المراجعة.
  - الالتزام: انتهاكات السياسة.
  - الأثر: من C31.
  - الكفاءة: التوكنز والزمن.
  - الاستقرار: الانحراف.

  الناتج **درجة نضج** `maturity_score` بأوزان وعتبات لكل مستوى، كلها بيانات قابلة للضبط.
- **محرك البحث والتطوير (حتمي، بلا توكنز):**
  - **الإشارات الأربع:** `drift.detect`، وفروق الأطر من C3، والاختناقات بـ `graph.dependency`، والأقران داخل المستأجر.
  - **فتح باب التطوير:** لا يُفتح إلا بمؤشر تجاوز عتبة (G-17).
  - **المخرج:** `improvement_proposal` يُبنى كـ Manifest مسودة عبر C22.
- **بوابة الترقية:** `POST /agents/{id}/promotion-requests`. شروط القبول:
  1. `maturity_score` ≥ عتبة المستوى المطلوب، لفترة رصد قابلة للضبط.
  2. تشغيل جاف ناجح إن تغير السلوك.
  3. **اعتماد صريح** من المشرف والإدارة، يُسجَّل.
  4. لمستوى L3 فما فوق: مرجع تفويض مكتوب من الجهة.

  عند استيفاء الشروط تصدر `PromotionApproved`. وأي نقص يعني الرفض مع السبب.
- **التخفيض الآلي:** هبوط الدرجة تحت عتبة الأمان ← تعليق الترقية واقتراح تخفيض، والتخفيض نفسه يحتاج اعتماداً.
- **القبول:** لا ترقية بدرجة وحدها، ولا ترقية باعتماد وحده، ومسار تدقيق كامل.
- **المتطلبات العميقة:** [DS-09.R001](deep-specs/DS-09-governance-maturity.md#ds-09r001)، [DS-09.R002](deep-specs/DS-09-governance-maturity.md#ds-09r002)، [DS-09.R003](deep-specs/DS-09-governance-maturity.md#ds-09r003)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R009](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r009)، [DS-09.R004](deep-specs/DS-09-governance-maturity.md#ds-09r004)، [DS-09.R005](deep-specs/DS-09-governance-maturity.md#ds-09r005)، [DS-09.R006](deep-specs/DS-09-governance-maturity.md#ds-09r006)، [DS-09.R007](deep-specs/DS-09-governance-maturity.md#ds-09r007)، [DS-09.R008](deep-specs/DS-09-governance-maturity.md#ds-09r008)، [DS-09.R009](deep-specs/DS-09-governance-maturity.md#ds-09r009)، [DS-09.R010](deep-specs/DS-09-governance-maturity.md#ds-09r010)، [DS-09.R011](deep-specs/DS-09-governance-maturity.md#ds-09r011)، [DS-09.R012](deep-specs/DS-09-governance-maturity.md#ds-09r012)، [DS-09.R013](deep-specs/DS-09-governance-maturity.md#ds-09r013)

### C30. `cockpit`: غرفة القيادة (نموذج قراءة)
- **الخريطة التنظيمية ثنائية الأبعاد:** React Flow، من القطاع إلى الوكيل، وكل عقدة تحمل مؤشراتها. التلوين التتابعي يظهر أثر قرار أو فجوة على الوحدات المرتبطة عبر `graph.cascade`.
- **بطاقات الإفصاح التدريجي:** الوفر، والساعات، ومعامل العائد، والإنجاز، والجاهزية. النقر يفتح درج الإثبات.
- **مرصد القوى العاملة:** الكود، والإنجاز، والأثر، والنضج.
- **"ماذا لو":** على المؤشرات، عبر `schedule.cpsat` و `graph.cascade`، بلا تنفيذ.
- **صندوق الاعتماد:** المقترحات، والترقيات، والقرارات، ومواصفات الوكلاء.
- **القبول:** كل رقم معروض قابل للنقر حتى مصدره، و"ماذا لو" لا يغير الحالة.
- **المتطلبات العميقة:** [DS-11.R004](deep-specs/DS-11-cyber-compliance.md#ds-11r004)، [DS-08.R001](deep-specs/DS-08-cockpit-ui.md#ds-08r001)، [DS-03.R006](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006)، [DS-07.R002](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r002)، [DS-08.R002](deep-specs/DS-08-cockpit-ui.md#ds-08r002)، [DS-04.R005](deep-specs/DS-04-zero-bureaucracy.md#ds-04r005)، [DS-09.R005](deep-specs/DS-09-governance-maturity.md#ds-09r005)، [DS-08.R004](deep-specs/DS-08-cockpit-ui.md#ds-08r004)، [DS-02.R006](deep-specs/DS-02-org-consciousness.md#ds-02r006)، [DS-08.R005](deep-specs/DS-08-cockpit-ui.md#ds-08r005)، [DS-08.R006](deep-specs/DS-08-cockpit-ui.md#ds-08r006)، [DS-08.R007](deep-specs/DS-08-cockpit-ui.md#ds-08r007)، [DS-02.R008](deep-specs/DS-02-org-consciousness.md#ds-02r008)

---

# القسم ب: مكونات الإصدارات اللاحقة
**القاعدة:**
- كل مكوّن يُكتب له قسم كامل بنمط القسم أ في أول PR من إصداره.
- لا يغيّر أي مكوّن لاحق مكوناً من القسم أ إلا بإضافة حقل اختياري.

| المكوّن | الإصدار | الغرض | البنود | المنفذ | المتطلبات العميقة |
|---|---|---|---|---|---|
| C34 `jury_sim` | V1.1 نصي · V1.4 صوتي | محاكي التحكيم وبنك أسئلة 360° | X-14 | S2، S3 | [DS-06.R008](deep-specs/DS-06-framework-packs.md#ds-06r008) |
| `ops.one_click` | V1.1 | التنفيذ بنقرة (تحديث SOP و RACI) والتراجع باللقطة | E-10، K-14 | S5، S6 | راجع C30 |
| `bpr.squad` | V1.1 | حزمة BPR بمراحلها الست | B-01 | S2، S3 | راجع C25 |
| `skills.synthesis` | V1.1 | توليف المهارات كاقتراحات | K-30 | S2 | — |
| `observability.otel` + `model.routing` + SOAR | V1.1 | OTel، والتوجيه حسب التكلفة، و SOAR (تصدير SIEM انتقل إلى V1.0 β بـ CR-003: `audit.siem`، C10) | K-25، K-18، C-15 | S5، S8 | — |
| C33 `simulation` | V1.2 | SimPy و PM4Py، والتوأم الرقمي، و "ماذا لو" الزمني، وتوافق BPMN، وماسح فرص الوكلاء | A-06، B-02، B-08، B-09 | S4، S11 | [DS-06.R001](deep-specs/DS-06-framework-packs.md#ds-06r001)، [DS-13.R004](deep-specs/DS-13-front-office.md#ds-13r004) |
| `cockpit.3d` | V1.2 | العرض ثلاثي الأبعاد | E-06 | S6 | راجع C30 |
| `connectors.live` | V1.2 | ERP، و DB، و SOAP، و MCP بوكيل تدقيق، و SFTP | I-01، K-16 | S11 | راجع C19 |
| `artifacts.ocr` + `memory.semantic` | V1.2 | OCR محلي، وبحث هجين | K-31، K-20 | S5، S11 | — |
| C32 `channels` | V1.3 الموظفون · V1.4 الجمهور | Teams و Slack والبريد، ثم WhatsApp والصوت والكشك | F-19، F-14، F-20، F-21 | S12 | [DS-10.R024](deep-specs/DS-10-technical-kernel.md#ds-10r024)، [DS-10.R025](deep-specs/DS-10-technical-kernel.md#ds-10r025)، [DS-08.R003](deep-specs/DS-08-cockpit-ui.md#ds-08r003)، [DS-13.R009](deep-specs/DS-13-front-office.md#ds-13r009) |
| `iso.squads` | V1.3 | فرق ISO الأخرى، ومولّد الوثائق، والتدقيق المستمر | O-02، O-03، O-05، O-06 | S2، S3 | راجع C3 |
| C38 `front_office` | V1.4 (DMZ) | وكيل المتعاملين، و Once-Only، والخزينة المؤقتة، ودرع الاحتيال، والاستمرارية، ونبض الرضا، و UAE Pass ونفاذ | F-01..F-18 | S7، S10، S11، S12 | [DS-13.R001](deep-specs/DS-13-front-office.md#ds-13r001)، [DS-13.R002](deep-specs/DS-13-front-office.md#ds-13r002)، [DS-13.R003](deep-specs/DS-13-front-office.md#ds-13r003)، [DS-13.R004](deep-specs/DS-13-front-office.md#ds-13r004)، [DS-13.R005](deep-specs/DS-13-front-office.md#ds-13r005)، [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006)، [DS-13.R007](deep-specs/DS-13-front-office.md#ds-13r007)، [DS-13.R008](deep-specs/DS-13-front-office.md#ds-13r008)، [DS-13.R009](deep-specs/DS-13-front-office.md#ds-13r009)، [DS-13.R010](deep-specs/DS-13-front-office.md#ds-13r010)، [DS-13.R011](deep-specs/DS-13-front-office.md#ds-13r011)، [DS-13.R012](deep-specs/DS-13-front-office.md#ds-13r012)، [DS-07.R009](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r009) |
| C36 `federation` | V2.0 | مستخلص الأنماط بين الجهات، والمتجر، والاتحاد | G-13، M-09، M-11، M-12 | S2، S5 | [DS-03.R012](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r012) |
| `interop.a2a` و `memory.graph` و `sandbox.kernel` و `identity.spiffe` و `security.hardware` و `enterprise.self_driving` و `commercial.oem` و `channels.voice_desk` | V2.0 | كما في السجل §5 | K-16، K-17، K-20، K-21، K-23، K-24، K-33، C-04، C-10، G-18، M-02، E-05، F-22 | — | — |

**C20:** محجوز (كان سابقاً للتقييم المستقل، ودُمج في C7 و C24).

## النشر
- **ملفات الخدمات:** Docker Compose للتطوير، و Helm و CloudFormation للإنتاج.
- **الخدمات:** `api`، و `worker`، و `web`، و `postgres`، و `opa`، و `commercial` (محيط مستقل)، و `model` اختياري.
- **الإعداد والأسرار:** متغيرات البيئة في `.env.example` بلا قيم حقيقية. الأسرار في مخزن (KMS/Vault) عبر `secret_ref`.
- **الصور:** بإصدارات مثبتة (digest) وموقعة، و SBOM لكل إصدار.
