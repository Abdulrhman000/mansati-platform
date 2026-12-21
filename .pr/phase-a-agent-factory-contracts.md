# مقترحات عقود T-114 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّت `proposed_studio` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، فما اختُبر هو ما كُتب هنا.

**الحجب حتى الضم:** كل عمليات `/studio/builds` ترد 409 `contract_pending` ما دام `agent-charter` أو `agent-team-plan` أو أي إجراء تدقيق أدناه غائباً. مقترح النموذج وحده محجوب كذلك حتى يضم `model-invocation` النوع `agent_charter`، وبقية المصنع تعمل بلا نموذج.

## 1. `agent-charter` 1.0.0 (عقد جديد: `agent-charter.schema.json`)

**السبب (C22؛ DS-03.R001، DS-03.R008، DS-03.R009):** 02 يسميه مخرجاً لـ C22. فئة كل بُعد (`builtin` أو `policy` أو `discovered`) هي قاعدة 80/15/5 في الوثيقة.

**التوافق:** عقد جديد، لا مستهلك سابق.

```json agent-charter
{
 "$schema": "https://json-schema.org/draft/2020-12/schema",
 "$id": "urn:mansati:contracts:agent-charter:v1",
 "x-version": "1.0.0",
 "title": "AgentCharter",
 "description": "ميثاق وكيل من جملة هدف (C22؛ DS-03.R001، DS-03.R009): يكتبه المصنع من قالب المجال وإجابات الإنسان، والعميل لا يكتب موجّهاً. كل بُعد من فئة واحدة: ثابت أو سياسة أو مكتشف.",
 "type": "object",
 "additionalProperties": false,
 "required": [
  "domain",
  "domain_name_ar",
  "blueprint_version",
  "goal_ar",
  "persona_ar",
  "steps_ar",
  "constraints_ar",
  "failure_criteria_ar",
  "subtasks",
  "tools",
  "dimensions",
  "questions",
  "llm_assisted"
 ],
 "properties": {
  "domain": {
   "type": "string",
   "pattern": "^[a-z][a-z0-9_]{1,39}$",
   "x-sensitivity": "internal"
  },
  "domain_name_ar": {
   "type": "string",
   "minLength": 1,
   "maxLength": 300,
   "x-sensitivity": "internal"
  },
  "blueprint_version": {
   "type": "string",
   "minLength": 1,
   "maxLength": 40,
   "description": "نسخة القالب المشترك والمجال",
   "x-sensitivity": "internal"
  },
  "goal_ar": {
   "type": "string",
   "minLength": 1,
   "maxLength": 500,
   "description": "جملة الهدف كما كتبها المستخدم",
   "x-sensitivity": "internal"
  },
  "persona_ar": {
   "type": "string",
   "minLength": 1,
   "maxLength": 300,
   "x-sensitivity": "internal"
  },
  "steps_ar": {
   "type": "array",
   "items": {
    "type": "string",
    "minLength": 1,
    "maxLength": 300
   },
   "minItems": 1,
   "maxItems": 10,
   "x-sensitivity": "internal"
  },
  "constraints_ar": {
   "type": "array",
   "items": {
    "type": "string",
    "minLength": 1,
    "maxLength": 300
   },
   "maxItems": 10,
   "description": "قيود إضافية فوق الأبعاد؛ لا تلغي بُعداً ثابتاً",
   "x-sensitivity": "internal"
  },
  "failure_criteria_ar": {
   "type": "array",
   "items": {
    "type": "string",
    "minLength": 1,
    "maxLength": 300
   },
   "minItems": 1,
   "maxItems": 10,
   "x-sensitivity": "internal"
  },
  "subtasks": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "id",
     "title_ar"
    ],
    "properties": {
     "id": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9_]{1,39}$"
     },
     "title_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 300
     }
    }
   },
   "minItems": 1,
   "description": "من القائمة المغلقة للمجال (DS-03.R002)",
   "x-sensitivity": "internal"
  },
  "tools": {
   "type": "array",
   "maxItems": 0,
   "description": "لا أدوات قبل V1.1",
   "x-sensitivity": "internal"
  },
  "dimensions": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "id",
     "title_ar",
     "class",
     "rule_ar",
     "angle"
    ],
    "properties": {
     "id": {
      "type": "string",
      "pattern": "^[a-z][A-Za-z0-9_.]{1,60}$"
     },
     "title_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 300
     },
     "class": {
      "type": "string",
      "enum": [
       "builtin",
       "policy",
       "discovered"
      ]
     },
     "rule_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 300
     },
     "angle": {
      "type": [
       "string",
       "null"
      ],
      "enum": [
       "operations",
       "risk",
       "experience",
       "legal",
       null
      ]
     }
    }
   },
   "minItems": 1,
   "description": "builtin لا يُسأل عنه العميل؛ policy إجابة سؤال؛ discovered قرار حالة كشفها التشغيل الجاف",
   "x-sensitivity": "internal"
  },
  "questions": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "id",
     "title_ar",
     "text_ar",
     "angle",
     "options",
     "answer"
    ],
    "properties": {
     "id": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9_]{1,39}$"
     },
     "title_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 300
     },
     "text_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 300
     },
     "angle": {
      "type": "string",
      "enum": [
       "operations",
       "risk",
       "experience",
       "legal"
      ]
     },
     "options": {
      "type": "array",
      "items": {
       "type": "object",
       "additionalProperties": false,
       "required": [
        "id",
        "label_ar",
        "recommended"
       ],
       "properties": {
        "id": {
         "type": "string",
         "pattern": "^[a-z][a-z0-9_]{1,39}$"
        },
        "label_ar": {
         "type": "string",
         "minLength": 1,
         "maxLength": 300
        },
        "recommended": {
         "type": "boolean"
        }
       }
      },
      "minItems": 2,
      "maxItems": 5
     },
     "answer": {
      "type": [
       "string",
       "null"
      ],
      "maxLength": 40
     }
    }
   },
   "minItems": 3,
   "maxItems": 5,
   "description": "من 3 إلى 5 أسئلة اختيار من متعدد (DS-03.R008)",
   "x-sensitivity": "internal"
  },
  "llm_assisted": {
   "type": "boolean",
   "description": "قَبِل إنسان نصاً اقترحه نموذج",
   "x-sensitivity": "internal"
  }
 }
}
```

## 2. `agent-team-plan` 1.0.0 (عقد جديد: `agent-team-plan.schema.json`)

**السبب (C22؛ DS-03.R028، DS-09.R003؛ CR-004 البند 8 (أ) و (ج)):** الخطة بأعضائها و `invocation_reason` لكل خبير، وتقرير التشغيل الجاف، والختم والقرارات. `autonomy.level` مقصور على `L0` في هذه النسخة لأن النضج يُكتسب بعد النشر.

**التوافق:** عقد جديد. لا يغيّر `agent-definition`: الوكيل المنشور يبقى بعقده.

```json agent-team-plan
{
 "$schema": "https://json-schema.org/draft/2020-12/schema",
 "$id": "urn:mansati:contracts:agent-team-plan:v1",
 "x-version": "1.0.0",
 "title": "AgentTeamPlan",
 "description": "خطة فرقة من المصنع (C22): ميثاقها وأعضاؤها وسبب استدعاء كل منهم وتقرير التشغيل الجاف وختمها وقراراتها البشرية. لا نشر بلا موافقة كل مشرف واعتماد الإدارة.",
 "type": "object",
 "additionalProperties": false,
 "required": [
  "id",
  "tenant_id",
  "source",
  "status",
  "revision",
  "seal",
  "framework",
  "charter",
  "members",
  "deferred",
  "dry_run",
  "proposal",
  "stages",
  "approvals",
  "created_by",
  "created_at",
  "updated_at",
  "submitted_by",
  "submitted_at",
  "deployed_by",
  "deployed_at"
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
  "source": {
   "type": "string",
   "enum": [
    "goal",
    "institutional_advisor"
   ],
   "x-sensitivity": "internal"
  },
  "status": {
   "type": "string",
   "enum": [
    "draft",
    "tested",
    "submitted",
    "rejected",
    "deployed"
   ],
   "x-sensitivity": "internal"
  },
  "revision": {
   "type": "integer",
   "minimum": 0,
   "description": "تزيد مع كل تقديم؛ القرار مربوط بها",
   "x-sensitivity": "internal"
  },
  "seal": {
   "type": [
    "string",
    "null"
   ],
   "pattern": "^[a-f0-9]{64}$",
   "description": "SHA-256 على الخطة كاملة وهوية من ختمها",
   "x-sensitivity": "internal"
  },
  "framework": {
   "type": [
    "object",
    "null"
   ],
   "additionalProperties": false,
   "required": [
    "framework_id",
    "version_id",
    "code",
    "gap_run_id",
    "gaps_computed_at"
   ],
   "properties": {
    "framework_id": {
     "type": "string",
     "format": "uuid"
    },
    "version_id": {
     "type": "string",
     "format": "uuid"
    },
    "code": {
     "type": "string",
     "minLength": 1,
     "maxLength": 40
    },
    "gap_run_id": {
     "type": "string",
     "format": "uuid"
    },
    "gaps_computed_at": {
     "type": "string",
     "format": "date-time"
    }
   },
   "description": "مصدر الاستشاري المؤسسي؛ null لفرقة من هدف",
   "x-sensitivity": "internal"
  },
  "charter": {
   "$ref": "urn:mansati:contracts:agent-charter:v1",
   "x-sensitivity": "internal"
  },
  "members": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "key",
     "lens",
     "name_ar",
     "goal_ar",
     "pack",
     "skills",
     "unit",
     "criterion_codes",
     "invocation_reason",
     "autonomy",
     "supervisor_user_id",
     "agent_id"
    ],
    "properties": {
     "key": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9_]{1,39}$"
     },
     "lens": {
      "type": "string",
      "enum": [
       "macro",
       "micro"
      ]
     },
     "name_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200
     },
     "goal_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 2000
     },
     "pack": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9_]{1,39}$"
     },
     "skills": {
      "type": "array",
      "items": {
       "type": "string",
       "minLength": 1,
       "maxLength": 150
      },
      "minItems": 1
     },
     "unit": {
      "type": [
       "object",
       "null"
      ],
      "additionalProperties": false,
      "required": [
       "id",
       "code",
       "name_ar"
      ],
      "properties": {
       "id": {
        "type": "string",
        "format": "uuid"
       },
       "code": {
        "type": "string",
        "minLength": 1,
        "maxLength": 40
       },
       "name_ar": {
        "type": "string",
        "minLength": 1,
        "maxLength": 300
       }
      }
     },
     "criterion_codes": {
      "type": "array",
      "items": {
       "type": "string",
       "minLength": 1,
       "maxLength": 20
      }
     },
     "invocation_reason": {
      "type": "object",
      "additionalProperties": false,
      "required": [
       "code",
       "text_ar",
       "gap_ids"
      ],
      "properties": {
       "code": {
        "type": "string",
        "enum": [
         "macro_synthesis",
         "open_gaps_in_unit",
         "open_gaps_in_criterion",
         "goal_request"
        ]
       },
       "text_ar": {
        "type": "string",
        "minLength": 1,
        "maxLength": 300
       },
       "gap_ids": {
        "type": "array",
        "items": {
         "type": "string",
         "format": "uuid"
        }
       }
      },
      "description": "سبب استدعاء هذا الخبير (CR-004 البند 8 (ج))"
     },
     "autonomy": {
      "type": "object",
      "additionalProperties": false,
      "required": [
       "level",
       "mode",
       "label_ar"
      ],
      "properties": {
       "level": {
        "type": "string",
        "enum": [
         "L0"
        ]
       },
       "mode": {
        "type": "string",
        "enum": [
         "simulation"
        ]
       },
       "label_ar": {
        "type": "string",
        "enum": [
         "محاكاة"
        ]
       }
      },
      "description": "كل وكيل يبدأ L0؛ الاسم عرض (CR-004 البند 8 (أ))"
     },
     "supervisor_user_id": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "personal"
     },
     "agent_id": {
      "type": [
       "string",
       "null"
      ],
      "format": "uuid"
     }
    }
   },
   "description": "فارغة لمجال بلا مهارات معتمدة؛ لا تُختبر ولا تُقدَّم",
   "x-sensitivity": "internal"
  },
  "deferred": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "unit_code",
     "criterion_codes",
     "gap_ids"
    ],
    "properties": {
     "unit_code": {
      "type": [
       "string",
       "null"
      ],
      "maxLength": 40
     },
     "criterion_codes": {
      "type": "array",
      "items": {
       "type": "string",
       "minLength": 1,
       "maxLength": 20
      }
     },
     "gap_ids": {
      "type": "array",
      "items": {
       "type": "string",
       "format": "uuid"
      }
     }
    }
   },
   "description": "ما زاد على حد الفرقة",
   "x-sensitivity": "internal"
  },
  "dry_run": {
   "type": [
    "object",
    "null"
   ],
   "additionalProperties": false,
   "required": [
    "execution_mode",
    "executed",
    "total",
    "counts",
    "shares_percent",
    "targets_percent",
    "within_targets",
    "builtin_dimension_percent",
    "unresolved",
    "cases"
   ],
   "properties": {
    "execution_mode": {
     "const": "dry_run"
    },
    "executed": {
     "const": false
    },
    "total": {
     "type": "integer",
     "minimum": 1
    },
    "counts": {
     "type": "object",
     "additionalProperties": false,
     "required": [
      "auto",
      "review",
      "escalate"
     ],
     "properties": {
      "auto": {
       "type": "integer",
       "minimum": 0
      },
      "review": {
       "type": "integer",
       "minimum": 0
      },
      "escalate": {
       "type": "integer",
       "minimum": 0
      }
     }
    },
    "shares_percent": {
     "type": "object",
     "additionalProperties": false,
     "required": [
      "auto",
      "review",
      "escalate"
     ],
     "properties": {
      "auto": {
       "type": "string",
       "pattern": "^(100|[0-9]{1,2})\\.[0-9]$"
      },
      "review": {
       "type": "string",
       "pattern": "^(100|[0-9]{1,2})\\.[0-9]$"
      },
      "escalate": {
       "type": "string",
       "pattern": "^(100|[0-9]{1,2})\\.[0-9]$"
      }
     }
    },
    "targets_percent": {
     "type": "object",
     "additionalProperties": false,
     "required": [
      "auto_min",
      "escalate_max"
     ],
     "properties": {
      "auto_min": {
       "type": "integer",
       "minimum": 0,
       "maximum": 100
      },
      "escalate_max": {
       "type": "integer",
       "minimum": 0,
       "maximum": 100
      }
     }
    },
    "within_targets": {
     "type": "boolean"
    },
    "builtin_dimension_percent": {
     "type": "string",
     "pattern": "^(100|[0-9]{1,2})\\.[0-9]$"
    },
    "unresolved": {
     "type": "array",
     "items": {
      "type": "string",
      "pattern": "^[a-z][A-Za-z0-9_.]{1,60}$"
     }
    },
    "cases": {
     "type": "array",
     "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
       "id",
       "title_ar",
       "source",
       "member",
       "dimension",
       "outcome",
       "rule_ar",
       "resolved",
       "intended_actions",
       "executed"
      ],
      "properties": {
       "id": {
        "type": "string",
        "pattern": "^[a-z][A-Za-z0-9_.]{1,60}$"
       },
       "title_ar": {
        "type": "string",
        "minLength": 1,
        "maxLength": 300
       },
       "source": {
        "type": "string",
        "enum": [
         "synthetic",
         "historical"
        ]
       },
       "member": {
        "type": "string",
        "pattern": "^[a-z][a-z0-9_]{1,39}$"
       },
       "dimension": {
        "type": [
         "string",
         "null"
        ],
        "maxLength": 40
       },
       "outcome": {
        "type": "string",
        "enum": [
         "auto",
         "review",
         "escalate"
        ]
       },
       "rule_ar": {
        "type": "string",
        "minLength": 1,
        "maxLength": 300
       },
       "resolved": {
        "type": "boolean"
       },
       "intended_actions": {
        "type": "array",
        "items": {
         "type": "object",
         "additionalProperties": false,
         "required": [
          "skill",
          "stage",
          "action_ar",
          "requires_human_approval"
         ],
         "properties": {
          "skill": {
           "type": "string",
           "minLength": 1,
           "maxLength": 150
          },
          "stage": {
           "type": "string",
           "enum": [
            "think",
            "review",
            "execute",
            "improve"
           ]
          },
          "action_ar": {
           "type": "string",
           "minLength": 1,
           "maxLength": 300
          },
          "requires_human_approval": {
           "type": "boolean"
          }
         }
        }
       },
       "executed": {
        "const": false
       }
      }
     },
     "minItems": 1
    }
   },
   "description": "تقرير 80/15/5؛ null بعد أي تعديل",
   "x-sensitivity": "internal"
  },
  "proposal": {
   "type": [
    "object",
    "null"
   ],
   "additionalProperties": false,
   "required": [
    "id",
    "status",
    "text",
    "code",
    "llm_assisted",
    "invocation_id"
   ],
   "properties": {
    "id": {
     "type": "string",
     "format": "uuid"
    },
    "status": {
     "type": "string",
     "enum": [
      "queued",
      "pending_review",
      "failed",
      "accepted",
      "rejected"
     ]
    },
    "text": {
     "type": [
      "object",
      "null"
     ]
    },
    "code": {
     "type": [
      "string",
      "null"
     ],
     "maxLength": 60
    },
    "llm_assisted": {
     "const": true
    },
    "invocation_id": {
     "type": [
      "string",
      "null"
     ],
     "format": "uuid"
    }
   },
   "description": "نص اقترحه نموذج؛ لا يدخل الميثاق إلا بقبول إنسان",
   "x-sensitivity": "internal"
  },
  "stages": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "id",
     "name_ar",
     "state"
    ],
    "properties": {
     "id": {
      "type": "string",
      "enum": [
       "goal",
       "discovery",
       "charter",
       "checks",
       "dry_run",
       "signature",
       "supervisor_approval",
       "management_approval",
       "deployment"
      ]
     },
     "name_ar": {
      "type": "string",
      "minLength": 1,
      "maxLength": 60
     },
     "state": {
      "type": "string",
      "enum": [
       "done",
       "current",
       "pending",
       "rejected"
      ]
     }
    }
   },
   "minItems": 9,
   "maxItems": 9,
   "x-sensitivity": "internal"
  },
  "approvals": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "kind",
     "decision",
     "reason",
     "decided_by",
     "decided_at"
    ],
    "properties": {
     "kind": {
      "type": "string",
      "enum": [
       "supervisor",
       "management"
      ]
     },
     "decision": {
      "type": "string",
      "enum": [
       "approved",
       "rejected"
      ]
     },
     "reason": {
      "type": [
       "string",
       "null"
      ],
      "maxLength": 500
     },
     "decided_by": {
      "type": "string",
      "format": "uuid",
      "x-sensitivity": "personal"
     },
     "decided_at": {
      "type": "string",
      "format": "date-time"
     }
    }
   },
   "x-sensitivity": "internal"
  },
  "created_by": {
   "type": "string",
   "format": "uuid",
   "x-sensitivity": "personal"
  },
  "created_at": {
   "type": "string",
   "format": "date-time",
   "x-sensitivity": "internal"
  },
  "updated_at": {
   "type": "string",
   "format": "date-time",
   "x-sensitivity": "internal"
  },
  "submitted_by": {
   "type": [
    "string",
    "null"
   ],
   "format": "uuid",
   "x-sensitivity": "personal"
  },
  "submitted_at": {
   "type": [
    "string",
    "null"
   ],
   "format": "date-time",
   "x-sensitivity": "internal"
  },
  "deployed_by": {
   "type": [
    "string",
    "null"
   ],
   "format": "uuid",
   "x-sensitivity": "personal"
  },
  "deployed_at": {
   "type": [
    "string",
    "null"
   ],
   "format": "date-time",
   "x-sensitivity": "internal"
  }
 }
}
```

## 3. `audit-event`: النسخة التالية عند الدمج (MINOR: توسيع enum)

**السبب:** كل خطوة وقرار في المصنع حدث مدقق. تفاصيلها معرّفات وأعداد ورموز، بلا نص الهدف ولا سبب القرار. تُضاف القيم إلى النسخة التالية لما يكون على `main` وقت الدمج (T-103 يأخذ 1.23.0 و T-111 التي تليها). الكود يفحص أسماء الإجراءات (`documents.ACTIONS`) لا رقم النسخة.

```json audit-actions
[
 "studio.build_created",
 "studio.build_updated",
 "studio.proposal_queued",
 "studio.proposal_ready",
 "studio.proposal_failed",
 "studio.proposal_decided",
 "studio.dry_run_completed",
 "studio.submitted",
 "studio.approved",
 "studio.rejected",
 "studio.deployed",
 "studio.deploy_rejected"
]
```

## 4. `model-invocation`: النسخة التالية عند الدمج (1.3.0 على أساس هذا الفرع؛ MINOR: توسيع enum)

`task_type` يضيف `agent_charter`. مدخله في `config/model-routing.yaml` موجود ومحجوب بـ `PROPOSED_TASK_TYPES`، فيُفعَّل بضم العقد (وتُفرَّغ القائمة حينها).

```json task-types
[
 "agent_charter"
]
```

## سطور `README.md` (الفهرس وسجل التغييرات)

| العقد | النسخة | التغيير | التوافق |
|---|---|---|---|
| `agent-charter` | 1.0.0 (جديد) | ميثاق الوكيل من المصنع: الشخصية والخطوات والقيود والأبعاد بفئاتها والأسئلة (C22، T-114) | عقد جديد |
| `agent-team-plan` | 1.0.0 (جديد) | خطة الفرقة: الأعضاء و `invocation_reason` وتقرير 80/15/5 والختم والقرارات (C22، T-114) | عقد جديد |
| `audit-event` | التالية | 12 إجراء `studio.*` (T-114) | MINOR: توسيع enum |
| `model-invocation` | التالية (1.3.0) | `task_type` يضيف `agent_charter` (T-114) | MINOR: توسيع enum |

عدد العقود يصير 23: يُحدَّث `test_twenty_one_contracts_are_discovered` وتُضاف أمثلة `tests/fixtures/contracts/` للعقدين. مخرجات اختبار القبول في `tests/integration/test_studio_pg.py` صالحة أمثلةً.
