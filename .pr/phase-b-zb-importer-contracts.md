# مقترح عقود T-203 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّت `ruleset_contracts` في `tests/proposed_contracts.py` يقرأ الكتل من هذا الملف نفسه، و `without_ruleset_contracts` يختبر الحال قبل الضم.

**قبل الضم:** `POST` و `GET /zb/import-tool` يعيدان 409 `contract_pending` بعد فحص الصلاحية، ولا يُكتب شيء. وبقية نسخ القواعد تعمل كما هي.

## 1. عقد جديد: `zb-ruleset` 1.0.0 (الملف `zb-ruleset.schema.json`)

**السبب:** نسخة القواعد لها محررون ومعتمد وسجلات فرز تُعاد منها، وصار لها مصدر ثانٍ هو ملف الأداة. العقد يصف نسخة القواعد كما تعيدها `GET /zb/rulesets`، ومعها `import` في رد `import-tool`.

```json zb-ruleset
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:zb-ruleset:v1",
  "x-version": "1.0.0",
  "title": "ZbRuleset",
  "description": "نسخة قواعد الفرز لجهة (C25، T-200): كل قيمة بأساسها ومصدرها. المسودة لا تسري قبل اعتماد إنسان لم يحررها. import حساب ملف الأداة الذي أنتجها، إن استُوردت (T-203).",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "version",
    "status",
    "content_sha256",
    "content",
    "versions"
  ],
  "properties": {
    "version": {
      "type": "integer",
      "minimum": 1,
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "draft",
        "approved"
      ],
      "x-sensitivity": "internal"
    },
    "content_sha256": {
      "type": "string",
      "pattern": "^[0-9a-f]{64}$",
      "x-sensitivity": "internal"
    },
    "content": {
      "$ref": "#/$defs/content",
      "x-sensitivity": "internal"
    },
    "versions": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "version",
          "status",
          "approved_at"
        ],
        "properties": {
          "version": {
            "type": "integer",
            "minimum": 1
          },
          "status": {
            "enum": [
              "draft",
              "approved"
            ]
          },
          "approved_at": {
            "anyOf": [
              {
                "type": "string",
                "format": "date-time"
              },
              {
                "type": "null"
              }
            ]
          }
        }
      },
      "minItems": 1,
      "x-sensitivity": "internal"
    },
    "import": {
      "$ref": "#/$defs/import",
      "x-sensitivity": "internal"
    }
  },
  "$defs": {
    "value": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "value",
        "basis",
        "source_ar"
      ],
      "properties": {
        "value": {
          "anyOf": [
            {
              "type": "string",
              "pattern": "^\\d{1,20}(\\.\\d{1,30})?$"
            },
            {
              "type": "null"
            }
          ]
        },
        "basis": {
          "enum": [
            "sourced",
            "estimated",
            "calibrated",
            "unset"
          ]
        },
        "source_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 300
        }
      },
      "description": "قيمة بأساسها ومصدرها؛ unset بلا قيمة، وغيرها بقيمة",
      "oneOf": [
        {
          "properties": {
            "basis": {
              "const": "unset"
            },
            "value": {
              "type": "null"
            }
          }
        },
        {
          "properties": {
            "basis": {
              "not": {
                "const": "unset"
              }
            },
            "value": {
              "type": "string"
            }
          }
        }
      ]
    },
    "content": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "path_order",
        "waste_source_ar",
        "dictionary_source_ar",
        "thresholds",
        "patterns",
        "dictionary",
        "complexity",
        "ranking",
        "ranking_minimum"
      ],
      "properties": {
        "path_order": {
          "const": [
            "eliminate",
            "merge",
            "simplify",
            "replace",
            "zero_input",
            "proactive",
            "automate_deterministic",
            "agentic_handoff"
          ],
          "description": "ثابت (T-200 §4)"
        },
        "waste_source_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 300
        },
        "dictionary_source_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 300
        },
        "thresholds": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "waiting_days",
            "hours_per_day",
            "simplify_complexity",
            "auto_readiness",
            "auto_maturity_max",
            "readiness_dimensions",
            "unused_automation_maturity_max",
            "agent_volume",
            "agent_data_readiness",
            "reference_chars",
            "minutes_per_step",
            "minutes_per_visit",
            "minutes_per_document"
          ],
          "properties": {
            "waiting_days": {
              "$ref": "#/$defs/value"
            },
            "hours_per_day": {
              "$ref": "#/$defs/value"
            },
            "simplify_complexity": {
              "$ref": "#/$defs/value"
            },
            "auto_readiness": {
              "$ref": "#/$defs/value"
            },
            "auto_maturity_max": {
              "$ref": "#/$defs/value"
            },
            "readiness_dimensions": {
              "$ref": "#/$defs/value"
            },
            "unused_automation_maturity_max": {
              "$ref": "#/$defs/value"
            },
            "agent_volume": {
              "$ref": "#/$defs/value"
            },
            "agent_data_readiness": {
              "$ref": "#/$defs/value"
            },
            "reference_chars": {
              "$ref": "#/$defs/value"
            },
            "minutes_per_step": {
              "$ref": "#/$defs/value"
            },
            "minutes_per_visit": {
              "$ref": "#/$defs/value"
            },
            "minutes_per_document": {
              "$ref": "#/$defs/value"
            }
          }
        },
        "patterns": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "code",
              "name_ar",
              "waste",
              "threshold",
              "drives",
              "source_ar"
            ],
            "properties": {
              "code": {
                "enum": [
                  "WP-01",
                  "WP-02",
                  "WP-03",
                  "WP-04",
                  "WP-05",
                  "WP-06",
                  "WP-07",
                  "WP-08",
                  "WP-09",
                  "WP-10",
                  "WP-11",
                  "WP-12",
                  "WP-13",
                  "WP-14"
                ]
              },
              "name_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300
              },
              "waste": {
                "enum": [
                  "transport",
                  "inventory",
                  "motion",
                  "waiting",
                  "overproduction",
                  "overprocessing",
                  "defects",
                  "skills"
                ]
              },
              "threshold": {
                "$ref": "#/$defs/value"
              },
              "drives": {
                "enum": [
                  "eliminate",
                  "merge",
                  "simplify",
                  "zero_input",
                  null
                ]
              },
              "source_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300
              }
            }
          },
          "minItems": 1,
          "maxItems": 14
        },
        "dictionary": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "phrase",
              "pattern",
              "priority"
            ],
            "properties": {
              "phrase": {
                "type": "string",
                "minLength": 2,
                "maxLength": 100
              },
              "pattern": {
                "enum": [
                  "WP-09",
                  "WP-10",
                  "WP-11",
                  "WP-12",
                  "WP-13",
                  "WP-14"
                ]
              },
              "priority": {
                "type": "integer",
                "minimum": 1,
                "maximum": 1000000
              }
            }
          },
          "maxItems": 500,
          "description": "الأصغر أولوية يفوز؛ لا أولوية مكررة"
        },
        "complexity": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "field",
              "offset",
              "multiplier",
              "cap",
              "source_ar"
            ],
            "properties": {
              "field": {
                "enum": [
                  "screens",
                  "fields",
                  "back_approvals",
                  "manual_interventions",
                  "data_rerequests",
                  "systems"
                ]
              },
              "offset": {
                "type": "string",
                "pattern": "^\\d{1,20}(\\.\\d{1,30})?$"
              },
              "multiplier": {
                "type": "string",
                "pattern": "^\\d{1,20}(\\.\\d{1,30})?$"
              },
              "cap": {
                "type": "string",
                "pattern": "^\\d{1,20}(\\.\\d{1,30})?$"
              },
              "source_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300
              }
            }
          },
          "minItems": 1,
          "maxItems": 6
        },
        "ranking": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "key",
              "name_ar",
              "weight",
              "source_ar",
              "measures"
            ],
            "properties": {
              "key": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100
              },
              "name_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300
              },
              "weight": {
                "anyOf": [
                  {
                    "type": "string",
                    "pattern": "^\\d{1,20}(\\.\\d{1,30})?$"
                  },
                  {
                    "type": "null"
                  }
                ]
              },
              "source_ar": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300
              },
              "measures": {
                "type": "array",
                "items": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "key",
                    "weight",
                    "scale",
                    "direction"
                  ],
                  "properties": {
                    "key": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 100
                    },
                    "weight": {
                      "type": "string",
                      "pattern": "^\\d{1,20}(\\.\\d{1,30})?$"
                    },
                    "scale": {
                      "enum": [
                        "percentile",
                        "direct"
                      ]
                    },
                    "direction": {
                      "enum": [
                        "higher_is_better",
                        "lower_is_better"
                      ]
                    }
                  }
                }
              }
            }
          },
          "minItems": 1
        },
        "ranking_minimum": {
          "$ref": "#/$defs/value"
        }
      }
    },
    "item": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "area",
        "sheet",
        "cell",
        "label",
        "value",
        "status",
        "target",
        "reason",
        "ksa"
      ],
      "properties": {
        "area": {
          "enum": [
            "patterns",
            "dictionary",
            "human_act",
            "settings",
            "formulas",
            "lists",
            "criteria"
          ]
        },
        "sheet": {
          "type": "string",
          "minLength": 1,
          "maxLength": 100
        },
        "cell": {
          "type": "string",
          "minLength": 1,
          "maxLength": 30
        },
        "label": {
          "type": "string",
          "minLength": 0,
          "maxLength": 2000
        },
        "value": {
          "anyOf": [
            {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            },
            {
              "type": "null"
            }
          ]
        },
        "status": {
          "enum": [
            "imported",
            "matched",
            "not_imported"
          ]
        },
        "target": {
          "anyOf": [
            {
              "type": "string",
              "minLength": 1,
              "maxLength": 300
            },
            {
              "type": "null"
            }
          ]
        },
        "reason": {
          "anyOf": [
            {
              "type": "string",
              "minLength": 1,
              "maxLength": 60
            },
            {
              "type": "null"
            }
          ]
        },
        "ksa": {
          "type": "boolean",
          "description": "يذكر جهة أو نظاماً أو عملة سعودية"
        }
      },
      "description": "عنصر في الملف: مستورد بموضعه، أو غيره بسببه",
      "oneOf": [
        {
          "properties": {
            "status": {
              "const": "imported"
            },
            "target": {
              "type": "string"
            }
          }
        },
        {
          "properties": {
            "status": {
              "enum": [
                "matched",
                "not_imported"
              ]
            },
            "target": {
              "type": "null"
            },
            "reason": {
              "type": "string"
            }
          }
        }
      ]
    },
    "import": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "import_no",
        "content_sha256",
        "file_id",
        "file_sha256",
        "imported_at",
        "edited_after",
        "tool_version",
        "notice_ar",
        "compared_to",
        "changes",
        "items",
        "sheets",
        "reasons"
      ],
      "properties": {
        "import_no": {
          "type": "integer",
          "minimum": 1
        },
        "content_sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$"
        },
        "file_id": {
          "type": "string",
          "format": "uuid"
        },
        "file_sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$"
        },
        "imported_at": {
          "type": "string",
          "format": "date-time"
        },
        "edited_after": {
          "type": "boolean",
          "description": "المسودة عُدّلت بعد هذا الاستيراد"
        },
        "tool_version": {
          "anyOf": [
            {
              "type": "string",
              "minLength": 1,
              "maxLength": 2000
            },
            {
              "type": "null"
            }
          ]
        },
        "notice_ar": {
          "type": "string",
          "minLength": 1,
          "maxLength": 1000
        },
        "compared_to": {
          "enum": [
            "platform",
            "latest"
          ]
        },
        "changes": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "field",
              "before",
              "after"
            ],
            "properties": {
              "field": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300
              },
              "before": {
                "anyOf": [
                  {
                    "type": "string",
                    "minLength": 0,
                    "maxLength": 2000
                  },
                  {
                    "type": "null"
                  }
                ]
              },
              "after": {
                "anyOf": [
                  {
                    "type": "string",
                    "minLength": 0,
                    "maxLength": 2000
                  },
                  {
                    "type": "null"
                  }
                ]
              }
            }
          }
        },
        "items": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/item"
          },
          "minItems": 1
        },
        "sheets": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "sheet",
              "reason",
              "ksa"
            ],
            "properties": {
              "sheet": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100
              },
              "reason": {
                "type": "string",
                "minLength": 1,
                "maxLength": 60
              },
              "ksa": {
                "type": "boolean"
              }
            }
          },
          "minItems": 1
        },
        "reasons": {
          "type": "object",
          "additionalProperties": {
            "type": "string",
            "minLength": 1,
            "maxLength": 500
          }
        }
      }
    }
  }
}
```

## 2. مثالان صالحان (`tests/fixtures/contracts/zb-ruleset/valid/`)

`saved.json`: بلا استيراد. القاموس هنا عبارتان للاختصار.

```json valid-saved
{
  "version": 1,
  "status": "draft",
  "content_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "content": {
    "path_order": [
      "eliminate",
      "merge",
      "simplify",
      "replace",
      "zero_input",
      "proactive",
      "automate_deterministic",
      "agentic_handoff"
    ],
    "waste_source_ar": "[تقدير] تصنيف كل نمط على TIMWOODS (zeroing-references-brief.md B3) من تعريف النوعين؛ لا جدول له في المستودع",
    "dictionary_source_ar": "ملف الأداة، 48_Pattern_Library العمودان A و B: أولوية كل عبارة رقم سطرها، وأول تطابق يفوز",
    "thresholds": {
      "waiting_days": {
        "value": "5",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B143 (PAT_T3B)"
      },
      "hours_per_day": {
        "value": "8",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B34 (C_HoursDay)"
      },
      "simplify_complexity": {
        "value": "60",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B92 (TR_SimplifyComplexity)"
      },
      "auto_readiness": {
        "value": "4",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B93 (TR_AutoReady)"
      },
      "auto_maturity_max": {
        "value": "4",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B94 (TR_AutoMaturity)"
      },
      "readiness_dimensions": {
        "value": "4",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B144 (EX_MinDims)"
      },
      "unused_automation_maturity_max": {
        "value": "3",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 44_Procedure_Registry!AB6"
      },
      "agent_volume": {
        "value": "5000",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B89 (AG_MinVolume)"
      },
      "agent_data_readiness": {
        "value": "4",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 51_Agentic_Candidacy!F6"
      },
      "reference_chars": {
        "value": "15",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B147 (HC_MinRef)"
      },
      "minutes_per_step": {
        "value": "15",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B129 (CV_MinPerStep)"
      },
      "minutes_per_visit": {
        "value": "45",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B130 (CV_MinPerVisit)"
      },
      "minutes_per_document": {
        "value": "20",
        "basis": "sourced",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B131 (CV_MinPerDoc)"
      }
    },
    "patterns": [
      {
        "code": "WP-01",
        "name_ar": "مستند تملكه الحكومة أصلاً",
        "waste": "overprocessing",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D6"
        },
        "drives": "zero_input",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-02",
        "name_ar": "موافقة بلا قرار",
        "waste": "overprocessing",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D7"
        },
        "drives": "eliminate",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-03",
        "name_ar": "فجوة الانتظار",
        "waste": "waiting",
        "threshold": {
          "value": "0.2",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D8"
        },
        "drives": null,
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6: لا يختار علاجاً، فهو مؤشر فقط (T-200 §2 و §4)"
      },
      {
        "code": "WP-04",
        "name_ar": "تعدد نقاط التواصل",
        "waste": "motion",
        "threshold": {
          "value": "2",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D9"
        },
        "drives": "merge",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-05",
        "name_ar": "أتمتة ممكنة غير مستغلة",
        "waste": "skills",
        "threshold": {
          "value": "4",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D10"
        },
        "drives": null,
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6: لا يختار علاجاً، فهو مؤشر فقط (T-200 §2 و §4)"
      },
      {
        "code": "WP-06",
        "name_ar": "الاستثناء المتضخم",
        "waste": "defects",
        "threshold": {
          "value": "0.15",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D11"
        },
        "drives": null,
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6: لا يختار علاجاً، فهو مؤشر فقط (T-200 §2 و §4)"
      },
      {
        "code": "WP-07",
        "name_ar": "إعادة إدخال البيانات",
        "waste": "overprocessing",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D12"
        },
        "drives": "zero_input",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-08",
        "name_ar": "تشتت الجهات",
        "waste": "transport",
        "threshold": {
          "value": "3",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D13"
        },
        "drives": "zero_input",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-09",
        "name_ar": "تسليم داخلي",
        "waste": "transport",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D14"
        },
        "drives": "eliminate",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-10",
        "name_ar": "تدقيق متكرر",
        "waste": "overprocessing",
        "threshold": {
          "value": "2",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D15"
        },
        "drives": "merge",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-11",
        "name_ar": "إبلاغ يدوي",
        "waste": "overproduction",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D16"
        },
        "drives": "eliminate",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-12",
        "name_ar": "حضور خارج القناة",
        "waste": "motion",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D17"
        },
        "drives": "eliminate",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-13",
        "name_ar": "المتعامل ناقل للبيانات",
        "waste": "overprocessing",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D18"
        },
        "drives": "zero_input",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      },
      {
        "code": "WP-14",
        "name_ar": "تأكيد زائد",
        "waste": "overprocessing",
        "threshold": {
          "value": "1",
          "basis": "sourced",
          "source_ar": "ملف الأداة، 48_Pattern_Library!D19"
        },
        "drives": "simplify",
        "source_ar": "ملف الأداة، 50_Treatment_Engine!G6 (T-200 §2 و §4)"
      }
    ],
    "dictionary": [
      {
        "phrase": "إبلاغ",
        "pattern": "WP-11",
        "priority": 25
      },
      {
        "phrase": "إحالة",
        "pattern": "WP-09",
        "priority": 32
      }
    ],
    "complexity": [
      {
        "field": "back_approvals",
        "offset": "0",
        "multiplier": "7",
        "cap": "20",
        "source_ar": "ملف الأداة، 47_Digital_Complexity!K6"
      },
      {
        "field": "data_rerequests",
        "offset": "0",
        "multiplier": "7",
        "cap": "15",
        "source_ar": "ملف الأداة، 47_Digital_Complexity!K6"
      },
      {
        "field": "fields",
        "offset": "0",
        "multiplier": "0.5",
        "cap": "20",
        "source_ar": "ملف الأداة، 47_Digital_Complexity!K6"
      },
      {
        "field": "manual_interventions",
        "offset": "0",
        "multiplier": "5",
        "cap": "15",
        "source_ar": "ملف الأداة، 47_Digital_Complexity!K6"
      },
      {
        "field": "screens",
        "offset": "0",
        "multiplier": "4",
        "cap": "20",
        "source_ar": "ملف الأداة، 47_Digital_Complexity!K6"
      },
      {
        "field": "systems",
        "offset": "1",
        "multiplier": "5",
        "cap": "10",
        "source_ar": "ملف الأداة، 47_Digital_Complexity!K6"
      }
    ],
    "ranking": [
      {
        "key": "complexity",
        "name_ar": "التعقيد الإجرائي",
        "weight": "20",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B123 (PP_W_Complexity)؛ المقسوم عدد الأنماط المفعّلة لا 8 (T-200 §2)",
        "measures": [
          {
            "key": "pattern_share",
            "weight": "1",
            "scale": "direct",
            "direction": "higher_is_better"
          }
        ]
      },
      {
        "key": "digital_readiness",
        "name_ar": "الجاهزية الرقمية",
        "weight": null,
        "source_ar": "لا وزن له في وثائق المستودع لهذا الترتيب؛ تحدده الجهة. البعد من DS-04.R004",
        "measures": []
      },
      {
        "key": "regulatory_dependency",
        "name_ar": "الاعتمادية التنظيمية",
        "weight": null,
        "source_ar": "لا وزن له في وثائق المستودع لهذا الترتيب؛ تحدده الجهة. البعد من C25 الخطوة 3",
        "measures": []
      },
      {
        "key": "risk",
        "name_ar": "المخاطر",
        "weight": null,
        "source_ar": "لا وزن له في وثائق المستودع لهذا الترتيب؛ تحدده الجهة. البعد من C25 الخطوة 3",
        "measures": []
      },
      {
        "key": "value",
        "name_ar": "القيمة العامة",
        "weight": "25",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B124 (PP_W_Value)، وعدساتها B102 (PV_W_Customer) و B103 (PV_W_Gov) و B134 (CV_W_Aggregate) و B135 (CV_W_Individual)",
        "measures": [
          {
            "key": "customer_minutes",
            "weight": "20",
            "scale": "percentile",
            "direction": "higher_is_better"
          },
          {
            "key": "customer_minutes_yearly",
            "weight": "20",
            "scale": "percentile",
            "direction": "higher_is_better"
          },
          {
            "key": "processing_minutes",
            "weight": "35",
            "scale": "percentile",
            "direction": "higher_is_better"
          }
        ]
      },
      {
        "key": "volume",
        "name_ar": "الحجم السنوي",
        "weight": "25",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B122 (PP_W_Volume)",
        "measures": [
          {
            "key": "annual_volume",
            "weight": "1",
            "scale": "percentile",
            "direction": "higher_is_better"
          }
        ]
      },
      {
        "key": "waste",
        "name_ar": "أنماط الهدر",
        "weight": "30",
        "source_ar": "ملف الأداة، 01B_Settings_Engine!B121 (PP_W_Waste)",
        "measures": [
          {
            "key": "fired_patterns",
            "weight": "1",
            "scale": "percentile",
            "direction": "higher_is_better"
          }
        ]
      }
    ],
    "ranking_minimum": {
      "value": "3",
      "basis": "sourced",
      "source_ar": "ملف الأداة، 19_Exec_Dashboard!A55"
    }
  },
  "versions": [
    {
      "version": 1,
      "status": "draft",
      "approved_at": null
    }
  ]
}
```

`imported.json`: `saved.json` ومعه `import` التالي:

```json valid-import
{
  "import_no": 1,
  "content_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "file_id": "11111111-1111-4111-8111-111111111111",
  "file_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "imported_at": "2026-01-05T08:00:00+00:00",
  "edited_after": false,
  "tool_version": "2.0",
  "notice_ar": "قيم الملف غير معايرة",
  "compared_to": "platform",
  "changes": [
    {
      "field": "patterns.WP-09.threshold.value",
      "before": "1",
      "after": "2"
    }
  ],
  "items": [
    {
      "area": "patterns",
      "sheet": "48_Pattern_Library",
      "cell": "D14",
      "label": "WP-09",
      "value": "1",
      "status": "imported",
      "target": "patterns.WP-09.threshold",
      "reason": null,
      "ksa": false
    },
    {
      "area": "settings",
      "sheet": "01B_Settings_Engine",
      "cell": "B39",
      "label": "C_Currency",
      "value": "ريال سعودي",
      "status": "not_imported",
      "target": null,
      "reason": "currency",
      "ksa": true
    }
  ],
  "sheets": [
    {
      "sheet": "14_Payment_Sadad",
      "reason": "register",
      "ksa": true
    }
  ],
  "reasons": {
    "currency": "عملة نسخة السعودية",
    "register": "سجل إدخال"
  }
}
```

## 3. أمثلة غير صالحة (`invalid/`)

كل مثال هو `imported.json` بتغيير واحد في الموضع المذكور. ومعه سطره في `INVALID_EXPECTED`.

```json invalid-changes
{
  "value-without-source": {
    "keyword": "minLength",
    "text": "source_ar",
    "set": {
      "content.thresholds.agent_volume.source_ar": ""
    }
  },
  "silent-loss": {
    "keyword": "oneOf",
    "text": "items",
    "set": {
      "import.items.1.reason": null
    }
  },
  "unknown-status": {
    "keyword": "enum",
    "text": "status",
    "set": {
      "status": "active"
    }
  }
}
```

## 4. `audit-event` وحزمة السياسات: لا تغيير

الاستيراد يكتب الحدث القائم `zb.ruleset_saved` وفي `details`: ‏`origin` (`tool_import`) و `file_id` و `items` و `imported`، ورفضه `zb.write_rejected` بعملية `tool_import`. وحفظ الملف بأحداث موصل الملفات القائمة. والصلاحية القائمة `zb.ruleset.manage`. فلم يُستعمل الرقمان المحجوزان audit-event ‏1.46.0 والحزمة 1.36.0.

## 5. سطرا `README.md`

في الفهرس:

| [zb-ruleset.schema.json](zb-ruleset.schema.json) | نسخة قواعد الفرز لجهة: كل قيمة بأساسها ومصدرها، وحساب ملف الأداة إن استُوردت منه | Zero-Bureaucracy Engine (C25) |

وفي سجل النسخ:

| `zb-ruleset` | 1.0.0 | عقد جديد: نسخة قواعد الفرز وحساب استيرادها (T-203) | جديد |

ويلزم مع الضم أن يصير عدد العقود في `test_every_contract_is_discovered` ‏33.
