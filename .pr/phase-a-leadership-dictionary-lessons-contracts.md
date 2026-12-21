# مقترحات عقود T-103 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّت `proposed_knowledge` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، فما اختُبر هو ما كُتب هنا.

**الحجب حتى الضم:** كل عملية على نوع تردّ 409 `contract_pending` ما لم يكن عقده وإجراءا تدقيقه موجودين (لا اعتماد بلا تدقيق). مطابقة الحقائق (`POST /org/reconciliation`) لا تتأثر: القاموس فارغ حتى الضم، فالنتيجة كما كانت.

**عند الضم أيضاً (خارج المسار المحمي):** `tests/unit/test_contracts.py` يعدّ العقود (21 ← 24).

## 1. `lexicon-entry` 1.0.0 (عقد جديد: `lexicon-entry.schema.json`)

**السبب (DS-05.R005، G-12):** مصطلح معتمد بتعريفه ومرادفاته لكل مستأجر. **التوافق:** عقد جديد، لا مستهلك سابق.

```json lexicon-entry
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:lexicon-entry:v1",
  "x-version": "1.0.0",
  "title": "LexiconEntry",
  "description": "مدخل القاموس المؤسسي للمستأجر (C2، T-103؛ DS-05.R005، G-12): مصطلح معتمد بتعريفه ومرادفاته المكتوبة صراحة. لا مرادف مستنتج.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "entry_id",
    "version",
    "status",
    "created_at",
    "decided_at",
    "closed_at",
    "reason_ar",
    "term_ar",
    "definition_ar",
    "synonyms_ar"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف النسخة",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "entry_id": {
      "type": "string",
      "format": "uuid",
      "description": "ثابت عبر نسخ المدخل",
      "x-sensitivity": "internal"
    },
    "version": {
      "type": "integer",
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "approved",
        "rejected",
        "superseded",
        "retired"
      ],
      "description": "لا يسري إلا approved، باعتماد إنسان غير محرر النسخة",
      "x-sensitivity": "internal"
    },
    "created_at": {
      "type": "string",
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "decided_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "closed_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "reason_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 2000,
      "description": "سبب الرفض أو السحب",
      "x-sensitivity": "internal"
    },
    "term_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "x-sensitivity": "internal"
    },
    "definition_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "x-sensitivity": "internal"
    },
    "synonyms_ar": {
      "type": "array",
      "maxItems": 50,
      "items": {
        "type": "string",
        "minLength": 1,
        "maxLength": 200
      },
      "uniqueItems": true,
      "x-sensitivity": "internal"
    }
  },
  "allOf": [
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "approved",
              "rejected",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "decided_at": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "rejected",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "reason_ar": {
            "type": "string"
          }
        }
      }
    }
  ]
}
```

## 2. `lesson` 1.0.0 (عقد جديد: `lesson.schema.json`)

**السبب (DS-02.R007، X-19):** درس بأسبابه ومصدره، وتنبيه التشابه يُبنى منه. النصوص `confidential`: فيها أسباب تعثر وملاحظات مقيمين. **التوافق:** عقد جديد، لا مستهلك سابق.

```json lesson
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:lesson:v1",
  "x-version": "1.0.0",
  "title": "Lesson",
  "description": "درس مستفاد (C2، T-103؛ DS-02.R007، X-19): مبادرة سابقة بنتيجتها، أو ملاحظة مقيم، أو عدم مطابقة في الأيزو، بأسبابها ومصدرها.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "entry_id",
    "version",
    "status",
    "created_at",
    "decided_at",
    "closed_at",
    "reason_ar",
    "lesson_kind",
    "outcome",
    "title_ar",
    "description_ar",
    "reasons_ar",
    "recommendation_ar",
    "period",
    "source_ar",
    "source_evidence_item_id",
    "unit_id"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف النسخة",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "entry_id": {
      "type": "string",
      "format": "uuid",
      "description": "ثابت عبر نسخ الدرس",
      "x-sensitivity": "internal"
    },
    "version": {
      "type": "integer",
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "approved",
        "rejected",
        "superseded",
        "retired"
      ],
      "description": "لا يسري إلا approved، باعتماد إنسان غير محرر النسخة",
      "x-sensitivity": "internal"
    },
    "created_at": {
      "type": "string",
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "decided_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "closed_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "reason_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 2000,
      "description": "سبب الرفض أو السحب",
      "x-sensitivity": "confidential"
    },
    "lesson_kind": {
      "type": "string",
      "enum": [
        "initiative",
        "assessor_note",
        "iso_nonconformity"
      ],
      "x-sensitivity": "internal"
    },
    "outcome": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "succeeded",
        "stalled",
        null
      ],
      "description": "للمبادرة وحدها، وإلزامية لها",
      "x-sensitivity": "internal"
    },
    "title_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "x-sensitivity": "confidential"
    },
    "description_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "x-sensitivity": "confidential"
    },
    "reasons_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000,
      "x-sensitivity": "confidential"
    },
    "recommendation_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 2000,
      "x-sensitivity": "confidential"
    },
    "period": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^\\d{4}(-(Q[1-4]|H[12]|0[1-9]|1[0-2]))?$",
      "x-sensitivity": "internal"
    },
    "source_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "description": "مصدر الدرس كما يذكره مسجله؛ يُعرض مع التنبيه",
      "x-sensitivity": "confidential"
    },
    "source_evidence_item_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "دليل المصدر إن وُجد؛ معتمد عند اعتماد الدرس",
      "x-sensitivity": "internal"
    },
    "unit_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "x-sensitivity": "internal"
    }
  },
  "allOf": [
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "approved",
              "rejected",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "decided_at": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "rejected",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "reason_ar": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "lesson_kind": {
            "const": "initiative"
          }
        }
      },
      "then": {
        "properties": {
          "outcome": {
            "type": "string"
          }
        }
      },
      "else": {
        "properties": {
          "outcome": {
            "type": "null"
          }
        }
      }
    }
  ]
}
```

## 3. `executive-persona` 1.0.0 (عقد جديد: `executive-persona.schema.json`)

**السبب (DS-05.R005، G-12):** تفضيلات صريحة لقيادي. `preferences` و `reason_ar` موسومان `personal`، والحجب يقرأ الوسم من العقد. **التوافق:** عقد جديد، لا مستهلك سابق.

```json executive-persona
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:executive-persona:v1",
  "x-version": "1.0.0",
  "title": "ExecutivePersona",
  "description": "الملف القيادي (C2، T-103؛ DS-05.R005، G-12): تفضيلات قراءة صريحة لشخص في الرسم المؤسسي، وافق عليها صاحبها أو مكتبه. لا استنتاج: null تعني «لم يُذكر».",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "entry_id",
    "version",
    "status",
    "created_at",
    "decided_at",
    "closed_at",
    "reason_ar",
    "preferences",
    "approval_source"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف النسخة",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "entry_id": {
      "type": "string",
      "format": "uuid",
      "description": "الشخص نفسه (person-profile.id)",
      "x-sensitivity": "internal"
    },
    "version": {
      "type": "integer",
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "approved",
        "rejected",
        "superseded",
        "retired"
      ],
      "description": "لا يسري إلا approved، باعتماد إنسان غير محرر النسخة",
      "x-sensitivity": "internal"
    },
    "created_at": {
      "type": "string",
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "decided_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "closed_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "reason_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 2000,
      "description": "سبب الرفض أو السحب",
      "x-sensitivity": "personal"
    },
    "preferences": {
      "description": "كائن التفضيلات، أو *** لمن لا يملك كشف البيانات الشخصية",
      "anyOf": [
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "depth",
            "max_lines",
            "red_green_figures",
            "comparisons",
            "legal_risks",
            "delivery_ar",
            "preferred_phrases_ar",
            "avoided_phrases_ar"
          ],
          "properties": {
            "depth": {
              "type": [
                "string",
                "null"
              ],
              "enum": [
                "brief",
                "detailed",
                null
              ]
            },
            "max_lines": {
              "type": [
                "integer",
                "null"
              ],
              "minimum": 1,
              "maximum": 200
            },
            "red_green_figures": {
              "type": [
                "boolean",
                "null"
              ]
            },
            "comparisons": {
              "type": [
                "boolean",
                "null"
              ]
            },
            "legal_risks": {
              "type": [
                "boolean",
                "null"
              ]
            },
            "delivery_ar": {
              "type": [
                "string",
                "null"
              ],
              "minLength": 1,
              "maxLength": 200
            },
            "preferred_phrases_ar": {
              "type": "array",
              "maxItems": 50,
              "items": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200
              }
            },
            "avoided_phrases_ar": {
              "type": "array",
              "maxItems": 50,
              "items": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200
              }
            }
          }
        },
        {
          "const": "***"
        }
      ],
      "x-sensitivity": "personal"
    },
    "approval_source": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "owner",
        "office",
        null
      ],
      "description": "من وافق: صاحب الملف أو مكتبه، كما يقر المعتمِد",
      "x-sensitivity": "internal"
    }
  },
  "allOf": [
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "approved",
              "rejected",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "decided_at": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "rejected",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "reason_ar": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "status": {
            "enum": [
              "approved",
              "retired"
            ]
          }
        }
      },
      "then": {
        "properties": {
          "approval_source": {
            "type": "string"
          }
        }
      }
    }
  ]
}
```

## 4. `audit-event` 1.23.0

**السبب:** حفظ نسخة، والبت فيها (`decision`: `approve` أو `reject` أو `retire`) لكل نوع. التفاصيل: `entry_id` و `version` و `decision` و `approval_source` وحدها، بلا نص. الرفض يُدقَّق بـ `org.write_rejected` القائم، والكشف بـ `org.personal_read` القائم. **التوافق:** MINOR: توسيع enum. إن سبقته مهمة أخرى إلى 1.23.0 فهو الإصدار التالي.

```json audit-actions
[
  "org.lexicon_saved",
  "org.lexicon_decided",
  "org.lesson_saved",
  "org.lesson_decided",
  "org.persona_saved",
  "org.persona_decided"
]
```

## 5. أسطر `README.md`

الفهرس:

```
| [lexicon-entry.schema.json](lexicon-entry.schema.json) | مدخل القاموس المؤسسي: مصطلح وتعريفه ومرادفاته | Organization |
| [lesson.schema.json](lesson.schema.json) | درس مستفاد بأسبابه ومصدره | Organization |
| [executive-persona.schema.json](executive-persona.schema.json) | الملف القيادي: تفضيلات صريحة (شخصية) | Organization |
```

سجل التغييرات:

```
| `lexicon-entry` | 1.0.0 (جديد) | مصطلح مؤسسي معتمد بتعريفه ومرادفاته (T-103) | عقد جديد |
| `lesson` | 1.0.0 (جديد) | درس مستفاد بنتيجته وأسبابه ومصدره (T-103) | عقد جديد |
| `executive-persona` | 1.0.0 (جديد) | تفضيلات قراءة صريحة لقيادي، وافق عليها صاحبها أو مكتبه (T-103) | عقد جديد |
| `audit-event` | 1.23.0 | `org.lexicon_saved`، و `org.lexicon_decided`، و `org.lesson_saved`، و `org.lesson_decided`، و `org.persona_saved`، و `org.persona_decided` (T-103) | MINOR: توسيع enum |
```
