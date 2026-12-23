# مقترح عقود T-208 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `maturity_contracts` في `tests/proposed_contracts.py` يقرأ الكتل من هذا الملف نفسه، و `without_maturity_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** كل مسارات بوابة النضج تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا تكتب شيئاً، ولا يُرفع تنبيه عن مسار زال. وتشغيل المهارات باسم وكيل يُسجَّل في `advisor.skill_runs` من الآن، فلا تضيع سجلاته.

## 1. `audit-event` 1.42.0

**السبب:** السياسة والتفويض وقرار كل موافق والاقتراحات وقراراتها كتابات تُدقَّق (C24، A15).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "maturity.policy_saved",
  "maturity.policy_approved",
  "maturity.delegation_recorded",
  "maturity.promotion_reviewed",
  "maturity.notice_raised",
  "maturity.notice_decided",
  "maturity.write_rejected"
]
```

`details` معرّفات ورموز وتواريخ وبصمات، بلا نص الأسباب ولا المرجع ولا فئة العمليات. والدرجة والترقية والتخفيض والإيقاف بالأحداث القائمة: `agent.maturity_scored` و `agent.promotion_requested` و `agent.promotion_approved` و `agent.promotion_rejected` و `agent.demotion_approved` و `agent.suspended`.

## 2. `maturity-scorecard` 2.0.0

**السبب:** الإصدار 1.0.0 يلزم كل بعد رقماً، فلا يحمل بعداً غير مقيس إلا بصفر مختلق. و 2.0.0 يحمل القيمة أو `null` بسببها، ومعرّفات سجلات كل رقم، ونسخة السياسة المعتمدة، والبصمتين.

**التوافق:** MAJOR. لا كود يستهلك 1.0.0؛ يستهلكه اختبار العقود وحده بعينات `tests/fixtures/contracts/maturity-scorecard/`، وتُستبدل عند الضم كما في البند 3.

```json maturity-scorecard
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:maturity-scorecard:v2",
  "x-version": "2.0.0",
  "title": "MaturityScorecard",
  "description": "درجة نضج الوكيل من سجلاته (C24، D01 P-13). تُحسب حتمياً بسياسة معتمدة. الدرجة وحدها لا تُرقّي: الترقية تتطلب أيضاً اعتماداً بشرياً صريحاً (A15).",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "agent_id",
    "card_no",
    "window_start",
    "window_end",
    "dimensions",
    "policy_version",
    "maturity_score",
    "eligible_level",
    "missing",
    "below_safety",
    "decision_record_id",
    "input_hash",
    "output_hash",
    "computed_at"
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
    "agent_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "card_no": {
      "type": "integer",
      "minimum": 1,
      "description": "رقم الدرجة لهذا الوكيل؛ الأحدث أكبرها",
      "x-sensitivity": "internal"
    },
    "window_start": {
      "type": "string",
      "format": "date",
      "x-sensitivity": "internal"
    },
    "window_end": {
      "type": "string",
      "format": "date",
      "x-sensitivity": "internal"
    },
    "dimensions": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "accuracy",
        "compliance",
        "impact",
        "efficiency",
        "stability"
      ],
      "description": "الأبعاد الخمسة، كل منها 0 إلى 100 أو غير مقيس بسببه",
      "x-sensitivity": "internal",
      "properties": {
        "accuracy": {
          "$ref": "#/$defs/dimension"
        },
        "compliance": {
          "$ref": "#/$defs/dimension"
        },
        "impact": {
          "$ref": "#/$defs/dimension"
        },
        "efficiency": {
          "$ref": "#/$defs/dimension"
        },
        "stability": {
          "$ref": "#/$defs/dimension"
        }
      }
    },
    "policy_version": {
      "type": "integer",
      "minimum": 1,
      "description": "نسخة الأوزان والعتبات المعتمدة",
      "x-sensitivity": "internal"
    },
    "maturity_score": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^(100\\.00|[0-9]{1,2}\\.[0-9]{2})$",
      "description": "null ما دام بعد موزون غير مقيس",
      "x-sensitivity": "internal"
    },
    "eligible_level": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "L0",
        "L1",
        "L2",
        "L3",
        "L4",
        null
      ],
      "description": "أعلى مستوى تسمح به الدرجة؛ ليس قرار ترقية",
      "x-sensitivity": "internal"
    },
    "missing": {
      "type": "array",
      "uniqueItems": true,
      "items": {
        "type": "string",
        "enum": [
          "accuracy",
          "compliance",
          "impact",
          "efficiency",
          "stability"
        ]
      },
      "description": "الأبعاد الموزونة غير المقيسة",
      "x-sensitivity": "internal"
    },
    "below_safety": {
      "type": "boolean",
      "description": "الدرجة تحت عتبة أمان المستوى الحالي: اقتراح للمشرف لا تنفيذ",
      "x-sensitivity": "internal"
    },
    "decision_record_id": {
      "type": "string",
      "format": "uuid",
      "description": "سجل القرار الحتمي (decision-record، S4)",
      "x-sensitivity": "internal"
    },
    "input_hash": {
      "type": "string",
      "pattern": "^[0-9a-f]{64}$",
      "x-sensitivity": "internal"
    },
    "output_hash": {
      "type": "string",
      "pattern": "^[0-9a-f]{64}$",
      "x-sensitivity": "internal"
    },
    "computed_at": {
      "type": "string",
      "format": "date-time",
      "x-sensitivity": "internal"
    }
  },
  "$defs": {
    "dimension": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "value",
        "weight",
        "reason",
        "record_ids"
      ],
      "oneOf": [
        {
          "properties": {
            "value": {
              "type": "string"
            },
            "reason": {
              "type": "null"
            }
          }
        },
        {
          "properties": {
            "value": {
              "type": "null"
            },
            "reason": {
              "type": "string"
            }
          }
        }
      ],
      "properties": {
        "value": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^(100\\.00|[0-9]{1,2}\\.[0-9]{2})$",
          "x-sensitivity": "internal"
        },
        "weight": {
          "type": "string",
          "pattern": "^(100\\.00|[0-9]{1,2}\\.[0-9]{2})$",
          "x-sensitivity": "internal"
        },
        "reason": {
          "type": [
            "string",
            "null"
          ],
          "enum": [
            "too_few_reviews",
            "too_few_runs",
            "not_linked",
            null
          ],
          "x-sensitivity": "internal"
        },
        "record_ids": {
          "type": "array",
          "items": {
            "type": "string",
            "format": "uuid"
          },
          "description": "السجلات التي حُسب منها الرقم",
          "x-sensitivity": "internal"
        }
      }
    }
  }
}
```

## 3. عينات العقد عند الضم

`valid/minimal.json`:

```json scorecard-sample
{
  "id": "0d9c4a7e-1c1b-4d39-8a71-3f0e5b6c7d8e",
  "tenant_id": "6a8f1f0e-55a5-4c4e-9d0a-1b2c3d4e5f60",
  "agent_id": "9e2d7c4b-3a21-4f5e-8b6a-7c8d9e0f1a2b",
  "card_no": 1,
  "window_start": "2026-07-01",
  "window_end": "2026-09-28",
  "dimensions": {
    "accuracy": {
      "value": "90.00",
      "weight": "30.00",
      "reason": null,
      "record_ids": [
        "2b1f0c52-7a3e-4a1d-9a55-0c6f1d2e3a4b"
      ]
    },
    "compliance": {
      "value": "100.00",
      "weight": "25.00",
      "reason": null,
      "record_ids": [
        "2b1f0c52-7a3e-4a1d-9a55-0c6f1d2e3a4b"
      ]
    },
    "impact": {
      "value": null,
      "weight": "20.00",
      "reason": "not_linked",
      "record_ids": []
    },
    "efficiency": {
      "value": null,
      "weight": "10.00",
      "reason": "not_linked",
      "record_ids": []
    },
    "stability": {
      "value": null,
      "weight": "15.00",
      "reason": "too_few_reviews",
      "record_ids": [
        "2b1f0c52-7a3e-4a1d-9a55-0c6f1d2e3a4b"
      ]
    }
  },
  "policy_version": 1,
  "maturity_score": null,
  "eligible_level": null,
  "missing": [
    "impact",
    "efficiency",
    "stability"
  ],
  "below_safety": false,
  "decision_record_id": "4c5d6e7f-8091-4a2b-b3c4-d5e6f7081920",
  "input_hash": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "output_hash": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "computed_at": "2026-09-28T09:00:00Z"
}
```

`invalid/missing-dimension.json`: العينة بلا `dimensions.stability`. و `invalid/dimension-out-of-range.json`: العينة وفيها `dimensions.stability.value` = `"100.01"` و `reason` = `null`. وسطرا `tests/unit/test_contracts.py`:

- `"maturity-scorecard/missing-dimension": ("required", "stability")` كما هو.
- `"maturity-scorecard/dimension-out-of-range": ("pattern", "100.01")`.

## 4. سطرا سجل التغييرات في `README.md`

| `audit-event` | 1.42.0 | `maturity.policy_saved` و `maturity.policy_approved` و `maturity.delegation_recorded` و `maturity.promotion_reviewed` و `maturity.notice_raised` و `maturity.notice_decided` و `maturity.write_rejected` (T-208) | MINOR: توسيع enum |

| `maturity-scorecard` | 2.0.0 | بعد غير مقيس بسببه لا بصفر، وسجلات كل رقم، ونسخة السياسة، والبصمتان (T-208) | MAJOR: الأبعاد كائنات، و `weights_version` صار `policy_version` |
