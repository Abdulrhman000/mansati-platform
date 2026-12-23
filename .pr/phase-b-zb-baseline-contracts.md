# مقترحات عقود T-201 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النصوص أدناه هي المقترح حرفياً ويطبقها المعماري عند الدمج. المثبّت `zb_contracts` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، و `without_zb_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** كل عملية في `/zb` تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا تكتب شيئاً.

## 1. `audit-event` 1.36.0

**السبب:** كل تغيير في خط الأساس يُدقَّق (T-200 §4، ZB-1)، والرفض كذلك (نمط Q-256).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "zb.procedure_saved",
  "zb.baseline_frozen",
  "zb.write_rejected"
]
```

`resource.type` هو `zb_procedure` و `resource.id` معرّف الإجراء، أو `null` لرفض قبل معرفته. `details` بلا اسم ولا قيمة رقم:
- `zb.procedure_saved`: `code` و `version` و `linked_to_sop` و `file_id`، والأعداد `steps` و `measured` و `estimated` و `missing`.
- `zb.baseline_frozen`: `code` و `version` و `content_sha256`، والأعداد نفسها.
- `zb.write_rejected`: `operation` (`save` أو `import` أو `freeze`) و `code` و `errors`.

## 2. `procedure` 1.0.0 (جديد)

**السبب:** شكل `GET /zb/procedures/{id}` (بلا قائمة `versions` التي تُضاف إلى الاستجابة)، وما يقرؤه T-202 من `frozen_baseline`. يثبت في العقد نفسه أن الرقم لا يخرج بلا أساس، وأن التقدير لا يُعرض مقيساً ولا بثقة عالية، وأن الناقص بلا قيمة.

**التوافق:** عقد جديد، لا أثر على غيره. يزيد عدد العقود واحداً، فيلزم تحديث `test_twenty_eight_contracts_are_discovered` ومثالان في `tests/fixtures/contracts/procedure/` (`valid` و `invalid`)، وقد أُضيفا عند الضم. (تصحيح T-202: كان هذا السطر يسمي ملفي مثال لم يوجدا قط.)

```json procedure
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:procedure:v1",
  "x-version": "1.0.0",
  "title": "Procedure",
  "description": "إجراء في محرك التصفير بنسخة واحدة من خط أساسه: خطواته ومتطلباته وأرقامه، كل رقم بأساسه وثقته (C25، T-201، DS-04.R003، DS-04.R004). النسخة المجمّدة لا تتغير.",
  "type": "object",
  "additionalProperties": false,
  "required": ["id", "tenant_id", "code", "title_ar", "unit_id", "sop_id", "version", "status", "annual_volume", "steps", "totals", "sop_changed", "content_sha256", "updated_at", "frozen_at"],
  "properties": {
    "id": {"type": "string", "format": "uuid", "x-sensitivity": "internal"},
    "tenant_id": {"type": "string", "format": "uuid", "x-sensitivity": "internal"},
    "code": {"type": "string", "pattern": "^[A-Za-z0-9._-]{1,40}$", "description": "رقم الإجراء، وهو رقم دليله إن وُجد", "x-sensitivity": "internal"},
    "title_ar": {"type": "string", "minLength": 1, "maxLength": 200, "x-sensitivity": "internal"},
    "unit_id": {"type": "string", "format": "uuid", "x-sensitivity": "internal"},
    "sop_id": {"type": ["string", "null"], "format": "uuid", "description": "دليل الإجراء (organization-sop) الذي تُقرأ منه الأسماء؛ null لإجراء بلا دليل", "x-sensitivity": "internal"},
    "version": {"type": "integer", "minimum": 1, "x-sensitivity": "internal"},
    "status": {"type": "string", "enum": ["draft", "frozen"], "x-sensitivity": "internal"},
    "annual_volume": {"$ref": "#/$defs/figure", "x-sensitivity": "internal"},
    "steps": {"type": "array", "maxItems": 999, "items": {"$ref": "#/$defs/step"}, "x-sensitivity": "internal"},
    "totals": {
      "type": "object",
      "additionalProperties": false,
      "required": ["steps", "processing_minutes_per_transaction", "waiting_minutes_per_transaction", "documents", "approvals", "data_fields"],
      "description": "محسوبة من الخطوات؛ لا تُدخل",
      "properties": {
        "steps": {"type": "integer", "minimum": 0},
        "processing_minutes_per_transaction": {"$ref": "#/$defs/total"},
        "waiting_minutes_per_transaction": {"$ref": "#/$defs/total"},
        "documents": {"$ref": "#/$defs/count"},
        "approvals": {"$ref": "#/$defs/count"},
        "data_fields": {"$ref": "#/$defs/count"}
      },
      "x-sensitivity": "internal"
    },
    "sop_changed": {"type": "boolean", "description": "تغيّر الدليل بعد آخر حفظ للمسودة، فلا تُجمَّد قبل مراجعتها", "x-sensitivity": "internal"},
    "content_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$", "description": "بصمة ما أُدخل؛ يرسلها المجمِّد كما قرأها", "x-sensitivity": "internal"},
    "updated_at": {"type": "string", "format": "date-time", "x-sensitivity": "internal"},
    "frozen_at": {"type": ["string", "null"], "format": "date-time", "x-sensitivity": "internal"}
  },
  "if": {"properties": {"status": {"const": "frozen"}}},
  "then": {"properties": {"frozen_at": {"type": "string"}, "sop_changed": {"const": false}}},
  "else": {"properties": {"frozen_at": {"type": "null"}}},
  "$defs": {
    "tag": {
      "type": "object",
      "required": ["basis", "confidence", "label_ar"],
      "properties": {
        "basis": {"type": "string", "enum": ["measured", "estimated", "missing"]},
        "confidence": {"type": ["string", "null"], "enum": ["low", "medium", "high", null]},
        "label_ar": {"type": "string", "minLength": 1, "maxLength": 100, "description": "الوسم الذي يُعرض مع الرقم دائماً"}
      },
      "allOf": [
        {"if": {"properties": {"basis": {"const": "measured"}}}, "then": {"properties": {"confidence": {"type": "string"}}}},
        {"if": {"properties": {"basis": {"const": "estimated"}}}, "then": {"properties": {"confidence": {"enum": ["low", "medium"]}}}},
        {"if": {"properties": {"basis": {"const": "missing"}}}, "then": {"properties": {"confidence": {"type": "null"}}}}
      ]
    },
    "valued": {
      "$ref": "#/$defs/tag",
      "type": "object",
      "required": ["value", "unit_ar"],
      "properties": {"value": {"type": ["number", "null"], "minimum": 0}, "unit_ar": {"type": "string"}},
      "if": {"properties": {"basis": {"const": "missing"}}},
      "then": {"properties": {"value": {"type": "null"}}},
      "else": {"properties": {"value": {"type": "number"}}}
    },
    "figure": {
      "$ref": "#/$defs/valued",
      "type": "object",
      "unevaluatedProperties": false,
      "properties": {
        "source_ar": {"type": "string", "minLength": 1, "maxLength": 300, "description": "مصدر القياس أو أساس التقدير كما كتبه من حصره"},
        "method": {"type": "string", "enum": ["stated", "observed_count", "peer_median"]},
        "method_ar": {"type": "string"},
        "inputs": {"type": "object", "description": "ما حُسب منه التقدير"}
      },
      "allOf": [
        {"if": {"properties": {"basis": {"const": "estimated"}}}, "then": {"required": ["method", "source_ar"]}, "else": {"properties": {"method": false}}},
        {"if": {"properties": {"basis": {"const": "measured"}}}, "then": {"required": ["source_ar"]}}
      ]
    },
    "total": {
      "$ref": "#/$defs/valued",
      "type": "object",
      "unevaluatedProperties": false,
      "required": ["missing_steps"],
      "properties": {"missing_steps": {"type": "array", "items": {"type": "integer"}}}
    },
    "count": {
      "type": "object",
      "additionalProperties": false,
      "required": ["count", "unrecorded_steps"],
      "properties": {
        "count": {"type": "integer", "minimum": 0},
        "unrecorded_steps": {"type": "array", "items": {"type": "integer"}, "description": "خطوات لم تُحصر قائمتها، فالعدد ناقص"}
      }
    },
    "step": {
      "type": "object",
      "additionalProperties": false,
      "required": ["step_no", "title_ar", "step_type", "step_type_ar", "documents", "approvals", "data_fields", "processing_minutes", "waiting_minutes", "repetitions", "data_confidence"],
      "properties": {
        "step_no": {"type": "integer", "minimum": 1, "maximum": 999},
        "title_ar": {"type": ["string", "null"], "maxLength": 200, "description": "null لخطوة حُذفت من الدليل بعد حفظ المسودة"},
        "step_type": {"type": ["string", "null"], "enum": ["document_request", "data_transfer", "verification", "approval", "decision", "document_analysis", "notification", "payment", "inspection", "other", null]},
        "step_type_ar": {"type": ["string", "null"]},
        "documents": {"type": ["array", "null"], "description": "null: لم تُحصر؛ []: لا يوجد", "items": {"type": "object", "additionalProperties": false, "required": ["name_ar", "holder_ar"], "properties": {"name_ar": {"type": "string"}, "holder_ar": {"type": ["string", "null"], "description": "الجهة التي تحوز المستند أصلاً"}}}},
        "approvals": {"type": ["array", "null"], "description": "null: لم تُحصر؛ []: لا يوجد", "items": {"type": "object", "additionalProperties": false, "required": ["approver_ar", "decides"], "properties": {"approver_ar": {"type": "string"}, "decides": {"type": ["boolean", "null"], "description": "هل يتخذ قراراً فعلياً؛ null إن لم يُعرف"}}}},
        "data_fields": {"type": ["array", "null"], "description": "null: لم تُحصر؛ []: لا يوجد", "items": {"type": "object", "additionalProperties": false, "required": ["name_ar", "source_ar"], "properties": {"name_ar": {"type": "string"}, "source_ar": {"type": ["string", "null"]}}}},
        "processing_minutes": {"$ref": "#/$defs/figure"},
        "waiting_minutes": {"$ref": "#/$defs/figure"},
        "repetitions": {"$ref": "#/$defs/figure"},
        "data_confidence": {"$ref": "#/$defs/tag", "type": "object", "unevaluatedProperties": false, "description": "وسم ثقة الخطوة: أضعف أرقامها الثلاثة"}
      }
    }
  }
}
```

## 3. سطرا سجل التغييرات في `README.md`

| `audit-event` | 1.36.0 | `zb.procedure_saved` و `zb.baseline_frozen` و `zb.write_rejected` (T-201) | MINOR: توسيع enum |
| `procedure` | 1.0.0 (جديد) | إجراء محرك التصفير بنسخة من خط أساسه، وكل رقم بأساسه وثقته (T-201) | عقد جديد |
