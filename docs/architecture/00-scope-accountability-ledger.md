# 00 — سجل المساءلة عن النطاق (Scope Accountability Ledger)

> **الحالة:** مسودة للمراجعة سطراً بسطر من المالك، أُعيد خط أساسها بتوجيه المالك D01 (2026-12-09). لا تصبح ملزمة إلا بعد توقيع المالك عليها، وبعد اعتماد طلب التغيير [CR-001](../change-requests/CR-001-full-vision-phasing.md) الذي يعدّل ADR-000 و ADR-004.
> **المصدر:** جرد كامل للرسائل M01 إلى M65 وتوجيه المالك [D01](deep-specs/source/D01.md)، مفرغة حرفياً ومرساة سطراً بسطر في [`deep-specs/`](deep-specs/README.md) في `00-inbox-raw/scattered-notes.md`، ومطابقته مع `01-distilled-vision/master-concept.md` (الأقسام 0–9 وسجل الملاحظات المرحّلة).
> **القاعدة الحاكمة:** لا يُحذف بند من الرؤية. كل بند إما يُبنى في V1.0، أو يُسند إلى إصدار لاحق. والبند المؤجل يُذكر معه سبب تأجيله، والمنفذ (Seam) الذي صُمم في V1.0 ليدخل منه البند لاحقاً دون إعادة بناء.

---

## 1. كيف تقرأ هذا السجل
| العمود | المعنى |
|---|---|
| **المعرّف** | رمز ثابت للبند يُستخدم في الـ PRs وطلبات التغيير (مثل `X-07`) |
| **البند** | اسم القدرة كما وردت في الرؤية، بالعربية مع المصطلح الإنجليزي |
| **المصدر** | رقم الرسالة `[Mxx]` في الملاحظات الخام |
| **الإصدار** | V1.0 · V1.1 · V1.2 · V1.3 · V1.4 · V2.0 (التعريفات في §2) |
| **الموقع** | السياق المحدد (Bounded Context) أو المكوّن في `01` و `02` |
| **سبب التأجيل** | لماذا ليس في V1.0؛ "—" إن كان في V1.0 |
| **منفذ V1.0** | المنفذ المعماري الموجود في V1.0 الذي يدخل منه البند لاحقاً (الرموز `S1`–`S14` في §3) |
| **موعد معلق: Q-360** | داخل خانة الإصدار: المواصفة تذكر موعداً آخر، والحسم للمالك. الموعد المكتوب في الخانة هو الساري حتى يقرر |
| **المواصفة العميقة** | المتطلبات `DS-xx.Rnnn` في [`deep-specs/`](deep-specs/README.md) التي تفصّل البند بنصه الخام. **شرط إلزامي:** لا يُقبل PR يمس بنداً دون ذكر معرّف DS المقابل |

**صدق الصياغة:** القدرات كلها محفوظة. لكن الادعاءات المطلقة في الرؤية، مثل "100%" و"صفر هلوسة" و"ضمان الجوائز"، تُكتب في المنتج كأهداف مقيسة لا كضمانات (ADR-000 P3). هذا تعديل في **اللغة** لا في **الميزة**، ومفصّل في §6.

---

## 2. خريطة الإصدارات (أُعيد خط الأساس بقرار المالك D01، 2026-12-09)
**التعريف:** MANSATI نظام تشغيل للقوى العاملة الرقمية المؤسسية (Enterprise Digital Workforce OS) يغني الجهة عن عقود الاستشارات. يقوم منذ V1.0 على خمس ركائز لا تنفصل ([D01](deep-specs/source/D01.md)):
1. الوعي المؤسسي.
2. العقل الاستشاري ومصنع الوكلاء.
3. محرك تصفير البيروقراطية المولّد للوكلاء.
4. العربية الأصيلة والأنسنة والتقارير المميزة.
5. منفذ البيع عبر AWS Marketplace.

ويحكمها جميعاً دستور "قابل للضبط ومبني على الأدلة" (P-01).

| الإصدار | الاسم | ما يضيفه | شرط الدخول القابل للقياس | المدة `[تقدير]` |
|---|---|---|---|---|
| **V1.0** | نظام التشغيل بالركائز الخمس | **النواة:** الطبقات السبع، والمنافذ S1–S14، و OPA، و SSO + MFA، والصور الموقعة، وتعدد المستأجرين. **الركيزة 1:** الرسم المؤسسي، والاختصاصات و RACI و SOP، والذاكرة المؤسسية، وحقيبة التسليم. **الركيزة 2:** محرك الأطر لأي إطار (التميز، الجوائز الداخلية، تصنيف النجوم، ISO 9001 مرجعياً)، ومصنع الوكلاء (هدف ← وكيل، المستكشف، المعماري العميق، 80/15/5)، والاستشاري والمتخصصون، والمهارات المخضرمة، ورادار الفجوات، والاستباقية. **الركيزة 3:** تصفير البيروقراطية بالمسارات الست، والتسليم لمصنع الوكلاء، واستيراد أداة Excel. **الركيزة 4:** السجل التكيفي، وبوابة الفصاحة بنموذج سيادي عند الحاجة، والتقارير المميزة. **الركيزة 5:** محول Marketplace، والباقات، والتأهيل الذاتي للمستأجر، و CPPO. **الحوكمة:** الطبقات الأربع، وبوابة النضج والترقية، والبحث والتطوير الحتمي. **غرفة القيادة:** ثنائية الأبعاد، مع "ماذا لو" على المؤشرات، ودفتر العائد بدرج الإثبات | G0–G3 + إدراج Marketplace مقبول + FTR + اختبار اختراق | 32–40 أسبوعاً بمعالم α (≈12) و β (≈24) و GA |
| **V1.1** | التنفيذ بنقرة والتحكيم | التنفيذ بنقرة والتراجع، ومحاكي التحكيم النصي، وحزمة BPR الكاملة، وتوليف المهارات كاقتراحات، و OTel، والتوجيه حسب التكلفة، و DAST، و ABAC | V1.0 GA + عميلان | 10–14 أسبوعاً |
| **V1.2** | المحاكاة وتعدين العمليات | SimPy و PM4Py، و "ماذا لو" الزمني، والتوأم الرقمي، والعرض ثلاثي الأبعاد، والموصلات الحية (DB و OpenAPI و MCP بوكيل تدقيق)، و OCR، والبحث الهجين | V1.1 + عميل يملك سجلات عمليات | 12–16 أسبوعاً |
| **V1.3** | القنوات وبقية ISO | Teams و Slack و WhatsApp للموظفين، وفرق ISO المتخصصة الأخرى، ومولّد الوثائق، والمخطط العام والتوازي وإعادة التخطيط (K-04، K-34)، وتقييم الظل (K-26) | V1.2 مقبول | 12–16 أسبوعاً |
| **V1.4** | المحيط الأمامي (DMZ) | وكيل المتعاملين، و"البيانات مرة واحدة"، و UAE Pass ونفاذ، والصوت، ونبض الرضا، ودرع الاحتيال | عميلان في المكتب الخلفي + اعتماد المشغل الوطني + تقييم أمني مستقل | 16–24 أسبوعاً |
| **V2.0** | الاتحاد والتوسع | الاتحاد ومستخلص الأنماط بين الجهات، و A2A، و GraphRAG، و gVisor، وحلقة كود ← تشغيل ← إصلاح، وصمامات البيانات، والحوسبة السرية، و Azure | إيراد متكرر من 5 جهات | يُخطط عند V1.3 |

**ما الذي تغيّر؟** انتقل إلى V1.0 كل ما تحتاجه الركائز الخمس لتبيع وتعمل وحدها. بقي في الإصدارات اللاحقة ما يتطلب أحد ثلاثة شروط:
- **بيانات تشغيل حقيقية:** المحاكاة الزمنية، وتعدين العمليات، والتوأم الرقمي.
- **اعتماداً حكومياً خارجياً:** المحيط الأمامي، و UAE Pass، ونفاذ.
- **سطح هجوم إضافياً:** الموصلات الحية، و MCP الخارجي، والقنوات الخارجية.

أما ما كان مؤجلاً لكنه في الواقع **إعداد بيانات** لا كود جديد، فانتقل إلى V1.0 خلف المنافذ: الأطر، والباقات، والسجلات، والعتبات. التفصيل لكل بند في عمود "الإصدار" (القيمة السابقة محفوظة بين قوسين) وفي فقرته في `deep-specs/`.

---

## 3. المنافذ المعمارية في V1.0 (Seams): الحلول الذكية التي تحفظ الرؤية
هذه هي القطع التي تُبنى في V1.0 **وإن لم تستخدمها إلا الحزمة الرائدة**. بفضلها يدخل كل بند لاحق كبيانات أو Manifest أو محوّل، لا كإعادة بناء.

| الرمز | المنفذ | ما يُبنى في V1.0 | ما يدخل منه لاحقاً |
|---|---|---|---|
| **S1** | **سجل القدرات والاستحقاقات (Capability Registry & Entitlements)** | حقول في الرخصة الموقعة: `tier` و `enabled_packs` و `capabilities` و `quotas` و `skill_learning_mode`. يرافقها `capability_check(name)` يفشل مغلقاً لأي قدرة غير معروفة، وكل قدرة مسماة في هذا السجل محجوزة باسمها. العقد: [capability-entitlement](03-data-contracts/capability-entitlement.schema.json) | الباقات Core و Gov و Sovereign، و Capability Switchboard، وسقوف التوكنز لكل قدرة، وقياس AWS، والتفعيل عند العتبة |
| **S2** | **Skill Manifest v1 بمخطط مُنمَّط** | حقول المهارة: `kind` (deterministic أو llm_assisted)، و `lens` (micro أو macro أو front_office أو platform)، و `perimeter` (core أو dmz)، و `requires_capability`، و `engine_ref`. ومعها `inputs_schema`/`outputs_schema`، و `activation` (on_demand أو scheduled أو threshold)، و `autonomy_max`. المحمّل يبني **رسماً موجهاً للمدخلات والمخرجات** ويرفض مهارة يتيمة أو مكررة. العقد: [skill-manifest](03-data-contracts/skill-manifest.schema.json) | كل الحزم، والمهارات الدقيقة (Micro-Skills)، و Connected Skill DAG Gate، و Need-Driven Gate، والتحميل الكسول، والمهارات الخمس لوكيل المتعاملين |
| **S3** | **الإطار كبيانات، والمحرك ككود (Framework-as-Data)** | كتالوج الإطار يقبل `framework_type` (award أو iso_standard أو internal_award أو methodology). والمعيار هو "بند" عام: معيار ← معيار فرعي ← متطلب دليل | 5 أطر جوائز إقليمية، والمعايير الـ 11، والجوائز الفردية والداخلية، و 11 معيار ISO، ومنهجيات Closed-Loop Domain Ontology. **كلها بيانات تُدخل، لا كود يُكتب** |
| **S4** | **منفذ المحركات الحتمية (Deterministic Engine Port)** | واجهة واحدة: `engine_id` و `version` ومخطط مدخلات ومخطط مخرجات. يرافقها `input_hash`/`output_hash` و `decision_record` لكل نتيجة. أول محرك فيها `coverage.weighted` (Decimal). العقد: [decision-record](03-data-contracts/decision-record.schema.json) | OR-Tools (CPM)، و NetworkX (الترابط)، و SimPy/PM4Py، و DuckDB/Polars، و pymcdm (MCDA)، و Statsmodels/ruptures، و Monte Carlo/FMEA، و Shapley. كل مكتبة تدخل كمحرك جديد خلف المنفذ نفسه |
| **S5** | **عمود الأحداث (Event Spine)** | جدول `domain_events` (Outbox) يكتبه كل سياق، وسلسلة تدقيق بالتجزئة | رادار الفجوات، ورادار الاحتكاك، ومحرك البحث والتطوير، و SIEM/SOAR، ودفتر العائد، وإشعارات القيادة. كلها **مستهلكات** للأحداث نفسها |
| **S6** | **الرسم التنظيمي (Org Graph)** | وحدة تنظيمية بحقول اختيارية: `mandates[]` و `sop_refs[]` و `digital_roles[]`. والوكيل يُسكَّن في وحدة (`agent-definition.placement`) | RACI الديناميكي، والخريطة التنظيمية التفاعلية، و Handover Pack، و Traceability Graph، ومرصد القوى العاملة الرقمية |
| **S7** | **المحيطات وتصنيف البيانات (Perimeters & Classification)** | `x-sensitivity` لكل حقل، و `perimeter` لكل مهارة ووكيل، وجدول `data_classification` للمستأجر، وقاعدة: **لا بيانات confidential+ إلى نموذج مستضاف** | المحيط الأمامي (DMZ) كوحدة نشر مستقلة من المستودع نفسه، و Ephemeral Session Vault، و Data Diode، و PII Redaction |
| **S8** | **بوابة النماذج بالمحولات** | محوّل محلي OpenAI-compatible، ومستضاف اختياري، ووهمي. معها توجيه بالإعداد، وسقوف، و `model_invocation`. وحقل `fallback_chain` في الإعداد يُستخدم في V1.0 بمحوّل واحد | Circuit Breaker، والتوجيه حسب التكلفة، والتخزين الدلالي المؤقت، و `reasoning_effort`، ومحولات الصوت، و OCR المحلي |
| **S9** | **سجل الوكلاء ودورة حياتهم (Agent Registry)** | تعريف الوكيل: الهوية، والهدف، والحزمة، والمهارات، و `autonomy_level` (سقفه L2 بسياسة لا بكود)، و `placement`، و `lens`. ودورة: Created ← Validated ← Deployed ← Suspended ← Retired. العقد: [agent-definition](03-data-contracts/agent-definition.schema.json) | Agent Studio، و Goal-to-Agent، و Multi-Angle Deep Architect، وبطاقة الأداء، والاستقلالية المكتسبة، والفرق الثنائية |
| **S10** | **نقطة قرار السياسات (Policy Decision Point)** | `authorize(subject, action, resource, context)` في Python (RBAC + نطاق). كل الاستدعاءات تمر بها | OPA/Rego خلف الواجهة نفسها (**V1.0**، C21؛ كان V1.1)، و ABAC، وحدود الباقات، وعزل الإقرارات السيادية، وقواعد الأهلية |
| **S11** | **منفذ الموصلات (Connector Port)** | واجهة `Connector`: `kind` و `direction` و `scope` و `secret_ref`. أول تنفيذ لها مستورد الملفات (CSV و XLSX و PDF) | DB، و OpenAPI و SOAP، و MCP عبر وكيل تدقيق، و RPA و SFTP، وموصل المجلدات المحلي، ونواقل G2G |
| **S12** | **منفذ القنوات (Channel Port)** | قناة الويب فقط، بـ `channel_session_id` مستقل عن قناة الوصول | Teams و Slack و WhatsApp والبريد، والصوت، والكشك، مع استمرارية الجلسة بين القنوات |
| **S13** | **دفتر القياس (Measurement Ledger)** | `kpi-series` بخط أساس، و `measurement_method`، و `source_evidence_item_id` إلزامي | دفتر العائد الحي، وخط الأساس المحافظ ±، ومنع الازدواج، والوفر المتسلسل، ونبض الرضا |
| **S14** | **خط المعالجة الرباعي (4-Stage Pipeline)** | المراحل ثابتة كآلة حالات: **فكّر** (محرك حتمي) ← **راجع** (بوابات النص والإسناد) ← **نفّذ** (اعتماد بشري + دليل) ← **حسّن** (أحداث وقياسات تُسجَّل) | الدورة الرباعية لكل وكيل (Think → Review → Execute → Improve)، و Critic Loop، و Post-Task Reflection كاقتراحات |

---

## 4. حلول التحديات الصعبة (بلا حذف)
| التحدي | الحل الهندسي | المنافذ |
|---|---|---|
| **12 حزمة ISO و 11 معيار تميز و 5 أطر جوائز** | **الإطار كبيانات + فرق محدودة النطاق (Bounded-Scope Squads).** محرك واحد للتغطية والفجوات، والمعايير والبنود بيانات في الكتالوج. لكل حزمة "فرقة" من 4–7 مهارات دقيقة بمدخلات ومخرجات مُنمَّطة. والمنسق يفعّل **مهارة واحدة لكل مرحلة**، ويمرر حالة مُهيكلة مضغوطة، فلا تُحمَّل الحزمة كلها في السياق | S2، S3، S4، S14 |
| **تضخم السياق وحرق التوكنز** | قواعد ثلاث: (1) **الخوارزمية أولاً والنموذج أخيراً**: المحرك يُخرج هيكل JSON، والنموذج يصوغ فقط. (2) **التنسيق بالبيانات لا بالمحادثة**: الوكلاء يتبادلون جداول لا رسائل. (3) **القدرات المُبوَّبة**: كل قدرة عميقة مطفأة افتراضياً، وتُفعَّل يدوياً أو بجدولة أو عند تجاوز عتبة، وبسقف توكنز لكل قدرة | S1، S2، S4، S5 |
| **القيود السيبرانية الحكومية** | **عزل بالمحيطات (Perimeter Isolation).** النواة الداخلية لا تواجه الجمهور أبداً. والمحيط الأمامي (V1.4) وحدة نشر مستقلة في DMZ: قاعدة بيانات خاصة به، و Vault مؤقت يُمسح عند إغلاق الجلسة، ولا يرى إلا بيانات المتعامل الحالي. تُضاف إليها خريطة ضوابط مكتوبة لكل دولة، يُتحقق منها قبل أي ادعاء امتثال | S7، S10، S11 |
| **"100% حتمي" مقابل وجود نموذج لغوي** | **بوابة القرار الحتمية أولاً (Deterministic-First Decision Gate).** كل قرار أو أولوية أو رقم يخرج من محرك عبر `decision_record` بـ Hash. والنموذج لا يصل إلى القرار، بل إلى الصياغة فقط، وكل صياغة تمر ببوابة الإسناد الرقمي | S4، S14 |
| **الاستقلالية العالية (L3/L4) في جهات حكومية** | **الاستقلالية المكتسبة بسياسة (Earned Autonomy as Policy).** الحقل موجود من V1.0، و**الترقية عبر بوابة النضج** (درجة مقيسة + اعتماد بشري صريح؛ CR-001 بدل سقف L2). والرفع إلى L3 يتطلب أيضاً: تفويضاً مكتوباً من الجهة لفئة عمليات، و Dry-Run بنتيجة مقيسة، واعتماداً في الـ Cockpit. الرفع لا يحتاج تعديل كود | S9، S10 |
| **التطور الذاتي دون تعديل ذاتي** | **التطور كاقتراح مُثبت.** المحرك يكتشف الحاجة بمؤشر رقمي، ويبني الترقية كملف قواعد أو Manifest، ويختبرها بمحاكاة على بيانات تاريخية. ثم يعتمدها إنسان، فتدخل بـ PR أو بحزمة موقعة. لا كود يعدّل Manifest وقت التشغيل | S2، S4، S5 |
| **المكتب الأمامي "نواة مشتركة 100%"** | **نواة مشتركة في الكود، ومحيط منفصل في النشر.** المهارات والسياسات والمحركات نفسها، تُنشر بإعداد `perimeter: dmz`. وهذا يحسم التعارض X1 دون حذف الميزة | S2، S7 |

---
## 5. السجل الكامل
> **V1.0** في عمود الإصدار يعني أن البند يُبنى في V1.0. وإن كان جزء منه فقط في V1.0، يُذكر في العمود نفسه الجزء المؤجل وإصداره.

### 5.1 نواة المنصة (Platform Kernel)
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| K-01 | فصل الذكاء عن التنسيق والتنفيذ والتحقق؛ النموذج يقترح ولا ينفذ ولا يحكم على نجاحه | M01 | V1.0 | كل السياقات | — | S4، S14 | [DS-01.R001](deep-specs/DS-01-identity-principles.md#ds-01r001)، [DS-14.R004](deep-specs/DS-14-delivery-governance.md#ds-14r004) |
| K-02 | الطبقة 1 إدارة الوكلاء: سجل، إصدارات، إعداد، دورة حياة، ملفات قدرات | M01 | V1.0 السجل ودورة الحياة · V1.3 منشئ الوكلاء التفاعلي | Agent Registry | المنشئ التفاعلي يحتاج أنطولوجيا المجال ومحاكاة Dry-Run | S9 | [DS-10.R001](deep-specs/DS-10-technical-kernel.md#ds-10r001)، [DS-03.R001](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r001) |
| K-03 | الطبقة 2 الذكاء: بوابة نماذج، محولات، موجّه، مدقق مخرجات مُهيكلة، مدير سياق، اكتشاف قدرات النموذج | M01، M04 | V1.0 البوابة والمحولات والمدقق · V1.1 اكتشاف القدرات | Model Gateway | اكتشاف القدرات يلزم حين يتعدد المزودون فعلياً | S8 | [DS-10.R002](deep-specs/DS-10-technical-kernel.md#ds-10r002) |
| K-04 | الطبقة 3 التنسيق: تخطيط، تفكيك، توزيع، تبعيات، توازٍ، إعادة تخطيط، آلة حالات المهمة | M01 | V1.0 مسارات ثابتة متعددة، والنموذج يقترح واحداً من قائمة معتمدة · V1.3 المخطط العام والتوازي وإعادة التخطيط _(CR-006؛ كان: V1.0 خط معالجة ثابت واحد)_ | Pipeline Orchestrator | التخطيط لأهداف حرة يحتاج وكلاء متعددين ونتائج مقيسة | S14، S9 | [DS-10.R003](deep-specs/DS-10-technical-kernel.md#ds-10r003) |
| K-05 | الطبقة 4 محرك التنفيذ: سجل أدوات، تشغيل، موصلات API، أتمتة متصفح، ملفات، قواعد بيانات، كود معزول، طابور، حالة تنفيذ | M01 | V1.0 الطابور والملفات · V1.2 سجل الأدوات والتشغيل المعزول · V2.0 أتمتة المتصفح | Execution / Jobs | لا أدوات خارجية في V1.0 بقرار أمني (ADR-003)؛ المتصفح أعلى خطراً | S11، S4 | [DS-10.R004](deep-specs/DS-10-technical-kernel.md#ds-10r004) |
| K-06 | الطبقة 5 الذاكرة: عاملة، عرضية، دلالية، إجرائية، مع المصدر والثقة والعزل | M01 | V1.0 العاملة (حالة مُهيكلة) والعرضية (أحداث وتدقيق) · V1.2 الدلالية (بحث هجين) · V1.3 الإجرائية (قواعد معتمدة) | Memory | الدلالية تحتاج تضمينات محلية مقيسة الجودة بالعربية؛ الإجرائية تحتاج حوكمة اقتراحات | S5، S2 | [DS-10.R005](deep-specs/DS-10-technical-kernel.md#ds-10r005) |
| K-07 | الطبقة 6 التقييم والتحقق المستقل (إنجاز، صحة، أثر أعمال) بمجموعات تقييم مُرقَّمة | M01 | V1.0 | Quality / Evaluation | — | S14 | [DS-10.R006](deep-specs/DS-10-technical-kernel.md#ds-10r006) |
| K-08 | الطبقة 7 الحوكمة: هوية، RBAC، محرك سياسات، أسرار، تدقيق، حدود، تكلفة، مراقبة، حوادث، اعتماد بشري | M01 | V1.0 كلها ومنها OPA، عدا · V1.1 إدارة الحوادث _(T-404 وفق D01 في A-08 و C-06؛ كان: V1.1 OPA وإدارة الحوادث)_ | Identity، Policy، Audit | واجهة القرار ثابتة _(كان: OPA يدخل حين تتعدد السياسات)_ | S10، S5 | [DS-11.R001](deep-specs/DS-11-cyber-compliance.md#ds-11r001) |
| K-09 | دورة تنفيذ المهمة كاملة، قابلة للاستئناف بعد الانقطاع | M01 | V1.0 · V1.3 التصعيد وإعادة التخطيط الآلي | Pipeline + Jobs | التصعيد الآلي يحتاج RACI ووكلاء متعددين | S14 | [DS-10.R003](deep-specs/DS-10-technical-kernel.md#ds-10r003)، [DS-10.R007](deep-specs/DS-10-technical-kernel.md#ds-10r007) |
| K-10 | مستويات الاستقلالية L0–L4 (L4 هدف) | M01 | **V1.0 المستويات L0–L4 بسلوك فعلي لـ L0–L2 (CR-006؛ كان: حقلاً) + بوابة النضج والترقية (درجة مقيسة + موافقة صريحة؛ L3+ بتفويض مكتوب من الجهة)** _(D01؛ كان: V1.0 الحقل بسقف L2 · V1.3 L3 بتفويض · V2.0 L4 بتفويض)_ | Agent Registry + Policy | — | S9، S10 | [DS-09.R001](deep-specs/DS-09-governance-maturity.md#ds-09r001)، [DS-09.R005](deep-specs/DS-09-governance-maturity.md#ds-09r005) |
| K-11 | مفتاح الإيقاف، الميزانية، المهلة، حد المحاولات، عمق التفويض، قاطع الدائرة، Idempotency، الإجراءات التعويضية | M01 | V1.0 الإيقاف والميزانية والمهلة والمحاولات و Idempotency وقاطع الدائرة · V1.2 التعويض · V1.3 عمق التفويض _(T-404 وفق D01 في G-10؛ كان: V1.1 قاطع الدائرة)_ | Jobs، Model Gateway | التعويض يلزم مع موصلات الكتابة؛ عمق التفويض مع الوكلاء المتعددين | S8، S11 | [DS-09.R001](deep-specs/DS-09-governance-maturity.md#ds-09r001) |
| K-12 | المحفزات: Webhook بتوقيع HMAC و Idempotency، وجدولة دائمة | M04 | **V1.0 الجدولة الدائمة · V1.2 Webhooks** _(D01؛ كان: V1.1 الجدولة · V1.2 Webhooks)_ | Triggers | الجدولة يحتاجها المحرك الاستباقي طوال العام؛ الـ Webhooks تحتاج موصلات حية | S5، S11 | [DS-10.R010](deep-specs/DS-10-technical-kernel.md#ds-10r010) |
| K-13 | SDK أدوات مخصصة بعزل (Python/TS، MCP، حاويات مؤقتة) | M04 | V1.2 · V2.0 gVisor/Firecracker/Wasm | Tool Runtime | لا أدوات مخصصة قبل ماسح سلسلة التوريد | S11، S2 | [DS-10.R011](deep-specs/DS-10-technical-kernel.md#ds-10r011) |
| K-14 | التحديث الذاتي الآمن (لقطة، ترحيل، فحص صحة، تراجع) | M04 | **V1.0 الترحيل والنسخ واللقطة · V1.1 التراجع بنقرة** _(D01؛ كان: V1.0 الترحيل والنسخ · V1.1 التراجع بنقرة)_ | Ops | التراجع الآلي يلزم من أول ترقية لدى العميل | S5 | [DS-10.R012](deep-specs/DS-10-technical-kernel.md#ds-10r012) |
| K-15 | نماذج محلية معزولة، تضمينات مضمنة، بدائل عند نقص قدرة النموذج | M04 | V1.0 المحول المحلي · V1.2 التضمينات المضمنة | Model Gateway | التضمينات تُستخدم أولاً في الذاكرة الدلالية | S8 | [DS-10.R009](deep-specs/DS-10-technical-kernel.md#ds-10r009) |
| K-16 | تشغيل بيني A2A + MCP | M06 | V1.2 عميل MCP عبر وكيل تدقيق · V2.0 A2A | Integration Hub | A2A يعرّض المنصة لوكلاء خارجيين؛ تلزم SPIFFE أولاً | S11 | [DS-10.R013](deep-specs/DS-10-technical-kernel.md#ds-10r013) |
| K-17 | بث أحداث الوكيل AG-UI (خطوات، أدوات، مقاطعة بشرية) | M06، M15 | V1.1 بث حالة المراحل · V2.0 AG-UI كامل _(موعد معلق: Q-360)_ | Web + API | المراحل في V1.0 قليلة وغير متزامنة | S5 | [DS-10.R013](deep-specs/DS-10-technical-kernel.md#ds-10r013) |
| K-18 | توجيه حسب التكلفة والدلالة، وتخزين دلالي مؤقت | M06 | V1.2 _(موعد معلق: Q-360)_ | Model Gateway | يلزم سجل استهلاك يكفي للقياس؛ ادعاء "40–65%" يُقاس قبل نشره | S8 | [DS-10.R014](deep-specs/DS-10-technical-kernel.md#ds-10r014) |
| K-19 | `reasoning_effort` في واجهة الاستدلال | M06 | V1.0 حقل في الإعداد · V1.2 استخدام فعلي _(موعد معلق: Q-360)_ | Model Gateway | — | S8 | [DS-10.R014](deep-specs/DS-10-technical-kernel.md#ds-10r014) |
| K-20 | GraphRAG وبحث هجين BM25 + متجهات | M06، M29 | V1.0 بحث نصي بالكلمات في مكتبة المراجع (CR-005) وملفات المشروع _(CR-006؛ كان: المراجع وحدها)_ · V1.2 الهجين · V2.0 GraphRAG | Memory | GraphRAG تكلفة عالية بلا حاجة مثبتة | S5 | [DS-10.R015](deep-specs/DS-10-technical-kernel.md#ds-10r015) |
| K-21 | دمج الذاكرة وتقادمها | M06 | V2.0 | Memory | يحتاج ذاكرة إجرائية ناضجة | S5 | [DS-10.R015](deep-specs/DS-10-technical-kernel.md#ds-10r015) |
| K-22 | حواجز ثنائية الاتجاه: حقن مباشر وغير مباشر، وإخفاء PII والأسرار | M06 | V1.0 الدفاع المعماري (لا أدوات، حدود المحتوى، إسناد رقمي) + محرك إخفاء PII قواعدي (T-025، Q-84) · V1.1 توسيع الأنماط وإخفاء الأسرار مع الأدوات الخارجية _(موعد معلق: Q-360)_ | Quality، Model Gateway | محرك الإخفاء يلزم قبل أي نموذج مستضاف لبيانات حساسة | S7 | [DS-11.R002](deep-specs/DS-11-cyber-compliance.md#ds-11r002)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012) |
| K-23 | عزل نواة النظام gVisor/Firecracker/Wasm | M06 | V2.0 | Tool Runtime | لا كود مخصص في V1.0 | S11 | [DS-11.R002](deep-specs/DS-11-cyber-compliance.md#ds-11r002) |
| K-24 | هوية تشفيرية للوكيل (SPIFFE، رموز قصيرة لكل خطوة) | M06 | V2.0 | Identity | تلزم مع A2A والخدمات المتعددة | S9 (`agent_id` في كل حدث) | [DS-11.R002](deep-specs/DS-11-cyber-compliance.md#ds-11r002) |
| K-25 | OpenTelemetry GenAI وشجرة تتبع مرئية للعميل | M06 | V1.1 OTel · V1.3 الشجرة المرئية | Observability | — | S5 | [DS-10.R016](deep-specs/DS-10-technical-kernel.md#ds-10r016) |
| K-26 | تقييم الظل وكشف الانحراف | M06، M62 | V1.3 | Evaluation | يحتاج إنتاجاً حياً كافياً للعينة | S5، S4 | [DS-10.R016](deep-specs/DS-10-technical-kernel.md#ds-10r016) |
| K-27 | ضغط السياق وتقليمه | M08 | V1.0 بالحالة المُهيكلة · V1.3 ضغط بالنموذج | Pipeline | — | S14 | [DS-10.R017](deep-specs/DS-10-technical-kernel.md#ds-10r017) |
| K-28 | كشف الغموض قبل الإنفاق | M08 | **V1.0 فحص حتمي للشروط المسبقة + أسئلة الاستوديو** _(D01؛ كان: V1.0 فحص حتمي للشروط المسبقة · V1.3 أسئلة الاستوديو)_ | Pipeline، Studio | — | S14 | [DS-10.R018](deep-specs/DS-10-technical-kernel.md#ds-10r018)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002) |
| K-29 | حلقة الناقد قبل التسليم | M08 | **V1.0 الناقد الحتمي + الناقد التحريري العربي** _(D01؛ كان: V1.0 الناقد الحتمي (البوابتان) · V1.1 الناقد التحريري بالنموذج)_ | Quality | — | S14 | [DS-10.R018](deep-specs/DS-10-technical-kernel.md#ds-10r018)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R003](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r003) |
| K-30 | التأمل بعد المهمة وتوليف المهارات | M08 | **V1.1 كاقتراحات · V2.0 اتحادياً** _(D01؛ كان: V1.3 كاقتراحات · V2.0 اتحادياً)_ | Workforce Evolution | لا تعديل ذاتي (ADR-004)؛ يلزم مسار اقتراح ← اعتماد ← PR | S2، S5 | [DS-09.R002](deep-specs/DS-09-governance-maturity.md#ds-09r002)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R003](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r003)، [DS-03.R005](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r005) |
| K-31 | ذكاء المستندات والرؤية (OCR، جداول، رسوم) | M08، M16 | V1.2 OCR محلي | Artifact Engine | الأرقام في V1.0 تُدخل مُهيكلة (ADR-005) لضمان الإسناد | S11 | [DS-10.R019](deep-specs/DS-10-technical-kernel.md#ds-10r019)، [DS-10.R021](deep-specs/DS-10-technical-kernel.md#ds-10r021) |
| K-32 | مخرجات غنية (Excel بمعادلات، PPTX، PDF) | M08، M16 | V1.0 DOCX و PDF · V1.1 PPTX (عرض التحكيم) و XLSX _(موعد معلق: Q-360)_ | Export | — | S4 | [DS-10.R019](deep-specs/DS-10-technical-kernel.md#ds-10r019)، [DS-10.R021](deep-specs/DS-10-technical-kernel.md#ds-10r021) |
| K-33 | حلقة كود ← تشغيل ← إصلاح في صندوق معزول | M16 | V2.0 | Tool Runtime | أعلى خطراً؛ يحتاج عزل النواة | S11 | [DS-10.R022](deep-specs/DS-10-technical-kernel.md#ds-10r022) |
| K-34 | Blackboard مشترك والأنماط الأربعة | M08 | V1.0 التسلسلي و Maker-Checker عبر حالة القاعدة · V1.3 Map-Reduce و Supervisor-Worker | Pipeline | — | S14 | [DS-10.R020](deep-specs/DS-10-technical-kernel.md#ds-10r020)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R003](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r003) |
| K-35 | Dry-Run ومحاكاة الظل قبل الترقية | M08، M15 | **V1.0 الحقل `execution_mode` + فحص القواعد على بيانات تاريخية + تشغيل تجريبي فعلي · V1.2 التوأم الرقمي SimPy** _(CR-006؛ كان: التشغيل الجاف بالقواعد وحدها)_ _(D01؛ كان: V1.0 الحقل `execution_mode` · V1.3 المحاكي)_ | Agent Registry | لا إجراءات خارجية في V1.0 تحتاج محاكاة | S9 | [DS-09.R003](deep-specs/DS-09-governance-maturity.md#ds-09r003)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R003](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r003)، [DS-03.R006](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006)، [DS-03.R008](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r008)، [DS-09.R010](deep-specs/DS-09-governance-maturity.md#ds-09r010) |
| K-36 | المعمارية العصبية-الرمزية على مستوى المنصة والوكلاء المولَّدين | M18، M19 | V1.0 | كل السياقات | — | S4 | [DS-01.R004](deep-specs/DS-01-identity-principles.md#ds-01r004)، [DS-01.R005](deep-specs/DS-01-identity-principles.md#ds-01r005)، [DS-01.R008](deep-specs/DS-01-identity-principles.md#ds-01r008)، [DS-03.R014](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r014) |
| K-37 | المعمارية الحتمية الطبقية (محركات نواة، محرك تنفيذ وتحقق عام، حزم خوارزمية) | M29 | V1.0 الهيكل · المكتبات حسب §5.3 | Engine Hub | — | S4 | [DS-01.R003](deep-specs/DS-01-identity-principles.md#ds-01r003)، [DS-01.R006](deep-specs/DS-01-identity-principles.md#ds-01r006)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| K-38 | الحوسبة خارج السياق (Code-to-Data) ومستودعات البيانات | M16 | **V1.0 DuckDB/Polars · V2.0 Snowflake/BigQuery/ClickHouse** _(D01؛ كان: V1.2 DuckDB · V2.0 Snowflake/BigQuery/ClickHouse)_ | Engine Hub | — | S4، S11 | [DS-10.R023](deep-specs/DS-10-technical-kernel.md#ds-10r023) |
| K-39 | تعدد المستأجرين | M01 | **V1.0 متعدد المستأجرين (SaaS عبر Marketplace) + مستأجر لكل نشر في السيادي** _(D01؛ كان: V1.0 `tenant_id` في كل كيان (مستأجر واحد لكل نشر) · V1.1 متعدد)_ | Identity & Tenancy | — | S7 | [DS-01.R001](deep-specs/DS-01-identity-principles.md#ds-01r001) |
| K-40 | المكدس الكامل (Temporal، Broker، Redis، pgvector) | M01 | **مستبدل بمكافئ:** V1.0 طابور PostgreSQL · V1.2 pgvector · Temporal و Broker عند حاجة مقيسة (V2.0) | Infrastructure | البساطة أولاً (ADR-000 P5)؛ القدرة نفسها بمكوّن أبسط | S5 | [DS-10.R008](deep-specs/DS-10-technical-kernel.md#ds-10r008) |

### 5.2 الحوكمة والهيكل والقوى العاملة الرقمية
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| G-01 | الدورة الرباعية لكل مهمة (فكّر ← راجع ← نفّذ ← حسّن) | M52، M55 | V1.0 | Pipeline | — | S14 | [DS-11.R017](deep-specs/DS-11-cyber-compliance.md#ds-11r017) |
| G-02 | بوابة القرار الحتمية أولاً وسياسة صفر هدر التوكنز | M40، M41، M43 | V1.0 | Engine Hub + Model Gateway | — | S4، S1 | [DS-01.R004](deep-specs/DS-01-identity-principles.md#ds-01r004)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-01.R008](deep-specs/DS-01-identity-principles.md#ds-01r008)، [DS-03.R014](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r014)، [DS-03.R025](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r025) |
| G-03 | انضباط المعمارية المعرفية: رسم مهارات متصل، بوابة الحاجة وعدم التكرار، تفعيل مرحلي | M57 | V1.0 | Skill Loader | — | S2 | [DS-03.R015](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r015)، [DS-03.R016](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r016)، [DS-03.R017](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r017) |
| G-04 | الحوكمة الاقتصادية وتفعيل القدرات (نمط Lean افتراضي، لوحة مفاتيح، تفعيل بعتبة، سقف توكنز لكل قدرة) | M63 | **V1.0 الاستحقاقات والسقوف ولوحة المفاتيح والتفعيل بالعتبة** _(D01؛ كان: V1.0 الاستحقاقات والسقوف · V1.3 لوحة المفاتيح والتفعيل بالعتبة)_ | Capability Registry | — | S1 | [DS-12.R014](deep-specs/DS-12-commercial-marketplace.md#ds-12r014)، [DS-09.R011](deep-specs/DS-09-governance-maturity.md#ds-09r011) |
| G-05 | محرك الاختصاصات و RACI (الدور الرقمي، RACI ديناميكي لكل خطوة SOP، مهام مجدولة مقابل مشروطة بالاعتماد) | M35 | **V1.0** _(D01؛ كان: V1.1 · V1.2 الربط الآلي بين SOP و RACI والسياسات)_ | Organization Model | — | S6، S10 | [DS-02.R001](deep-specs/DS-02-org-consciousness.md#ds-02r001)، [DS-02.R002](deep-specs/DS-02-org-consciousness.md#ds-02r002) |
| G-06 | التفكير الاستراتيجي الاستباقي، استشعار القضايا، تطبيق الأيزو كسلوك | M37، M55 | **V1.0** _(D01؛ كان: V1.1)_ | Excellence Squad | — | S3، S5 | [DS-03.R011](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r011) |
| G-07 | مطابقة الحقائق بين الإدارات وحل التعارض | M38 | **V1.0 على الملفات المرفوعة · V1.2 على الموصلات الحية** _(D01؛ كان: V1.2)_ | Process Intelligence | يحتاج موصلات DB وأكثر من مصدر للرقم نفسه | S4، S11 | [DS-02.R003](deep-specs/DS-02-org-consciousness.md#ds-02r003)، [DS-03.R023](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r023) |
| G-08 | بطاقات تبرير القرار المقروءة للبشر | M38 | **V1.0** _(D01؛ كان: V1.1)_ | Drafting & Quality | — | S4 | [DS-05.R004](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r004) |
| G-09 | حقيبة التسليم الفوري عند تغير القيادات | M38 | **V1.0** _(D01؛ كان: V1.1)_ | Organization Model | — | S6 | [DS-02.R004](deep-specs/DS-02-org-consciousness.md#ds-02r004) |
| G-10 | قاطع الدائرة والوضع المتدهور | M39، M61 | **V1.0** _(D01؛ كان: V1.1)_ | Model Gateway | — | S8 | [DS-10.R027](deep-specs/DS-10-technical-kernel.md#ds-10r027)، [DS-10.R031](deep-specs/DS-10-technical-kernel.md#ds-10r031) |
| G-11 | وسيط كسر الجمود و SLA بين الإدارات (آلة حالات) | M39 | **V1.0 على التدفقات الداخلية** _(D01؛ كان: V1.2)_ | Process Intelligence | — | S5، S6 | [DS-02.R005](deep-specs/DS-02-org-consciousness.md#ds-02r005) |
| G-12 | ملف التكيف القيادي والقاموس المؤسسي | M39 | **V1.0 القاموس الكامل والملف القيادي** _(D01؛ كان: V1.0 قائمة العبارات للمستأجر · V1.1 القاموس الكامل)_ | Quality | — | S2 | [DS-05.R001](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r001)، [DS-05.R005](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r005) |
| G-13 | مستخلص الأنماط المجردة الخالي من البيانات الشخصية | M39، M60 | V1.3 داخل المستأجر · V2.0 عبر المشاريع | Learning | الاستخلاص عبر المشاريع يحتاج موافقة ومسار تعقيم مُختبر | S5 | [DS-03.R012](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r012) |
| G-14 | بطاقة أداء أسطول الوكلاء (5 أبعاد) وبوابة الاستقلالية المكتسبة | M42 | **V1.0 (بوابة النضج)** _(D01؛ كان: V1.3)_ | Workforce Evolution | — | S9، S5 | [DS-09.R005](deep-specs/DS-09-governance-maturity.md#ds-09r005)، [DS-09.R010](deep-specs/DS-09-governance-maturity.md#ds-09r010) |
| G-15 | البحث والتطوير الذاتي الحتمي بإثبات المحاكاة ومؤشر R&D | M42 | **V1.0 الاكتشاف والمقترح والتشغيل الجاف · V1.2 التوأم الرقمي** _(D01؛ كان: V1.3)_ | Workforce Evolution | يحتاج SimPy ودفتر العائد | S4، S5 | [DS-09.R006](deep-specs/DS-09-governance-maturity.md#ds-09r006)، [DS-09.R009](deep-specs/DS-09-governance-maturity.md#ds-09r009)، [DS-09.R010](deep-specs/DS-09-governance-maturity.md#ds-09r010) |
| G-16 | حلقة الاقتراحات والرؤية التنفيذية المستمرة | M42 | **V1.0** _(D01؛ كان: V1.1 تغذية الاعتمادات · V1.3 الاقتراحات)_ | Cockpit | — | S5 | [DS-02.R006](deep-specs/DS-02-org-consciousness.md#ds-02r006) |
| G-17 | بوابة صفر هدر التوكنز للبحث والتطوير (تحفيز سلبي بالأحداث، رسم الترابط عبر القطاعات، معادلة الأثر المؤسسي الصافي، حزمة مقترح موثقة) | M43، M44 | **V1.0** _(D01؛ كان: V1.3)_ | Workforce Evolution | — | S5، S6، S4 | [DS-09.R007](deep-specs/DS-09-governance-maturity.md#ds-09r007)، [DS-09.R008](deep-specs/DS-09-governance-maturity.md#ds-09r008) |
| G-18 | دورة المؤسسة ذاتية القيادة (اكتشاف وقراءة ومحاكاة ذاتية، وتفعيل بشري) | M26 | V2.0 _(موعد معلق: Q-360)_ | Workforce Evolution | تجمع كل ما سبق، وتحتاج تفويض L3 | S5، S9 | [DS-09.R004](deep-specs/DS-09-governance-maturity.md#ds-09r004) |
| G-19 | التطور الاستباقي للقوى العاملة: 4 إشارات (الانحراف، فرق المعايير والتشريعات، اختناقات الترابط، مقارنة الأقران) و 4 بوابات (مُحفِّز رياضي، تجميع مُهيكل، اختبار رجعي بالمحاكاة، اعتماد بشري) | M62 | **V1.0 داخل المستأجر · V2.0 مقارنة الأقران بين الجهات** _(D01؛ كان: V1.3 · V2.0 مقارنة الأقران بين الجهات)_ | Workforce Evolution | — | S2، S4، S5 | [DS-09.R009](deep-specs/DS-09-governance-maturity.md#ds-09r009) |
| G-20 | رادار فجوات القدرات الاستباقي | M58 | **V1.0** _(D01؛ كان: V1.3)_ | Workforce Evolution | — | S2، S3 | [DS-03.R018](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r018)، [DS-03.R024](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r024) |
| G-21 | الثنائية: المتخصص بعقلية استشارية (عدسة دقيقة) والاستشاري الشامل (عدسة كلية) | M58، M59 | **V1.0** _(D01؛ كان: V1.3)_ | Agent Registry | — | S9 (`lens`)، S6 | [DS-03.R019](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r019)، [DS-03.R022](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r022)، [DS-03.R024](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r024) |
| G-22 | مكتبة الأدوات الاستشارية الموحدة (+20) بعدسة نطاق، والتنسيق بالبيانات لا بالمحادثة | M59 | **V1.0** _(D01؛ كان: V1.3)_ | Skill Library | — | S2، S5 | [DS-03.R023](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r023)، [DS-03.R025](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r025) |
| G-23 | محرك اكتمال المجال: أنطولوجيا مغلقة من 12–15 منهجية (PESTEL، SWOT، رحلة المتعامل، أصحاب المصلحة، FMEA، BSC، RCA، استمرارية الأعمال...) | M58 | **V1.0** _(D01؛ كان: V1.3)_ | Framework Catalog (`methodology`) | — | S3 | [DS-03.R020](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r020)، [DS-03.R024](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r024) |
| G-24 | الاستيعاب الجنائي النقدي لملفات المالك (هياكل ناجحة، عزل المسودات، إخفاء الهوية) | M58 | **V1.0** _(D01؛ كان: V1.2)_ | Artifact Engine | — | S11، S7 | [DS-03.R021](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r021)، [DS-03.R024](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r024) |
| G-25 | موصل المجلدات المحلي بقائمة بيضاء | M58 | **V1.0 (قائمة مجلدات بيضاء، قراءة فقط)** _(D01؛ كان: V1.2)_ | Integration Hub | — | S11 | [DS-10.R029](deep-specs/DS-10-technical-kernel.md#ds-10r029)، [DS-03.R024](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r024) |
| G-26 | تحليل الفجوات والتفكير القائم على المخاطر في نواة كل وكيل (FMEA، Monte Carlo، ISO 31000) | M63 | **V1.0 تحليل الفجوات و FMEA/مونت كارلو** _(D01؛ كان: V1.0 تحليل الفجوات (محرك الفجوات) · V1.3 المخاطر)_ | Engine Hub | — | S4 | [DS-03.R026](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r026)، [DS-07.R010](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r010) |
| G-27 | محرك الاستكشاف المعماري الموجّه، مخططات المجالات، معالج الفجوات بأربع خطوات، ميثاق الوكيل، الحالات غير المغطاة | M20 | **V1.0** _(D01؛ كان: V1.3)_ | Agent Studio | — | S9، S3 | [DS-03.R007](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r007)، [DS-03.R008](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r008) |
| G-28 | شبكة الأمان 80/15/5 والاستكشاف الحي في الإنتاج | M21 | **V1.0** _(D01؛ كان: V1.3)_ | Agent Studio | — | S2 | [DS-03.R009](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r009) |
| G-29 | المعماري العميق متعدد الزوايا (5 مراجعين، خطتان، 3 أسئلة) | M22 | **V1.0 الزوايا والأسئلة · V1.1 الخطتان** _(CR-006؛ كان: V1.0 كاملاً؛ وقبلها V1.3)_ | Agent Studio | — | S9 | [DS-03.R010](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r010) |
| G-30 | منشئ الهدف إلى وكيل (Goal-to-Agent) | M08، M15 | **V1.0** _(D01؛ كان: V1.3)_ | Agent Studio | — | S9 | [DS-10.R001](deep-specs/DS-10-technical-kernel.md#ds-10r001)، [DS-03.R001](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r001)، [DS-03.R002](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r002)، [DS-03.R003](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r003)، [DS-03.R006](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006) |

### 5.3 المحركات الحتمية والمكتبات
| المعرّف | المكتبة أو المحرك | المصدر | الإصدار | الاستخدام الأول | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|
| A-01 | تغطية موزونة بـ Decimal | M40 | V1.0 | التغطية والفجوات | S4 | [DS-01.R005](deep-specs/DS-01-identity-principles.md#ds-01r005)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009) |
| A-02 | OR-Tools CP-SAT (المسار الحرج والجدولة) | M40، M45 | **V1.0** _(D01؛ كان: V1.1)_ | خارطة سد الفجوات والدورة السنوية | S4 | [DS-06.R009](deep-specs/DS-06-framework-packs.md#ds-06r009)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-09.R007](deep-specs/DS-09-governance-maturity.md#ds-09r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| A-03 | Statsmodels و Prophet و ruptures (التنبؤ ونقاط التغير) | M45 | **V1.0 Statsmodels و ruptures · Prophet بطلب تغيير** _(موعد معلق: Q-360)_ _(D01؛ كان: V1.1)_ | استشعار القضايا والإنذار المبكر | S4 | [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| A-04 | pymcdm و SciPy (TOPSIS، AHP، PROMETHEE) | M25، M45 | **V1.0** _(D01؛ كان: V1.2)_ | فرز تصفير البيروقراطية | S4 | [DS-04.R004](deep-specs/DS-04-zero-bureaucracy.md#ds-04r004)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| A-05 | NetworkX و rustworkx | M45 | **V1.0 NetworkX · rustworkx بطلب تغيير** _(D01؛ كان: V1.2)_ | سلسلة القيمة، الوفر المتسلسل، الترابط | S4، S6 | [DS-09.R007](deep-specs/DS-09-governance-maturity.md#ds-09r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028)، [DS-07.R007](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r007) |
| A-06 | SimPy و PM4Py | M45 | V1.2 | المحاكاة وتعدين العمليات | S4 | [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028)، [DS-07.R007](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r007) |
| A-07 | DuckDB و Polars | M45 | **V1.0** _(D01، D02؛ كان: V1.2)_ | مطابقة الحقائق والحوسبة خارج السياق | S4 | [DS-10.R023](deep-specs/DS-10-technical-kernel.md#ds-10r023)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| A-08 | OPA و Rego | M45 | **V1.0 · V1.4 الأهلية** _(D01؛ كان: V1.1)_ | السياسات و RACI؛ و V1.4 الأهلية | S10 | [DS-01.R006](deep-specs/DS-01-identity-principles.md#ds-01r006)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| A-09 | Transitions (آلات الحالات) | M45 | **V1.0** _(D01؛ كان: V1.2)_ | وسيط SLA | S4 | [DS-02.R005](deep-specs/DS-02-org-consciousness.md#ds-02r005)، [DS-01.R007](deep-specs/DS-01-identity-principles.md#ds-01r007)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |
| A-10 | Monte Carlo و FMEA | M63 | **V1.0** _(T-404 وفق D01 في G-26، والمهمة T-216؛ كان: V1.3)_ | التفكير القائم على المخاطر | S4 | [DS-03.R026](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r026) |
| A-11 | Shapley والإسناد النسبي | M55 | **V1.0** _(CR-006؛ كان: V1.2)_ | منع الازدواج في العائد | S4 | [DS-07.R008](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r008) |
| A-12 | python-bidi + regex | M45 | V1.0 | منقّي BiDi | S4 | [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003)، [DS-01.R009](deep-specs/DS-01-identity-principles.md#ds-01r009)، [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) |

مكتبات V1.0 أعلاه معتمدة بـ CR-001 (ADR-004)، وتمر بمراجعة T-012. أي مكتبة غيرها تدخل بطلب تغيير يربطها بمعيار قبول في إصدارها، وتمر بمراجعة التبعيات (الأمن، الترخيص، العمل دون اتصال).

### 5.4 حزمة التميز المؤسسي والجوائز (الحزمة الرائدة)
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| X-01 | سجل الأدلة، والتغطية الحتمية، وصياغة المعيار الفرعي من الأدلة المعتمدة فقط، والتصدير بملحق أدلة | M24، M28، M32 | V1.0 | Excellence Squad | — | S3، S13، S14 | [DS-07.R003](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r003)، [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002) |
| X-02 | الإطار كاملاً بكل معاييره (المعايير الـ 11) | M36 | **V1.0 (أي إطار كبيانات)** _(D01؛ كان: V1.1)_ | Framework Catalog | — | S3 | [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007) |
| X-03 | الأطر الإقليمية: GEM 2.0/2.1، دبي، أبوظبي، الملك عبدالعزيز، مصر | M32 | **V1.0 كبيانات عبر محرك الأطر (كل إطار يُدخل ويراجع بشرياً)** _(D01؛ كان: V1.0 إطار العميل الأول · V1.1 البقية كبيانات)_ | Framework Catalog | — | S3 | [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003) |
| X-04 | فئات المعايير (إدارة واحدة أو مشتركة)، والجوائز الفردية، والمبادرات والفرق | M36 | **V1.0** _(D01؛ كان: V1.1)_ | Framework Catalog | — | S3 | [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007) |
| X-05 | تصميم الجوائز الداخلية (هيكل، مسطرة تقييم، أوزان) | M28 | **V1.0** _(D01؛ كان: V1.1)_ | Framework Catalog (`internal_award`) | — | S3 | [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002) |
| X-06 | مصفوفة الممكنات والنتائج بمؤشرات قائدة ومتأخرة | M32 | **V1.0** _(D01؛ كان: V1.1)_ | Evidence Ledger | — | S13 | [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003) |
| X-07 | قاعدة المعايير الحية (RADAR و ADLI) ومحرك تقييم المسطرة | M32، M57 | **V1.0** _(D01؛ كان: V1.1)_ | Readiness Engine | — | S3، S4 | [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004) |
| X-08 | تقييم الفجوة والنضج (خط أساس مقابل مستهدف) | M32 | **V1.0 التغطية والفجوات ودرجة النضج بالمسطرة** _(D01؛ كان: V1.0 التغطية والفجوات · V1.1 درجة النضج بالمسطرة)_ | Readiness Engine | — | S4 | [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004) |
| X-09 | خارطة سد الفجوات وتوزيع المهام على الإدارات | M32 | **V1.0** _(D01؛ كان: V1.1)_ | Excellence Squad | — | S6، S4 | [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004) |
| X-10 | ملف الترشح والأدلة | M28، M32 | **V1.0 · V1.1 عرض التحكيم PPTX** _(D01؛ كان: V1.0 · V1.1 ردود التعقيب وعرض التحكيم PPTX)_ _(موعد معلق: Q-360)_ | Export | — | S14 | [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002)، [DS-06.R004](deep-specs/DS-06-framework-packs.md#ds-06r004) |
| X-11 | جاهزية الأدلة من اليوم الأول: قائمة التحقق، وقفل الأدلة قبل الصياغة | M36 | V1.0 | Evidence + Drafting | — | S14 | [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007) |
| X-12 | الإنذار المبكر بالفجوات ووكيل المقيّم الداخلي | M36 | **V1.0** _(D01؛ كان: V1.1)_ | Excellence Squad | — | S5 | [DS-06.R007](deep-specs/DS-06-framework-packs.md#ds-06r007) |
| X-13 | المحرك الاستباقي طوال العام (الشهران 1–2 الخطة، 3–8 الحصاد، 9–11 الصياغة والتدريب) | M37 | **V1.0** _(D01؛ كان: V1.1)_ | Excellence Squad | — | S4، S5 | [DS-06.R009](deep-specs/DS-06-framework-packs.md#ds-06r009) |
| X-14 | محاكي التدريب على التحكيم (بنك أسئلة 360°، تقييم الإجابات، إجابات نموذجية من الأدلة) | M36 | V1.1 نصي · V1.4 صوتي | Excellence Squad | الصوت ضمن المحيط الأمامي | S2، S12 | [DS-10.R025](deep-specs/DS-10-technical-kernel.md#ds-10r025)، [DS-06.R002](deep-specs/DS-06-framework-packs.md#ds-06r002)، [DS-06.R008](deep-specs/DS-06-framework-packs.md#ds-06r008) |
| X-15 | المهارات الاستشارية المخضرمة عند الطلب: المقارنات المعيارية، استشعار القضايا الجوهرية | M56 | **V1.0** _(D01؛ كان: V1.1)_ | Skill Library | — | S2، S4 | [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003)، [DS-03.R013](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r013) |
| X-16 | المهارات المخضرمة: سلسلة القيمة والسيناريوهات الاستباقية | M32، M56 | **V1.0 · V1.2 محاكاة السيناريوهات الزمنية** _(D01؛ كان: V1.2)_ | Skill Library | تحتاج NetworkX و SimPy | S2، S4 | [DS-06.R003](deep-specs/DS-06-framework-packs.md#ds-06r003)، [DS-03.R013](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r013) |
| X-17 | المهارات المخضرمة: الابتكار المؤسسي المبني على القيود | M56 | **V1.0** _(D01؛ كان: V1.3)_ | Skill Library | — | S2، S4 | [DS-03.R013](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r013) |
| X-18 | حزمة أدلة التميز بنقرة (قبل/بعد، سجل أثر مختوم مرتبط بالمعاملات) | M24 | **V1.0 كاملاً (قبل/بعد من دفتر العائد)** _(D01؛ كان: V1.0 الملحق بـ sha256 وسلسلة التدقيق · V1.2 رسوم قبل/بعد)_ | Export | — | S13، S5 | [DS-07.R003](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r003)، [DS-07.R004](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r004)، [DS-07.R005](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r005) |
| X-19 | خزينة الذاكرة المؤسسية والدروس المستفادة وتقارير المقيمين السابقين | M53، M60 | **V1.0** _(D01؛ كان: V1.1)_ | Evidence Ledger (`evidence_kind: lesson`) | — | S13 | [DS-02.R007](deep-specs/DS-02-org-consciousness.md#ds-02r007) |

### 5.5 حزمة الأيزو
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| O-01 | تفكيك بنود ISO 9001 (4–10) إلى متطلبات ومعلومات موثقة، وجاهزية المطابقة بالمحرك نفسه | M32 | **V1.0 (حزمة ISO 9001 مرجعية عبر محرك الأطر)** _(D01؛ كان: V1.1)_ | ISO Squad | — | S3 | [DS-06.R005](deep-specs/DS-06-framework-packs.md#ds-06r005)، [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006) |
| O-02 | المعايير القابلة للشهادة: 27001، 22301، 20000، 14001، 45001 | M32 | V1.3 | ISO Squads | لكل معيار فرقة وكتالوج يدخله مختص | S3، S2 | [DS-06.R005](deep-specs/DS-06-framework-packs.md#ds-06r005) |
| O-03 | المعايير الإرشادية: 31000، 37000، 56002، 55000، 30401 | M32 | V1.3 | ISO Squads | — | S3 | [DS-06.R005](deep-specs/DS-06-framework-packs.md#ds-06r005) |
| O-04 | تدقيق المطابقة بنداً ببند (كاملة، جزئية، فجوة حرجة) | M32 | **V1.0 بالرفع · V1.3 عبر MCP** _(D01؛ كان: V1.1 بالرفع · V1.3 عبر MCP)_ | ISO Squad | — | S4، S11 | [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006) |
| O-05 | مولّد الوثائق (SOPs، سياسات، مصفوفات مخاطر، سجلات تدقيق داخلي) بإحالات أدلة | M32 | V1.3 | ISO Squad | يحتاج بوابة الإسناد للنصوص الإجرائية | S14 | [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006) |
| O-06 | التدقيق الداخلي المستمر ومتتبع الجاهزية | M32 | V1.3 | ISO Squad | يحتاج الجدولة والموصلات | S5 | [DS-06.R006](deep-specs/DS-06-framework-packs.md#ds-06r006) |
| O-07 | الأيزو كسلوك يومي لكل وكيل (وسم البنود أثناء العمل) | M55، M59 | **V1.0** _(D01؛ كان: V1.3)_ | Agent Registry | — | S3، S9 | [DS-03.R023](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r023) |

**ملاحظة حقوق:** نصوص بنود ISO محمية بحقوق النشر. الكتالوج يخزن رقم البند، وصياغةً يُدخلها مختص يملك نسخة مرخصة لدى العميل، لا النص الأصلي.

### 5.6 إعادة الهندسة وتصفير البيروقراطية وذكاء العمليات
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| B-01 | حزمة BPR بمراحلها الست (As-Is، تحليل القيمة، الاختناقات، To-Be، المحاكاة، بطاقة الأثر) | M28 | V1.2 _(موعد معلق: Q-360)_ | BPR Squad | تحتاج بيانات عمليات وصيغ BPMN | S3، S4 | [DS-06.R001](deep-specs/DS-06-framework-packs.md#ds-06r001) |
| B-02 | توافق BPMN 2.0 مع Signavio و ARIS و Bizagi و Camunda و iGrafx و Trisotech و Visio و Celonis | M28 | V1.2 ملفات BPMN XML · V2.0 تكامل API مباشر _(موعد معلق: Q-360)_ | Process Intelligence | — | S11 | [DS-06.R001](deep-specs/DS-06-framework-packs.md#ds-06r001) |
| B-03 | محرك تصفير البيروقراطية والفرز الثلاثي (إلغاء، أتمتة حتمية، مرشح وكيل) | M25 | **V1.0 (المسارات الست + التسليم لمصنع الوكلاء + استيراد Excel)** _(D01؛ كان: V1.2)_ | Process Intelligence | — | S4 | [DS-04.R002](deep-specs/DS-04-zero-bureaucracy.md#ds-04r002)، [DS-04.R003](deep-specs/DS-04-zero-bureaucracy.md#ds-04r003) |
| B-04 | مصفوفة الأولويات متعددة المعايير | M25 | **V1.0** _(D01؛ كان: V1.2)_ | Process Intelligence | — | S4 | [DS-04.R004](deep-specs/DS-04-zero-bureaucracy.md#ds-04r004) |
| B-05 | التقدير بالوكالة ووسم ثقة البيانات | M25 | **V1.0** _(D01؛ كان: V1.2)_ | Process Intelligence | — | S13 | [DS-04.R004](deep-specs/DS-04-zero-bureaucracy.md#ds-04r004) |
| B-06 | الوكيل المراقب الظلي (أسبوعان للقياس) | M25 | **V1.0 قابل للضبط (مدة القياس إعداد)** _(D01؛ كان: V1.3)_ | Process Intelligence | — | S11، S9 | [DS-04.R004](deep-specs/DS-04-zero-bureaucracy.md#ds-04r004) |
| B-07 | مخطط التحول التنفيذي (خريطة الخدمات، المكاسب السريعة، أفضل 10 وكلاء، الإنشاء بنقرة) | M25 | **V1.0** _(D01؛ كان: V1.3)_ | Cockpit + Studio | — | S9 | [DS-04.R005](deep-specs/DS-04-zero-bureaucracy.md#ds-04r005) |
| B-08 | ماسح فرص الوكلاء بتعدين العمليات | M23 | V1.2 _(موعد معلق: Q-360)_ | Process Intelligence | — | S4 | [DS-04.R001](deep-specs/DS-04-zero-bureaucracy.md#ds-04r001) |
| B-09 | المحاكاة بالأحداث المنفصلة و What-If | M28، M40 | V1.2 | Process Intelligence | — | S4 | [DS-06.R001](deep-specs/DS-06-framework-packs.md#ds-06r001) |

### 5.7 القيادة التنفيذية والعائد
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| E-01 | صندوق الاعتماد البشري مع الشرح | M15 | V1.0 | Web | — | S14 | [DS-08.R001](deep-specs/DS-08-cockpit-ui.md#ds-08r001) |
| E-02 | مركز الإدارة والترخيص والتدقيق | M15 | **V1.0 ومنه تصدير SIEM** _(T-404 وفق CR-003 في C-15؛ كان: V1.1 تصدير SIEM)_ _(D01؛ كان: V1.0 حالة الرخصة ومستكشف التدقيق · V1.1 تصدير SIEM والتكلفة لكل إدارة)_ | Web + Audit | — | S1، S5 | [DS-03.R006](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006) |
| E-03 | مساحة العمل المقسومة (محادثة + لوحة تنفيذ حية) | M15 | V1.0 محادثة مرتبطة بالمهمة وخطواتها · V1.3 الباقي _(CR-006؛ كان: V1.3)_ | Web | تحتاج البث والوكلاء المتعددين | S5، S12 | [DS-08.R001](deep-specs/DS-08-cockpit-ui.md#ds-08r001) |
| E-04 | الوضع الداكن والفاتح | M15 | V1.0 _(CR-006؛ كان: V1.1)_ | Web | — | — | [DS-08.R001](deep-specs/DS-08-cockpit-ui.md#ds-08r001) |
| E-05 | الهوية البصرية القابلة للتغيير (White-labeling) | M15 | V1.1 · V2.0 مقيدة بـ `oem_reseller` | Web + Licensing | — | S1 | [DS-12.R006](deep-specs/DS-12-commercial-marketplace.md#ds-12r006) |
| E-06 | الخريطة التنظيمية التفاعلية (قطاع ← إدارة ← قسم) | M42، M45 | **V1.0 ثنائي الأبعاد + التلوين التتابعي · V1.2 ثلاثي الأبعاد** _(D01؛ كان: V1.1)_ | Cockpit | — | S6 | [DS-02.R001](deep-specs/DS-02-org-consciousness.md#ds-02r001)، [DS-08.R004](deep-specs/DS-08-cockpit-ui.md#ds-08r004)، [DS-08.R005](deep-specs/DS-08-cockpit-ui.md#ds-08r005)، [DS-08.R006](deep-specs/DS-08-cockpit-ui.md#ds-08r006) |
| E-07 | مرصد القوى العاملة الرقمية الحي (الكود، الإنجاز، الأثر، مؤشر R&D، باب الترقية) | M42 | **V1.0** _(D01؛ كان: V1.3)_ | Cockpit | — | S9، S5 | [DS-09.R005](deep-specs/DS-09-governance-maturity.md#ds-09r005)، [DS-08.R004](deep-specs/DS-08-cockpit-ui.md#ds-08r004) |
| E-08 | بطاقات العائد الكلي، الإفصاح التدريجي، درج الإثبات | M54 | **V1.0** _(D01؛ كان: V1.1 بطاقات الجاهزية مع النقر إلى الدليل · V1.2 بطاقات العائد والشهادة)_ | Cockpit | — | S13، S4 | [DS-08.R007](deep-specs/DS-08-cockpit-ui.md#ds-08r007) |
| E-09 | محاكي الأثر المتسلسل و What-If بعدادات حية (ساعات، مال، زمن، جاهزية الجائزة والأيزو) | M42، M45 | **V1.0 على المؤشرات (CP-SAT/NetworkX) · V1.2 محاكاة زمنية SimPy** _(D01؛ كان: V1.2)_ | Cockpit | يحتاج SimPy و NetworkX | S4 | [DS-08.R005](deep-specs/DS-08-cockpit-ui.md#ds-08r005)، [DS-08.R006](deep-specs/DS-08-cockpit-ui.md#ds-08r006) |
| E-10 | التنفيذ بنقرة (تحديث SOPs و RACI) والتراجع الفوري بلقطة | M45 | **V1.1** _(D01؛ كان: V1.3)_ | Cockpit | التنفيذ يغير حالة مؤسسية؛ يحتاج L3 بتفويض | S9، S10 | [DS-08.R005](deep-specs/DS-08-cockpit-ui.md#ds-08r005)، [DS-08.R006](deep-specs/DS-08-cockpit-ui.md#ds-08r006) |
| E-11 | دفتر العائد والوقت الموفر الحي | M23، M24 | **V1.0** _(D01؛ كان: V1.2)_ | Measurement Ledger | — | S13 | [DS-07.R002](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r002)، [DS-07.R003](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r003) |
| E-12 | حوكمة العائد القابلة للتدقيق (وسيط محافظ ±10%، احتساب بعد اعتماد المخرج، As-Is ↔ To-Be × تكلفة الساعة المعتمدة لدى الجهة) | M55 | **V1.0** _(D01؛ كان: V1.2)_ | Measurement Ledger | — | S13، S4 | [DS-07.R006](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r006) |
| E-13 | اكتشاف الوفر الخفي المتسلسل | M55 | **V1.0 بالرسم · V1.2 بالمحاكاة** _(D01؛ كان: V1.2)_ | Measurement Ledger | — | S4، S6 | [DS-07.R007](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r007) |
| E-14 | حارس منع التضخيم والازدواج | M55 | **V1.0** _(D01؛ كان: V1.2)_ | Measurement Ledger | — | S4 | [DS-07.R008](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r008) |
| E-15 | ملخص العائد وتجنب التكلفة الربعي | M53 | **V1.0** _(D01؛ كان: V1.2)_ | Measurement Ledger | — | S13 | [DS-07.R005](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r005) |
| E-16 | بيئة العرض بنقرة ببيانات حكومية اصطناعية | M53 | **V1.0 بالنماذج الثلاثة (وزارة، بلدية، بنك)** _(D01؛ كان: V1.0 بيانات اصطناعية للمستأجر التجريبي · V1.1 ثلاثة نماذج (وزارة، بلدية، بنك))_ | Identity & Tenancy | — | S7 | [DS-12.R009](deep-specs/DS-12-commercial-marketplace.md#ds-12r009)، [DS-12.R017](deep-specs/DS-12-commercial-marketplace.md#ds-12r017) |
| E-17 | المحاسبة الداخلية، سقوف الإدارات، تقارير التكلفة لكل عملية | M04 | **V1.0** _(D01؛ كان: V1.2)_ | Measurement Ledger | — | S13، S1 | [DS-07.R001](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r001) |
| E-18 | التحويل الدافئ إلى الإنسان بملخص من 3 أسطر | M23، M61 | V1.2 المكتب الخلفي · V1.4 المكتب الأمامي _(موعد معلق: Q-360)_ | Pipeline | — | S14 | [DS-08.R002](deep-specs/DS-08-cockpit-ui.md#ds-08r002)، [DS-10.R031](deep-specs/DS-10-technical-kernel.md#ds-10r031) |

### 5.8 المحيط الأمامي والقنوات والصوت
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| F-01 | وكيل خدمة المتعاملين وإنهاء المعاملات | M60 | V1.4 | Front-Office Perimeter | أعلى سطح هجوم؛ يحتاج اعتماداً حكومياً وتقييماً أمنياً مستقلاً | S7، S2 | [DS-13.R001](deep-specs/DS-13-front-office.md#ds-13r001)، [DS-13.R005](deep-specs/DS-13-front-office.md#ds-13r005)، [DS-13.R008](deep-specs/DS-13-front-office.md#ds-13r008) |
| F-02 | "البيانات تُطلب مرة واحدة": محولات GSB/GSX، تكامل/يسّر، المحول الحكومي المصري | M60، M61 | V1.4 | Integration Hub (`g2g`) | يحتاج اعتماد مزود لدى المشغل الوطني | S11 | [DS-13.R001](deep-specs/DS-13-front-office.md#ds-13r001)، [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006) |
| F-03 | UAE Pass و Nafath (OIDC) | M60، M61 | V1.4 للمتعاملين | Identity | دخول الموظفين الموحد في V1.0 (C-05) بالمحول نفسه _(كان: V1.1)_ | S10 | [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006) |
| F-04 | قارئات بطاقات الهوية الذكية و NFC | M61 | V1.4 | Channel Gateway | — | S12 | [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006) |
| F-05 | التعبئة الصامتة والتحقق من الأهلية بالسياسات | M60 | V1.4 | Front-Office Squad | — | S10 | [DS-03.R012](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r012)، [DS-13.R001](deep-specs/DS-13-front-office.md#ds-13r001) |
| F-06 | عزل الإجراءات السيادية للمتعامل (إقرار، توقيع، تحقق حيوي، سداد، مرفق جديد) | M60 | V1.4 | Front-Office Squad | — | S10 | [DS-13.R002](deep-specs/DS-13-front-office.md#ds-13r002) |
| F-07 | المعالجة المباشرة (STP) | M60 | V1.4 بسقف L2 · L3 بتفويض مكتوب | Front-Office Squad | القرار الإداري الحكومي يحتاج سلطة مفوضة | S9، S10 | [DS-13.R003](deep-specs/DS-13-front-office.md#ds-13r003) |
| F-08 | رصد الاحتكاك الحي وإرساله لمحرك التصفير | M60، M61 | V1.4 | Front-Office → Process Intelligence | — | S5 | [DS-13.R003](deep-specs/DS-13-front-office.md#ds-13r003) |
| F-09 | خزينة الجلسة المؤقتة (صفر احتفاظ) ورمز موافقة لحظي محدود الغرض | M61 | V1.4 | Front-Office Perimeter | — | S7 | [DS-13.R006](deep-specs/DS-13-front-office.md#ds-13r006) |
| F-10 | بوابة API ومحوّل DMZ | M61 | V1.4 | Front-Office Perimeter | — | S7، S11 | [DS-10.R030](deep-specs/DS-10-technical-kernel.md#ds-10r030) |
| F-11 | خطوط الاستمرارية: طابور التخزين وإعادة الإرسال، التدهور الآمن، التحويل الدافئ، الإنذار الاستباقي | M61 | **V1.0 للمكتب الخلفي (الطابور، التدهور، الإنذار) · V1.4 للمتعاملين** _(D01؛ كان: V1.1 الإنذار والتدهور · V1.4 طابور التخزين)_ | Jobs + Ops | — | S5، S8 | [DS-08.R002](deep-specs/DS-08-cockpit-ui.md#ds-08r002)، [DS-10.R031](deep-specs/DS-10-technical-kernel.md#ds-10r031) |
| F-12 | مهارات المتعاملين الخمس: التوجيه التنبؤي، التعبئة لمرة واحدة، عزل الإقرارات، احتواء الغضب، التقاط الاحتكاك | M61 | V1.4 | Front-Office Squad | — | S2 | [DS-13.R007](deep-specs/DS-13-front-office.md#ds-13r007) |
| F-13 | قياس التسرب والاحتكاك، ومحاكي تجربة المتعامل الاصطناعي | M61 | V1.4 | Front-Office Squad | — | S4 | [DS-13.R004](deep-specs/DS-13-front-office.md#ds-13r004) |
| F-14 | تكافؤ القنوات والوصول الشامل (WhatsApp، صوت، كشك، كبار السن، أصحاب الهمم) | M62 | V1.4 | Channel Gateway | — | S12 | [DS-13.R009](deep-specs/DS-13-front-office.md#ds-13r009) |
| F-15 | درع الاحتيال وحقن الأوامر (تعقيم المدخلات، تحقق الحياة، تحقق ثنائي عبر الهوية الوطنية) | M62 | V1.4 | Front-Office Perimeter | — | S7، S10 | [DS-13.R010](deep-specs/DS-13-front-office.md#ds-13r010) |
| F-16 | الحالات الرمادية والتصعيد الإنساني | M62 | V1.4 | Front-Office Squad | — | S10 | [DS-13.R011](deep-specs/DS-13-front-office.md#ds-13r011) |
| F-17 | محسّن فجوات رحلة المتعامل | M63 | V1.4 | Front-Office → Process Intelligence | — | S4 | [DS-13.R012](deep-specs/DS-13-front-office.md#ds-13r012) |
| F-18 | نبض الرضا الاختياري في 20 ثانية (CSAT/CES منفصل عن الدوري، مع استبعاد حالات الرفض القانوني) | M63 | V1.4 | Measurement Ledger | — | S13 | [DS-07.R009](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r009)، [DS-07.R010](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r010) |
| F-19 | قنوات عمل الموظفين (Teams، Slack، WhatsApp، البريد) مع الاعتماد داخل القناة | M23 | V1.3 | Channel Gateway | — | S12 | [DS-08.R003](deep-specs/DS-08-cockpit-ui.md#ds-08r003) |
| F-20 | بوابة الصوت (فوري سحابي، أو محلي STT ← نموذج ← TTS) | M17 | V1.4 | Channel Gateway + Model Gateway | — | S8، S12 | [DS-10.R024](deep-specs/DS-10-technical-kernel.md#ds-10r024) |
| F-21 | المساعد الصوتي التنفيذي | M17 | V1.4 | Channel Gateway | — | S12 | [DS-10.R024](deep-specs/DS-10-technical-kernel.md#ds-10r024)، [DS-10.R025](deep-specs/DS-10-technical-kernel.md#ds-10r025) |
| F-22 | مكتب الصوت الهاتفي (SIP) وذكاء الاجتماعات | M17 | V2.0 | Channel Gateway | — | S12 | [DS-10.R024](deep-specs/DS-10-technical-kernel.md#ds-10r024)، [DS-10.R025](deep-specs/DS-10-technical-kernel.md#ds-10r025) |

### 5.9 اللغة العربية والأنسنة
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| L-01 | بوابة الفصاحة، الجزء الحتمي: BiDi، الأقواس، الأرقام، العبارات المحظورة، أنماط الترجمة الحرفية مثل "تم ... من قبل" | M31، M32 | V1.0 | Quality | — | S14 | [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003) |
| L-02 | فلتر المبالغة، ومنقّي BiDi والطباعة | M32 | V1.0 | Quality | — | S14 | [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003) |
| L-03 | التمريرة التحريرية للمحرر العربي الأول (ناقد بالنموذج) | M31 | **V1.0** _(D01؛ كان: V1.1)_ | Quality | — | S14 | [DS-05.R003](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003) |
| L-04 | محرك الأنسنة ونبرة الخطاب بثلاثة سجلات | M28 | **V1.0 السجلات حسب الموقع والدور والموقف · V1.4 سجل المتعامل باللهجات** _(D01؛ كان: V1.0 سجل القيادة والجوائز · V1.1 سجل الموظف · V1.4 سجل المتعامل باللهجات)_ | Quality | — | S2 (`register`) | [DS-05.R001](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r001)، [DS-13.R005](deep-specs/DS-13-front-office.md#ds-13r005) |
| L-05 | الأنسنة الشاملة وإزالة أنماط النص الآلي، بما فيها الصوت | M30 | **V1.0 النص · V1.4 الصوت** _(D01؛ كان: V1.1 النص · V1.4 الصوت)_ | Quality | — | S2 | [DS-05.R002](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r002) |

### 5.10 الأمن السيبراني والامتثال السيادي
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| C-01 | الاستضافة داخل الدولة، النشر المحلي، صفر اتصال صادر | M07، M47 | V1.0 | Deployment | — | S7 | [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003)، [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009) |
| C-02 | عزل الجهة (مخطط ومفاتيح خاصة) | M47 | **V1.0 معزول منطقياً (Core) + VPC مخصص (Gov) + نشر لكل جهة (Sovereign)** _(D01؛ كان: V1.0 نشر لكل جهة · V1.3 VPC مخصص للباقة السيادية)_ | Deployment | — | S7 | [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009) |
| C-03 | التشغيل المعزول كلياً | M04، M47 | V1.0 (A7) | Deployment | — | S8 | [DS-10.R009](deep-specs/DS-10-technical-kernel.md#ds-10r009)، [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009) |
| C-04 | صمامات البيانات أحادية الاتجاه | M33، M47 | V2.0 | Integration Hub | تحتاج عتاداً وشريكاً معتمداً | S11 (الاستيراد والتصدير عبر ملفات فقط) | [DS-11.R007](deep-specs/DS-11-cyber-compliance.md#ds-11r007)، [DS-11.R009](deep-specs/DS-11-cyber-compliance.md#ds-11r009) |
| C-05 | الدخول الموحد SAML/OIDC + MFA | M07، M47 | **V1.0 SSO (SAML/OIDC) + MFA** _(D01؛ كان: V1.0 TOTP · V1.1 SSO)_ | Identity | — | S10 | [DS-11.R004](deep-specs/DS-11-cyber-compliance.md#ds-11r004)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-11.R010](deep-specs/DS-11-cyber-compliance.md#ds-11r010) |
| C-06 | RBAC + ABAC عبر OPA بأقل صلاحية | M47 | **V1.0 RBAC + OPA · V1.1 ABAC** _(D01؛ كان: V1.0 RBAC · V1.1 OPA و ABAC)_ | Policy | — | S10 | [DS-11.R010](deep-specs/DS-11-cyber-compliance.md#ds-11r010) |
| C-07 | مهلة الجلسة | M47 | V1.0 | Identity | — | — | [DS-11.R010](deep-specs/DS-11-cyber-compliance.md#ds-11r010) |
| C-08 | الأسرار في Vault أو KMS أو HSM مع التدوير | M07، M47 | V1.0 أسرار Docker · V1.1 Vault و KMS · V2.0 HSM | Ops | — | S11 (`secret_ref`) | [DS-12.R003](deep-specs/DS-12-commercial-marketplace.md#ds-12r003)، [DS-11.R006](deep-specs/DS-11-cyber-compliance.md#ds-11r006)، [DS-11.R010](deep-specs/DS-11-cyber-compliance.md#ds-11r010) |
| C-09 | TLS 1.3، و mTLS داخلي، و AES-256 بمفاتيح العميل (CMK) | M07، M47 | V1.0 TLS 1.3 وتشفير القرص · V1.1 CMK · V1.3 mTLS _(موعد معلق: Q-360)_ | Deployment | mTLS يلزم عند تعدد الخدمات | S7 | [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003)، [DS-11.R011](deep-specs/DS-11-cyber-compliance.md#ds-11r011) |
| C-10 | الحوسبة السرية (GPU) | M47 | V2.0 | Deployment | — | S8 | [DS-11.R011](deep-specs/DS-11-cyber-compliance.md#ds-11r011) |
| C-11 | ماسح سلسلة التوريد للمهارات وخوادم MCP | M34 | V1.0 التبعيات والصور (SBOM، CVE) · V1.2 المهارات و MCP | Supply Chain | لا مهارات مستوردة قبل V1.2 | S2 | [DS-11.R008](deep-specs/DS-11-cyber-compliance.md#ds-11r008)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012) |
| C-12 | صور حاويات موقعة | M47 | **V1.0** _(D01؛ كان: V1.1)_ | Supply Chain | — | — | [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012) |
| C-13 | بوابة اعتماد بشري حتمية | M47 | V1.0 | Pipeline + Policy | — | S14 | [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012) |
| C-14 | تدقيق غير قابل للتعديل (WORM، توقيت NTP، هوية المستخدم والوكيل) | M47 | V1.0 سلسلة التجزئة · V1.1 تصدير WORM | Audit | — | S5 | [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003)، [DS-11.R006](deep-specs/DS-11-cyber-compliance.md#ds-11r006)، [DS-11.R013](deep-specs/DS-11-cyber-compliance.md#ds-11r013) |
| C-15 | تكامل SIEM/SOAR (CEF، Syslog، OTel) | M07، M47 | V1.0 β تصدير CEF/Syslog-TLS (CR-003) · V1.1 SOAR و OTel | Audit | — | S5 | [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-11.R013](deep-specs/DS-11-cyber-compliance.md#ds-11r013) |
| C-16 | WAF و DDoS وتقسيم الشبكة | M47 | V1.0 دليل النشر · V1.4 إلزامي للمحيط الأمامي | Deployment | — | S7 | [DS-11.R014](deep-specs/DS-11-cyber-compliance.md#ds-11r014) |
| C-17 | SAST و DAST و VAPT وشهادة اختبار الاختراق | M07، M47 | **V1.0 SAST + VAPT قبل الإطلاق العام · V1.1 DAST** _(D01؛ كان: V1.0 SAST، و VAPT قبل الإنتاج (G6) · V1.1 DAST)_ | CI + Security | — | — | [DS-11.R005](deep-specs/DS-11-cyber-compliance.md#ds-11r005)، [DS-11.R014](deep-specs/DS-11-cyber-compliance.md#ds-11r014) |
| C-18 | نسخ احتياطي مشفر وموزع جغرافياً داخل الدولة (RTO/RPO) | M47 | V1.0 يومي (A10) · V1.3 جغرافي | Ops | — | — | [DS-11.R014](deep-specs/DS-11-cyber-compliance.md#ds-11r014) |
| C-19 | مصفوفة الامتثال: NCA ECC/CSCC، PDPL، NDMO، DESC ISR، UAE IA، TDRA، قانون مصر 151/2020 | M07، M47، M61 | **V1.0 الإمارات والسعودية · V1.1–V1.3 البقية** _(D01؛ كان: V1.0 دولة العميل الأول · V1.1–V1.3 البقية)_ | Compliance Annex | كل دولة تحتاج تحققاً من النصوص الرسمية | S7 | [DS-11.R004](deep-specs/DS-11-cyber-compliance.md#ds-11r004)، [DS-11.R015](deep-specs/DS-11-cyber-compliance.md#ds-11r015)، [DS-11.R016](deep-specs/DS-11-cyber-compliance.md#ds-11r016)، [DS-11.R017](deep-specs/DS-11-cyber-compliance.md#ds-11r017)، [DS-11.R018](deep-specs/DS-11-cyber-compliance.md#ds-11r018) |
| C-20 | حزمة الأمن والامتثال السيادية للمبيعات (ضوابط + مخطط تدفق + تقرير ثغرات) | M47، M48 | **V1.0** _(D01؛ كان: V1.1)_ | Compliance Annex | — | — | [DS-11.R015](deep-specs/DS-11-cyber-compliance.md#ds-11r015) |
| C-21 | مصفوفات OWASP Agentic Top 10 و MITRE ATLAS | M33 | V1.0 ضمن نموذج التهديد (G6) · V1.2 كاملة | Security | — | — | [DS-11.R007](deep-specs/DS-11-cyber-compliance.md#ds-11r007)، [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012) |
| C-22 | سجل الموافقات، حق المحو، المحو التشفيري | M07 | V1.0 الاحتفاظ والحذف (ADR-005) · V1.3 المحو التشفيري | Audit + Retention | — | S7 | [DS-11.R005](deep-specs/DS-11-cyber-compliance.md#ds-11r005)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004) |
| C-23 | إخفاء البيانات الشخصية (الهوية، الإقامة، IBAN، الجوال) قبل أي نموذج خارجي | M07 | V1.0 منع كامل بالتصنيف + محرك إخفاء قواعدي قبل `hosted_public` (T-025، Q-84) · V1.1 توسيع الأنماط | Model Gateway | — | S7، S8 | [DS-11.R003](deep-specs/DS-11-cyber-compliance.md#ds-11r003) |
| C-24 | تصاريح الربط متعددة الولايات (AWS Well-Architected، ATO) | M61 | **V1.0 مصفوفة المطابقة (التصريح قرار الجهة)** _(D01؛ كان: V1.3)_ | Compliance Annex | — | — | [DS-11.R018](deep-specs/DS-11-cyber-compliance.md#ds-11r018) |

### 5.11 التجاري والترخيص والتوزيع
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| M-01 | رخصة Ed25519 بحقولها، ووسيط الإنفاذ، ومنع إرجاع الساعة، والانتهاء المتدرج، والتجديد الحي | M04، M05 | V1.0 | Licensing | — | S1 | [DS-12.R001](deep-specs/DS-12-commercial-marketplace.md#ds-12r001)، [DS-12.R002](deep-specs/DS-12-commercial-marketplace.md#ds-12r002)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004) |
| M-02 | `deployment_mode` و `max_tenants` و `max_users` | M05 | V1.0 · V2.0 `oem_reseller` | Licensing | البيع عبر موزعين يحتاج عقوداً وفصل بيانات | S1 | [DS-12.R002](deep-specs/DS-12-commercial-marketplace.md#ds-12r002) |
| M-03 | حماية الملكية الفكرية (Nuitka/Cython، صور خاصة للسحب فقط) | M04، M50 | V1.0 صور فقط بلا مصدر · V1.1 التجميع الثنائي | Build | — | — | [DS-12.R001](deep-specs/DS-12-commercial-marketplace.md#ds-12r001)، [DS-12.R002](deep-specs/DS-12-commercial-marketplace.md#ds-12r002)، [DS-12.R011](deep-specs/DS-12-commercial-marketplace.md#ds-12r011) |
| M-04 | دفتر القياس غير القابل للتعديل (المهام، الأدوات، التوكنز، التكلفة) | M04 | **V1.0 التوكنز والمهام والأدوات** _(D01؛ كان: V1.0 التوكنز · V1.2 المهام والأدوات)_ | Measurement Ledger | — | S5، S13 | [DS-07.R001](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r001) |
| M-05 | محوّل القياس والاستحقاق في AWS Marketplace | M46 | **V1.0 (شرط إطلاق)** _(D01؛ كان: V1.3)_ | Commercial Metering | — | S1 | [DS-12.R003](deep-specs/DS-12-commercial-marketplace.md#ds-12r003)، [DS-12.R004](deep-specs/DS-12-commercial-marketplace.md#ds-12r004)، [DS-12.R007](deep-specs/DS-12-commercial-marketplace.md#ds-12r007)، [DS-12.R010](deep-specs/DS-12-commercial-marketplace.md#ds-12r010)، [DS-12.R012](deep-specs/DS-12-commercial-marketplace.md#ds-12r012)، [DS-12.R016](deep-specs/DS-12-commercial-marketplace.md#ds-12r016) |
| M-06 | الباقات Core و Gov و Sovereign بحدود برمجية (15/50/غير محدود، الحزم، الموصلات، نمط النشر) | M51 | **V1.0 الباقات الثلاث كحدود بيانات** _(D01؛ كان: V1.0 الحقول والإنفاذ العام · V1.3 الباقات الثلاث)_ | Capability Registry | — | S1 | [DS-12.R005](deep-specs/DS-12-commercial-marketplace.md#ds-12r005)، [DS-12.R014](deep-specs/DS-12-commercial-marketplace.md#ds-12r014)، [DS-12.R015](deep-specs/DS-12-commercial-marketplace.md#ds-12r015)، [DS-12.R016](deep-specs/DS-12-commercial-marketplace.md#ds-12r016) |
| M-07 | التغليف (Helm، Terraform، CloudFormation) ومراجعة AWS FTR | M07 | **V1.0 Helm/CloudFormation + مراجعة FTR · V2.0 Azure** _(D01؛ كان: V1.3 · V2.0 Azure)_ | Deployment | — | — | [DS-12.R003](deep-specs/DS-12-commercial-marketplace.md#ds-12r003)، [DS-12.R011](deep-specs/DS-12-commercial-marketplace.md#ds-12r011) |
| M-08 | CPPO، و ECR خاص، وجدولة الدفع المرنة | M50 | **V1.0** _(D01؛ كان: V1.3)_ | Commercial | — | S1 | [DS-12.R012](deep-specs/DS-12-commercial-marketplace.md#ds-12r012)، [DS-12.R013](deep-specs/DS-12-commercial-marketplace.md#ds-12r013)، [DS-12.R016](deep-specs/DS-12-commercial-marketplace.md#ds-12r016) |
| M-09 | `skill_learning_mode` | M11 | V1.0 الحقل بقيمة `isolated_sovereign` · V2.0 `federated_opt_in` | Licensing | — | S1 | [DS-03.R004](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r004)، [DS-03.R005](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r005) |
| M-10 | الحزم الرسمية الموقعة | M11 | **V1.0** _(D01؛ كان: V1.1)_ | Skill Loader | — | S2 | [DS-03.R004](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r004)، [DS-12.R005](deep-specs/DS-12-commercial-marketplace.md#ds-12r005) |
| M-11 | متجر المهارات بثلاث طبقات، ومسار التقطير والتعقيم | M11 | V2.0 | Learning | — | S2 | [DS-03.R004](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r004) |
| M-12 | حزم مجالات إضافية (الضرائب والزكاة، المناقصات، المشتريات، خدمة العملاء) | M11 | V2.0 | Packs | كل حزمة فرقة جديدة على النواة نفسها | S2، S3 | [DS-03.R004](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r004) |
| M-13 | التسعير والتوسع التدريجي والطيار السريع ($35k) | M51 | V1.0 يمكّن الطيار | Commercial | — | — | [DS-12.R015](deep-specs/DS-12-commercial-marketplace.md#ds-12r015) |
| M-14 | خطة السوق: بيع عن بُعد، شركاء محليون، 3 فيديوهات، إدراج AWS | M49 | **V1.0** _(D01؛ كان: V1.1 الفيديوهات · V1.3 الإدراج)_ | Commercial | — | — | [DS-12.R008](deep-specs/DS-12-commercial-marketplace.md#ds-12r008)، [DS-12.R009](deep-specs/DS-12-commercial-marketplace.md#ds-12r009)، [DS-12.R010](deep-specs/DS-12-commercial-marketplace.md#ds-12r010) |
| M-15 | مؤشرات المنتج (نجاح المهام، التكلفة لكل مهمة، نسبة التدخل البشري) | M01 | V1.0 | Measurement | — | S5 | [DS-01.R002](deep-specs/DS-01-identity-principles.md#ds-01r002) |
| M-16 | اختبار جاهزية البيع (مشروع 15 مهمة مترابطة بأعطال متعمدة) | M01 | **V1.0** _(D01؛ كان: V1.3 · في V1.0 يقابله سيناريو القبول الشامل)_ | Evaluation | — | S14 | [DS-14.R005](deep-specs/DS-14-delivery-governance.md#ds-14r005) |
| M-17 | API عامة بمفاتيح وإدارة اشتراكات | M01 | V1.0 API داخلية موثقة · V1.3 مفاتيح عامة | API | — | S1 | [DS-01.R002](deep-specs/DS-01-identity-principles.md#ds-01r002) |

### 5.12 حوكمة التسليم (بنود منجزة في الحزمة)
| المعرّف | البند | المصدر | الحالة | المواصفة العميقة |
|---|---|---|---|---|
| D-01 | نظام Builder و Consultant المزدوج | M03 | منجز: `CLAUDE.md` و `consultant-workspace/` | [DS-14.R001](deep-specs/DS-14-delivery-governance.md#ds-14r001)، [DS-14.R008](deep-specs/DS-14-delivery-governance.md#ds-14r008) |
| D-02 | قواعد المستودع، فروع المراحل، الوسوم | M02 | منجز: `scripts/hooks/pre-commit`. حماية الفرع على GitHub إجراء للمالك | [DS-14.R007](deep-specs/DS-14-delivery-governance.md#ds-14r007) |
| D-03 | Pre-commit hook و CODEOWNERS | M14 | منجز. استبدال `@OWNER-PLACEHOLDER` إجراء للمالك | [DS-14.R012](deep-specs/DS-14-delivery-governance.md#ds-14r012) |
| D-04 | المراحل التسع وبواباتها ومعايير الجودة الرقمية | M01 | مدمجة في الإصدارات (§2) وفي تعريف المنجز | [DS-14.R002](deep-specs/DS-14-delivery-governance.md#ds-14r002)، [DS-14.R003](deep-specs/DS-14-delivery-governance.md#ds-14r003) |
| D-05 | حزمة اختبار لكل وكيل (من السهل إلى خارج الاختصاص، حقن، أعطال، تجاوز ميزانية) | M01 | V1.0 لمهارات الفرقة الرائدة (T-115 وغيرها) | [DS-14.R003](deep-specs/DS-14-delivery-governance.md#ds-14r003) |
| D-06 | مواصفة المعمارية v1.0 | M01 | هذه الحزمة (01–05) | [DS-14.R004](deep-specs/DS-14-delivery-governance.md#ds-14r004)، [DS-14.R006](deep-specs/DS-14-delivery-governance.md#ds-14r006) |
| D-07 | خريطة عُدّة البناء مقابل وقت التشغيل | M12، M13 | منجز | [DS-14.R001](deep-specs/DS-14-delivery-governance.md#ds-14r001)، [DS-14.R010](deep-specs/DS-14-delivery-governance.md#ds-14r010)، [DS-14.R011](deep-specs/DS-14-delivery-governance.md#ds-14r011) |
| D-08 | جدول `04-tech-stack-and-dependencies.md` | M13 | المهمة T-012 في `05` | [DS-10.R008](deep-specs/DS-10-technical-kernel.md#ds-10r008)، [DS-14.R011](deep-specs/DS-14-delivery-governance.md#ds-14r011) |
| D-09 | تجميد المعمارية والموجات | M09، M10 | مُستبدل بهذا السجل | [DS-14.R009](deep-specs/DS-14-delivery-governance.md#ds-14r009) |
| D-10 | نسخ Prompt 0 المتتالية | M28–M60 | مُستبدلة بنص واحد في `05` §6 | [DS-14.R014](deep-specs/DS-14-delivery-governance.md#ds-14r014)، [DS-14.R015](deep-specs/DS-14-delivery-governance.md#ds-14r015)، [DS-14.R016](deep-specs/DS-14-delivery-governance.md#ds-14r016)، [DS-14.R017](deep-specs/DS-14-delivery-governance.md#ds-14r017)، [DS-14.R018](deep-specs/DS-14-delivery-governance.md#ds-14r018)، [DS-14.R019](deep-specs/DS-14-delivery-governance.md#ds-14r019)، [DS-14.R020](deep-specs/DS-14-delivery-governance.md#ds-14r020)، [DS-14.R021](deep-specs/DS-14-delivery-governance.md#ds-14r021)، [DS-14.R022](deep-specs/DS-14-delivery-governance.md#ds-14r022)، [DS-14.R023](deep-specs/DS-14-delivery-governance.md#ds-14r023)، [DS-14.R024](deep-specs/DS-14-delivery-governance.md#ds-14r024)، [DS-14.R025](deep-specs/DS-14-delivery-governance.md#ds-14r025)، [DS-14.R026](deep-specs/DS-14-delivery-governance.md#ds-14r026)، [DS-14.R027](deep-specs/DS-14-delivery-governance.md#ds-14r027)، [DS-14.R028](deep-specs/DS-14-delivery-governance.md#ds-14r028)، [DS-14.R029](deep-specs/DS-14-delivery-governance.md#ds-14r029)، [DS-14.R030](deep-specs/DS-14-delivery-governance.md#ds-14r030)، [DS-14.R031](deep-specs/DS-14-delivery-governance.md#ds-14r031)، [DS-14.R032](deep-specs/DS-14-delivery-governance.md#ds-14r032)، [DS-14.R033](deep-specs/DS-14-delivery-governance.md#ds-14r033)، [DS-14.R034](deep-specs/DS-14-delivery-governance.md#ds-14r034) |

### 5.13 مركز التكامل الشامل
| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| I-01 | مركز التكامل الشامل بمساراته الأربعة: (1) خوادم MCP لـ SAP و Salesforce و ServiceNow و M365 و Jira، (2) موصل قواعد بيانات للقراءة والكتابة المضبوطة، (3) محول OpenAPI/REST/SOAP من Swagger، (4) جسر RPA و SFTP للأنظمة القديمة. يرافقها أقل صلاحية، وخزينة أسرار لا يراها النموذج، ووكيل تدقيق MCP يسجل كل استعلام | M27 | V1.0 مستورد الملفات · V1.2 قواعد البيانات و OpenAPI و MCP بوكيل التدقيق و SFTP · V1.3 RPA | Integration Hub | الموصلات الحية تتطلب تقييماً أمنياً لكل نظام لدى العميل | S11 | [DS-10.R021](deep-specs/DS-10-technical-kernel.md#ds-10r021)، [DS-10.R026](deep-specs/DS-10-technical-kernel.md#ds-10r026)، [DS-11.R006](deep-specs/DS-11-cyber-compliance.md#ds-11r006)، [DS-10.R030](deep-specs/DS-10-technical-kernel.md#ds-10r030) |

### 5.14 توجيه المالك 2026-12-09 (D01): الركائز الخمس وإغلاق G0
مصدر هذه البنود [`source/D01.md`](deep-specs/source/D01.md)، وهو يعلو الرسائل 1–63 عند التعارض.

| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| P-01 | دستور سرعة العائد: كل رقم أو مدة أو عتبة أو سعر في الأمثلة إعدادٌ قابل للضبط ومبني على الأدلة، لا ثابت في الكود | D01 | V1.0 | كل السياقات | — | S1، S3، S13 | [DS-01.R010](deep-specs/DS-01-identity-principles.md#ds-01r010) |
| P-02 | تعريف المنصة: نظام تشغيل القوى العاملة الرقمية المؤسسية (Enterprise Digital Workforce OS) يغني عن عقود الاستشارات، بخمس ركائز لا تنفصل | D01 | V1.0 | كل السياقات | — | — | [DS-01.R011](deep-specs/DS-01-identity-principles.md#ds-01r011) |
| P-03 | الركيزة 1: الوعي المؤسسي الحي (الهيكل، الاختصاصات، الأدوار، العلاقات، موقع كل فرد وإدارة) | D01 | V1.0 | Organization | — | S6 | [DS-02.R008](deep-specs/DS-02-org-consciousness.md#ds-02r008) |
| P-04 | الركيزة 2: عقل استشاري يستوعب أي إطار (التميز، الجوائز الداخلية، تصفير البيروقراطية، تصنيف النجوم، الأيزو، أي إطار جديد) | D01 | V1.0 | Framework | — | S3 | [DS-03.R027](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r027) |
| P-05 | مصنع الوكلاء: الاستشاري المؤسسي (Macro Advisor) والمتخصصون محدودو النطاق (Micro Specialists) | D01 | V1.0 | Agent Studio | — | S2، S9 | [DS-03.R028](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r028) |
| P-06 | الاستباقية الحية: رصد الفجوات، استشعار القضايا، المبادرات الاستباقية | D01 | V1.0 | Advisor | — | S5 | [DS-03.R029](deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r029) |
| P-07 | الركيزة 3: محرك تصفير البيروقراطية بالمسارات الست، والتسليم الآلي لمواصفة الوكيل إلى المصنع، واستيراد أداة Excel | D01 | V1.0 | Zero-Bureaucracy | — | S4، S9 | [DS-04.R006](deep-specs/DS-04-zero-bureaucracy.md#ds-04r006) |
| P-08 | الركيزة 4: السجل التكيفي حسب الموقع والدور والموقف | D01 | V1.0 | Register | — | S6 | [DS-05.R006](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r006) |
| P-09 | بوابة G2: لا تنازل عن الفصاحة؛ نموذج سيادي/خاص عند قصور المحلي، بضوابط حماية البيانات | D01 | V1.0 | Model Gateway | — | S7، S8 | [DS-05.R007](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r007) |
| P-10 | التقارير المميزة: تسلسل الحجة، إبراز المؤشرات والفجوات، درج الإثبات، حواشي الأدلة | D01 | V1.0 | Reports | — | S13، S14 | [DS-05.R008](deep-specs/DS-05-arabic-humanization-reports.md#ds-05r008) |
| P-11 | الركيزة 5: AWS Marketplace شرط إطلاق (ResolveCustomer، BatchMeterUsage، SNS Entitlement، الباقات، التأهيل الذاتي للمستأجر) | D01 | V1.0 | Marketplace + Provisioning | — | S1 | [DS-12.R018](deep-specs/DS-12-commercial-marketplace.md#ds-12r018) |
| P-12 | طبقات الحوكمة الأربع: خط رباعي + خوارزميات حتمية + مشرف بشري لكل وكيل + اعتماد الإدارة العليا | D01 | V1.0 | Policy + Pipeline | — | S10، S14 | [DS-09.R012](deep-specs/DS-09-governance-maturity.md#ds-09r012) |
| P-13 | بوابة النضج والترقية: درجة نضج مقيسة + موافقة بشرية صريحة | D01 | V1.0 | Maturity | — | S9، S13 | [DS-09.R013](deep-specs/DS-09-governance-maturity.md#ds-09r013) |
| P-14 | التفريغ الشامل في deep-specs وربط كل بند ومكون بفقرة DS؛ لا PR بلا رابط DS | D01 | V1.0 | Delivery | — | — | [DS-14.R035](deep-specs/DS-14-delivery-governance.md#ds-14r035) |
| P-15 | متطلبات إغلاق G0 (إعادة صياغة الوثائق، deep-specs، إثبات التغطية) | D01 | منجز | Delivery | — | — | [DS-14.R036](deep-specs/DS-14-delivery-governance.md#ds-14r036) |

### 5.15 توجيه المالك 2026-12-09 (D02): اعتماد CR-001، وإضافة الأدلة، وتفويض التنفيذ
مصدر هذه البنود [`source/D02.md`](deep-specs/source/D02.md).

| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| P-16 | اعتماد CR-001 و ADR-000 المراجعة 2 والسجل والمواصفات العميقة؛ إغلاق G0 | D02 | منجز | Delivery | — | — | [DS-14.R037](deep-specs/DS-14-delivery-governance.md#ds-14r037) |
| P-17 | صيغ أدلة إضافية: EML و MSG و PNG و JPG و WEBP مرفقات أدلة بالبصمة والبيانات الوصفية والربط بالمعيار (OCR يبقى V1.2) | D02 | V1.0 | Evidence + Connectors | — | S11 | [DS-07.R011](deep-specs/DS-07-measurement-roi-evidence.md#ds-07r011) |
| P-18 | الحوسبة خارج السياق لـ 1000+ دليل للمعيار وللمجلدات الضخمة عبر `local_folder`: المتن مقاطع في PostgreSQL، والجداول الكبيرة في Polars، ومحرك التغطية، بلا ملفات خام في سياق النموذج _(CR-006؛ كان: DuckDB/Polars للكل)_ | D02 | V1.0 | Evidence + Engines | — | S4، S11 | [DS-10.R032](deep-specs/DS-10-technical-kernel.md#ds-10r032) |
| P-19 | تفويض قيادة التنفيذ: الحفظ والدمج، و PR العقود، والباني بـ Prompt 0، ومراجعة PRs بـ DS، وتقارير المعالم | D02 | V1.0 | Delivery | — | — | [DS-14.R038](deep-specs/DS-14-delivery-governance.md#ds-14r038) |

### 5.16 توجيه المالك 2026-12-09 (D03): تفويض الدمج والرفع
مصدر هذا البند [`source/D03.md`](deep-specs/source/D03.md).

| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| P-20 | تفويض المعماري بدمج المهام المعتمدة في `main` ورفعها والانتقال الآلي للمهمة التالية من T-004؛ التوقف عند G1 أو G7 أو طلب تغيير أو ملف محمي أو نهاية المرحلة | D03 | V1.0 | Delivery | — | — | [DS-14.R039](deep-specs/DS-14-delivery-governance.md#ds-14r039) |
| P-21 | قرارات بوابة G1: الإمارات، ومنظومة أبوظبي للأداء والتميز الحكومي 2026، و SIEM في β، وأداة Excel أساساً هندسياً ببوابة تحليل قبل الكود، وحزمة الأسلوب المؤسسي مرجعاً إلزامياً، والاحتفاظ 365 يوماً | D04 | V1.0 | Delivery | — | — | [DS-14.R040](deep-specs/DS-14-delivery-governance.md#ds-14r040) |
| P-22 | اعتماد خارطة M1 و CR-006 والقرارات الستة، وأمر بدء التنفيذ، وتوجيهات التسريع وحماية المتطلبات وجودة القراءة وذكاء الوكيل وتجربة المالك والمخرجات والأمن والتقارير والتفويض | D05 | V1.0 | Delivery | — | — | [خطة M1](06-m1-execution.md) |

### 5.17 توجيهات المالك، ديسمبر 2026: المعرّفات المؤقتة N-01 إلى N-24
أدخلتها T-404 بقرار المالك 10 (D05). المعرّف الرسمي = `P-` ثم رقم المعرّف المؤقت زائد 22، ويبقى المؤقت بين قوسين في عمود المصدر.
نص التوجيهات الثلاثة (الاستكمال، وتصحيح المسار، والإضافي) ليس في المستودع، فلا مرساة DS لهذه البنود. الإحالة إلى فقرات التوجيه كما سجلها المعماري. «قريب من» يذكر ما يجاور البند ولا يغني عنه.

| المعرّف | البند | المصدر | الإصدار | الموقع | سبب التأجيل | منفذ V1.0 | المواصفة العميقة |
|---|---|---|---|---|---|---|---|
| P-23 | محادثة محدودة مرتبطة بالمهمة | توجيه الاستكمال §3 (N-01) | V1.0 | work + Web | — | S12، S14 | [خطة M1](06-m1-execution.md). قريب من: E-03، S12 |
| P-24 | تجربة شخصية معزولة بلا شخص ثانٍ | توجيه الاستكمال §2 (N-02) | V1.0 | work + Policy | — | S9، S10 | [خطة M1](06-m1-execution.md). قريب من: K-35، K-10، P-12 |
| P-25 | قراءة متن ملفات الجهة وسجل التغطية | تصحيح المسار §4 (N-03) | V1.0 | Connectors + Evidence | — | S11 | [خطة M1](06-m1-execution.md). قريب من: P-18، G-25، K-31 |
| P-26 | فك الأرشيفات والصيغ القديمة أو تسميتها | تصحيح المسار §4 (N-04) | V1.0 | Connectors | — | S11 | [خطة M1](06-m1-execution.md). قريب من: P-17، G-25 |
| P-27 | ربط دليل واحد بأكثر من بند واقتراح الربط | تصحيح المسار §4 (N-05) | V1.0 | Evidence | — | — | [الأعمال التالية](07-backlog.md). قريب من: X-01، P-18 |
| P-28 | كشف الإصدارات القديمة والمتعارضة في المتون | تصحيح المسار §4 (N-06) | V1.0 | Evidence | — | — | [الأعمال التالية](07-backlog.md). قريب من: G-07، G-24 |
| P-29 | تصنيف التصحيح في ثمانية أنواع بنطاق ومصدر | تصحيح المسار §5 (N-07) | V1.0 | work | — | — | [خطة M1](06-m1-execution.md). قريب من: K-30، X-19 |
| P-30 | حالة مرجعية ومقارنة قبل التصحيح وبعده | تصحيح المسار §3 (N-08) | V1.0 | work | — | — | [خطة M1](06-m1-execution.md). قريب من: K-07، D-05، K-35 |
| P-31 | تركيب خطة من مهارات معتمدة وإعادة التخطيط | تصحيح المسار §6 و§7 (N-09) | V1.3 | work + Agent Studio | يُقترح V1.1 بعد نتيجة X-04 (ق-7) | — | [الأعمال التالية](07-backlog.md). قريب من: K-04 |
| P-32 | قاعدة حسم التعارض بين مصادر المعرفة | توجيه الاستكمال §6 (N-10) | V1.0 | work + Organization | — | — | [خطة M1](06-m1-execution.md). قريب من: T-119 (مراجع)، K-06 |
| P-33 | قواعد ومسارات يصنعها العميل من مكونات معتمدة | توجيه الاستكمال §7 (N-11) | V1.1 | Agent Studio | المبدأ معتمد في CR-006 البند 8 | — | [الأعمال التالية](07-backlog.md). قريب من: G-22، K-02 |
| P-34 | تخصص ثانٍ مصغر لاختبار التعميم | توجيه الاستكمال §7 (N-12) | V1.1 | Packs | يحتاج القواعد والمسارات المركبة أولاً | — | [الأعمال التالية](07-backlog.md). قريب من: M-12 |
| P-35 | إدارة مشروع بفريق وكلاء | توجيه الاستكمال §8 (N-13) | V1.3 | work | الفرق بلا تغيير في CR-006 | — | [الأعمال التالية](07-backlog.md). قريب من: K-04، K-34، G-11، M-16 |
| P-36 | تصيير الملف ومعاينته وفحصه بصرياً | التوجيه الإضافي §6 (N-14) | V1.0 التصيير والمعاينة · V1.1 الفحص البصري بمعيارين | Export | الفحص يحتاج محرك العروض | — | [خطة M1](06-m1-execution.md). قريب من: K-32، C8 |
| P-37 | استيعاب هوية الجهة وقوالبها | التوجيه الإضافي §4 (N-15) | V1.1 | Export | CR-006 البند 9: تجربة قالب واحد الآن، والمحرك لاحقاً | — | [الأعمال التالية](07-backlog.md). قريب من: E-05، K-32 |
| P-38 | اختيار طريقة عرض المعلومة والتكوين | التوجيه الإضافي §5 (N-16) | V1.1 | Export | يحتاج محرك العروض | — | [الأعمال التالية](07-backlog.md). قريب من: R7، G-22 |
| P-39 | تعديل جزء من المخرج وتثبيت الباقي والمقارنة والرجوع | التوجيه الإضافي §7 (N-17) | V1.0 إعادة الجزء المتأثر والرجوع إلى نسخة · V1.1 تثبيت جزء والمقارنة بين النسخ | work + Export | التثبيت يحتاج محرك العروض | — | [خطة M1](06-m1-execution.md). قريب من: K-32، E-03 |
| P-40 | مكتبة قوالب وتصاميم للمنصة | التوجيه الإضافي §4 (N-18) | V1.1 | Export | مع هوية الجهة | — | [الأعمال التالية](07-backlog.md). قريب من: P-10، K-32 |
| P-41 | مخططات قابلة للتحرير وإنفوجرافيك ولوحات في الملفات | التوجيه الإضافي §3 (N-19) | V1.1 | Export | يحتاج محرك العروض | — | [الأعمال التالية](07-backlog.md). قريب من: R7، DS-10.R021 |
| P-42 | تتبع دائم يمنع سقوط المتطلبات | التوجيه الإضافي §2 و§9 (N-20) | V1.0 | Delivery | — | — | [خطة M1](06-m1-execution.md). قريب من: P-14 |
| P-43 | مستوى بصري مؤسسي لواجهة المنصة | توجيه الاستكمال §9 (N-21) | V1.0 | Web | — | — | [خطة M1](06-m1-execution.md). قريب من: C14، E-04 |
| P-44 | تقديم قدرات الوكيل بواجهة API ودمجها في منتجات | تصحيح المسار §10 (N-22) | V1.3 | API | يحتاج M1 ومزود مفاتيح إنتاجياً | — | [الأعمال التالية](07-backlog.md). قريب من: M-17، K-16 |
| P-45 | وضع خبير داخل المهمة نفسها | تصحيح المسار (الملحق) (N-23) | V1.0 | Web | — | — | [خطة M1](06-m1-execution.md). قريب من: E-08، C-14 |
| P-46 | محتوى صوتي ومرئي ضمن ملفات الجهة | تصحيح المسار §4 (N-24) | بعد V1.3 | Artifact Engine | طلب عميل ونموذج صوت محلي | — | [الأعمال التالية](07-backlog.md). قريب من: F-22 |

---

## 6. صدق الادعاءات: الميزة محفوظة والصياغة مقيسة
| ادعاء الرؤية | الصياغة في المنتج | كيف يُقاس |
|---|---|---|
| "100% حتمي"، "صفر هلوسة" | القرارات والأرقام حتمية ومُثبتة بالـ Hash؛ الصياغة `llm_assisted` بمراجعة بشرية | A1، A2 |
| "ضمان الجوائز" | رفع الجاهزية المقيسة بالتغطية والنضج | تقرير التغطية قبل/بعد |
| "أقل من 15% من التوكنز"، "توفير 40–65%" | أهداف `[تقدير]` | دفتر القياس (M-04) |
| "يجتاز تدقيق NCA و DESC" | خريطة ضوابط وتقييم مستقل؛ لا ادعاء امتثال قبل الشهادة | C-19، C-17 |
| "STP دون تدخل بشري" | بسقف L2 حتى يصدر تفويض مكتوب | F-07 |
| "البنية جاهزة بنسبة 98%" | لا تُذكر | — |

---

## 7. تعديلات مطلوبة على الوثائق المحمية (قرار المالك)
هذه المسارات محمية، ولا يعدّلها غير المالك. التعديلات مقترحة في [CR-001](../change-requests/CR-001-full-vision-phasing.md):

| الوثيقة | التعديل المقترح | السبب |
|---|---|---|
| ADR-000 | **أُعيدت كتابته في هذه الحزمة بطلب صريح من المالك (D01.L037)**: التعريف بالركائز الخمس، ودستور قابل للضبط، وطبقات الحوكمة الأربع، وبوابة النضج والترقية. يدخل حيز النفاذ بتوقيع المالك على CR-001 | D01 |
| ADR-001 | حقول رخصة وباقات: `tier` و `enabled_packs` و `capabilities` و `quotas` و `skill_learning_mode`، ورخصة دون اتصال للسيادي، واستحقاق Marketplace مصدراً للحقول في SaaS | S1، P-11 |
| ADR-002 | بوابة النماذج: فئة `sovereign_private` (نقطة خاصة معتمدة من المستأجر) مسموحة لـ confidential، والمستضاف العام ممنوع لها؛ وبوابة G2 للفصاحة | S8، P-09 |
| ADR-003 | مبدأ المحيطات (`perimeter`)، وشروط المحيط الأمامي في V1.4، وفصل مستوى التجارة عن مستوى البيانات | S7، X1، P-11 |
| ADR-004 | توسيع Manifest (S2)، وإدخال مكتبات V1.0 (§5.3)، وبوابة النضج والترقية بدل سقف L2 الثابت، والمواصفة المولّدة من محرك التصفير كمسودة تمر بالمصنع | S2، S4، S9، P-07، P-13 |
| ADR-005 | منفذ الموصلات (S11)، والموصل المحلي بقائمة بيضاء، واحتفاظ صفري لخزينة الجلسة المؤقتة | S11، G-25، F-09 |
| `CLAUDE.md` | تعريف المنتج بالركائز الخمس بدل "محرك جاهزية ملف التميز". §2: "المرحلة 0 والمرحلة 1 فقط" تصبح "V1.0 كما في 04-roadmap"، وإزالة منع OPA والمكتبات المدرجة في V1.0. §3.4: "سقف L2" يصبح "لا ترقية إلا ببوابة النضج (درجة مقيسة + اعتماد بشري)". قاعدة جديدة: كل PR يذكر معرّف DS | D01، P-13، P-14 |
| `mvp-acceptance.md` | A1–A10 تبقى، وتُضاف A11–A16 للركائز: Marketplace end-to-end، والتأهيل الذاتي، والمسارات الست مع التسليم، والسجل التكيفي، وبوابة G2، وبوابة الترقية | P-04..P-13 |
| `.github/pull_request_template.md` | حقل إلزامي "معرّفات DS المتأثرة"، وخطوة CI تشغّل `build.py --check` | P-14 |

---

## 8. فحص التغطية: من كل رسالة إلى بنود السجل
| الرسالة | البنود |
|---|---|
| M01 | K-01..K-11، K-39، K-40، M-15..M-17، D-04..D-06 |
| M02 | D-02 |
| M03 | D-01 |
| M04 | K-03، K-12..K-15، M-01، M-03، M-04، E-17، C-03 |
| M05 | M-01، M-02 |
| M06 | K-16..K-26 |
| M07 | C-01، C-05، C-08، C-09، C-15، C-17، C-19، C-22، C-23، M-07 |
| M08 | K-27..K-32، K-34، K-35، G-30 |
| M09، M10 | D-09 |
| M11 | M-09..M-12 |
| M12، M13 | D-07، D-08 |
| M14 | D-03 |
| M15 | E-01..E-05، K-17، K-35، G-30 |
| M16 | K-31..K-33، K-38 |
| M17 | F-20..F-22 |
| M18، M19 | K-36 |
| M20 | G-27 |
| M21 | G-28 |
| M22 | G-29 |
| M23 | B-08، E-11، E-18، F-19 |
| M24 | X-01، X-18، E-11 |
| M25 | B-03..B-07 |
| M26 | G-18 |
| M27 | I-01 |
| M28 | L-04، B-01، B-02، X-01، X-05، X-10 |
| M29 | K-20، K-37 |
| M30 | L-05 |
| M31 | L-01، L-03 |
| M32 | X-03، X-06..X-08، X-10، X-16، O-01..O-06، L-01، L-02 |
| M33 | C-04، C-21 |
| M34 | C-11 |
| M35 | G-05 |
| M36 | X-02، X-04، X-11، X-12، X-14 |
| M37 | X-13، G-06 |
| M38 | G-07..G-09 |
| M39 | G-10..G-13 |
| M40، M41 | G-02، B-09، A-01..A-09 |
| M42 | G-14..G-16، E-06، E-07، E-09 |
| M43، M44 | G-17، G-02 |
| M45 | E-06، E-09، E-10، A-01..A-12 |
| M46 | M-05 |
| M47، M48 | C-01..C-20 |
| M49 | M-14 |
| M50 | M-03، M-08 |
| M51 | M-06، M-13 |
| M52 | G-01 (ملخص، لا بنود جديدة) |
| M53 | E-15، E-16، X-19 |
| M54 | E-08 |
| M55 | E-12..E-14، G-06، A-11 |
| M56 | X-15..X-17 |
| M57 | G-03 |
| M58 | G-20، G-23..G-25 |
| M59 | G-21، G-22، O-07 |
| M60 | F-01..F-03، F-05..F-08 |
| M61 | F-02..F-04، F-09..F-13، C-24 |
| M62 | G-19، F-14..F-16 |
| M63 | G-04، G-26، F-17، F-18، A-10 |
| M64، M65 | إعلان اكتمال الإرسال وعبارة التفعيل؛ لا بنود |
| D01 | P-01..P-15 |
| D02 | P-16..P-19 |
| D03 | P-20 |
| D04 | P-21 |
| D05 | P-22 |
| توجيهات ديسمبر 2026 (نصها خارج المستودع) | P-23..P-46 |

**الحصيلة:** 40 بنداً للنواة، و 30 للحوكمة والقوى العاملة، و 12 للمحركات، و 19 للتميز، و 7 للأيزو (O)، و 9 لإعادة الهندسة، و 18 للقيادة والعائد، و 22 للمحيط الأمامي، و 5 للغة، و 24 للأمن، و 17 للتجاري، و 10 لحوكمة التسليم، وبند واحد للتكامل، و 15 لتوجيه المالك D01، و 4 لتوجيه المالك D02، وبند لكل من D03 و D04 و D05، و 24 لتوجيهات ديسمبر 2026. **المجموع 260 بنداً، ولا بند محذوف.** كل بند حتى P-21 مرتبط بمتطلب عميق واحد على الأقل. P-22 يرتبط عند تطبيق المالك `CR-006-apply`، و P-23 إلى P-46 بلا متطلب عميق حتى يدخل نصها `deep-specs/source/`.

**الإثبات الآلي على مستوى السطر:** [`deep-specs/99-coverage.md`](deep-specs/99-coverage.md) (كل سطر من 2566 سطراً مرساة مغطاة) و [`deep-specs/98-traceability.md`](deep-specs/98-traceability.md) (كل بند ← متطلباته). يُعاد التحقق بالأمر `python docs/architecture/deep-specs/_build/build.py --check`.
