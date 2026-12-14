## المهمة
T-109-cont2: متابعات البوابة الحتمية للنص (C7، C1). القبول: مستأجر إماراتي لا يمرَّر له سوق يدوياً.

## معرّفات DS المتأثرة (إلزامي)
- DS-05.R003 (بوابة الفصاحة: المحظورات والمبالغة قبل خروج أي تقرير، بسوق الجهة)
- DS-05.R002 (قائمة العبارات المحظورة، الفحص الحتمي)
- DS-01.R004 (المدقق الرقمي الحتمي؛ الأسماء ذات الأرقام)
- DS-11.R001 (كل تغيير لإعداد يغيّر سلوك البوابة يُدقَّق)

## ما الذي تغيّر
### T-109-cont2a: إعداد `market` للمستأجر (Q-242، C1)
- الهجرة **0036**: العمود `identity.tenants.market` بقيد `ae` أو `sa`، بلا قيمة افتراضية، و `GRANT UPDATE (market)` لدور التطبيق. المستأجر القائم قبل الهجرة يبقى `NULL` حتى يضبطه مديره.
- **التأهيل:** `create_tenant(..., market=)` إلزامي ويُرفض غير `ae`/`sa` قبل أي كتابة، و `python -m app.identity.bootstrap --market {ae,sa}` إلزامي (`argparse` يرفض غيابه). حدث `tenant.created` يحمل `{"market": ...}`.
- **التعديل:** `PATCH /admin/tenant/settings` يقبل `market` خلف `settings.manage` (مدير النظام) وحالة الرخصة كبقية الإعدادات. `null` و `"eg"` و `"AE"` ← 422 برسالة عربية؛ السوق لا يُمحى بعد ضبطه.
- **التدقيق:** كل تغيير فعلي ← `tenant.settings_updated` بالتفاصيل `{"fields": ["market"], "market": {"from": "ae", "to": "sa"}}`. لا تغيير ← لا كتابة ولا حدث (كما في T-014-cont).
- المنفذ `TenantMarkets(db).market(tenant_id)` في `app.identity.api` (على غرار `SovereignApprovals`) داخل `tenant_scope`: RLS يمنع قراءة سوق مستأجر آخر.

### T-109-cont2b: البوابة تقرأ السوق من الإعداد (Q-242، C7)
- `app.drafting.api.run_gates(tenant_id, text, lookup, markets, *, settings=None)` و `check_text(tenant_id, text, markets)`: **لا معامل `market` في الواجهة العامة**. السوق يُسأل من المنفذ `TenantMarkets` في كل استدعاء، فتغيير الإعداد يسري في الاستدعاء التالي.
- مستأجر بلا سوق مضبوط (أو بقيمة غير معروفة) ← `MarketNotSet` برسالة عربية، **قبل** قراءة أي دليل. لا سوق مفترض.
- المسار الصريح بقي داخلياً: `app.drafting.text_gate.gate.default_gate(market)`، ولا يستورده سياق آخر (اختبار `test_contexts` يمنع ذلك). مستعملاه: اختبارات البوابة، وفحص CI للحزم المرجعية `scripts.ci.framework_packs`. والفحص الأخير صار يأخذ السوق من `market` في بيان الحزمة نفسها بدل الثابت `"ae"`، وسوق غير `ae`/`sa` في البيان يُرفع مخالفة `market`.

### T-109-cont2c: مطابقة الأسماء ذات الأرقام بعد التطبيع (Q-243)
- في `numeric_names.py`: الرقم في الاسم يطابق صوره الثلاث (0–9 و ٠–٩ و ۰–۹)، والفاصلة العشرية `.` تطابق `٫`، والحرف اللاتيني يطابق بلا اعتبار للحالة. «رؤية ٢٠٣٠» و «iso 9001» و «ISO ٩٠٠١:٢٠١٥» و «gem ٢٫١» تُستثنى الآن.
- الحروف العربية بنصها: «رؤيه 2030» ليست «رؤية 2030»، و «رؤية ٢٠٣٠١» ليست الاسم.
- ملف القائمة يرفض اسمين يتطابقان بعد التطبيع (`ISO 1` و `iso ١`). القائمة نفسها (16 اسماً) لم تتغير، وتغيّر تعليقها فقط.

### T-109-cont2d: `market` و `ruleset_version` في المسودة
- `GateOutcome.market` و `GateOutcome.ruleset_version` = `style-pack-v3+claims-v1+names-v1` (الحزمة والادعاءات المطلقة وقائمة الأسماء، لأن الثلاثة تغيّر الحكم).
- `GateOutcome.draft_fields()` يعيد الحقلين **بقدر ما يضمه عقد `draft-section`**. مع العقد الحالي 1.1.0 يعيد `{}`، فالمسودة تبقى صالحة. ومع 1.2.0 المقترح (مثبّت `proposed_draft` في `tests/proposed_contracts.py`) يعيد الحقلين، ويُتحقق منهما بالعقد.

## مقترحات العقود (لا تعديل لـ `docs/architecture/03-data-contracts/`)
### `draft-section` 1.2.0
`x-version` إلى `1.2.0`، وحقلان اختياريان في `properties` (اختياريان للتوافق مع مسودات 1.1.0، و C6 يكتبهما دائماً):
```json
"market": { "type": "string", "enum": ["ae", "sa"], "description": "سوق المستأجر الذي فُحص به النص، من إعداده (Q-242)", "x-sensitivity": "internal" },
"ruleset_version": { "type": "string", "maxLength": 100, "pattern": "^[a-z0-9][a-z0-9.+-]*$", "description": "إصدار قواعد بوابة النص التي فُحص بها (الحزمة والادعاءات المطلقة وقائمة الأسماء ذات الأرقام)", "x-sensitivity": "internal" }
```
أثر التوافق: إضافة اختيارية، فلا تنكسر أي وثيقة 1.1.0.

### `audit-event`: لا إجراء جديد
تغيير السوق يُكتب بالإجراء القائم `tenant.settings_updated` (1.9.0)، و `details` فيه كائن حر. الشكل المستعمل: `{"fields": [...], "market": {"from": "ae"|"sa"|null, "to": "ae"|"sa"}}`، و `tenant.created` يحمل `{"market": "ae"|"sa"}`. إن أراد المعماري إجراءً مستقلاً (`tenant.market_changed`) فهو تغيير صغير خلف `audit_wired`.

### إعدادات المستأجر: لا عقد قائم
لا يوجد عقد `tenant-settings` في `03-data-contracts/`؛ شكل `GET /admin/tenant/settings` نموذج Pydantic صار فيه `market`. إن أُريد عقد، فالمقترح `tenant-settings` 1.0.0:
```json
{ "type": "object", "additionalProperties": false, "required": ["timezone", "sovereign_adapters", "market"],
  "properties": {
    "timezone": { "type": ["string", "null"], "maxLength": 64, "x-sensitivity": "internal" },
    "sovereign_adapters": { "type": "array", "maxItems": 20, "uniqueItems": true, "items": { "type": "string", "pattern": "^[a-z][a-z0-9_-]{0,49}$" }, "x-sensitivity": "internal" },
    "market": { "type": ["string", "null"], "enum": ["ae", "sa", null], "x-sensitivity": "internal" } } }
```
لا كود يعتمد عليه.

## معايير القبول المتأثرة (A1–A17)
- A1 (المدقق الرقمي: الاستثناء بعد التطبيع لا يمس رقماً خارج اسم مدرج).
- A6 (مصفوفة الصلاحيات لتعديل السوق؛ عزل القراءة بـ RLS).
- A12 (التأهيل يضبط السوق).

## الاختبارات
- [x] الاختبارات تمر محلياً (انظر الأرقام في تقرير التسليم): وحدات `test_text_gate_tenant_market.py` (جديد)، و `test_numeric_names.py`، و `test_tenant_settings.py`؛ وتكامل PostgreSQL `test_tenant_settings_pg.py` (التدقيق بالقيمتين، ومصفوفة الأدوار × تعديل السوق، والمستأجر القائم قبل 0036، و `TenantMarkets` والعزل)، و `test_admin_pg.py` (`bootstrap --market`)، و `test_evidence_index_pg.py` (البوابة بـ `TenantMarkets` الحقيقي).
- [x] اختبارات صلاحيات لنقطة التعديل (5 أدوار × تعديل السوق).
- [x] سجل تدقيق لكل تغيير سوق، وعند الإنشاء.
- [x] لا تبعية جديدة.
- [x] العقد المقترح متحقق منه بالمثبّت؛ العقود الحالية بلا تعديل.
- [x] `python docs/architecture/deep-specs/_build/build.py --check` ينجح، وكذلك `lockfile.py verify` و ruff و mypy و `check_claims` و `app.policy.bundle --check` (الحزمة بلا تغيير) و `style_pack --check` و `framework_packs --check` واختبارات Rego.

## التزام القواعد الصلبة (CLAUDE.md §3)
- [x] لا ميزة أو مكتبة خارج النطاق.
- [x] لا أرقام بلا إسناد: التطبيع يوسّع صور الاسم المدرج وحده، والرقم المجاور للاسم يبقى رقماً يطلب إسناداً.
- [x] لا اتصال صادر، ولا أسرار.

## افتراضات وأسئلة
- `[افتراض]` العمود يقبل `NULL` لأن الهجرة لا تستطيع اختيار سوق للمستأجر القائم دون قيمة افتراضية (Q-242). والبديل المغلق هو `MarketNotSet` حتى يضبطه مديره. **سؤال:** هل يُفضَّل أن يملأ المالك سوق المستأجرين القائمين بخطوة بيانات في الهجرة، ثم يصير العمود `NOT NULL`؟
- **ترقيم الهجرة:** الرقم 0036 مخصص لهذا الفرع، و `app.shared.migrate.discover` يشترط ترقيماً متتالياً. لذلك يفشل هذا الفرع وحده بـ `MigrationError` (المتوقع 0035) إلى أن تُدمج هجرة 0035 من فرع آخر. شغّلت الحزمة الكاملة بالملف نفسه مسمّى مؤقتاً `0035_tenant_market.sql` دون إيداع، والإيداع باسم 0036. يرتّبها المعماري عند الدمج.
- `[افتراض]` السوق لا يُمحى بعد ضبطه (`null` ← 422)، ويتغير بين `ae` و `sa` فقط.
- `[افتراض]` الفاصلة العشرية العربية `٫` من تطبيع الأرقام (من أجل «GEM ٢٫١»). Q-243 ذكر الأرقام والحالة نصاً، فإن رأى المعماري أن الفاصلة خارج القرار فحذفها سطر واحد.
- `[افتراض]` `ruleset_version` يضم إصدار قائمة الأسماء (`+names-v1`) لأنها تغيّر حكم المدقق.
- **سؤال:** مسودة تُعاد فحصها بعد تغيير سوق المستأجر (`PATCH /drafts/{id}/text` في T-111) تأخذ السوق الجديد. هل يُبطل تغيير السوق المسودات التي تنتظر المراجعة؟ لم أبنِ شيئاً لذلك: لا مسودات مخزنة قبل T-111.
- لا واجهة رسومية لإعدادات المستأجر بعد. السوق يُضبط من الواجهة البرمجية، والشاشة مع مهمة واجهات الإدارة.
- **سؤال:** هل يُنشأ إجراء تدقيق مستقل لتغيير السوق، أم يكفي `tenant.settings_updated` بالقيمتين؟

🤖 Generated with [Claude Code](https://claude.com/claude-code)
