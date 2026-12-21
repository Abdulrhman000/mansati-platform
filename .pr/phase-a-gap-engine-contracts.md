# مقترحات عقود T-108 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّت `proposed_gap` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، فما اختُبر هو ما كُتب هنا.

**الحجب حتى الضم:** تشغيل محرك الفجوات وقراءته يردان 409 `contract_pending` ما دام `gap` غائباً أو `coverage-result` دون 1.1.0. إجراءات التدقيق الثلاثة لا تُكتب قبل ضمها. المحركان أنفسهما وسجلات القرار ومهمة `engines.run` لا تعتمد على شيء من هذا.

## 1. `gap` 1.0.0 (عقد جديد: `gap.schema.json`)

**السبب (DS-03.R026، DS-06.R007، CR-004 البند 1):** كل فجوة بنوعها وشدتها وسجلات مصدرها ومعرّف ثابت، ومنها الأنواع الأربعة: `undocumented_practice` و `partial_practice` و `unsupported_claim` و `existence_without_effectiveness`.

**التوافق:** عقد جديد، لا مستهلك سابق. `kpi_without_methodology` من CR-004 البند 2. الأنواع `maturity_below_target` و `capability_missing` و `risk_above_threshold` من 02 C5 محجوزة بلا منتج حتى تأتي مصادرها.

```json gap
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:gap:v1",
  "x-version": "1.0.0",
  "title": "Gap",
  "description": "فجوة حتمية بين القائم ومتطلب الإطار (C5)، يكشفها gap.detect بلا نموذج لغوي من سجلات معروفة. لا تحمل رقماً: الرقم في coverage-result.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "framework_version_id",
    "decision_record_id",
    "computed_at",
    "type",
    "severity",
    "violation",
    "obligation",
    "node_id",
    "node_code",
    "criterion_key",
    "requirement_id",
    "period",
    "subject",
    "reason",
    "intent_ar",
    "sources",
    "evidence_item_ids"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "ثابت عبر التشغيلات على نسخة الإطار نفسها: من النسخة والنوع والموضع، لا من الشدة ولا الأدلة",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "framework_version_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "decision_record_id": {
      "type": "string",
      "format": "uuid",
      "description": "سجل قرار gap.detect الذي كشفها (decision-record)",
      "x-sensitivity": "internal"
    },
    "computed_at": {
      "type": "string",
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "type": {
      "type": "string",
      "enum": [
        "missing_evidence",
        "unapproved_evidence",
        "incomplete_results_period",
        "kpi_without_baseline",
        "kpi_without_methodology",
        "undocumented_practice",
        "partial_practice",
        "unsupported_claim",
        "existence_without_effectiveness",
        "maturity_below_target",
        "capability_missing",
        "risk_above_threshold"
      ],
      "description": "الأنواع الثلاثة الأخيرة محجوزة لمصادرها (النضج والقدرات والمخاطر) ولا يُنتجها gap.detect 1.0.0",
      "x-sensitivity": "internal"
    },
    "severity": {
      "type": "string",
      "enum": [
        "high",
        "medium",
        "low"
      ],
      "x-sensitivity": "internal"
    },
    "violation": {
      "type": "boolean",
      "description": "false لفجوة على معيار إرشادي ولممارسة غير موثقة: لا تُعرض مخالفة (CR-004)",
      "x-sensitivity": "internal"
    },
    "obligation": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "mandatory",
        "advisory",
        null
      ],
      "description": "الإلزام الفعلي للبند (الغائب في الإطار mandatory)؛ null لفجوة على الإطار كله",
      "x-sensitivity": "internal"
    },
    "node_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "البند أو المعيار؛ null لفجوة على الإطار كله",
      "x-sensitivity": "internal"
    },
    "node_code": {
      "type": [
        "string",
        "null"
      ],
      "maxLength": 20,
      "pattern": "^[0-9A-Za-z.]+$",
      "x-sensitivity": "internal"
    },
    "criterion_key": {
      "type": [
        "string",
        "null"
      ],
      "maxLength": 100,
      "description": "<رمز الإطار>:<رمز المعيار>؛ مفتاح نطاق الصلاحية",
      "x-sensitivity": "internal"
    },
    "requirement_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "متطلب الدليل إن خصّت متطلباً",
      "x-sensitivity": "internal"
    },
    "period": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^\\d{4}(-(0[1-9]|1[0-2]|Q[1-4]|H[12]))?$",
      "description": "الفترة الناقصة",
      "x-sensitivity": "internal"
    },
    "subject": {
      "type": [
        "string",
        "null"
      ],
      "maxLength": 150,
      "description": "ما خصّ الفجوة غير المتطلب والفترة: sop:<رمز> أو mandate:<رمز> أو claim:<مفتاح> أو evidence:<معرّف>",
      "x-sensitivity": "internal"
    },
    "reason": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "requirements",
        "scope",
        "no_approved_evidence",
        "rejected_evidence",
        "not_improving",
        "no_results",
        "moved",
        "removed",
        null
      ],
      "description": "سبب النوع حين تكشفه أكثر من قاعدة؛ moved و removed لدليل بقي على بند ليس في النسخة المنشورة بعد نقل الأدلة (T-106-cont)",
      "x-sensitivity": "internal"
    },
    "intent_ar": {
      "type": [
        "string",
        "null"
      ],
      "maxLength": 2000,
      "description": "نية المعيار من framework-criterion 1.4.0 كما كانت عند الحساب",
      "x-sensitivity": "internal"
    },
    "sources": {
      "type": "array",
      "minItems": 1,
      "description": "السجلات التي جاءت منها الفجوة، ومنها غير المعتمد؛ ليست سنداً",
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
              "framework_node",
              "evidence_requirement",
              "results_period",
              "evidence_item",
              "kpi_series",
              "sop",
              "mandate",
              "claim",
              "organization_unit"
            ]
          },
          "ref": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100
          }
        }
      },
      "x-sensitivity": "internal"
    },
    "evidence_item_ids": {
      "type": "array",
      "items": {
        "type": "string",
        "format": "uuid"
      },
      "uniqueItems": true,
      "description": "الأدلة المعتمدة وحدها",
      "x-sensitivity": "internal"
    }
  }
}
```

**المثال الصالح** (`tests/fixtures/contracts/gap/valid/minimal.json`، يُضاف مع العقد لأن اختبار العقود يشترط تطابق المجلدين):

```json gap-example
{
  "id": "00000000-0000-4000-8000-000000000070",
  "tenant_id": "00000000-0000-4000-8000-000000000001",
  "framework_version_id": "00000000-0000-4000-8000-000000000021",
  "decision_record_id": "00000000-0000-4000-8000-000000000071",
  "computed_at": "2026-12-19T08:00:00Z",
  "type": "missing_evidence",
  "severity": "high",
  "violation": true,
  "obligation": "mandatory",
  "node_id": "00000000-0000-4000-8000-000000000022",
  "node_code": "1.1",
  "criterion_key": "FW-SYN:1.1",
  "requirement_id": "00000000-0000-4000-8000-000000000023",
  "period": null,
  "subject": null,
  "reason": null,
  "intent_ar": null,
  "sources": [
    {
      "kind": "framework_node",
      "ref": "00000000-0000-4000-8000-000000000022"
    }
  ],
  "evidence_item_ids": []
}
```

ويصير اختبار العدد في `tests/unit/test_contracts.py` (`test_nineteen_contracts_are_discovered`) عشرين، ويُضاف السطر إلى فهرس `README.md`:

```
| [gap.schema.json](gap.schema.json) | فجوة بنوعها وشدتها وسجلات مصدرها | Readiness & Gap Engine |
```

## 2. `coverage-result` 1.0.0 ← 1.1.0 (MINOR)

**السبب (Q-284):** بند بلا متطلبات أدلة «غير مقاس» (`null`) لا صفر؛ والأدلة الداعمة وسجل القرار يلزمان التتبع؛ وفجوات المعيار نفسه بلا بنود فرعية لم يكن لها مكان؛ والفترة الناقصة لا تخص متطلباً.

**التوافق:** كل وثيقة 1.0.0 صالحة في 1.1.0 (حقول اختيارية، وتوسيع أنواع، و `requirement_id` صار اختيارياً). القارئ الذي يفترض `coverage` نصاً دائماً يلزمه معالجة `null`؛ لا مستهلك في المستودع قبل هذه المهمة. `detail` يبقى ولا يُكتب.

```json coverage-result
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:coverage-result:v1",
  "x-version": "1.1.0",
  "title": "CoverageResult",
  "description": "ناتج حتمي لحساب التغطية والفجوات. المدخل نفسه (input_hash) يعطي الناتج نفسه (output_hash). engine_version و input_hash لسجل gap.detect الذي يضم لقطته تغطية coverage.weighted.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "framework_version_id",
    "engine_version",
    "computed_at",
    "input_hash",
    "output_hash",
    "criteria"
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
    "framework_version_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "engine_version": {
      "type": "string",
      "pattern": "^\\d+\\.\\d+\\.\\d+$",
      "x-sensitivity": "internal"
    },
    "computed_at": {
      "type": "string",
      "format": "date-time",
      "description": "لا يدخل في output_hash",
      "x-sensitivity": "internal"
    },
    "input_hash": {
      "type": "string",
      "pattern": "^[a-f0-9]{64}$",
      "x-sensitivity": "internal"
    },
    "output_hash": {
      "type": "string",
      "pattern": "^[a-f0-9]{64}$",
      "description": "sha256 لـ criteria كاملة بصيغة JSON قانونية، قبل قصرها على نطاق القارئ",
      "x-sensitivity": "internal"
    },
    "decision_record_id": {
      "type": "string",
      "format": "uuid",
      "description": "سجل قرار coverage.weighted الذي جاءت منه النسب (1.1.0)",
      "x-sensitivity": "internal"
    },
    "coverage": {
      "anyOf": [
        {
          "$ref": "#/$defs/ratio"
        },
        {
          "type": "null"
        }
      ],
      "description": "تغطية الإطار كله؛ null إن لم يُقس شيء أو إن كان القارئ يرى بعض المعايير وحدها (1.1.0)",
      "x-sensitivity": "internal"
    },
    "criteria": {
      "type": "array",
      "x-sensitivity": "internal",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "criterion_id",
          "coverage",
          "subcriteria"
        ],
        "properties": {
          "criterion_id": {
            "type": "string",
            "format": "uuid"
          },
          "coverage": {
            "anyOf": [
              {
                "$ref": "#/$defs/ratio"
              },
              {
                "type": "null"
              }
            ],
            "description": "null: غير مقاس (بلا متطلبات أدلة)، وليس صفراً (1.1.0)"
          },
          "subcriteria": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "subcriterion_id",
                "coverage",
                "gaps"
              ],
              "properties": {
                "subcriterion_id": {
                  "type": "string",
                  "format": "uuid"
                },
                "coverage": {
                  "anyOf": [
                    {
                      "$ref": "#/$defs/ratio"
                    },
                    {
                      "type": "null"
                    }
                  ],
                  "description": "null: غير مقاس (بلا متطلبات أدلة)، وليس صفراً (1.1.0)"
                },
                "gaps": {
                  "$ref": "#/$defs/gaps"
                },
                "evidence_item_ids": {
                  "$ref": "#/$defs/evidence"
                },
                "code": {
                  "$ref": "#/$defs/code"
                }
              }
            }
          },
          "gaps": {
            "$ref": "#/$defs/gaps"
          },
          "evidence_item_ids": {
            "$ref": "#/$defs/evidence"
          },
          "code": {
            "$ref": "#/$defs/code"
          }
        }
      }
    }
  },
  "$defs": {
    "ratio": {
      "type": "string",
      "pattern": "^(0(\\.\\d{1,4})?|1(\\.0{1,4})?)$",
      "description": "نسبة بين 0 و 1 بأربع خانات عشرية كحد أقصى، كنص"
    },
    "gaps": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "type"
        ],
        "properties": {
          "type": {
            "type": "string",
            "enum": [
              "missing_evidence",
              "unapproved_evidence",
              "incomplete_results_period",
              "kpi_without_baseline",
              "kpi_without_methodology",
              "undocumented_practice",
              "partial_practice",
              "unsupported_claim",
              "existence_without_effectiveness",
              "maturity_below_target",
              "capability_missing",
              "risk_above_threshold"
            ]
          },
          "requirement_id": {
            "type": "string",
            "format": "uuid",
            "description": "غائب في فجوة لا تخص متطلباً (1.1.0: صار اختيارياً)"
          },
          "detail": {
            "type": "string",
            "maxLength": 500,
            "description": "مثل الفترة الناقصة 2024"
          },
          "period": {
            "type": "string",
            "pattern": "^\\d{4}(-(0[1-9]|1[0-2]|Q[1-4]|H[12]))?$",
            "description": "الفترة الناقصة (1.1.0)"
          },
          "gap_id": {
            "type": "string",
            "format": "uuid",
            "description": "الفجوة في عقد gap (1.1.0)"
          }
        }
      }
    },
    "evidence": {
      "type": "array",
      "items": {
        "type": "string",
        "format": "uuid"
      },
      "description": "الأدلة المعتمدة وحدها (1.1.0)"
    },
    "code": {
      "type": "string",
      "maxLength": 20,
      "pattern": "^[0-9A-Za-z.]+$",
      "description": "رمز البند (1.1.0)"
    }
  }
}
```

## 3. `audit-event` 1.21.0 ← 1.22.0 (MINOR: توسيع enum)

إضافة ثلاث قيم إلى `action.enum` بعد `"engine.decision_recorded"`:

```json audit-actions
["gap.detected", "gap.practice_linked", "gap.practice_unlinked"]
```

| الإجراء | `resource` | `details` |
|---|---|---|
| `gap.detected` | `gap` ومعرّف التشغيل | `framework_id`، وعدد الفجوات، وعددها لكل نوع، ومعرّفا سجلي القرار |
| `gap.practice_linked` و `gap.practice_unlinked` | `gap` ومفتاح الممارسة (`sop:<رمز>` أو `mandate:<رمز>`) | `framework_id` ورمز البند |

الفاعل إنسان دائماً (`user`)، ولا بيانات شخصية ولا نص من الأدلة.

## أسطر سجل التغييرات المقترحة في `README.md`

```
| `gap` | 1.0.0 | فجوة حتمية بنوعها وشدتها وسجلات مصدرها ومعرّف ثابت، ومنها الأنواع الأربعة في CR-004 (T-108) | عقد جديد |
| `coverage-result` | 1.1.0 | `null` لغير المقاس، و `decision_record_id` و `coverage` الكلية، و `code` و `evidence_item_ids` و `gaps` للمعيار، و `gap_id` و `period` للفجوة، و `requirement_id` اختياري، وأنواع الفجوات كعقد `gap` (T-108، Q-284) | MINOR: حقول اختيارية وتوسيع |
| `audit-event` | 1.22.0 | `gap.detected`، و `gap.practice_linked`، و `gap.practice_unlinked` (T-108) | MINOR: توسيع enum |
```

## لا تغيير في غيره

- **`decision-record`:** `gap.detect` و `coverage.weighted` يوافقان نمط `engine_id`، و `triggered_by` يضم `event`.
- **`domain-event`:** لا حدث جديد؛ المشترك على `framework.published` القائم.
- **`kpi-series` 1.1.0:** العقد يضم `methodology`، لكن سجل الأدلة (C4) لا يحفظه بعد؛ انظر أسئلة الـ PR.
