# مقترح عقود T-437: `run` 1.1.0 و `audit-event` 1.57.0

المقترح للمعماري؛ لا تعديل مني على `docs/architecture/03-data-contracts/`. الكتل أدناه هي ما تختبره
`tests/proposed_contracts.py` نفسه. وقبل الضم ترد واجهات الإيقاف والاستئناف والإلغاء والجواب بـ 409
`contract_pending`، و `GET /runs/{id}` كما كان، وخطوة تسأل إنساناً تفشل بالرمز نفسه.

`run-step` لا يتغير: الخطوة السائلة تبقى `pending`، ومفتاح الأثر يُشتق من معرّفها.

## 1. `run` 1.1.0: حقلان جديدان ووصفان

`x-version` يصير `1.1.0`، ويُضاف الحقلان إلى `properties` بلا إلزام. الأسئلة وأجوبتها مشفرة في القاعدة.

```json run-properties
{
  "stop_request": {
    "type": ["object", "null"],
    "additionalProperties": false,
    "required": ["kind", "by", "at"],
    "properties": {
      "kind": {"type": "string", "enum": ["pause", "cancel"]},
      "by": {"type": "string", "format": "uuid"},
      "at": {"type": "string", "format": "date-time"}
    },
    "description": "طلب إنسان قائم: في تشغيل running تكمل الخطوة الجارية ثم يُنفذ، وفي waiting أو stopped نُفذ. فارغ بعد الاستئناف",
    "x-sensitivity": "internal"
  },
  "waits": {
    "type": "array",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": ["id", "step_id", "key", "question", "for_user", "asked_at", "remind_at", "reminded_at", "answer", "answered_by", "answered_at"],
      "properties": {
        "id": {"type": "string", "format": "uuid"},
        "step_id": {"type": "string", "format": "uuid"},
        "key": {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,63}$"},
        "question": {"type": "string", "minLength": 1, "maxLength": 4000},
        "for_user": {"type": ["string", "null"], "format": "uuid"},
        "asked_at": {"type": "string", "format": "date-time"},
        "remind_at": {"type": "string", "format": "date-time"},
        "reminded_at": {"type": ["string", "null"], "format": "date-time"},
        "answer": {"type": ["string", "null"], "maxLength": 4000},
        "answered_by": {"type": ["string", "null"], "format": "uuid"},
        "answered_at": {"type": ["string", "null"], "format": "date-time"}
      }
    },
    "description": "أسئلة الخطوات لإنسان بترتيبها، وواحد مفتوح على الأكثر. for_user عضو يجيب وحده، وإن غاب أجاب من يملك إيقاف التشغيل. و reminded_at تذكير بالتأخر، لا إلغاء",
    "x-sensitivity": "confidential"
  }
}
```

```json run-descriptions
{
  "status": "running قائم، و waiting واقف وسببه في reason ولا تعمل له خطوة، و succeeded اكتملت خطواته كلها، و failed توقف ورمزه في reason، و stopped ألغاه إنسان وما تم من خطواته باقٍ",
  "reason": "رمز ثابت، بلا نص خطأ. في waiting: paused أوقفه إنسان، و person ينتظر جواباً. وفي stopped: cancelled. وفي failed من التشغيل: account_inactive و membership_lost و role_lost و task_closed و pipeline_changed و step_error و question_repeated و answerer_not_member، ومن مصدر الوكيل مثل agent_suspended، أو رمز سمته خطوة المسار"
}
```

## 2. `audit-event` 1.57.0: خمسة إجراءات

التفاصيل معرّفات ورموز، بلا نص السؤال ولا الجواب. والإلغاء `run.finished` القائم بحالة `stopped` و `requested_by`، ورفض الاستئناف `run.refused` القائم على مورد التشغيل.

```json audit-actions
[
  "run.paused",
  "run.resumed",
  "run.wait_opened",
  "run.wait_answered",
  "run.wait_overdue"
]
```

## التوافق

MINOR في العقدين: حقلان اختياريان، وتوسيع `action`. قيمتا `waiting` و `stopped` في `status` منذ 1.0.0. ولا عقد جديد، فعدد العقود لا يتغير. والرقم 1.56.0 لمهمة موازية.

## أسطر سجل التغيير في README العقود

| العقد | الإصدار | التغيير | التوافق |
|---|---|---|---|
| `run` | 1.1.0 | `stop_request` و `waits`: طلب الوقف، وأسئلة الخطوات لإنسان وأجوبتها (T-437) | MINOR: حقلان اختياريان |
| `audit-event` | 1.57.0 | `run.paused` و `run.resumed` و `run.wait_opened` و `run.wait_answered` و `run.wait_overdue` (T-437) | MINOR: توسيع enum |
