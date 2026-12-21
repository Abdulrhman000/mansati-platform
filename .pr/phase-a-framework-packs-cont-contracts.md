# مقترحات عقود T-105-cont (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النصوص أدناه هي النص المقترح حرفياً، ويطبقها المعماري بمراجعة الـ Consultant (Q-272). المصدر نفسه في `tests/fixtures/proposed_contracts/`، ويطبقه المثبّت `framework_packs_cont` في `tests/proposed_contracts.py` على نسخة مؤقتة من العقود، فالكود مختبر قبل الضم وبعده.

## 1. `framework-criterion` 1.4.0 ← 1.5.0 (MINOR، متوافق إلى الخلف)

**السبب:** Q-272. أبعاد بطاقة التقييم ومعادلة الدرجة كانت في بيان الحزمة فقط، فلا تصل إلى نسخة المستأجر ولا يحسبها محرك.

**التوافق:** جزءان اختياريان داخل `rubric`. المسطرة التي لا تذكرهما شكلها وبصمتها كما كانا. قبل الضم، `contract_rubric` في `app/framework/packs.py` لا يكتب في وثيقة العقدة جزءاً لا يعرفه العقد المحمَّل؛ ومسطرة النسخة نفسها (`rubric` في `GET /frameworks/{id}`) تحملهما الآن.

`x-version`: `"1.5.0"`، ويُضاف إلى `properties.rubric.properties`:

```json
{
  "dimensions": {
    "type": "array",
    "description": "تجميع خصائص المسطرة في أبعاد (مثل التخطيط = A و B)؛ كل خاصية في بُعد واحد على الأكثر",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "code",
        "label_ar",
        "attributes"
      ],
      "properties": {
        "code": {
          "type": "string",
          "pattern": "^[A-Za-z0-9._-]{1,40}$"
        },
        "label_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 300
        },
        "label_en": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 300
        },
        "attributes": {
          "type": "array",
          "minItems": 1,
          "uniqueItems": true,
          "items": {
            "type": "string",
            "pattern": "^[A-Za-z0-9._-]{1,40}$"
          }
        }
      }
    }
  },
  "formula": {
    "type": [
      "object",
      "null"
    ],
    "additionalProperties": false,
    "description": "معادلة الدرجة كبيانات: multiplier × Σ(الوزن × الدرجة) ÷ divisor، والوزن نسبة من مجموع الأوزان؛ null أو غائبة: متوسط موزون من 0 إلى 100",
    "required": [
      "kind",
      "multiplier",
      "divisor",
      "scale_min",
      "scale_max"
    ],
    "properties": {
      "kind": {
        "type": "string",
        "enum": [
          "weighted_sum"
        ]
      },
      "multiplier": {
        "type": "string",
        "pattern": "^\\d{1,3}(\\.\\d{1,4})?$"
      },
      "divisor": {
        "type": "string",
        "pattern": "^\\d{1,3}(\\.\\d{1,4})?$"
      },
      "scale_min": {
        "type": "string",
        "pattern": "^\\d{1,3}(\\.\\d{1,4})?$"
      },
      "scale_max": {
        "type": "string",
        "pattern": "^\\d{1,3}(\\.\\d{1,4})?$"
      },
      "step": {
        "type": [
          "string",
          "null"
        ],
        "pattern": "^\\d{1,3}(\\.\\d{1,4})?$",
        "description": "خطوة المقياس (مثل 0.5)؛ null بلا خطوة"
      }
    }
  }
}
```

**لماذا معاملات لا نص معادلة:** كان المقترح السابق (`$defs/scoring`) يحمل `expression` نصاً. نص كهذا يتطلب مقيّم تعابير، ومعاملات منظمة تُفحص بالعقد وتُحسب مباشرة. صيغة جديدة = قيمة جديدة في `kind`.

سطر جدول التحديثات في `README.md`:

| `framework-criterion` | 1.5.0 | اختياريان في `rubric`: `dimensions` (تجميع الخصائص في أبعاد) و `formula` (`multiplier × Σ(الوزن × الدرجة) ÷ divisor` ومقياس الدرجة) (Q-272، T-105-cont) | MINOR: حقول اختيارية |

## 2. `framework-pack-manifest` 1.0.0 (جديد)

**السبب:** Q-272. بيان الحزمة يفحصه الكود وحده، فلا عقد لمن يكتب حزمة جديدة، ومفتاح مكتوب خطأ يمر بصمت.

**التوافق:** عقد جديد. الحزم الست المودعة تطابقه (`test_packs_pass_with_the_proposed_contracts`). حين يُضم الملف يفحص به `scripts.ci.framework_packs --check` كل بيان تلقائياً (رمز الخطأ `manifest_contract`)، بلا تغيير في الكود.

الملف `framework-pack-manifest.schema.json`:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:framework-pack-manifest:v1",
  "x-version": "1.0.0",
  "title": "FrameworkPackManifest",
  "description": "بيان حزمة مرجعية (config/framework_packs/<pack_id>/manifest.json): المصادر وبصماتها، والإصدار، وحالة الأوزان، وملفات الأطر. قيم المفردات المغلقة تُفحص أيضاً بأنطولوجيا المجال (G-23).",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "format_version",
    "pack_id",
    "pack_version",
    "kind",
    "framework_type",
    "title_ar",
    "languages",
    "market",
    "license_pack",
    "ontology_version",
    "relations",
    "sources",
    "frameworks",
    "weights",
    "verbatim_exceptions"
  ],
  "properties": {
    "format_version": {
      "const": 1,
      "description": "إصدار صيغة المجلد",
      "x-sensitivity": "public"
    },
    "pack_id": {
      "type": "string",
      "pattern": "^[a-z0-9-]{1,60}$",
      "description": "اسم مجلد الحزمة",
      "x-sensitivity": "public"
    },
    "pack_version": {
      "type": "string",
      "pattern": "^\\d+\\.\\d+\\.\\d+$",
      "x-sensitivity": "public"
    },
    "kind": {
      "type": "string",
      "enum": [
        "reference",
        "template",
        "ontology"
      ],
      "x-sensitivity": "public"
    },
    "framework_type": {
      "type": "string",
      "enum": [
        "award",
        "internal_award",
        "star_rating",
        "zero_bureaucracy",
        "iso_standard",
        "methodology",
        "custom"
      ],
      "description": "كـ framework-criterion.framework_type",
      "x-sensitivity": "public"
    },
    "title_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 300,
      "x-sensitivity": "public"
    },
    "title_en": {
      "type": [
        "string",
        "null"
      ],
      "maxLength": 300,
      "x-sensitivity": "public"
    },
    "languages": {
      "type": "array",
      "minItems": 1,
      "uniqueItems": true,
      "items": {
        "type": "string",
        "enum": [
          "ar",
          "en"
        ]
      },
      "x-sensitivity": "public"
    },
    "market": {
      "type": "string",
      "enum": [
        "ae",
        "sa"
      ],
      "x-sensitivity": "public"
    },
    "license_pack": {
      "type": "string",
      "enum": [
        "excellence",
        "iso",
        "bpr"
      ],
      "x-sensitivity": "public"
    },
    "ontology_version": {
      "type": "string",
      "pattern": "^\\d+\\.\\d+\\.\\d+$",
      "x-sensitivity": "public"
    },
    "relations": {
      "type": "array",
      "uniqueItems": true,
      "items": {
        "type": "string",
        "enum": [
          "contains",
          "caps",
          "evidenced_by",
          "maps_to"
        ]
      },
      "x-sensitivity": "public"
    },
    "sources": {
      "type": "array",
      "description": "وثائق المصدر المودعة وبصماتها؛ فارغة لقالب أو لمصدر غير مودع",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "path",
          "sha256",
          "language"
        ],
        "properties": {
          "path": {
            "type": "string",
            "pattern": "^docs/inputs/"
          },
          "sha256": {
            "type": "string",
            "pattern": "^[0-9a-f]{64}$"
          },
          "language": {
            "type": "string",
            "enum": [
              "ar",
              "en"
            ]
          },
          "title": {
            "type": "string",
            "maxLength": 300
          }
        }
      },
      "x-sensitivity": "public"
    },
    "frameworks": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "file",
          "code"
        ],
        "properties": {
          "file": {
            "type": "string",
            "pattern": "^[a-z0-9-]{1,80}\\.json$"
          },
          "code": {
            "type": "string",
            "pattern": "^[A-Za-z0-9._-]{1,40}$"
          },
          "category": {
            "type": "string",
            "pattern": "^[a-z0-9_]{1,60}$"
          },
          "scoring": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "printed"
            ],
            "description": "نص المعادلة كما طُبع، للإسناد فقط؛ المعادلة المحسوبة في بيانات الإطار (framework-criterion.rubric.formula)",
            "properties": {
              "printed": {
                "type": "array",
                "minItems": 1,
                "items": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "language",
                    "page",
                    "text"
                  ],
                  "properties": {
                    "language": {
                      "type": "string",
                      "enum": [
                        "ar",
                        "en"
                      ]
                    },
                    "page": {
                      "type": "integer",
                      "minimum": 1
                    },
                    "text": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 300
                    }
                  }
                }
              }
            }
          },
          "thematic_areas": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "ar"
              ],
              "properties": {
                "ar": {
                  "type": "string",
                  "maxLength": 300
                },
                "en": {
                  "type": "string",
                  "maxLength": 300
                }
              }
            }
          }
        }
      },
      "x-sensitivity": "public"
    },
    "weights": {
      "type": "object",
      "required": [
        "status",
        "owner_confirmation_required"
      ],
      "properties": {
        "status": {
          "type": "string",
          "enum": [
            "stated_by_source",
            "unspecified_by_source",
            "template_placeholder"
          ]
        },
        "owner_confirmation_required": {
          "type": "boolean",
          "description": "true: لا درجة معتمدة قبل تأكيد المالك (Q-268)"
        },
        "rule": {
          "const": "equal_siblings"
        },
        "note_ar": {
          "type": "string"
        },
        "note_en": {
          "type": "string"
        },
        "discrepancies": {
          "type": "array",
          "items": {
            "type": "object"
          }
        }
      },
      "additionalProperties": false,
      "x-sensitivity": "public"
    },
    "verbatim_exceptions": {
      "type": "array",
      "description": "نصوص رسمية تخالف بوابة النص وتبقى حرفية",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "text",
          "reason"
        ],
        "properties": {
          "text": {
            "type": "string",
            "minLength": 1
          },
          "reason": {
            "type": "string",
            "minLength": 1
          }
        }
      },
      "x-sensitivity": "public"
    },
    "ontology": {
      "type": "object",
      "description": "مفردات الأنطولوجيا المغلقة؛ لحزمة kind=ontology وحدها",
      "x-sensitivity": "public"
    },
    "scale": {
      "type": "object",
      "description": "تسميات مقياس الدرجات كما طُبعت",
      "x-sensitivity": "public"
    },
    "scoring_notes": {
      "type": "array",
      "description": "ملاحظات على نص المعادلات",
      "x-sensitivity": "public"
    },
    "eligibility": {
      "type": "object",
      "description": "شروط الأهلية كما وردت؛ لا يحسبها المحرك",
      "x-sensitivity": "public"
    },
    "level_descriptors": {
      "type": "string",
      "description": "هل أوصاف المستويات مضمَّنة",
      "x-sensitivity": "public"
    },
    "level_descriptors_note": {
      "type": "string",
      "x-sensitivity": "public"
    },
    "scorecard": {
      "type": "object",
      "description": "ما طُبع في بطاقة التقييم ولا يحمله ملف الإطار",
      "x-sensitivity": "public"
    },
    "title_variants": {
      "type": "array",
      "description": "صيغ العناوين المختلفة في المصدر",
      "x-sensitivity": "public"
    },
    "title_rule": {
      "type": "string",
      "x-sensitivity": "public"
    },
    "structure_notes": {
      "type": "array",
      "x-sensitivity": "public"
    },
    "edition": {
      "type": "string",
      "x-sensitivity": "public"
    },
    "copyright": {
      "type": "string",
      "x-sensitivity": "public"
    },
    "arabic_titles": {
      "type": "object",
      "description": "حالة العناوين العربية",
      "x-sensitivity": "public"
    },
    "star_scale_note_en": {
      "type": "string",
      "x-sensitivity": "public"
    }
  },
  "allOf": [
    {
      "if": {
        "properties": {
          "kind": {
            "const": "ontology"
          }
        }
      },
      "then": {
        "required": [
          "ontology"
        ]
      },
      "else": {
        "properties": {
          "ontology": false
        }
      }
    },
    {
      "if": {
        "properties": {
          "weights": {
            "properties": {
              "status": {
                "const": "stated_by_source"
              }
            }
          }
        }
      },
      "else": {
        "properties": {
          "weights": {
            "properties": {
              "owner_confirmation_required": {
                "const": true
              }
            }
          }
        }
      }
    }
  ]
}
```

صف الفهرس في `README.md`:

| [framework-pack-manifest.schema.json](framework-pack-manifest.schema.json) | بيان حزمة مرجعية: المصادر وبصماتها، والإصدار، وحالة الأوزان | Framework Catalog |

وسطر جدول التحديثات:

| `framework-pack-manifest` | 1.0.0 (جديد) | بيان الحزمة المرجعية (Q-272، T-105-cont) | عقد جديد |

## 3. ما يلزم عند الضم

`tests/unit/test_contracts.py` يطلب لكل عقد مثالاً صالحاً، ويثبّت عدد العقود. لذلك مع ضم البند 2:
1. انسخ `config/framework_packs/iso-9001/manifest.json` إلى `tests/fixtures/contracts/framework-pack-manifest/valid/iso-9001.json`.
2. زد العدد في `test_nineteen_contracts_are_discovered` بواحد (ومعه ما يضيفه عقد `gap` من T-108 إن ضُم).

لم أضف المجلد هنا لأن `test_fixture_folders_match_contract_names` يرفض مجلداً بلا عقد. بعد الضم يصير المثبّت بلا أثر ويبقى الاختبار صحيحاً.
