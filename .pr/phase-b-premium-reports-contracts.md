# مقترح عقود T-207 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّتان `premium_contracts` و `without_premium_contracts` في `tests/proposed_contracts.py` يقرآن الكتل من هذا الملف نفسه. الكود يعمل قبل الضم وبعده.

**لا إجراء تدقيق جديد:** إصدار التقرير يُسجَّل بالحدث القائم `export.generated` بمورد `report`. فالرقم `audit-event` 1.45.0 لم يُستعمل. **ملاحظة خارج النطاق:** القيمة `export.generated` مكررة مرتين في `enum` العقد الحالي. JSON Schema يوصي بقيم فريدة، ولم أغيّر شيئاً.

## 1. `draft-section` 1.4.0

**السبب:** Q-338 البند 2. رقم نسخة المصفوفة وحده لا يميز مصفوفة المنصة عن مصفوفة الجهة.

**التوافق:** MINOR، حقل اختياري؛ الوثائق السابقة صالحة. لا يكتبه الكود إلا إذا وجده في العقد المطبَّق، والقيمة محفوظة من الآن في سياق كل مسودة. يُضاف إلى `properties`:

```json draft-matrix-source
{
  "register_matrix_source": {
    "type": "string",
    "enum": [
      "platform",
      "tenant"
    ],
    "description": "صاحب مصفوفة السجل التي أعطت النصوص: المنصة أو الجهة؛ رقم الإصدار وحده لا يميز بينهما",
    "x-sensitivity": "internal"
  }
}
```

ويُرفع `x-version` إلى `1.4.0`.

## 2. `justification-card` 1.0.0 (جديد)

**السبب:** Q-338 البند 3. يلزم البطاقة عقد قبل أن يضمها تقرير. لا يضمها أي قالب في هذا الفرع.

**التوافق:** عقد جديد يطابق ما تعيده الواجهة القائمة، بلا تغيير فيها. يُفحص في الاختبارات على بطاقات من المصدرين.

```json justification-card
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:justification-card:v1",
  "x-version": "1.0.0",
  "title": "JustificationCard",
  "description": "بطاقة تبرير القرار (C26؛ DS-05.R004، G-08): لماذا، وكيف يخدمك. شرح لاقتراح وليست قراراً، وكل رقم فيها بدليل معتمد، وما لا دليل له في missing بلا قيمته.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "kind",
    "id",
    "status",
    "proposal_ar",
    "why_ar",
    "serves_you_ar",
    "reasons",
    "numbers",
    "missing",
    "sources",
    "register",
    "situation",
    "register_matrix",
    "llm_assisted",
    "requires_human_approval"
  ],
  "properties": {
    "kind": {
      "type": "string",
      "enum": [
        "zb-decision",
        "advisor-proposal"
      ],
      "x-sensitivity": "internal"
    },
    "id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "minLength": 1,
      "maxLength": 50,
      "description": "حالة الاقتراح عند القراءة",
      "x-sensitivity": "internal"
    },
    "proposal_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "x-sensitivity": "confidential"
    },
    "why_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 5000,
      "x-sensitivity": "confidential"
    },
    "serves_you_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "x-sensitivity": "internal"
    },
    "reasons": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "code",
          "text_ar"
        ],
        "properties": {
          "code": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "x-sensitivity": "internal"
          },
          "text_ar": {
            "type": "string",
            "minLength": 1,
            "maxLength": 1000,
            "x-sensitivity": "internal"
          }
        },
        "x-sensitivity": "internal"
      },
      "x-sensitivity": "internal",
      "description": "أسباب المحرك بعباراتها الثابتة"
    },
    "numbers": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "key",
          "label_ar",
          "value",
          "unit_ar",
          "period",
          "evidence_item_ids",
          "checked"
        ],
        "properties": {
          "key": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "x-sensitivity": "internal"
          },
          "label_ar": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "x-sensitivity": "internal"
          },
          "value": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "x-sensitivity": "confidential",
            "description": "كما سُجل؛ لا حساب في البطاقة"
          },
          "unit_ar": {
            "type": [
              "string",
              "null"
            ],
            "maxLength": 50,
            "x-sensitivity": "internal"
          },
          "period": {
            "type": [
              "string",
              "null"
            ],
            "maxLength": 20,
            "x-sensitivity": "internal"
          },
          "evidence_item_ids": {
            "type": "array",
            "minItems": 1,
            "items": {
              "type": "string",
              "format": "uuid",
              "x-sensitivity": "internal"
            },
            "x-sensitivity": "internal"
          },
          "checked": {
            "type": "boolean",
            "description": "طابق قيمة مهيكلة في الدليل؛ وإلا فدليله ملف معتمد يطابقه إنسان",
            "x-sensitivity": "internal"
          }
        },
        "x-sensitivity": "internal"
      },
      "x-sensitivity": "internal"
    },
    "missing": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "code",
          "about",
          "message_ar"
        ],
        "properties": {
          "code": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "x-sensitivity": "internal"
          },
          "about": {
            "type": [
              "string",
              "null"
            ],
            "maxLength": 100,
            "x-sensitivity": "internal"
          },
          "message_ar": {
            "type": "string",
            "minLength": 1,
            "maxLength": 1000,
            "x-sensitivity": "internal"
          }
        },
        "x-sensitivity": "internal"
      },
      "x-sensitivity": "internal",
      "description": "ما لم يُعرض وسببه"
    },
    "sources": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "decision_record_id",
        "evidence_item_ids"
      ],
      "properties": {
        "decision_record_id": {
          "type": "string",
          "format": "uuid",
          "x-sensitivity": "internal"
        },
        "evidence_item_ids": {
          "type": "array",
          "items": {
            "type": "string",
            "format": "uuid",
            "x-sensitivity": "internal"
          },
          "x-sensitivity": "internal"
        }
      },
      "x-sensitivity": "internal"
    },
    "register": {
      "type": "string",
      "enum": [
        "top_leadership",
        "department_head",
        "executive_staff"
      ],
      "description": "السجلات الداخلية وحدها؛ لا بطاقة للمتعامل",
      "x-sensitivity": "internal"
    },
    "situation": {
      "type": "string",
      "enum": [
        "request",
        "achievement",
        "early_warning",
        "escalation"
      ],
      "x-sensitivity": "internal"
    },
    "register_matrix": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "source",
        "version"
      ],
      "properties": {
        "source": {
          "type": "string",
          "enum": [
            "platform",
            "tenant"
          ],
          "x-sensitivity": "internal"
        },
        "version": {
          "type": "integer",
          "minimum": 1,
          "x-sensitivity": "internal"
        }
      },
      "x-sensitivity": "internal"
    },
    "llm_assisted": {
      "const": false,
      "x-sensitivity": "internal"
    },
    "requires_human_approval": {
      "const": true,
      "x-sensitivity": "internal"
    }
  }
}
```

## 3. ما لم يُقترح

عقد `roi-entry` (Q-331 البند 11) في T-207-cont: التقارير هنا تقرأ الدفتر من منفذه داخل الكود، ولا وثيقة قيد تعبر سياقاً خارجياً بعد.
