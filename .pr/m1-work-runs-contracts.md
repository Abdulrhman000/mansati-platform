# مقترح عقود T-421: `run` و `run-step` 1.0.0 و `audit-event` 1.55.0

المقترح للمعماري؛ لا تعديل مني على `docs/architecture/03-data-contracts/`. الكتل أدناه هي ما تختبره
`tests/proposed_contracts.py` نفسه. وقبل الضم يرد `POST /tasks/{id}/runs` و `GET /runs/{id}` بـ 409 `contract_pending`.

## 1. `run` 1.0.0 (جديد)

السبب: لا سجل اليوم لما عمل به الوكيل حين أنجز مهمة. ومحتوى اللقطة كاملاً في `$defs.snapshot_document`.

```json run
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:run:v1",
  "x-version": "1.0.0",
  "title": "Run",
  "description": "تشغيل مهمة بوكيل على لقطة ثابتة (السياق 27، T-421؛ DS-10.R007). حالاته ليست حالات المهمة، والمنتهي لا يتغير. وتنفيذ خطواته مهام في الطابور.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "project_id",
    "task_id",
    "status",
    "reason",
    "agent",
    "snapshot",
    "pipeline",
    "autonomy",
    "started_by",
    "started_at",
    "finished_at",
    "steps"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف التشغيل",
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
    "status": {
      "type": "string",
      "enum": [
        "running",
        "waiting",
        "succeeded",
        "failed",
        "stopped"
      ],
      "description": "running قائم، و succeeded اكتملت خطواته كلها، و failed توقف ورمزه في reason. و waiting و stopped محجوزان لـ T-437 ولا يُكتبان قبلها",
      "x-sensitivity": "internal"
    },
    "reason": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^[a-z][a-z0-9_]{0,63}$",
      "description": "رمز الفشل الثابت، بلا نص خطأ. من التشغيل: account_inactive و membership_lost و role_lost و task_closed و pipeline_changed و step_error، ومن مصدر الوكيل مثل agent_suspended، أو رمز سمته خطوة المسار",
      "x-sensitivity": "internal"
    },
    "agent": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "kind",
        "id",
        "member",
        "revision",
        "name"
      ],
      "properties": {
        "kind": {
          "type": "string",
          "enum": [
            "registered",
            "draft"
          ]
        },
        "id": {
          "type": "string",
          "format": "uuid"
        },
        "member": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^[a-z][a-z0-9_]{0,63}$"
        },
        "revision": {
          "type": "integer",
          "minimum": 0
        },
        "name": {
          "type": "string"
        }
      },
      "description": "من أين أُخذت اللقطة: وكيل مسجل برقم إصداره، أو عضو مسودة لم تُنشر برقم مراجعتها. ومسودتان بالمراجعة نفسها تفرقهما بصمة اللقطة",
      "x-sensitivity": "internal"
    },
    "snapshot": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "sha256",
        "skills",
        "models",
        "engines",
        "policy_bundle"
      ],
      "properties": {
        "id": {
          "type": "string",
          "format": "uuid"
        },
        "sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$"
        },
        "skills": {
          "type": "array",
          "minItems": 1,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "id",
              "version",
              "sha256"
            ],
            "properties": {
              "id": {
                "type": "string"
              },
              "version": {
                "type": "string"
              },
              "sha256": {
                "type": "string",
                "pattern": "^[0-9a-f]{64}$"
              }
            }
          }
        },
        "models": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "task_type",
              "reasoning_effort",
              "arabic_drafting",
              "timeout_seconds",
              "chain"
            ],
            "properties": {
              "task_type": {
                "type": "string"
              },
              "reasoning_effort": {
                "type": "string"
              },
              "arabic_drafting": {
                "type": "boolean"
              },
              "timeout_seconds": {
                "type": "number"
              },
              "chain": {
                "type": "array",
                "minItems": 1,
                "items": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "adapter",
                    "adapter_class",
                    "model",
                    "g2_certified",
                    "supports_reasoning_effort"
                  ],
                  "properties": {
                    "adapter": {
                      "type": "string"
                    },
                    "adapter_class": {
                      "type": "string"
                    },
                    "model": {
                      "type": "string"
                    },
                    "g2_certified": {
                      "type": "boolean"
                    },
                    "supports_reasoning_effort": {
                      "type": "boolean"
                    }
                  }
                }
              }
            }
          }
        },
        "engines": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "id",
              "version"
            ],
            "properties": {
              "id": {
                "type": "string"
              },
              "version": {
                "type": "string"
              }
            }
          }
        },
        "policy_bundle": {
          "type": "string"
        }
      },
      "description": "النسخ التي عمل بها التشغيل، بأرقامها وبصماتها",
      "x-sensitivity": "internal"
    },
    "pipeline": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "name",
        "version",
        "sha256"
      ],
      "properties": {
        "name": {
          "type": "string",
          "pattern": "^[a-z][a-z0-9_.]{0,63}$"
        },
        "version": {
          "type": "string",
          "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+$"
        },
        "sha256": {
          "type": "string",
          "pattern": "^[0-9a-f]{64}$"
        }
      },
      "description": "المسار المسجل وإصداره",
      "x-sensitivity": "internal"
    },
    "autonomy": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "requested",
        "effective"
      ],
      "properties": {
        "requested": {
          "type": "string",
          "enum": [
            "L0",
            "L1",
            "L2"
          ]
        },
        "effective": {
          "type": "string",
          "enum": [
            "L0",
            "L1",
            "L2"
          ]
        }
      },
      "description": "المستوى المطلوب والمستوى الذي عمل به: أدنى المطلوب واستقلالية الوكيل ونضجه وسقف كل مهارة فيه. فوق L2 يُرفض قبل البدء",
      "x-sensitivity": "internal"
    },
    "started_by": {
      "type": "string",
      "format": "uuid",
      "description": "من بدأه؛ يعمل بصلاحياته هو، وتُفحص قبل كل خطوة",
      "x-sensitivity": "internal"
    },
    "started_at": {
      "type": "string",
      "format": "date-time",
      "description": "وقت البدء",
      "x-sensitivity": "internal"
    },
    "finished_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "وقت الانتهاء",
      "x-sensitivity": "internal"
    },
    "steps": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object"
      },
      "description": "خطواته بترتيبها، كل منها بعقد run-step",
      "x-sensitivity": "internal"
    }
  },
  "$defs": {
    "snapshot_document": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "definition",
        "charter",
        "prompts",
        "skills",
        "models",
        "engines",
        "policy_bundle",
        "pipeline",
        "autonomy"
      ],
      "properties": {
        "definition": {
          "type": "object",
          "description": "تعريف الوكيل أو المسودة كما هو: الاسم والهدف والحزمة والمهارات والعدسة والمحيط والموضع والمشرف والنضج والأطر والاستقلالية والتفويض ووضع التنفيذ وحد التوكنز. وخارجه id و tenant_id و status و version و created_at و maturity_score: تعرّف صف الوكيل أو تاريخه لا عمله، ومرجعه ومراجعته في agent. و code فارغ في المسودة"
        },
        "charter": {
          "type": "object",
          "description": "الميثاق بنصه كاملاً"
        },
        "prompts": {
          "type": "array",
          "description": "تعليمات كل خطوة نموذج بنصها وبصمتها",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "step",
              "sha256",
              "text"
            ],
            "properties": {
              "step": {
                "type": "string",
                "pattern": "^[a-z][a-z0-9_]{0,63}$"
              },
              "sha256": {
                "type": "string",
                "pattern": "^[0-9a-f]{64}$"
              },
              "text": {
                "type": "string",
                "minLength": 1
              }
            }
          }
        },
        "skills": {
          "type": "array",
          "minItems": 1,
          "description": "كل مهارة بمعرّفها وإصدارها وبصمة ملفها والملف نفسه",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "id",
              "version",
              "sha256",
              "manifest"
            ],
            "properties": {
              "id": {
                "type": "string"
              },
              "version": {
                "type": "string"
              },
              "sha256": {
                "type": "string",
                "pattern": "^[0-9a-f]{64}$"
              },
              "manifest": {
                "type": "object"
              }
            }
          }
        },
        "models": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "task_type",
              "reasoning_effort",
              "arabic_drafting",
              "timeout_seconds",
              "chain"
            ],
            "properties": {
              "task_type": {
                "type": "string"
              },
              "reasoning_effort": {
                "type": "string"
              },
              "arabic_drafting": {
                "type": "boolean"
              },
              "timeout_seconds": {
                "type": "number"
              },
              "chain": {
                "type": "array",
                "minItems": 1,
                "items": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "adapter",
                    "adapter_class",
                    "model",
                    "g2_certified",
                    "supports_reasoning_effort"
                  ],
                  "properties": {
                    "adapter": {
                      "type": "string"
                    },
                    "adapter_class": {
                      "type": "string"
                    },
                    "model": {
                      "type": "string"
                    },
                    "g2_certified": {
                      "type": "boolean"
                    },
                    "supports_reasoning_effort": {
                      "type": "boolean"
                    }
                  }
                }
              }
            }
          },
          "description": "لكل نوع مهمة في المسار: المحولات والنماذج بترتيبها وما يغير ناتجها. فارغة لمسار بلا نموذج"
        },
        "engines": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "id",
              "version"
            ],
            "properties": {
              "id": {
                "type": "string"
              },
              "version": {
                "type": "string"
              }
            }
          },
          "description": "إصدارات محركات المنصة كلها"
        },
        "policy_bundle": {
          "type": "string",
          "description": "إصدار حزمة السياسات"
        },
        "pipeline": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "name",
            "version",
            "sha256"
          ],
          "properties": {
            "name": {
              "type": "string",
              "pattern": "^[a-z][a-z0-9_.]{0,63}$"
            },
            "version": {
              "type": "string",
              "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+$"
            },
            "sha256": {
              "type": "string",
              "pattern": "^[0-9a-f]{64}$"
            }
          }
        },
        "autonomy": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "requested",
            "effective"
          ],
          "properties": {
            "requested": {
              "type": "string",
              "enum": [
                "L0",
                "L1",
                "L2"
              ]
            },
            "effective": {
              "type": "string",
              "enum": [
                "L0",
                "L1",
                "L2"
              ]
            }
          }
        }
      },
      "description": "محتوى اللقطة كاملاً، مشفراً في work.agent_snapshots ومعنوناً ببصمته (sha256 لصيغة JSON بمفاتيح مرتبة). غياب جزء منه يرفض التشغيل باسمه (snapshot_incomplete). لا يخرج نصه من الواجهة."
    }
  }
}
```

## 2. `run-step` 1.0.0 (جديد)

```json run-step
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:run-step:v1",
  "x-version": "1.0.0",
  "title": "RunStep",
  "description": "خطوة في تشغيل مهمة (السياق 27، T-421). المنتهية لا تتغير، وتنفيذها مهمة واحدة في الطابور.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "run_id",
    "snapshot_id",
    "agent_revision",
    "position",
    "name",
    "kind",
    "status",
    "reason",
    "attempt",
    "inputs",
    "outputs",
    "started_at",
    "finished_at"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف الخطوة",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "description": "الجهة",
      "x-sensitivity": "internal"
    },
    "run_id": {
      "type": "string",
      "format": "uuid",
      "description": "تشغيلها",
      "x-sensitivity": "internal"
    },
    "snapshot_id": {
      "type": "string",
      "format": "uuid",
      "description": "اللقطة التي عملت بها",
      "x-sensitivity": "internal"
    },
    "agent_revision": {
      "type": "integer",
      "minimum": 0,
      "description": "رقم نسخة الوكيل، ظاهر مع كل نتيجة",
      "x-sensitivity": "internal"
    },
    "position": {
      "type": "integer",
      "minimum": 1,
      "description": "ترتيبها",
      "x-sensitivity": "internal"
    },
    "name": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9_]{0,63}$",
      "description": "اسمها في المسار",
      "x-sensitivity": "internal"
    },
    "kind": {
      "type": "string",
      "enum": [
        "deterministic",
        "model"
      ],
      "description": "كود، أو استدعاء نموذج",
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "succeeded",
        "failed"
      ],
      "description": "pending لم تنته: أولها في تشغيل قائم هي الجارية أو التالية، وفي تشغيل منتهٍ لم تُنفذ",
      "x-sensitivity": "internal"
    },
    "reason": {
      "type": [
        "string",
        "null"
      ],
      "pattern": "^[a-z][a-z0-9_]{0,63}$",
      "description": "رمز الفشل الثابت",
      "x-sensitivity": "internal"
    },
    "attempt": {
      "type": [
        "integer",
        "null"
      ],
      "minimum": 1,
      "description": "محاولة الطابور التي أنهتها؛ فارغ إن ماتت مهمتها أو لم تُنفذ",
      "x-sensitivity": "internal"
    },
    "inputs": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "type",
          "id",
          "sha256"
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
          }
        }
      },
      "description": "ما قرأته: مرجع كل سجل وبصمته",
      "x-sensitivity": "internal"
    },
    "outputs": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "type",
          "id",
          "sha256"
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
          }
        }
      },
      "description": "ما كتبته: مرجع كل سجل وبصمته. و work_step مرجعها هي حين يُحفظ ناتجها مشفراً معها",
      "x-sensitivity": "internal"
    },
    "started_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "بداية المحاولة التي أنهتها",
      "x-sensitivity": "internal"
    },
    "finished_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "وقت الانتهاء",
      "x-sensitivity": "internal"
    }
  }
}
```

## 3. `audit-event` 1.55.0: ثلاثة إجراءات

التفاصيل معرّفات ورموز ومستويات ونسخ، بلا نص من المهمة ولا من الميثاق. ورفض البدء (`run.refused`) على مورد المهمة لأن التشغيل لم يوجد، ومعه المستوى المطلوب.

```json audit-actions
[
  "run.started",
  "run.refused",
  "run.finished"
]
```

## التوافق

العقدان جديدان، وتوسيع `action` في `audit-event` MINOR كسوابقه. لا مستهلك قائماً يتغير. العقود المستودعة تصير 38 عند الضم، فيتغير العدد في `tests/unit/test_contracts.py`.

## أسطر سجل التغيير في README العقود

| العقد | الإصدار | التغيير | التوافق |
|---|---|---|---|
| `run` | 1.0.0 | عقد جديد: تشغيل مهمة بلقطة الوكيل ومستواه، ومحتوى اللقطة (السياق 27، T-421) | جديد |
| `run-step` | 1.0.0 | عقد جديد: خطوة التشغيل بمراجع مداخلها ومخارجها وبصماتها (السياق 27، T-421) | جديد |
| `audit-event` | 1.55.0 | `run.started` و `run.refused` و `run.finished` (T-421) | MINOR: توسيع enum |
