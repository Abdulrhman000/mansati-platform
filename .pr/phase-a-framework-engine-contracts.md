# مقترحات عقود T-104 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النصوص أدناه هي النص المقترح حرفياً، ويطبقها المعماري في PR عقود مستقل يراجعه الـ Consultant.

## 1. `framework-criterion` 1.2.1 ← 1.3.0 (MINOR، متوافق إلى الخلف)

**السبب:** منظومة أبوظبي 2026 فيها محركات ومسرّع ونتيجة، و C3 يصف «محور ← معيار ← معيار فرعي ← متطلب». العقد الحالي لا يعرف إلا `criterion` و `subcriterion`. والحقول الأخرى يعيدها `GET /frameworks/{id}/versions/{n}` اليوم إلى جانب حقول العقد.

**التوافق:** هذا التغيير يوسّع قائمة القيم ويضيف حقولاً اختيارية فقط، فكل وثيقة صالحة في 1.2.1 تبقى صالحة.

استبدال الخاصية `kind`:

```json
"kind": {
  "type": "string",
  "enum": ["dimension", "criterion", "subcriterion", "requirement", "accelerator", "outcome"],
  "description": "نوع العقدة في شجرة الإطار (C3): محور، معيار، معيار فرعي، متطلب، مسرّع، نتيجة. العمق بيانات لا حد له في العقد.",
  "x-sensitivity": "public"
}
```

إضافات تُلحق بـ `properties`:

```json
"title_en": { "type": ["string", "null"], "maxLength": 300, "x-sensitivity": "public" },
"parent_code": { "type": ["string", "null"], "pattern": "^[0-9A-Za-z.]{1,20}$", "description": "رمز الأصل داخل النسخة نفسها (ثابت عبر النسخ بخلاف parent_id)", "x-sensitivity": "public" },
"ordinal": { "type": "integer", "minimum": 0, "description": "الترتيب بين الإخوة", "x-sensitivity": "public" },
"llm_assisted": { "type": "boolean", "default": false, "description": "اقترحه نموذج عبر بوابة النماذج (CLAUDE.md §3.2)", "x-sensitivity": "internal" },
"review_status": { "type": "string", "enum": ["not_required", "pending", "accepted"], "default": "not_required", "description": "pending: لا نشر للنسخة حتى يقبله إنسان", "x-sensitivity": "internal" },
"rubric": {
  "type": ["object", "null"],
  "additionalProperties": false,
  "description": "مسطرة البند (أو الإطار في النسخة): خصائص ونطاقات تغطية وسقوف ونجوم ومستويات، كلها بيانات",
  "x-sensitivity": "public",
  "properties": {
    "attributes": { "type": "array", "items": { "type": "object", "additionalProperties": false, "required": ["code", "label_ar"], "properties": { "code": { "type": "string", "pattern": "^[A-Za-z0-9._-]{1,40}$" }, "label_ar": { "type": "string", "minLength": 1, "maxLength": 300 } } } },
    "bands": { "type": "array", "items": { "type": "object", "additionalProperties": false, "required": ["code", "label_ar", "low", "high"], "properties": { "code": { "type": "string", "pattern": "^[A-Za-z0-9._-]{1,40}$" }, "label_ar": { "type": "string", "minLength": 1, "maxLength": 300 }, "low": { "type": "string", "pattern": "^\\d{1,3}(\\.\\d{1,4})?$" }, "high": { "type": "string", "pattern": "^\\d{1,3}(\\.\\d{1,4})?$" } } } },
    "caps": { "type": "array", "items": { "type": "object", "additionalProperties": false, "required": ["by", "capped"], "properties": { "by": { "type": "string" }, "capped": { "type": "string" } } } },
    "stars": { "type": "array", "items": { "type": "object", "additionalProperties": false, "required": ["stars", "min_score"], "properties": { "stars": { "type": "integer", "minimum": 0, "maximum": 7 }, "min_score": { "type": "string", "pattern": "^\\d{1,3}(\\.\\d{1,4})?$" }, "label_ar": { "type": ["string", "null"], "maxLength": 300 } } } },
    "levels": { "type": "array", "items": { "type": "object", "additionalProperties": false, "required": ["code", "label_ar", "score"], "properties": { "code": { "type": "string", "pattern": "^[A-Za-z0-9._-]{1,40}$" }, "label_ar": { "type": "string", "minLength": 1, "maxLength": 300 }, "score": { "type": "string", "pattern": "^\\d{1,3}(\\.\\d{1,4})?$" }, "description_ar": { "type": ["string", "null"], "maxLength": 1000 } } } }
  }
}
```

وتعديل وصف `parent_id`: «إلزامي للمعيار الفرعي؛ null لعقدة في المستوى الأعلى». و `x-version`: `"1.3.0"`.

## 2. `audit-event` 1.16.0 ← 1.17.0 (MINOR)

إضافة سبع قيم إلى `action.enum`. `framework.published` موجودة في العقد:

```json
"framework.created",
"framework.version_created",
"framework.draft_updated",
"framework.imported",
"framework.import_rejected",
"framework.extracted",
"framework.node_reviewed"
```

**التفاصيل** (`details`) لا تحمل نصوص المحتوى ولا اسم الملف:
- `created`: الرمز والنوع.
- `version_created`: `version_no` و `from`.
- `draft_updated`: `version_no` و `op` (add أو update أو delete أو rubric) و `code`.
- `imported`: `file_id` و `sha256` و `version_no` و `nodes`.
- `import_rejected`: `code` و `errors` و `sha256`، بـ `outcome: failure`.
- `extracted`: `file_id` و `version_no` و `nodes` و `invocation_id`.
- `node_reviewed`: `version_no` و `code`.

الكود يكتب هذه الأحداث حين يضمها العقد (`audit_wired`). الاختبار `proposed_audit` يثبت ذلك بضمها في الذاكرة.

## 3. `model-invocation` 1.1.0 ← 1.2.0 (MINOR)

```json
"task_type": { "type": "string", "enum": ["draft_subcriterion", "g2_evaluation", "framework_extraction"], "description": "يُوسَّع بإضافة MINOR", "x-sensitivity": "internal" }
```

**ما يلزم بعد ضم العقد:**
- مدخل `task_types.framework_extraction` في `config/model-routing.yaml` بالقيم: `arabic_drafting: false` لأنه نقل حرفي لا صياغة، و `timeout_seconds: 120`، و `fallback_chain: local`.
- توصيل `GatewayExtractor` في الإقلاع حين يكون `gateway_ready()` صحيحاً. لم يُبنَ هذا هنا لأن البوابة نفسها غير موصولة في `app/main.py` بعد.
