# مقترحات عقود T-112 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` للمعماري وحده. النص أدناه هو المقترح حرفياً. المثبّتان `proposed_critic` و `without_critic_contracts` في `tests/proposed_contracts.py` يقرآن كتل JSON من هذا الملف نفسه.

**الحجب حتى الضم:** لا تُطلب تمريرة نقد ولا يُدرج لها صف ولا مهمة ولا يُستدعى نموذج، و `critique` في قراءة المسودة `null`، ما لم تُضم الثلاثة معاً. الصياغة والبوابات والاعتماد كما هي، وملاحظات السبك الحتمية (TG-050 إلى TG-054) تعمل بلا عقد جديد لأنها ضمن `draft-section.gate_findings`.

## 1. `editorial-critique` 1.0.0 (عقد جديد: `editorial-critique.schema.json`)

**السبب (C7، DS-05.R003، DS-10.R018):** ملاحظات الناقد التحريري على نسخة من مسودة، يقرر فيها إنسان.

**التوافق:** عقد جديد بلا مستهلك سابق. يصير عدد العقود 29، ويُحدَّث اختباره في `tests/unit/test_contracts.py` وفهرس `README.md`، ويُنسخ المثال من `tests/fixtures/proposed_contracts/editorial-critique-valid.json` إلى `tests/fixtures/contracts/editorial-critique/valid/`.

```json editorial-critique
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:editorial-critique:v1",
  "x-version": "1.0.0",
  "title": "EditorialCritique",
  "description": "ملاحظات الناقد التحريري العربي (C7) على نسخة واحدة من مسودة. مشورة لإنسان: لا تغيّر نصاً ولا حالة، ولا يُطبَّق اقتراحها آلياً.",
  "type": "object",
  "additionalProperties": false,
  "required": ["id", "tenant_id", "draft_id", "revision", "kind", "status", "code", "message_ar", "critic_version", "notes", "dropped_notes", "model_invocation_id", "retry_at", "created_at", "finished_at"],
  "properties": {
    "id": {"type": "string", "format": "uuid", "x-sensitivity": "internal"},
    "tenant_id": {"type": "string", "format": "uuid", "x-sensitivity": "internal"},
    "draft_id": {"type": "string", "format": "uuid", "x-sensitivity": "internal"},
    "revision": {"type": "integer", "minimum": 1, "description": "نسخة المسودة التي قرأها الناقد (draft-section.revision)", "x-sensitivity": "internal"},
    "kind": {"const": "llm_assisted", "description": "تسمية صادقة لطبيعة الملاحظات", "x-sensitivity": "public"},
    "status": {"type": "string", "enum": ["requested", "completed", "failed"], "x-sensitivity": "internal"},
    "code": {"type": ["string", "null"], "pattern": "^[a-z][a-z0-9_]{1,59}$", "description": "سبب failed", "x-sensitivity": "internal"},
    "message_ar": {"type": "string", "minLength": 1, "maxLength": 500, "description": "حالة التمريرة للمراجع", "x-sensitivity": "internal"},
    "critic_version": {"type": "integer", "minimum": 1, "description": "إصدار موجّه الناقد", "x-sensitivity": "internal"},
    "notes": {
      "type": "array",
      "x-sensitivity": "confidential",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["field", "offset", "end_offset", "quote_ar", "quote_offset", "quote_end_offset", "kind", "pack_rule_id", "comment_ar", "suggestion_ar", "suggestion_refused_ar"],
        "properties": {
          "field": {"type": "string", "enum": ["text_ar", "summary_ar"], "description": "حقل draft-section"},
          "offset": {"type": "integer", "minimum": 0, "description": "بداية الجملة في الحقل"},
          "end_offset": {"type": "integer", "minimum": 0},
          "quote_ar": {"type": "string", "minLength": 1, "maxLength": 500, "description": "العبارة المنتقدة كما هي في النص"},
          "quote_offset": {"type": "integer", "minimum": 0},
          "quote_end_offset": {"type": "integer", "minimum": 0},
          "kind": {"type": "string", "enum": ["literal_translation", "word_order", "connector", "register", "rhythm", "punctuation", "exaggeration", "unsupported", "clarity"]},
          "pack_rule_id": {"type": ["string", "null"], "pattern": "^[A-R]\\d{2}$", "description": "بند حزمة الأسلوب الذي يستند إليه"},
          "comment_ar": {"type": "string", "minLength": 1, "maxLength": 500, "description": "بلا رقم ولا وسم إسناد"},
          "suggestion_ar": {"type": ["string", "null"], "maxLength": 2000, "description": "بديل الجملة كاملة بأرقامها ووسومها نفسها؛ اجتاز البوابات، ولا يُطبَّق آلياً"},
          "suggestion_refused_ar": {"type": ["string", "null"], "maxLength": 200, "description": "لماذا حُذف اقتراح النموذج"}
        }
      }
    },
    "dropped_notes": {"type": "integer", "minimum": 0, "description": "ملاحظات لم تجتز الفحص الحتمي فلم تُعرض", "x-sensitivity": "internal"},
    "model_invocation_id": {"type": ["string", "null"], "format": "uuid", "x-sensitivity": "internal"},
    "retry_at": {"type": ["string", "null"], "format": "date-time", "description": "موعد المحاولة التالية حين تكون معلقة", "x-sensitivity": "internal"},
    "created_at": {"type": "string", "format": "date-time", "x-sensitivity": "internal"},
    "finished_at": {"type": ["string", "null"], "format": "date-time", "x-sensitivity": "internal"}
  }
}
```

## 2. `model-invocation` 1.4.0: نوع مهمة الناقد

**السبب:** كل استدعاء نموذج يُسجَّل بنوعه (DS-10.R017). **التوافق:** MINOR، توسيع `enum`.

```json task-types
["editorial_critique"]
```

مدخل `config/model-routing.yaml` مكتوب ولا يُفعَّل قبل الضم (`PROPOSED_TASK_TYPES`)، وتُفرغ القائمة بعده.

## 3. `audit-event` 1.35.0: انتهاء تمريرة الناقد

**السبب:** كل حدث مهم يُدقَّق؛ ومن راجع يُعرف ما كان أمامه. **التوافق:** MINOR، توسيع `enum`.

```json audit-actions
["draft.critiqued"]
```

الفاعل `system` بمعرّف `arabic_critic`، والمورد `draft`. `details` بلا نص: `critique_id` و `revision` و `status`، ثم `notes` و `dropped` (عدد لكل سبب) و `refused_suggestions` و `invocation_id` عند الاكتمال، أو `code` عند الإخفاق. و `draft.review_decided` القائم يحمل بعد الضم `critique`: حالة التمريرة وقت القرار.

## سطور سجل التغييرات في `README.md`

| `editorial-critique` | 1.0.0 (جديد) | ملاحظات الناقد التحريري العربي على نسخة مسودة، يقرر فيها إنسان (T-112) | عقد جديد |
| `model-invocation` | 1.4.0 | `task_type` يضيف `editorial_critique` (T-112) | MINOR: توسيع enum |
| `audit-event` | 1.35.0 | `draft.critiqued` (T-112) | MINOR: توسيع enum |
