# مقترح عقود T-426: `artifact` 1.0.0 و `audit-event` 1.60.0

المقترح للمعماري؛ لا تعديل مني على `docs/architecture/03-data-contracts/`. الكتلتان أدناه هما ما تختبره
`tests/proposed_contracts.py` نفسه. وقبل الضم يرد `GET /artifacts/{id}` و `/versions` بـ 409
`contract_pending`، وخطوة تكتب مخرجاً تفشل بالرمز نفسه.

عقد واحد يكفي: قائمة النسخ عناصرها `$defs.version` من العقد نفسه.

## 1. `artifact` 1.0.0 (جديد)

السبب: للمسودة والتقرير شكلان خاصان، ولا شكل لنتيجة وكيل بنسخ.

```json artifact
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:artifact:v1",
  "x-version": "1.0.0",
  "title": "Artifact",
  "description": "مخرج تشغيل بنسخة من نسخه (السياق 27، T-426): كتل بمعرّفات ثابتة، بلا أي صيغة ملف. النسخة لا تتغير بعد كتابتها، والرجوع نسخة جديدة. العقد يُجرَّب على قالب عرض (X-05) قبل تثبيته.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "project_id",
    "task_id",
    "run_kind",
    "latest_version",
    "version",
    "blocks",
    "dropped"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف المخرج، واحد لكل نسخه",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "description": "الجهة",
      "x-sensitivity": "internal"
    },
    "project_id": {
      "type": "string",
      "format": "uuid",
      "description": "المشروع",
      "x-sensitivity": "internal"
    },
    "task_id": {
      "type": "string",
      "format": "uuid",
      "description": "المهمة",
      "x-sensitivity": "internal"
    },
    "run_kind": {
      "type": "string",
      "enum": [
        "trial"
      ],
      "description": "نوع التشغيل، من القاعدة. لا نوع إلا trial حتى T-422",
      "x-sensitivity": "internal"
    },
    "latest_version": {
      "type": "integer",
      "minimum": 1,
      "description": "رقم أحدث نسخة",
      "x-sensitivity": "internal"
    },
    "version": {
      "$ref": "#/$defs/version",
      "description": "النسخة المعروضة",
      "x-sensitivity": "confidential"
    },
    "blocks": {
      "type": "array",
      "minItems": 1,
      "maxItems": 1000,
      "items": {
        "$ref": "#/$defs/block"
      },
      "description": "كتل النسخة بترتيبها",
      "x-sensitivity": "confidential"
    },
    "dropped": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "id",
          "type",
          "sha256"
        ],
        "properties": {
          "id": {
            "type": "string",
            "format": "uuid"
          },
          "type": {
            "type": "string",
            "enum": [
              "paragraph",
              "table",
              "finding",
              "gap"
            ]
          },
          "sha256": {
            "type": "string",
            "pattern": "^[0-9a-f]{64}$"
          }
        }
      },
      "description": "كتل كانت في النسخة السابقة وخرجت من هذه، ببصمتها هناك",
      "x-sensitivity": "internal"
    }
  },
  "$defs": {
    "version": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "number",
        "status",
        "title",
        "sha256",
        "run_id",
        "step_id",
        "restored_from",
        "created_at",
        "changes"
      ],
      "properties": {
        "id": {
          "type": "string",
          "format": "uuid"
        },
        "number": {
          "type": "integer",
          "minimum": 1
        },
        "status": {
          "type": "string",
          "enum": [
            "draft"
          ],
          "description": "مخرج التجربة لا يُعتمد، فلا قيمة أخرى قبل النوع الرسمي"
        },
        "title": {
          "type": "string",
          "minLength": 1,
          "maxLength": 300
        },
        "sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$",
          "description": "بصمة العنوان والكتل بترتيبها"
        },
        "run_id": {
          "type": "string",
          "format": "uuid",
          "description": "التشغيل الذي كتب هذه النسخة"
        },
        "step_id": {
          "type": "string",
          "format": "uuid"
        },
        "restored_from": {
          "type": [
            "integer",
            "null"
          ],
          "minimum": 1,
          "description": "رقم النسخة التي أُعيد محتواها"
        },
        "created_at": {
          "type": "string",
          "format": "date-time"
        },
        "changes": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "new",
            "changed",
            "unchanged",
            "dropped"
          ],
          "properties": {
            "new": {
              "type": "integer",
              "minimum": 0
            },
            "changed": {
              "type": "integer",
              "minimum": 0
            },
            "unchanged": {
              "type": "integer",
              "minimum": 0
            },
            "dropped": {
              "type": "integer",
              "minimum": 0
            }
          },
          "description": "عدد الكتل بحالها منذ النسخة السابقة"
        }
      },
      "description": "نسخة بلا كتلها. وهي عنصر قائمة GET /artifacts/{id}/versions"
    },
    "block": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "sha256",
        "change",
        "content"
      ],
      "properties": {
        "id": {
          "type": "string",
          "format": "uuid",
          "description": "ثابت بين النسخ، ونوع الكتلة ثابت معه"
        },
        "type": {
          "type": "string",
          "enum": [
            "paragraph",
            "table",
            "finding",
            "gap"
          ]
        },
        "sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$",
          "description": "بصمة النوع والمحتوى"
        },
        "change": {
          "type": "string",
          "enum": [
            "new",
            "changed",
            "unchanged"
          ],
          "description": "منذ النسخة السابقة، تحسبه القاعدة"
        },
        "content": {
          "type": "object"
        }
      },
      "allOf": [
        {
          "if": {
            "properties": {
              "type": {
                "const": "paragraph"
              }
            }
          },
          "then": {
            "properties": {
              "content": {
                "$ref": "#/$defs/paragraph"
              }
            }
          }
        },
        {
          "if": {
            "properties": {
              "type": {
                "const": "table"
              }
            }
          },
          "then": {
            "properties": {
              "content": {
                "$ref": "#/$defs/table"
              }
            }
          }
        },
        {
          "if": {
            "properties": {
              "type": {
                "const": "finding"
              }
            }
          },
          "then": {
            "properties": {
              "content": {
                "$ref": "#/$defs/finding"
              }
            }
          }
        },
        {
          "if": {
            "properties": {
              "type": {
                "const": "gap"
              }
            }
          },
          "then": {
            "properties": {
              "content": {
                "$ref": "#/$defs/gap"
              }
            }
          }
        }
      ]
    },
    "paragraph": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "text",
        "numbers"
      ],
      "properties": {
        "text": {
          "type": "string",
          "minLength": 1,
          "maxLength": 20000
        },
        "numbers": {
          "type": "array",
          "maxItems": 200,
          "items": {
            "$ref": "#/$defs/number"
          }
        }
      }
    },
    "table": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "caption",
        "columns",
        "rows"
      ],
      "properties": {
        "caption": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 500
        },
        "columns": {
          "type": "array",
          "minItems": 1,
          "maxItems": 50,
          "items": {
            "type": "string",
            "minLength": 1,
            "maxLength": 300
          }
        },
        "rows": {
          "type": "array",
          "maxItems": 2000,
          "items": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "text",
                "source"
              ],
              "properties": {
                "text": {
                  "type": "string",
                  "minLength": 0,
                  "maxLength": 2000
                },
                "source": {
                  "anyOf": [
                    {
                      "$ref": "#/$defs/source"
                    },
                    {
                      "type": "null"
                    }
                  ],
                  "description": "سجل القرار أو المصدر الذي جاء منه الرقم"
                }
              }
            }
          },
          "description": "خلايا كل صف بعدد الأعمدة"
        }
      }
    },
    "finding": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "subject",
        "text",
        "status",
        "basis",
        "sources",
        "numbers"
      ],
      "properties": {
        "subject": {
          "type": "string",
          "minLength": 1,
          "maxLength": 500,
          "description": "ما يقع عليه الحكم"
        },
        "text": {
          "type": "string",
          "minLength": 1,
          "maxLength": 4000,
          "description": "الحكم"
        },
        "status": {
          "type": "string",
          "enum": [
            "met",
            "partial",
            "not_met",
            "insufficient"
          ],
          "description": "insufficient: ما قُرئ لا يكفي للحكم"
        },
        "basis": {
          "type": "string",
          "enum": [
            "source",
            "assumption",
            "missing_evidence"
          ],
          "description": "سند الحكم: مصادر مذكورة، أو افتراض معلن، أو دليل غائب"
        },
        "sources": {
          "type": "array",
          "maxItems": 100,
          "items": {
            "$ref": "#/$defs/source"
          }
        },
        "numbers": {
          "type": "array",
          "maxItems": 200,
          "items": {
            "$ref": "#/$defs/number"
          }
        }
      },
      "if": {
        "properties": {
          "basis": {
            "const": "source"
          }
        }
      },
      "then": {
        "properties": {
          "sources": {
            "minItems": 1
          }
        }
      },
      "else": {
        "properties": {
          "sources": {
            "maxItems": 0
          }
        }
      }
    },
    "gap": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "subject",
        "text",
        "numbers"
      ],
      "properties": {
        "subject": {
          "type": "string",
          "minLength": 1,
          "maxLength": 500,
          "description": "ما فيه النقص"
        },
        "text": {
          "type": "string",
          "minLength": 1,
          "maxLength": 4000,
          "description": "ما غاب"
        },
        "numbers": {
          "type": "array",
          "maxItems": 200,
          "items": {
            "$ref": "#/$defs/number"
          }
        }
      }
    },
    "number": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "number_text",
        "offset",
        "source"
      ],
      "properties": {
        "number_text": {
          "type": "string",
          "minLength": 1,
          "maxLength": 50
        },
        "offset": {
          "type": "integer",
          "minimum": 0,
          "description": "موضعه في text بالحروف"
        },
        "source": {
          "$ref": "#/$defs/source"
        }
      },
      "description": "رقم محسوب أو منقول في نص الكتلة، وما جاء منه. الاسمان كما في citations من draft-section"
    },
    "source": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "type",
        "id",
        "sha256",
        "place"
      ],
      "properties": {
        "type": {
          "type": "string",
          "pattern": "^[a-z][a-z0-9_]{0,40}$"
        },
        "id": {
          "type": "string",
          "format": "uuid"
        },
        "sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$"
        },
        "place": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 500,
          "description": "الموضع داخل المصدر"
        }
      },
      "description": "مرجع سجل ببصمته كمراجع run-step، وموضع فيه. حكم له ادعاء في السجل يذكره بـ claim، ورقم محرك بـ decision_record"
    }
  }
}
```

### ما أتوقع أن يتغير

| الجزء | لماذا |
|---|---|
| `source.place` | نص حر اليوم. T-446 يفتح المقطع، فيحتاج موضعاً تقرؤه الآلة |
| `finding.status` | أربع قيم اخترتها `[افتراض]`. معايير T-439 هي التي تثبتها |
| أنواع الكتل | قالب العرض (X-05) قد يحتاج مؤشراً بارزاً أو رسماً أو مستوى عنوان |
| `table` | خلايا نصية بلا نوع ولا وحدة ولا دمج؛ والرسم من جدول يحتاج قيمة رقمية |
| `run_kind` و `version.status` | قيمة واحدة لكل منهما، وتوسيعهما مع T-422 ثم الاعتماد الرسمي |

المعرّف والبصمة وحال الكتلة ومبدأ «مصدر أو وسم» لا أتوقع تغييرها.

## 2. `audit-event` 1.60.0: إجراء واحد

على مورد `artifact`. التفاصيل معرّفات التشغيل والمهمة والخطوة، ورقم النسخة ونوع التشغيل، وأعداد الكتل بحالها والأحكام بسندها. بلا عنوان ولا نص ولا موضع في مصدر.

```json audit-actions
[
  "artifact.version_written"
]
```

## الأمثلة

`tests/fixtures/proposed_contracts/artifact/valid` و `invalid`، وتُنقل عند الضم إلى `tests/fixtures/contracts/artifact`. وأسباب الرفض لـ `INVALID_EXPECTED` في `tests/unit/test_artifact_contract.py`.

## التوافق

العقد جديد، وتوسيع `action` MINOR كسوابقه. تصير العقود 39 عند الضم، فيتغير العدد في `tests/unit/test_contracts.py`. والرقم 1.59.0 لمهمة موازية.

## أسطر سجل التغيير في README العقود

| العقد | الإصدار | التغيير | التوافق |
|---|---|---|---|
| `artifact` | 1.0.0 | عقد جديد: مخرج تشغيل بنسخه وكتله، ولكل حكم مصدر أو وسم (السياق 27، T-426) | جديد |
| `audit-event` | 1.60.0 | `artifact.version_written` (T-426) | MINOR: توسيع enum |
