# مقترح عقود T-207-cont (الدفعة الثالثة) (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري. التجهيزة `roi_entry_contract` في `tests/proposed_contracts.py` تقرأ الكتلة من هذا الملف نفسه، والأمثلة في `tests/fixtures/proposed_contracts/roi-entry/`.

## `roi-entry` 1.0.0 (جديد)

**السبب:** القيد في دفتر القياس تقرؤه التقارير والشاشات وبطاقة أداء الوكيل بلا عقد يصفه.

**ما يصفه:** ما تعيده الواجهة الآن، بلا تغيير فيها: عنصر `GET /measurement/entries` بحقوله الأساسية، ثم `GET /measurement/entries/{id}` بستة حقول إضافية تأتي معاً أو تغيب معاً (`proof` و `net` و `model_calls` و `contributors` و `attribution_proof` و `cascade_links`).

**ما يفرضه من القواعد القائمة:**
- المقيس للوفر المباشر وحده، وتجنب التكلفة بنطاقه، والأثر المتتابع بمصدره وثقته.
- لا مبلغ بلا عملة، ولا صفر مكان مبلغ لم يُحسب.
- ما يُحتسب معتمد ودليله كله قائم.
- كل قيد بدليل واحد على الأقل وسجل قرار.

**التوافق:** عقد جديد. لا يقرؤه الكود وقت التشغيل، فلا يتغير سلوك بضمه. مخرجات الدفتر الحقيقية تُفحص عليه في `tests/integration/test_roi_entry_contract_pg.py`.

**ما لا يصفه:** شكل `inputs` و `output` داخل درج الإثبات. يحكمهما نموذج كل محرك.

```json roi-entry
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:roi-entry:v1",
  "x-version": "1.0.0",
  "title": "RoiEntry",
  "description": "قيد في دفتر القياس والعائد (C31؛ DS-07.R003، DS-07.R006 إلى DS-07.R008) كما تعيده الواجهة: رقم بأساسه ووسمه وسجل قراره وأدلته. القائمة بحقوله الأساسية، وبطاقة القيد المفردة تزيد درج الإثبات والصافي والمساهمين.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "kind",
    "kind_ar",
    "basis",
    "label_ar",
    "amount",
    "currency",
    "low",
    "high",
    "hours_saved",
    "confidence",
    "from",
    "to",
    "status",
    "counts",
    "lapsed",
    "procedure_id",
    "baseline_version",
    "reference_id",
    "source_entry_id",
    "evidence_item_ids",
    "decision_record_id",
    "attribution_record_id",
    "created_at",
    "decided_at",
    "note_ar",
    "withdrawn_at",
    "withdrawn_note_ar",
    "gross_ar"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "kind": {
      "type": "string",
      "enum": [
        "direct_saving",
        "cost_avoidance",
        "cascade"
      ],
      "description": "الأنواع الثلاثة لا تُجمع في رقم واحد (Q-331)",
      "x-sensitivity": "internal"
    },
    "kind_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 50,
      "x-sensitivity": "internal"
    },
    "basis": {
      "type": "string",
      "enum": [
        "measured",
        "estimated"
      ],
      "description": "المقيس للوفر المباشر وحده؛ والتقدير يبقى تقديراً ولو اعتُمد",
      "x-sensitivity": "internal"
    },
    "label_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "description": "وسم الرقم كما يُعرض بجانبه دائماً",
      "x-sensitivity": "internal"
    },
    "amount": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^-?[0-9]{1,22}\\.[0-9]{2}$",
      "description": "بعملة currency وبإشارته. null لوفر بالساعات بلا تكلفة ساعة معتمدة، ولا صفر مكانه",
      "x-sensitivity": "confidential"
    },
    "currency": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^[A-Z]{3}$",
      "x-sensitivity": "internal"
    },
    "low": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^[0-9]{1,22}\\.[0-9]{2}$",
      "description": "أدنى نطاق تجنب التكلفة",
      "x-sensitivity": "confidential"
    },
    "high": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^[0-9]{1,22}\\.[0-9]{2}$",
      "x-sensitivity": "confidential"
    },
    "hours_saved": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^-?[0-9]{1,22}\\.[0-9]{4}$",
      "description": "للوفر المباشر وحده، بإشارته",
      "x-sensitivity": "confidential"
    },
    "confidence": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "high",
        "medium",
        "low",
        null
      ],
      "description": "أدنى ثقة في سلسلة الأثر المتتابع",
      "x-sensitivity": "internal"
    },
    "from": {
      "type": "string",
      "format": "date",
      "x-sensitivity": "internal"
    },
    "to": {
      "type": "string",
      "format": "date",
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "approved",
        "rejected",
        "withdrawn"
      ],
      "x-sensitivity": "internal"
    },
    "counts": {
      "type": "boolean",
      "description": "معتمد ودليله ومصدره محتسبان الآن. وحده يدخل في المجموع",
      "x-sensitivity": "internal"
    },
    "lapsed": {
      "type": "array",
      "items": {
        "type": "string",
        "pattern": "^(evidence|series|entry):[0-9a-f-]{36}$"
      },
      "uniqueItems": true,
      "description": "ما أوقف احتساب قيد معتمد بعد اعتماده",
      "x-sensitivity": "internal"
    },
    "procedure_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "baseline_version": {
      "type": [
        "integer",
        "null"
      ],
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "reference_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "تكلفة الساعة أو الوسيط الذي حُسب به",
      "x-sensitivity": "internal"
    },
    "source_entry_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "القيد الذي بدأ منه الأثر المتتابع",
      "x-sensitivity": "internal"
    },
    "evidence_item_ids": {
      "type": "array",
      "items": {
        "type": "string",
        "format": "uuid"
      },
      "uniqueItems": true,
      "minItems": 1,
      "x-sensitivity": "internal"
    },
    "decision_record_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "internal"
    },
    "attribution_record_id": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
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
    "note_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 300,
      "x-sensitivity": "internal"
    },
    "withdrawn_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "x-sensitivity": "internal"
    },
    "withdrawn_note_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 300,
      "x-sensitivity": "internal"
    },
    "gross_ar": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 200,
      "description": "وسم أن المبلغ قبل خصم تكلفة تشغيل النماذج؛ الصافي رقم مستقل",
      "x-sensitivity": "internal"
    },
    "proof": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "decision_record_id",
        "engine_id",
        "engine_version",
        "inputs",
        "rationale_keys",
        "output",
        "input_hash",
        "output_hash"
      ],
      "properties": {
        "decision_record_id": {
          "type": "string",
          "format": "uuid",
          "x-sensitivity": "internal"
        },
        "engine_id": {
          "type": "string",
          "pattern": "^[a-z_]+\\.[a-z_]+$",
          "x-sensitivity": "internal"
        },
        "engine_version": {
          "type": "string",
          "pattern": "^\\d+\\.\\d+\\.\\d+$",
          "x-sensitivity": "internal"
        },
        "inputs": {
          "type": "object",
          "description": "مدخلات المحرك كما حُفظت، وكل رقم فيها بأدلته. شكلها من عقد المحرك لا من هنا",
          "x-sensitivity": "confidential"
        },
        "rationale_keys": {
          "type": "array",
          "items": {
            "type": "string",
            "minLength": 1
          },
          "x-sensitivity": "internal"
        },
        "output": {
          "type": "object",
          "description": "مخرج المحرك كما حُفظ",
          "x-sensitivity": "confidential"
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
        }
      },
      "description": "درج إثبات القيد. في بطاقة القيد المفردة وحدها، كالحقول الخمسة بعده",
      "x-sensitivity": "confidential"
    },
    "net": {
      "type": [
        "object",
        "null"
      ],
      "additionalProperties": false,
      "required": [
        "amount",
        "model_cost",
        "currency",
        "label_ar",
        "no_model_statement_id",
        "decision_record_id",
        "missing",
        "proof"
      ],
      "properties": {
        "amount": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^-?[0-9]{1,22}\\.[0-9]{2}$",
          "x-sensitivity": "confidential"
        },
        "model_cost": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^[0-9]{1,22}\\.[0-9]{2}$",
          "x-sensitivity": "confidential"
        },
        "currency": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^[A-Z]{3}$",
          "x-sensitivity": "internal"
        },
        "label_ar": {
          "type": [
            "string",
            "null"
          ],
          "minLength": 1,
          "maxLength": 300,
          "x-sensitivity": "internal"
        },
        "no_model_statement_id": {
          "type": [
            "string",
            "null"
          ],
          "format": "uuid",
          "description": "إقرار معتمد بأن الإجراء لا يستعمل نموذجاً، وليس قياساً لتكلفة",
          "x-sensitivity": "internal"
        },
        "decision_record_id": {
          "type": [
            "string",
            "null"
          ],
          "format": "uuid",
          "x-sensitivity": "internal"
        },
        "missing": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "code",
              "message_ar",
              "items",
              "count"
            ],
            "properties": {
              "code": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100,
                "x-sensitivity": "internal"
              },
              "message_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 1000,
                "x-sensitivity": "internal"
              },
              "items": {
                "type": "array",
                "items": {
                  "type": "string"
                },
                "x-sensitivity": "internal"
              },
              "count": {
                "type": "integer",
                "minimum": 0,
                "x-sensitivity": "internal"
              }
            },
            "x-sensitivity": "internal"
          },
          "x-sensitivity": "internal"
        },
        "proof": {
          "type": [
            "object",
            "null"
          ],
          "additionalProperties": false,
          "required": [
            "decision_record_id",
            "engine_id",
            "engine_version",
            "inputs",
            "rationale_keys",
            "output",
            "input_hash",
            "output_hash"
          ],
          "properties": {
            "decision_record_id": {
              "type": "string",
              "format": "uuid",
              "x-sensitivity": "internal"
            },
            "engine_id": {
              "type": "string",
              "pattern": "^[a-z_]+\\.[a-z_]+$",
              "x-sensitivity": "internal"
            },
            "engine_version": {
              "type": "string",
              "pattern": "^\\d+\\.\\d+\\.\\d+$",
              "x-sensitivity": "internal"
            },
            "inputs": {
              "type": "object",
              "description": "مدخلات المحرك كما حُفظت، وكل رقم فيها بأدلته. شكلها من عقد المحرك لا من هنا",
              "x-sensitivity": "confidential"
            },
            "rationale_keys": {
              "type": "array",
              "items": {
                "type": "string",
                "minLength": 1
              },
              "x-sensitivity": "internal"
            },
            "output": {
              "type": "object",
              "description": "مخرج المحرك كما حُفظ",
              "x-sensitivity": "confidential"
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
            }
          },
          "description": "سجل حساب الصافي",
          "x-sensitivity": "confidential"
        }
      },
      "description": "الصافي أو أسباب غيابه؛ null لغير الوفر المباشر",
      "x-sensitivity": "confidential"
    },
    "model_calls": {
      "type": [
        "object",
        "null"
      ],
      "additionalProperties": false,
      "required": [
        "unlinked",
        "agent_only"
      ],
      "properties": {
        "unlinked": {
          "type": "integer",
          "minimum": 0,
          "x-sensitivity": "internal"
        },
        "agent_only": {
          "type": "integer",
          "minimum": 0,
          "x-sensitivity": "internal"
        }
      },
      "description": "استدعاءات لم تُنسب إلى إجراء في المدة: عدد وحده",
      "x-sensitivity": "internal"
    },
    "contributors": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "key",
          "name_ar",
          "agent_id",
          "share",
          "hours",
          "amount"
        ],
        "properties": {
          "key": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "x-sensitivity": "internal"
          },
          "name_ar": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "نص حر قد يسمّي شخصاً",
            "x-sensitivity": "personal"
          },
          "agent_id": {
            "type": [
              "string",
              "null"
            ],
            "format": "uuid",
            "x-sensitivity": "internal"
          },
          "share": {
            "type": "integer",
            "minimum": 0,
            "maximum": 10000,
            "description": "من عشرة آلاف",
            "x-sensitivity": "confidential"
          },
          "hours": {
            "type": "string",
            "pattern": "^-?[0-9]{1,22}\\.[0-9]{4}$",
            "x-sensitivity": "confidential"
          },
          "amount": {
            "type": [
              "string",
              "null"
            ],
            "pattern": "^-?[0-9]{1,22}\\.[0-9]{2}$",
            "x-sensitivity": "confidential"
          }
        },
        "x-sensitivity": "internal"
      },
      "x-sensitivity": "confidential"
    },
    "attribution_proof": {
      "type": [
        "object",
        "null"
      ],
      "additionalProperties": false,
      "required": [
        "decision_record_id",
        "engine_id",
        "engine_version",
        "inputs",
        "rationale_keys",
        "output",
        "input_hash",
        "output_hash"
      ],
      "properties": {
        "decision_record_id": {
          "type": "string",
          "format": "uuid",
          "x-sensitivity": "internal"
        },
        "engine_id": {
          "type": "string",
          "pattern": "^[a-z_]+\\.[a-z_]+$",
          "x-sensitivity": "internal"
        },
        "engine_version": {
          "type": "string",
          "pattern": "^\\d+\\.\\d+\\.\\d+$",
          "x-sensitivity": "internal"
        },
        "inputs": {
          "type": "object",
          "description": "مدخلات المحرك كما حُفظت، وكل رقم فيها بأدلته. شكلها من عقد المحرك لا من هنا",
          "x-sensitivity": "confidential"
        },
        "rationale_keys": {
          "type": "array",
          "items": {
            "type": "string",
            "minLength": 1
          },
          "x-sensitivity": "internal"
        },
        "output": {
          "type": "object",
          "description": "مخرج المحرك كما حُفظ",
          "x-sensitivity": "confidential"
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
        }
      },
      "description": "سجل توزيع الوفر على المساهمين",
      "x-sensitivity": "confidential"
    },
    "cascade_links": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "source_procedure_id",
          "target_procedure_id",
          "coefficient",
          "confidence",
          "source_ar",
          "evidence_item_ids"
        ],
        "properties": {
          "source_procedure_id": {
            "type": "string",
            "format": "uuid",
            "x-sensitivity": "internal"
          },
          "target_procedure_id": {
            "type": "string",
            "format": "uuid",
            "x-sensitivity": "internal"
          },
          "coefficient": {
            "type": [
              "string",
              "number"
            ],
            "x-sensitivity": "internal"
          },
          "confidence": {
            "type": "string",
            "enum": [
              "high",
              "medium",
              "low"
            ],
            "x-sensitivity": "internal"
          },
          "source_ar": {
            "type": "string",
            "minLength": 1,
            "maxLength": 300,
            "x-sensitivity": "internal"
          },
          "evidence_item_ids": {
            "type": "array",
            "items": {
              "type": "string",
              "format": "uuid"
            },
            "uniqueItems": true,
            "minItems": 1,
            "x-sensitivity": "internal"
          }
        },
        "x-sensitivity": "internal"
      },
      "description": "أضلاع الأثر المتتابع كما أُدخلت بأدلتها",
      "x-sensitivity": "internal"
    }
  },
  "dependentRequired": {
    "proof": [
      "net",
      "model_calls",
      "contributors",
      "attribution_proof",
      "cascade_links"
    ],
    "net": [
      "proof",
      "model_calls",
      "contributors",
      "attribution_proof",
      "cascade_links"
    ],
    "model_calls": [
      "proof",
      "net",
      "contributors",
      "attribution_proof",
      "cascade_links"
    ],
    "contributors": [
      "proof",
      "net",
      "model_calls",
      "attribution_proof",
      "cascade_links"
    ],
    "attribution_proof": [
      "proof",
      "net",
      "model_calls",
      "contributors",
      "cascade_links"
    ],
    "cascade_links": [
      "proof",
      "net",
      "model_calls",
      "contributors",
      "attribution_proof"
    ]
  },
  "allOf": [
    {
      "if": {
        "properties": {
          "kind": {
            "const": "direct_saving"
          }
        }
      },
      "then": {
        "properties": {
          "basis": {
            "const": "measured"
          },
          "hours_saved": {
            "type": "string"
          },
          "procedure_id": {
            "type": "string"
          },
          "low": {
            "type": "null"
          },
          "high": {
            "type": "null"
          }
        }
      },
      "else": {
        "properties": {
          "basis": {
            "const": "estimated"
          },
          "hours_saved": {
            "type": "null"
          },
          "amount": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "kind": {
            "const": "cost_avoidance"
          }
        }
      },
      "then": {
        "properties": {
          "low": {
            "type": "string"
          },
          "high": {
            "type": "string"
          },
          "reference_id": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "kind": {
            "const": "cascade"
          }
        }
      },
      "then": {
        "properties": {
          "source_entry_id": {
            "type": "string"
          },
          "confidence": {
            "type": "string"
          }
        }
      },
      "else": {
        "properties": {
          "source_entry_id": {
            "type": "null"
          },
          "confidence": {
            "type": "null"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "amount": {
            "type": "null"
          }
        }
      },
      "then": {
        "properties": {
          "currency": {
            "type": "null"
          },
          "gross_ar": {
            "type": "null"
          }
        }
      },
      "else": {
        "properties": {
          "currency": {
            "type": "string"
          }
        }
      }
    },
    {
      "if": {
        "properties": {
          "counts": {
            "const": true
          }
        }
      },
      "then": {
        "properties": {
          "status": {
            "const": "approved"
          },
          "lapsed": {
            "maxItems": 0
          },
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
            "const": "withdrawn"
          }
        }
      },
      "then": {
        "properties": {
          "withdrawn_at": {
            "type": "string"
          },
          "withdrawn_note_ar": {
            "type": "string"
          }
        }
      },
      "else": {
        "properties": {
          "withdrawn_at": {
            "type": "null"
          }
        }
      }
    }
  ]
}
```

### عند الضم

1. تُحفظ الكتلة في `docs/architecture/03-data-contracts/roi-entry.schema.json`.
2. يُنقل المجلد `tests/fixtures/proposed_contracts/roi-entry/` إلى `tests/fixtures/contracts/roi-entry/`.
3. تُضاف إلى `INVALID_EXPECTED` في `tests/unit/test_contracts.py`:

```python
    "roi-entry/amount-without-currency": ("type", "currency"),
    "roi-entry/figure-without-evidence": ("minItems", "evidence_item_ids"),
    "roi-entry/estimate-shown-as-measured": ("const", "basis"),
    "roi-entry/avoidance-without-range": ("type", "low"),
    "roi-entry/pending-that-counts": ("const", "status"),
    "roi-entry/lapsed-that-counts": ("maxItems", "lapsed"),
    "roi-entry/zero-in-place-of-unknown": ("pattern", "amount"),
    "roi-entry/cascade-without-source": ("type", "source_entry_id"),
    "roi-entry/proof-without-net": ("dependentRequired", "net"),
    "roi-entry/summed-kinds": ("additionalProperties", "total"),
```

4. سطر الفهرس في `README.md`:

`| [roi-entry.schema.json](roi-entry.schema.json) | قيد دفتر القياس والعائد: رقم بأساسه ووسمه وسجل قراره وأدلته، وصافيه أو سبب غيابه | Measurement (C31) |`

5. سطر سجل التغييرات:

`| `roi-entry` | 1.0.0 | عقد جديد: قيد الدفتر كما تعيده الواجهة (T-207-cont) | جديد |`
