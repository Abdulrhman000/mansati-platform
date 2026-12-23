# مقترح عقود T-204 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `spec_contracts` في `tests/proposed_contracts.py` يقرأ الكتل من هذا الملف نفسه، و `without_spec_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** إنشاء مسودة من مسار تحويل يعيد 409 `contract_pending` بعد فحص الصلاحية ولا يكتب شيئاً. وبقية المصنع تعمل كما هي.

## 1. عقد جديد: `agent-spec-draft` 1.0.0 (الملف `agent-spec-draft.schema.json`)

**السبب:** حقول المواصفة ومصدر كل منها وما ينقصها وحالتها الآن (C25 الخطوة 4، DS-04.R006).

```json agent-spec-draft
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:agent-spec-draft:v1",
  "x-version": "1.0.0",
  "title": "AgentSpecDraft",
  "description": "مواصفة وكيل من مسار تحويل معتمد (C25 الخطوة 4، ZB-8): كل حقل بمصدره المسجل أو بكاتبه أو ناقص. تدخل خط المصنع مسودةً، ولا نشر منها إلا بفحوصه وموافقاته.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "decision_id",
    "decision_record_id",
    "procedure_id",
    "baseline_version",
    "step_no",
    "status",
    "stale_reasons",
    "missing",
    "fields"
  ],
  "properties": {
    "decision_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "decision_record_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "procedure_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "baseline_version": {
      "type": "integer",
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "step_no": {
      "type": "integer",
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "current",
        "stale"
      ],
      "description": "تُحسب عند القراءة؛ stale توقف التقديم والموافقة والنشر",
      "x-sensitivity": "internal"
    },
    "stale_reasons": {
      "type": "array",
      "maxItems": 4,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "code",
          "message_ar"
        ],
        "properties": {
          "code": {
            "type": "string",
            "enum": [
              "path_replaced",
              "path_not_approved",
              "baseline_superseded",
              "positions_changed"
            ]
          },
          "message_ar": {
            "type": "string",
            "minLength": 1,
            "maxLength": 500
          }
        }
      },
      "x-sensitivity": "internal"
    },
    "missing": {
      "type": "array",
      "uniqueItems": true,
      "items": {
        "type": "string",
        "enum": [
          "goal",
          "scope",
          "inputs",
          "outputs",
          "success_indicators",
          "skills",
          "unit",
          "decision_limits",
          "supervisor",
          "escalation"
        ]
      },
      "description": "الحقول الناقصة والشاغرة",
      "x-sensitivity": "internal"
    },
    "fields": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "goal",
        "scope",
        "inputs",
        "outputs",
        "success_indicators",
        "skills",
        "unit",
        "decision_limits",
        "supervisor",
        "escalation"
      ],
      "properties": {
        "goal": {
          "$ref": "#/$defs/field"
        },
        "scope": {
          "$ref": "#/$defs/field"
        },
        "inputs": {
          "$ref": "#/$defs/field"
        },
        "outputs": {
          "$ref": "#/$defs/field"
        },
        "success_indicators": {
          "$ref": "#/$defs/field"
        },
        "skills": {
          "$ref": "#/$defs/field"
        },
        "unit": {
          "$ref": "#/$defs/field"
        },
        "decision_limits": {
          "$ref": "#/$defs/field"
        },
        "supervisor": {
          "$ref": "#/$defs/field"
        },
        "escalation": {
          "$ref": "#/$defs/field"
        }
      },
      "x-sensitivity": "internal"
    }
  },
  "$defs": {
    "field": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "title_ar",
        "state",
        "items",
        "sources",
        "position",
        "entered_by",
        "entered_at"
      ],
      "properties": {
        "title_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 100
        },
        "state": {
          "type": "string",
          "enum": [
            "recorded",
            "entered",
            "vacant",
            "missing"
          ],
          "description": "مسجل بمصدره، أو كتبه إنسان، أو وظيفة شاغرة، أو ناقص"
        },
        "items": {
          "type": "array",
          "maxItems": 500,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "text_ar",
              "basis"
            ],
            "properties": {
              "text_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 2000
              },
              "basis": {
                "type": "string",
                "enum": [
                  "recorded",
                  "entered"
                ]
              }
            }
          }
        },
        "sources": {
          "type": "array",
          "maxItems": 10,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "kind",
              "ref"
            ],
            "properties": {
              "kind": {
                "type": "string",
                "enum": [
                  "baseline_step",
                  "decision_record",
                  "raci_accountable",
                  "reporting_line",
                  "position_link"
                ]
              },
              "ref": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200
              }
            }
          }
        },
        "position": {
          "type": [
            "object",
            "null"
          ],
          "additionalProperties": false,
          "required": [
            "id",
            "link_id"
          ],
          "properties": {
            "id": {
              "type": "string",
              "format": "uuid"
            },
            "link_id": {
              "type": [
                "string",
                "null"
              ],
              "format": "uuid"
            }
          },
          "description": "للمشرف ونقطة التصعيد؛ link_id فارغ: شاغرة"
        },
        "entered_by": {
          "type": [
            "string",
            "null"
          ],
          "format": "uuid"
        },
        "entered_at": {
          "type": [
            "string",
            "null"
          ],
          "format": "date-time"
        }
      }
    }
  }
}
```

## 2. `agent-team-plan` 1.2.0

**السبب:** المسودة من مسار تحويل تدخل خط المصنع نفسه، ويظهر منها مصدرها.

**التوافق:** MINOR، توسيع `enum` وحقل اختياري؛ الخطط السابقة صالحة.

تُضاف إلى `properties.source.enum`:

```json plan-sources
["agent_spec"]
```

وتُضاف إلى `code` في `invocation_reason` لأعضاء `members`:

```json plan-reasons
["approved_handoff"]
```

ويُضاف الحقل الاختياري `spec` (لا يدخل `required`، ويغيب عن المصدرين الآخرين):

```json plan-spec
{
  "$ref": "urn:mansati:contracts:agent-spec-draft:v1",
  "description": "مع source = agent_spec وحده",
  "x-sensitivity": "internal"
}
```

## 3. `audit-event`: لا تغيير

الكتابتان بالحدثين القائمين `studio.build_created` و `studio.build_updated`، وتحمل `details` معهما: `decision_id` و `decision_record_id` و `procedure_id` و `baseline_version` و `step_no` و `missing` (أسماء حقول)، ومع التعديل `spec_fields` (أسماء ما عُدّل). لا نص ولا اسم. فالرقم 1.42.0 المخصص لم يُستعمل، ولا رقم حزمة السياسات 1.34.0.

## 4. أسطر `README.md`

| `agent-spec-draft` | 1.0.0 | عقد جديد: مواصفة وكيل من مسار تحويل معتمد، بمصدر كل حقل ونواقصه وقِدمها (T-204) | جديد |
| `agent-team-plan` | 1.2.0 | `source` يقبل `agent_spec`، و `approved_handoff` في سبب الاستدعاء، و `spec` اختياري (T-204) | MINOR: حقل اختياري وتوسيع enum |
