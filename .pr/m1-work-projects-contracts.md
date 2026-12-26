# مقترح عقود T-420: `project` و `task` 1.0.0 و `audit-event` 1.53.0

المقترح للمعماري؛ لا تعديل مني على `docs/architecture/03-data-contracts/`. الكتل أدناه هي ما تختبره
`tests/proposed_contracts.py` نفسه. وقبل الضم ترد كل مسارات `/projects` و `/tasks` بـ 409 `contract_pending`.

## 1. `project` 1.0.0 (جديد)

```json project
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:project:v1",
  "x-version": "1.0.0",
  "title": "Project",
  "description": "مشروع (السياق 27، T-420): عمل بهدف يجمع مهامه وأعضاءه. لا يراه إلا أعضاؤه النشطون.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "status",
    "name",
    "goal",
    "my_role",
    "created_by",
    "created_at",
    "updated_at",
    "archived_by",
    "archived_at"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف المشروع",
      "x-sensitivity": "internal"
    },
    "tenant_id": {
      "type": "string",
      "format": "uuid",
      "description": "الجهة",
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "active",
        "archived"
      ],
      "description": "active مفتوح، و archived مغلق لا يُكتب فيه حتى يعيده مالكه",
      "x-sensitivity": "internal"
    },
    "name": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "description": "اسم المشروع، مشفر عند الحفظ",
      "x-sensitivity": "confidential"
    },
    "goal": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 4000,
      "description": "هدف المشروع، مشفر عند الحفظ",
      "x-sensitivity": "confidential"
    },
    "my_role": {
      "type": "string",
      "enum": [
        "owner",
        "member"
      ],
      "description": "دور القارئ في المشروع، لا دوره في المنصة",
      "x-sensitivity": "internal"
    },
    "created_by": {
      "type": "string",
      "format": "uuid",
      "description": "من أنشأه",
      "x-sensitivity": "internal"
    },
    "created_at": {
      "type": "string",
      "format": "date-time",
      "description": "وقت الإنشاء",
      "x-sensitivity": "internal"
    },
    "updated_at": {
      "type": "string",
      "format": "date-time",
      "description": "آخر تعديل للاسم أو الهدف أو الحالة",
      "x-sensitivity": "internal"
    },
    "archived_by": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "من أرشفه",
      "x-sensitivity": "internal"
    },
    "archived_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "منه تُحسب مدة الاحتفاظ",
      "x-sensitivity": "internal"
    },
    "members": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "user_id",
          "role",
          "added_at"
        ],
        "properties": {
          "user_id": {
            "type": "string",
            "format": "uuid"
          },
          "role": {
            "type": "string",
            "enum": [
              "owner",
              "member"
            ]
          },
          "added_at": {
            "type": "string",
            "format": "date-time"
          }
        }
      },
      "description": "الأعضاء النشطون؛ يغيب في القوائم",
      "x-sensitivity": "internal"
    }
  }
}
```

## 2. `task` 1.0.0 (جديد)

الحالات من DS-10.R003 بأسمائها: `Created` و `Assigned` و `Completed` و `Cancelled`. وما بقي منها
(`Planned` و `Running` و `Verifying` و `Failed` و `Suspended` و `Retrying`) حال التشغيل، وتأتي مع T-421 و T-437.

```json task
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:mansati:contracts:task:v1",
  "x-version": "1.0.0",
  "title": "Task",
  "description": "مهمة في مشروع (السياق 27، T-420؛ DS-10.R003): طلب بمالك بشري ومنفذ. حال العمل نفسه في التشغيل لا هنا.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "id",
    "tenant_id",
    "project_id",
    "status",
    "title",
    "owner_id",
    "executor",
    "created_by",
    "created_at",
    "updated_at",
    "assigned_by",
    "assigned_at",
    "closed_by",
    "closed_at"
  ],
  "properties": {
    "id": {
      "type": "string",
      "format": "uuid",
      "description": "معرّف المهمة",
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
      "description": "مشروعها، ولا تنتقل منه",
      "x-sensitivity": "internal"
    },
    "status": {
      "type": "string",
      "enum": [
        "created",
        "assigned",
        "completed",
        "cancelled"
      ],
      "description": "created مسودة طلب، و assigned كُلّف بها منفذها، و completed أغلقها إنسان منجزة (ليس اعتماداً رسمياً لمخرج)، و cancelled ألغاها إنسان",
      "x-sensitivity": "internal"
    },
    "title": {
      "type": "string",
      "minLength": 1,
      "maxLength": 200,
      "description": "عنوان المهمة، مشفر عند الحفظ",
      "x-sensitivity": "confidential"
    },
    "request": {
      "type": "string",
      "minLength": 1,
      "maxLength": 20000,
      "description": "نص الطلب، مشفر عند الحفظ؛ يغيب في القوائم",
      "x-sensitivity": "confidential"
    },
    "goal": {
      "type": [
        "string",
        "null"
      ],
      "minLength": 1,
      "maxLength": 4000,
      "description": "هدف المهمة، مشفر عند الحفظ؛ يغيب في القوائم",
      "x-sensitivity": "confidential"
    },
    "owner_id": {
      "type": "string",
      "format": "uuid",
      "description": "المالك البشري المسؤول، عضو في المشروع",
      "x-sensitivity": "internal"
    },
    "executor": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "kind",
        "user_id",
        "agent_id"
      ],
      "properties": {
        "kind": {
          "type": "string",
          "enum": [
            "human",
            "agent"
          ]
        },
        "user_id": {
          "type": [
            "string",
            "null"
          ],
          "format": "uuid"
        },
        "agent_id": {
          "type": [
            "string",
            "null"
          ],
          "format": "uuid"
        }
      },
      "description": "المنفذ: إنسان عضو في المشروع أو وكيل. مرجعه فارغ قبل التكليف فقط",
      "x-sensitivity": "internal"
    },
    "depends_on": {
      "type": "array",
      "uniqueItems": true,
      "items": {
        "type": "string",
        "format": "uuid"
      },
      "description": "مهام في المشروع نفسه تكتمل قبلها، بلا دوائر؛ يغيب في القوائم",
      "x-sensitivity": "internal"
    },
    "created_by": {
      "type": "string",
      "format": "uuid",
      "description": "من أنشأها",
      "x-sensitivity": "internal"
    },
    "created_at": {
      "type": "string",
      "format": "date-time",
      "description": "وقت الإنشاء",
      "x-sensitivity": "internal"
    },
    "updated_at": {
      "type": "string",
      "format": "date-time",
      "description": "آخر تعديل",
      "x-sensitivity": "internal"
    },
    "assigned_by": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "من كلّف بها",
      "x-sensitivity": "internal"
    },
    "assigned_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "وقت التكليف",
      "x-sensitivity": "internal"
    },
    "closed_by": {
      "type": [
        "string",
        "null"
      ],
      "format": "uuid",
      "description": "من أغلقها، منجزة أو ملغاة",
      "x-sensitivity": "internal"
    },
    "closed_at": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "وقت الإغلاق",
      "x-sensitivity": "internal"
    }
  }
}
```

## 3. `audit-event` 1.53.0 (من 1.52.0): سبعة إجراءات

التفاصيل معرّفات وأسماء حقول وحالات، بلا نص من المشروع أو المهمة.

```json audit-actions
[
  "project.created",
  "project.updated",
  "project.status_changed",
  "project.member_changed",
  "task.created",
  "task.updated",
  "task.status_changed"
]
```

## التوافق

العقدان جديدان، وتوسيع `action` في `audit-event` MINOR كسوابقه. لا مستهلك قائماً يتغير.

## أسطر سجل التغيير في README العقود

| العقد | الإصدار | التغيير | التوافق |
|---|---|---|---|
| `project` | 1.0.0 | عقد جديد: مشروع باسمه وهدفه وأعضائه (السياق 27، T-420) | جديد |
| `task` | 1.0.0 | عقد جديد: مهمة بطلبها ومالكها البشري ومنفذها وتبعياتها (السياق 27، T-420) | جديد |
| `audit-event` | 1.53.0 | `project.created` و `project.updated` و `project.status_changed` و `project.member_changed` و `task.created` و `task.updated` و `task.status_changed` (T-420) | MINOR: توسيع enum |
