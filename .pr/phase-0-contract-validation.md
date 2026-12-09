## المهمة
T-004: التحقق من العقود (JSON Schema 2020-12). القبول: كل الفحوص تمر في CI.

## معرّفات DS المتأثرة (إلزامي)
- DS-01.R003: عقود تستوعب كل شيء وتنفيذ متدرج. العقود صارت قابلة للتحقق آلياً وقت التشغيل وفي الاختبارات.
- DS-10.R001: تعريف الوكيل. قواعد `agent-definition` الحرجة مختبرة (المشرف البشري، وتفويض L3+).
- DS-09.R001: بوابة النضج. أبعاد `maturity-scorecard` الخمسة إلزامية ومحدودة.
- DS-07.R011: صيغ الأدلة EML و MSG و PNG و JPEG و WEBP، ورفض الصيغة غير المدرجة (A17 على مستوى العقد).
- DS-10.R009: لا اتصال صادر. `$ref` يُحل محلياً فقط، ولا جلب عبر الشبكة.

## ما الذي تغيّر
- **`app/shared/contracts.py`:**
  - `validate(contract_name, instance)` يحمّل المخطط بالاسم من `docs/architecture/03-data-contracts/` ويخزّنه (`functools.cache`). يتحقق بـ `Draft202012Validator` مع `FORMAT_CHECKER` (uuid و date-time و date مفعّلة فعلاً).
  - يرفع `ContractError` برسالة عربية تذكر العقد وكل حقل مخالف والكلمة المفتاحية، ومعها قائمة `violations` مُهيكلة.
  - `UnknownContractError` لاسم غير موجود أو غير آمن (`../secrets`).
  - `$ref` يُحل من سجل `referencing` محلي يضم العقود الثلاثة عشر، و `retrieve` يرفض أي URI آخر، فلا جلب عبر الشبكة.
  - الوحدة ترفض الإقلاع إن نقص مدقق صيغة مطلوب.
- **`tests/fixtures/contracts/<name>/{valid,invalid}/`:** 23 مثالاً صالحاً (واحد على الأقل لكل عقد من الثلاثة عشر) و 20 غير صالح، وكل مثال غير صالح مقرون بسبب الرفض المتوقع (الكلمة المفتاحية والحقل):

  | العقد | غير صالح (يُرفض) | صالح (يُقبل) |
  |---|---|---|
  | `agent-definition` | بلا `supervisor_user_id`؛ L3 بلا `autonomy_mandate_ref`؛ L4 بتفويض `null`؛ L3 بتفويض فارغ؛ uuid خاطئ؛ date-time خاطئ؛ حقل غير موثق (`allowed_tools`) | الحد الأدنى؛ L3 بتفويض |
  | `framework-criterion` | `star_rating` بلا `star_scale`، أو بـ `null`؛ معيار فرعي بلا `parent_id` | الحد الأدنى؛ نجوم بمسطرة؛ معيار فرعي |
  | `evidence-item` | `media_type` خارج القائمة (`.exe`)؛ ملف بلا `file`؛ `approved` بلا معتمد؛ date خاطئ | PDF، و **EML و MSG و PNG و JPEG و WEBP**، وبيانات وصفية لإيميل |
  | `maturity-scorecard` | بُعد ناقص (`stability`)؛ بُعد فوق الحد | الحد الأدنى |
  | `model-invocation` | محول `hosted` مع بيانات `confidential` بحالة `success` (القاعدة الصلبة 7) | `blocked_by_classification` |
  | `draft-section` | `approved` بلا مراجعة؛ `kind` غير `llm_assisted` | الحد الأدنى |
  | `skill-manifest` | `llm_assisted` بلا اعتماد بشري | الحد الأدنى |
- **`tests/unit/test_contracts.py`** (118 حالة):
  - كل مخطط صالح مقابل meta-schema 2020-12.
  - `$id` يطابق `urn:mansati:contracts:<name>:v<major>`، وفريد، والاسم يطابق الملف.
  - `x-version` بصيغة SemVer، ورقمه الرئيسي = رقم `$id`.
  - `additionalProperties: false` في كل كيان.
  - جدول "الفهرس" في README يذكر كل ملف مخطط ولا يذكر ملفاً غير موجود.
  - الصيغ مفروضة لا تعليقات.
  - الرسالة عربية.
  - التخزين المؤقت يعمل، والمراجع البعيدة لا تُجلب.
- **الصورة:**
  - `docker/python.Dockerfile` ينسخ ملفات المخططات وحدها (`.dockerignore`: `docs/**` ثم `!docs/architecture/03-data-contracts/*.schema.json`).
  - اختُبر داخل الحاوية بـ `--network none`: 23 صالحاً تمر، و 20 غير صالح تُرفض.
- **التبعيات (قاعدة Q-04، تُدرج في T-012):**
  - `jsonschema==4.26.0` و `rfc3339-validator==0.1.4`، تبعيتا تشغيل، والثانية تفعّل `date-time`. كلتاهما MIT.
  - المتعدية المقفلة: `attrs` و `referencing` و `rpds-py` و `jsonschema-specifications` و `six`.
  - القفلان أُعيد توليدهما (`verify` و `drift` نظيفان).
  - mypy: تجاهل الأنواع المفقودة لـ `jsonschema` بدل إضافة `types-jsonschema`.
- `05` §3: حالة T-003 (مدموج) و T-004.

**CI:** لا خطوة جديدة. الفحص يجري عبر `pytest` في مهمة `python` الحالية، فلا حاجة لتعديل `.github/` ولا `ci/ci.proposed.yml`.

## معايير القبول المتأثرة (A1–A17)
- A17 (على مستوى العقد): الصيغ الخمس تُقبل، والصيغة غير المدرجة تُرفض. فحص المحتوى الفعلي يأتي في T-016.
- A15 (تمهيد): بطاقة النضج بلا بُعد ناقص.
- A6 و A9: بلا تغيير. Trivy على صورة api الجديدة: صفر عالية أو حرجة. `pip-audit` على القفلين: `No known vulnerabilities found`.

## الاختبارات والفحوص المحلية
- [x] `pytest`: 220 ناجحاً، والتغطية 98.86%. `app/shared/contracts.py` مغطاة 100%.
- [x] `ruff check` و `ruff format --check` و `mypy`: نظيفة.
- [x] `check_claims.py`: صفر. `lockfile.py verify` و `drift`: نظيفان.
- [x] `pip-audit` على القفلين: لا ثغرات معروفة.
- [x] Trivy (HIGH/CRITICAL، يشمل غير المُصلحة) على صورة api: خروج 0.
- [x] `python docs/architecture/deep-specs/_build/build.py --check`: `sources=65 lines=2582 reqs=220 errors=0`
- [x] اختبارات صلاحيات: لا نقاط API جديدة.

## عيوب العقود (لم تُصحَّح هنا؛ تنتظر قرار المعماري)
| # | العقد | العيب | الأثر | المقترح |
|---|---|---|---|---|
| CD-1 | `skill-manifest` | كل خصائصه العشرين في المستوى الأعلى بلا `x-sensitivity`، خلافاً لقاعدة README "كل خاصية تحمل x-sensitivity" | تصنيف الحساسية غير قابل للفحص الآلي لهذا العقد | إضافة `internal` (Manifest في المستودع)، أو استثناء صريح في README لعقود التعريف غير المخزنة لدى المستأجر |
| CD-2 | 10 عقود | خصائص متداخلة بلا `x-sensitivity`: 76 خاصية، منها `extracted_metadata.from/to/cc/subject` في `evidence-item` (عناوين بريد = بيانات شخصية)، و `actor.ip` في `audit-event`، و `placement.*` في `agent-definition`، و `dimensions.*` في `maturity-scorecard` | الحقول الشخصية المتداخلة لا تُصنَّف `personal`، فلا يطالها جدول الاحتفاظ وإخفاء الهوية (ADR-005) ولا منع النموذج المستضاف آلياً | توضيح القاعدة: هل تنطبق على المتداخل؟ وعلى الأقل وسم `personal` لحقول البريد و `ip` |
| CD-3 | `agent-definition` | قيد L3/L4 مكرر في `allOf`، والنسخة الأولى بلا `required` داخل `if`، فتتحقق شرطاً فارغاً حين يغيب `autonomy_level` وتطلب `autonomy_mandate_ref` | أثر عملي محدود لأن `autonomy_level` إلزامي، لكنه يضيف مخالفة مضللة عند غياب الحقل | حذف النسخة الأولى |
| CD-4 | `agent-definition` | "autonomy_level لا يتجاوز maturity_level" مذكور في الوصف فقط، ولا يمكن التعبير عنه في JSON Schema. اختُبر: L3 استقلالية مع L0 نضج **يُقبل** | القاعدة الصلبة 4 لا تُفرض بالعقد | يُفرض في الكود (المحمّل T-017، وبوابة النضج T-208) باختبار سلبي. أقترح إضافة جملة "يُفرض في الكود" في وصف الحقل |
| CD-5 | README العقود | §سياسة الإصدار تقول `$id` بصيغة `.../<name>/v1.json`، والمخططات كلها تستخدم `urn:mansati:contracts:<name>:v1` | تعارض توثيقي؛ الاختبار يعتمد صيغة URN كما طُلب | تحديث سطر README |
| CD-6 | عدة عقود | أرقام ثابتة في القيود قد تكون إعدادات P-01: `size_bytes.maximum = 52428800` (50 MiB) في `evidence-item`، و `grace_period_days.maximum = 90`، و `max_stars.maximum = 7` | الحد الفعلي لحجم الدليل يجب أن يكون إعداداً للمستأجر أو الباقة | إبقاء الحد في العقد سقفاً أعلى صلباً، والحد الفعلي إعداداً في `config/`، يُطبَّق في T-106 |

- اختبار `test_top_level_sensitivity_gaps_match_the_known_defect_list` يطابق CD-1 تماماً. أي عيب جديد أو تصحيح يُفشله حتى يُحدَّث الجدول.
- **ملاحظة عددية:** في `03-data-contracts/` **13** مخططاً، لا 12. الاختبار يثبت العدد 13.

## التزام القواعد الصلبة (CLAUDE.md §3)
- [x] لا ميزة أو مكتبة وظيفية خارج النطاق: `jsonschema` مكتبة بنية لـ T-004 تحت Q-04.
- [x] لا أرقام بلا إسناد، ولا ادعاءات مطلقة.
- [x] لا اتصال صادر جديد، ولا أسرار. `$ref` البعيد مرفوض صراحة.
- [x] لم يُعدَّل أي ملف في `03-data-contracts/`.

## افتراضات وأسئلة
- `[افتراض]` `validate` يعيد كل المخالفات لا أولها، مرتبة بالمسار.
- `[افتراض]` رسائل jsonschema الداخلية بالإنجليزية، ملفوفة برسالة عربية تذكر العقد والحقل والكلمة المفتاحية. ترجمة نص كل رسالة ليست في نطاق T-004؛ الواجهة (T-011) تعرض رسائل عربية من `keyword` و `path`.
- `[افتراض]` تخزين المخطط مؤقتاً طوال عمر العملية. العقود لا تتغير وقت التشغيل (القاعدة الصلبة 3).
- **سؤال:** CD-1 و CD-2: هل تنطبق قاعدة `x-sensitivity` على الخصائص المتداخلة، وعلى عقود التعريف (`skill-manifest`)؟

🤖 Generated with [Claude Code](https://claude.com/claude-code)
