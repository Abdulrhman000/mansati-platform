# مقترحات عقود T-105-cont2 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `sourced_weights` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، فما اختُبر هو ما كُتب هنا. الكود يعمل قبل الضم وبعده.

## 1. `framework-criterion` 1.6.0: وزن غير منشور ومصدر الوزن

**السبب:** وثائق رسمية كثيرة لا تنشر أوزاناً (منظومة أبوظبي 2026، ومعايير أيزو). العقد 1.5.0 يلزم بوزن نصي، فكانت الحزم تحمل أوزاناً متساوية مخترعة. `weight` يقبل `null`، و `weight_source` اختياري.

**التوافق:** الوثائق السابقة صالحة. من يقرأ `weight` ويفترضه نصاً يجب أن يعالج `null`. الحقل `weight` يبقى في `required`.

**قبل الضم:** قراءة نسخة إطار بلا أوزان تعيد `weight: null` (قراءة HTTP لا تُفحص بالعقد)، وفحص الحزم يستبدل الغائب بصفر للفحص وحده ولا يحفظه.

يُستبدل `properties.weight` ويُضاف `properties.weight_source`:

```json criterion-properties
{
  "weight": {
    "type": [
      "string",
      "null"
    ],
    "pattern": "^\\d{1,3}(\\.\\d{1,4})?$",
    "description": "نسبة عشرية كنص لتفادي أخطاء float؛ مجموع أوزان الإخوة = 100. null: المصدر لم ينشر وزناً، فلا وزن للإخوة كلهم، وليس صفراً (1.6.0)",
    "x-sensitivity": "public"
  },
  "weight_source": {
    "type": [
      "object",
      "null"
    ],
    "additionalProperties": false,
    "required": [
      "reference_id",
      "edition",
      "page"
    ],
    "description": "أين نُشر الوزن: معرّف المرجع في docs/inputs/reference-map.md وإصداره والصفحة المطبوعة؛ null لوزن أدخله المستأجر بلا مصدر (1.6.0)",
    "properties": {
      "reference_id": {
        "type": "string",
        "pattern": "^[a-z0-9][a-z0-9.-]{0,59}$"
      },
      "edition": {
        "type": "string",
        "minLength": 1,
        "maxLength": 60
      },
      "page": {
        "type": "integer",
        "minimum": 1,
        "maximum": 9999
      }
    },
    "x-sensitivity": "public"
  }
}
```

ويصير `properties.evidence_requirements.items.properties.weight`:

```json evidence-weight
{
  "type": [
    "string",
    "null"
  ],
  "pattern": "^\\d{1,3}(\\.\\d{1,4})?$"
}
```

## 2. `framework-pack-manifest` 1.1.0: المراجع وصفحات القواعد

**السبب:** كل سقف ونطاق ومعادلة ونجوم ومستوى يحتاج صفحة أو إعلاناً أنه غير منشور، وطبعة أيزو 2015 يجب أن تُعلن انتقالية.

**التوافق:** كلها اختيارية في العقد. الفحص `scripts.ci.framework_packs --check` هو الذي يلزم بها. `weights.rule` (`equal_siblings`) يبقى في العقد للبيانات السابقة، والفحص يرفضه.

**قبل الضم:** الفحص بالعقد يتجاوز هذه الحقول الأربعة وحدها، والكود يفحصها.

تُضاف إلى `properties`:

```json manifest-properties
{
  "references": {
    "type": "array",
    "description": "المراجع التي أخذت منها الحزمة أوزانها وقواعدها، بمعرّفاتها في docs/inputs/reference-map.md (1.1.0)",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "reference_id",
        "edition"
      ],
      "properties": {
        "reference_id": {
          "type": "string",
          "pattern": "^[a-z0-9][a-z0-9.-]{0,59}$"
        },
        "edition": {
          "type": "string",
          "minLength": 1,
          "maxLength": 60
        }
      }
    },
    "x-sensitivity": "public"
  },
  "rule_sources": {
    "type": "array",
    "description": "صفحة كل قاعدة حساب في مسطرة الحزمة، أو إعلان أنها غير منشورة (1.1.0)",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "framework",
        "rule",
        "status"
      ],
      "properties": {
        "framework": {
          "type": "string",
          "pattern": "^[A-Za-z0-9._-]{1,40}$"
        },
        "rule": {
          "type": "string",
          "enum": [
            "caps",
            "bands",
            "stars",
            "levels",
            "formula"
          ]
        },
        "status": {
          "type": "string",
          "enum": [
            "published",
            "not_published"
          ]
        },
        "reference_id": {
          "type": "string",
          "pattern": "^[a-z0-9][a-z0-9.-]{0,59}$"
        },
        "edition": {
          "type": "string",
          "minLength": 1,
          "maxLength": 60
        },
        "page": {
          "type": "integer",
          "minimum": 1,
          "maximum": 9999
        },
        "note_en": {
          "type": "string",
          "maxLength": 500
        }
      }
    },
    "x-sensitivity": "public"
  },
  "clause_pages": {
    "type": "object",
    "description": "صفحة كل بند في وثيقة المعيار، بالرمز؛ لا نص من المعيار (1.1.0)",
    "propertyNames": {
      "pattern": "^[0-9A-Za-z.]{1,20}$"
    },
    "additionalProperties": {
      "type": "integer",
      "minimum": 1,
      "maximum": 9999
    },
    "x-sensitivity": "public"
  },
  "edition_status": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "status"
    ],
    "description": "حالة إصدار المصدر، والحزمة التي حلت محله (1.1.0)",
    "properties": {
      "status": {
        "type": "string",
        "enum": [
          "current",
          "transitional",
          "withdrawn"
        ]
      },
      "superseded_by": {
        "type": "string",
        "pattern": "^[a-z0-9-]{1,60}$"
      },
      "note_ar": {
        "type": "string",
        "maxLength": 500
      }
    },
    "x-sensitivity": "public"
  }
}
```

## 3. `coverage-result` 1.2.0: أساس الرقم والعدد الصريح

**السبب:** `coverage: null` كانت تعني «غير مقاس» وحده. إطار بلا أوزان منشورة مقاس ولا نسبة موزونة له، فيلزم التفريق، ومعه عدد البنود المغطاة.

**التوافق:** حقول اختيارية. من يفسر `null` بأنه غير مقاس يجب أن يقرأ `basis`.

**قبل الضم:** لا تظهر في الوثيقة. الرقم نفسه والبنود غير المغطاة في `coverage_summary` من رد التشغيل، خارج وثيقة العقد.

تُضاف إلى `properties`:

```json coverage-properties
{
  "basis": {
    "type": [
      "string",
      "null"
    ],
    "enum": [
      "weighted",
      "count",
      "unweighted",
      null
    ],
    "description": "أساس الرقم: أوزان منشورة، أو حصة عدد المستوفى، أو unweighted: مقاس ولا نسبة له لأن أجزاءه بلا أوزان منشورة. null: غير مقاس (1.2.0)؛ أو القارئ يرى بعض المعايير وحدها",
    "x-sensitivity": "internal"
  },
  "covered_criteria": {
    "type": "integer",
    "minimum": 0,
    "description": "عدد البنود التي استوفت كل متطلبات أدلتها، ضمن نطاق القارئ. عدد لا درجة (1.2.0)",
    "x-sensitivity": "internal"
  },
  "measured_criteria": {
    "type": "integer",
    "minimum": 0,
    "description": "عدد البنود التي لها متطلبات أدلة، ضمن نطاق القارئ (1.2.0)",
    "x-sensitivity": "internal"
  }
}
```

ويُضاف `basis` التالي إلى `properties` في عنصر `criteria` وفي عنصر `subcriteria`:

```json coverage-entry-basis
{
  "type": [
    "string",
    "null"
  ],
  "enum": [
    "weighted",
    "count",
    "unweighted",
    null
  ],
  "description": "أساس الرقم: أوزان منشورة، أو حصة عدد المستوفى، أو unweighted: مقاس ولا نسبة له لأن أجزاءه بلا أوزان منشورة. null: غير مقاس (1.2.0)"
}
```

## 4. `audit-event` 1.29.0: حالة بند أيزو

**السبب:** حكم إنسان على تطبيق بند يجب أن يُدقَّق. `details`: `version_no` و `code` و `status` و `previous` و `has_reason`، بلا نص السبب.

**قبل الضم:** الكتابة ترفض 409 `contract_pending`، والقراءة متاحة. الرقم 1.29.0 مخصص لهذه المهمة، و 1.28.0 لفرع T-101-cont3.

تُضاف إلى `properties.action.enum`:

```json audit-actions
[
  "framework.clause_status_set"
]
```

## سطور README

- `framework-criterion` 1.6.0: `weight` يقبل `null` (غير منشور)، و `weight_source` اختياري (T-105-cont2).
- `framework-pack-manifest` 1.1.0: `references` و `rule_sources` و `clause_pages` و `edition_status` (T-105-cont2).
- `coverage-result` 1.2.0: `basis` و `covered_criteria` و `measured_criteria` (T-105-cont2).
- `audit-event` 1.29.0: `framework.clause_status_set` (T-105-cont2).
