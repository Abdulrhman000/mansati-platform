# مقترحات عقود T-111 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` للمعماري وحده. النص أدناه هو المقترح حرفياً. المثبّت `proposed_drafting` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه ويضمها إلى نسخة مؤقتة من العقود.

**الحجب حتى الضم:** مسارات `/drafts` كلها ترد 409 `contract_pending` بعد فحص الصلاحية ما دام `claim` غائباً أو `draft-section` بلا حقول 1.3.0. إجراء التدقيق `draft.invalidated` لا يُكتب قبل ضمه، والإبطال نفسه يعمل. محرك `claim.proof` وبوابة جملة الحكم لا يعتمدان على شيء من هذا.

## 1. `claim` 1.0.0 (عقد جديد: `claim.schema.json`)

**السبب (CR-004 البند 3، DS-01.R004، DS-01.R005، DS-05.R008):** كل جملة حكم مربوطة بـ `claim_id`، والحكم من سبعة أجزاء ودرجة إثبات من خمس تحسبها `claim.proof`.

**التوافق:** عقد جديد، لا مستهلك سابق. عدد العقود يصير 22 (`tests/unit/test_contracts.py::test_twenty_one_contracts_are_discovered`).

```json claim
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:claim:v1",
  "x-version": "1.0.0",
  "title": "Claim",
  "description": "ادعاء في سجل الادعاء (CR-004 البند 3): حكم من سبعة أجزاء على بند إطار، ودرجة إثبات يحسبها محرك claim.proof من الأدلة المعتمدة وحدها. إلحاقي: لا يُعدل بعد كتابته.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "draft_id",
    "framework_version_id",
    "node_id",
    "node_code",
    "criterion_key",
    "requirement_ar",
    "statement_ar",
    "evidence_item_ids",
    "sufficiency_ar",
    "limits_ar",
    "assessment_ar",
    "recommendation_ar",
    "proof_degree",
    "decision_record_id",
    "entity_wide",
    "scope_unit_ids",
    "kind",
    "created_at"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "draft_id": {
      "type": "string",
      "format": "uuid",
      "description": "المسودة التي كُتب معها الادعاء",
      "x-sensitivity": "internal"
    },
    "framework_version_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "node_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "node_code": {
      "type": "string",
      "pattern": "^[0-9A-Za-z.]{1,20}$",
      "x-sensitivity": "internal"
    },
    "criterion_key": {
      "type": "string",
      "minLength": 1,
      "maxLength": 100,
      "x-sensitivity": "internal"
    },
    "requirement_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 4000,
      "description": "1: المتطلب، من الإطار",
      "x-sensitivity": "confidential"
    },
    "statement_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 1000,
      "description": "2: الادعاء",
      "x-sensitivity": "confidential"
    },
    "evidence_item_ids": {
      "type": "array",
      "items": {
        "type": "string",
        "format": "uuid"
      },
      "uniqueItems": true,
      "description": "3: الدليل: أدلة معتمدة للبند نفسه",
      "x-sensitivity": "internal"
    },
    "sufficiency_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "description": "4: تحليل الكفاية، حتمي من خطوات claim.proof",
      "x-sensitivity": "confidential"
    },
    "limits_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "description": "5: حدود الاستنتاج، حتمية من أول درجة لم تتحقق",
      "x-sensitivity": "confidential"
    },
    "assessment_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 1000,
      "description": "6: التقييم",
      "x-sensitivity": "confidential"
    },
    "recommendation_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 1000,
      "description": "7: التوصية",
      "x-sensitivity": "confidential"
    },
    "proof_degree": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "exists",
        "applied",
        "effective",
        "results",
        "attributed_impact",
        null
      ],
      "description": "أعلى درجة تسندها الأدلة المعتمدة؛ null: لا دليل معتمداً، والبوابة تحجب الجملة",
      "x-sensitivity": "internal"
    },
    "decision_record_id": {
      "type": "string",
      "format": "uuid",
      "description": "سجل قرار claim.proof الذي حسب الدرجة (decision-record)",
      "x-sensitivity": "internal"
    },
    "entity_wide": {
      "type": "boolean",
      "description": "يعمم على الجهة كلها",
      "x-sensitivity": "internal"
    },
    "scope_unit_ids": {
      "type": "array",
      "items": {
        "type": "string",
        "format": "uuid"
      },
      "uniqueItems": true,
      "description": "الوحدات التي يشملها الادعاء؛ فارغة: لا نطاق معلناً",
      "x-sensitivity": "internal"
    },
    "kind": {
      "const": "llm_assisted",
      "description": "صياغة الادعاء والتقييم والتوصية بمساعدة نموذج؛ الدرجة حتمية",
      "x-sensitivity": "public"
    },
    "created_at": {
      "type": "string",
      "format": "date-time",
      "x-sensitivity": "internal"
    }
  }
}
```

مثال صالح: `tests/fixtures/proposed_contracts/claim-valid.json`، ينقله المعماري إلى `tests/fixtures/contracts/claim/valid/draft-claim.json`.

## 2. `draft-section` 1.2.0 ← **1.3.0** (MINOR: خصائص اختيارية)

**السبب (CR-004 البندان 3 و 4، Q-288 البند 6، Q-285):** السجل والموقف وإصدار المصفوفة، ومستويات الشرح، والادعاءات، وإسناد كل جملة، والإبطال والأعلام. تُضاف إلى `properties`:

```json draft-section-properties
{
  "document_type": {
    "type": "string",
    "pattern": "^[a-z][a-z0-9_]{1,59}$",
    "description": "نوع المستند في مصفوفة السجل (C26)",
    "x-sensitivity": "internal"
  },
  "register": {
    "type": "string",
    "enum": [
      "top_leadership",
      "department_head",
      "executive_staff",
      "customer"
    ],
    "description": "سجل الجمهور الذي كُتبت به (Q-288 البند 6)",
    "x-sensitivity": "internal"
  },
  "situation": {
    "type": "string",
    "enum": [
      "achievement",
      "early_warning",
      "request",
      "escalation"
    ],
    "x-sensitivity": "internal"
  },
  "register_matrix_version": {
    "type": "integer",
    "minimum": 1,
    "description": "إصدار مصفوفة السجل التي أعطت النصوص",
    "x-sensitivity": "internal"
  },
  "framework_version_id": {
    "type": "string",
    "format": "uuid",
    "description": "نسخة الإطار التي كُتبت عليها المسودة",
    "x-sensitivity": "internal"
  },
  "summary_ar": {
    "type": [
      "string",
      "null"
    ],
    "maxLength": 300,
    "description": "المستوى الأول من الشرح: سطر واحد",
    "x-sensitivity": "confidential"
  },
  "reasoning_steps": {
    "type": "array",
    "maxItems": 30,
    "description": "المستوى الثاني: خطوات الاستدلال، ولكل خطوة مرجع واحد على الأقل",
    "x-sensitivity": "confidential",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "text_ar",
        "refs"
      ],
      "properties": {
        "text_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 1000
        },
        "refs": {
          "type": "array",
          "minItems": 1,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "kind",
              "id"
            ],
            "properties": {
              "kind": {
                "type": "string",
                "enum": [
                  "evidence_item",
                  "decision_record",
                  "claim"
                ]
              },
              "id": {
                "type": "string",
                "format": "uuid"
              }
            }
          }
        }
      }
    }
  },
  "claim_ids": {
    "type": "array",
    "items": {
      "type": "string",
      "format": "uuid"
    },
    "uniqueItems": true,
    "description": "ادعاءات المسودة (claim)",
    "x-sensitivity": "internal"
  },
  "sentences": {
    "type": "array",
    "description": "إسناد كل جملة في text_ar",
    "x-sensitivity": "internal",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "offset",
        "end_offset",
        "kind",
        "claim_ids",
        "evidence_item_ids",
        "decision_record_ids"
      ],
      "properties": {
        "offset": {
          "type": "integer",
          "minimum": 0
        },
        "end_offset": {
          "type": "integer",
          "minimum": 0
        },
        "kind": {
          "type": "string",
          "enum": [
            "judgement",
            "fact",
            "heading"
          ]
        },
        "claim_ids": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "type": "string",
            "format": "uuid"
          }
        },
        "evidence_item_ids": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "type": "string",
            "format": "uuid"
          }
        },
        "decision_record_ids": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "type": "string",
            "format": "uuid"
          }
        }
      }
    }
  },
  "flags": {
    "type": "array",
    "uniqueItems": true,
    "items": {
      "type": "string",
      "enum": [
        "evidence_changed",
        "framework_changed"
      ]
    },
    "description": "محسوبة عند القراءة: تغير دليل مُسنَد إليه، أو نُشرت نسخة إطار أحدث. المعلّمة لا تُعتمد",
    "x-sensitivity": "internal"
  },
  "invalidated": {
    "type": [
      "object",
      "null"
    ],
    "additionalProperties": false,
    "required": [
      "reason",
      "at"
    ],
    "properties": {
      "reason": {
        "const": "market_changed"
      },
      "at": {
        "type": "string",
        "format": "date-time"
      }
    },
    "description": "أبطلها تغيير سوق المستأجر (Q-285)؛ لا تُعتمد حتى تُفحص بقواعد السوق الجديد",
    "x-sensitivity": "internal"
  },
  "revision": {
    "type": "integer",
    "minimum": 1,
    "description": "يزيد بكل توليد أو تحرير؛ القرار يذكر النسخة التي قرأها المراجع",
    "x-sensitivity": "internal"
  }
}
```

**التوافق:** كلها اختيارية، فالوثائق السابقة صالحة. `gate_findings.rule_id` بلا تغيير: الرموز الجديدة TG-030 إلى TG-041 داخل النمط القائم.

## 3. `audit-event` 1.22.0 ← **1.23.0** (MINOR: توسيع `enum` الإجراء)

```json audit-actions
[
  "draft.invalidated"
]
```

يُكتب مرة لكل تغيير سوق أبطل مسودات، بالتفاصيل `{reason, drafts, from, to}`. قد يقترح بانٍ موازٍ الرقم 1.23.0 نفسه؛ الترقيم للمعماري.

## 4. README العقود

الفهرس:

```text
| [claim.schema.json](claim.schema.json) | ادعاء بأجزائه السبعة ودرجة إثباته وسجل قرارها | Drafting & Quality |
```

سجل التغيير:

```text
| `claim` | 1.0.0 | عقد جديد: سجل الادعاء بسبعة أجزاء وخمس درجات إثبات (T-111، CR-004 البند 3) | جديد |
| `draft-section` | 1.3.0 | السجل والموقف وإصدار المصفوفة ونوع المستند، ونسخة الإطار، و `summary_ar` و `reasoning_steps` و `claim_ids` و `sentences`، و `flags` و `invalidated` و `revision` (T-111) | MINOR: حقول اختيارية |
| `audit-event` | 1.23.0 | `draft.invalidated` (T-111، Q-285) | MINOR: توسيع enum |
```
