# مقترحات عقود T-115 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّت `proposed_advisor` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، فما اختُبر هو ما كُتب هنا.

**الحجب حتى الضم:** كل عمليات `/advisor` ترد 409 `contract_pending` ما دام `proposal` أو أي إجراء تدقيق أدناه غائباً، والرادار يتجاوز الحدث بلا أثر ولا خطأ. لا يضيع إنذار: حالة الرادار تبقى فارغة، فأول تشغيل للفجوات بعد الضم يرفع كل القائم.

## 1. `proposal` 1.0.0 (عقد جديد: `proposal.schema.json`)

**السبب (C23؛ DS-03.R018):** 02 يسميه مخرج C23: مقترح بالدليل والمحرك والسجل المقترح. `decision_record_id` إلزامي في العقد وفي القاعدة.

**التوافق:** عقد جديد، لا مستهلك سابق.

```json proposal
{
 "$schema": "https://json-schema.org/draft/2020-12/schema",
 "$id": "urn:mansati:contracts:proposal:v1",
 "x-version": "1.0.0",
 "title": "Proposal",
 "description": "مقترح الاستشاري (C23؛ DS-03.R018): إنذار من رادار الفجوات أو نتيجة مهارة، بدليله ومحركه وسجل قراره والسجل المقترح. لا يُنفَّذ شيء منه، وقبوله قرار مسجَّل فقط.",
 "type": "object",
 "additionalProperties": false,
 "required": [
  "id",
  "tenant_id",
  "kind",
  "code",
  "skill_id",
  "lens",
  "status",
  "title_ar",
  "action_ar",
  "subject_id",
  "framework_id",
  "criterion_key",
  "node_code",
  "unit_id",
  "severity",
  "previous_severity",
  "reason",
  "period",
  "sources",
  "facts",
  "evidence_item_ids",
  "decision_record_id",
  "engine_id",
  "engine_version",
  "suggested_register",
  "situation",
  "llm_assisted",
  "requires_human_approval",
  "still_observed",
  "supersedes",
  "superseded_by",
  "created_at",
  "updated_at",
  "decisions"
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
  "kind": {
   "type": "string",
   "enum": [
    "gap_new",
    "gap_worsened",
    "gap_returned",
    "early_warning",
    "skill"
   ],
   "description": "فجوة جديدة أو ازدادت شدتها أو عادت بعد زوالها، أو إنذار مبكر (ليس فجوة، Q-297)، أو نتيجة مهارة استشارية",
   "x-sensitivity": "internal"
  },
  "code": {
   "type": "string",
   "pattern": "^[a-z][a-z0-9_]{2,59}$",
   "description": "نوع الفجوة أو رمز النتيجة؛ منه تُبنى النصوص العربية بقالب ثابت",
   "x-sensitivity": "internal"
  },
  "skill_id": {
   "type": [
    "string",
    "null"
   ],
   "pattern": "^[a-z][a-z0-9_]*\\.[a-z][a-z0-9_]*$",
   "description": "إلزامي إن كان kind=skill",
   "x-sensitivity": "internal"
  },
  "lens": {
   "type": "string",
   "enum": [
    "micro",
    "macro"
   ],
   "description": "micro داخل وحدة واحدة، و macro عبر الوحدات",
   "x-sensitivity": "internal"
  },
  "status": {
   "type": "string",
   "enum": [
    "open",
    "accepted",
    "rejected",
    "deferred",
    "superseded"
   ],
   "description": "superseded حين يحل محله مقترح أحدث للموضوع نفسه؛ وما عداه قرار بشري",
   "x-sensitivity": "internal"
  },
  "title_ar": {
   "type": "string",
   "minLength": 1,
   "maxLength": 300,
   "x-sensitivity": "internal"
  },
  "action_ar": {
   "type": "string",
   "minLength": 1,
   "maxLength": 500,
   "description": "ما يُقترح على الإنسان أن ينظر فيه؛ لا يُنفَّذ آلياً",
   "x-sensitivity": "internal"
  },
  "subject_id": {
   "type": "string",
   "format": "uuid",
   "description": "معرّف ثابت للموضوع عبر التشغيلات: معرّف الفجوة أو الإنذار، أو موضوع المهارة",
   "x-sensitivity": "internal"
  },
  "framework_id": {
   "type": [
    "string",
    "null"
   ],
   "format": "uuid",
   "x-sensitivity": "internal"
  },
  "criterion_key": {
   "type": [
    "string",
    "null"
   ],
   "maxLength": 100,
   "description": "مفتاح نطاق الصلاحية؛ null لما يخص الإطار كله أو الوحدة",
   "x-sensitivity": "internal"
  },
  "node_code": {
   "type": [
    "string",
    "null"
   ],
   "maxLength": 20,
   "x-sensitivity": "internal"
  },
  "unit_id": {
   "type": [
    "string",
    "null"
   ],
   "format": "uuid",
   "x-sensitivity": "internal"
  },
  "severity": {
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
   "description": "شدة الفجوة؛ null لإنذار أو نتيجة مهارة",
   "x-sensitivity": "internal"
  },
  "previous_severity": {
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
   "x-sensitivity": "internal"
  },
  "reason": {
   "type": [
    "string",
    "null"
   ],
   "maxLength": 60,
   "x-sensitivity": "internal"
  },
  "period": {
   "type": [
    "string",
    "null"
   ],
   "maxLength": 10,
   "x-sensitivity": "internal"
  },
  "sources": {
   "type": "array",
   "description": "السجلات التي جاء منها، ومنها غير المعتمد؛ ليست سنداً",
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
      "maxLength": 40
     },
     "ref": {
      "type": "string",
      "minLength": 1,
      "maxLength": 150
     }
    }
   },
   "x-sensitivity": "internal"
  },
  "facts": {
   "type": "array",
   "description": "كل رقم بدليله المعتمد؛ لا رقم في النص",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "key",
     "period",
     "value",
     "evidence_item_ids"
    ],
    "properties": {
     "key": {
      "type": "string",
      "enum": [
       "actual",
       "target",
       "first",
       "last",
       "benchmark"
      ]
     },
     "period": {
      "type": [
       "string",
       "null"
      ],
      "maxLength": 10
     },
     "value": {
      "type": "string",
      "pattern": "^-?\\d+(\\.\\d+)?$"
     },
     "evidence_item_ids": {
      "type": "array",
      "minItems": 1,
      "uniqueItems": true,
      "items": {
       "type": "string",
       "format": "uuid"
      }
     }
    }
   },
   "x-sensitivity": "confidential"
  },
  "evidence_item_ids": {
   "type": "array",
   "uniqueItems": true,
   "items": {
    "type": "string",
    "format": "uuid"
   },
   "description": "الأدلة المعتمدة وحدها؛ فارغة حين يكون المقترح عن غياب الدليل",
   "x-sensitivity": "internal"
  },
  "decision_record_id": {
   "type": "string",
   "format": "uuid",
   "description": "سجل القرار الذي جاء منه؛ إلزامي: لا مقترح بلا decision-record",
   "x-sensitivity": "internal"
  },
  "engine_id": {
   "type": "string",
   "pattern": "^[a-z][a-z0-9_.]{2,60}$",
   "x-sensitivity": "internal"
  },
  "engine_version": {
   "type": "string",
   "pattern": "^\\d+\\.\\d+\\.\\d+$",
   "x-sensitivity": "internal"
  },
  "suggested_register": {
   "type": "string",
   "enum": [
    "top_leadership",
    "department_head",
    "executive_staff",
    "customer"
   ],
   "description": "السجل المقترح من مصفوفة C26 بالعدسة",
   "x-sensitivity": "internal"
  },
  "situation": {
   "type": "string",
   "enum": [
    "achievement",
    "early_warning"
   ],
   "x-sensitivity": "internal"
  },
  "llm_assisted": {
   "type": "boolean",
   "const": false,
   "description": "نص المقترح قالب ثابت بلا نموذج في هذا الإصدار",
   "x-sensitivity": "internal"
  },
  "requires_human_approval": {
   "type": "boolean",
   "const": true,
   "x-sensitivity": "internal"
  },
  "still_observed": {
   "type": [
    "boolean",
    "null"
   ],
   "description": "هل ظهر الموضوع في آخر تشغيل للرادار؛ null لنتيجة مهارة",
   "x-sensitivity": "internal"
  },
  "supersedes": {
   "type": [
    "string",
    "null"
   ],
   "format": "uuid",
   "x-sensitivity": "internal"
  },
  "superseded_by": {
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
  "updated_at": {
   "type": "string",
   "format": "date-time",
   "x-sensitivity": "internal"
  },
  "decisions": {
   "type": "array",
   "items": {
    "type": "object",
    "additionalProperties": false,
    "required": [
     "decision",
     "reason",
     "decided_by",
     "decided_at"
    ],
    "properties": {
     "decision": {
      "type": "string",
      "enum": [
       "accepted",
       "rejected",
       "deferred"
      ]
     },
     "reason": {
      "type": "string",
      "minLength": 3,
      "maxLength": 500,
      "x-sensitivity": "confidential"
     },
     "decided_by": {
      "type": "string",
      "description": "معرّف المستخدم، أو *** لمن لا يملك org.personal.read وليس صاحب القرار",
      "x-sensitivity": "personal"
     },
     "decided_at": {
      "type": "string",
      "format": "date-time"
     }
    }
   },
   "x-sensitivity": "personal"
  }
 },
 "allOf": [
  {
   "if": {
    "properties": {
     "kind": {
      "const": "skill"
     }
    }
   },
   "then": {
    "properties": {
     "skill_id": {
      "type": "string"
     }
    }
   },
   "else": {
    "properties": {
     "skill_id": {
      "type": "null"
     }
    }
   }
  }
 ]
}
```

## 2. `audit-event` 1.26.0 (MINOR: توسيع enum)

**السبب:** رفع المقترحات، والبت فيها، وتشغيل مهارة أحداث مهمة. التفاصيل معرّفات وأعداد ورموز، بلا نص السبب.

```json audit-actions
[
 "advisor.proposals_raised",
 "advisor.proposal_decided",
 "advisor.skill_run"
]
```

## 3. سجل أنواع الأحداث الداخلية (`domain-event`) في `README.md`

| النوع | النسخة | المُصدِر | الحمولة |
|---|---|---|---|
| `gap.run_completed` | 1 | C5 (T-115)، في معاملة `gap.run` نفسها؛ مستهلكه C23 (رادار الفجوات) | `framework_id` و `version_id` و `run_id` و `gap_record_id` و `watch_record_id` (أو null) و `gaps` و `warnings` |

## سطور `README.md` (الفهرس وسجل التغييرات)

| العقد | النسخة | التغيير | التوافق |
|---|---|---|---|
| `proposal` | 1.0.0 (جديد) | مقترح الاستشاري: إنذار الرادار ونتيجة المهارة بسجل قرارهما وأدلتهما وقراراتهما البشرية (C23، T-115) | عقد جديد |
| `audit-event` | 1.26.0 | 3 إجراءات `advisor.*` (T-115) | MINOR: توسيع enum |

عدد العقود يصير 28: يُحدَّث `test_twenty_seven_contracts_are_discovered` وتُضاف أمثلة `tests/fixtures/contracts/proposal/`. مخرجات `tests/integration/test_advisor_pg.py` صالحة أمثلةً.
