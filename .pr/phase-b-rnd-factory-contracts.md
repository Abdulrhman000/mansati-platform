# مقترح عقود T-209-cont (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `rnd_factory_contracts` في `tests/proposed_contracts.py` يقرأ الكتل من هذا الملف نفسه، و `without_rnd_factory_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** طلب البناء والإغلاق وأرقام الوكيل تعيد 409 `contract_pending` بعد فحص الصلاحية ولا تكتب شيئاً. وبقية `/rnd` والمصنع كما هي.

## `audit-event` 1.48.0

**السبب:** طلب بناء من دراسة، وإغلاق دراسة بسبب مكتوب، قراران بشريان يُدقَّقان (DS-09.R004، Q-346 البند 4).

**التوافق:** MINOR، توسيع `enum` بثلاث قيم. إن ضُم فرع آخر قبله فالرقم التالي له.

```json audit-actions
[
  "rnd.build_requested",
  "rnd.study_closed",
  "advisor.proposals_closed"
]
```

`details`، بلا نصوص ولا أسماء: `rnd.build_requested` فيه `build_id` و `signal`، و `rnd.study_closed` فيه `signal` و `from_status`. ونص السبب في صف الدراسة وحده. و `advisor.proposals_closed` من فاعل نظام، وفيه `framework_id` و `version_no` و `reason` (`node_removed`) و `proposal_ids`. والرفض بالحدث القائم `maturity.write_rejected`، و `operation` هو `rnd_build` أو `rnd_close`.

## `agent-team-plan` 1.3.0

**السبب:** مسودة المصنع تأتي من دراسة مجتازة، وتحمل رابطها وسجلات قرارها (DS-09.R010 البند 2).

**التوافق:** MINOR: قيمة في `source`، وقيمة في سبب الاستدعاء، وحقل اختياري `study`. الوثائق السابقة صالحة.

```json plan-sources
["rnd_study"]
```

```json plan-reasons
["rnd_study"]
```

```json plan-study
{
  "type": "object",
  "additionalProperties": false,
  "required": ["study_id", "signal", "change_ar", "from_agent_id", "decision_record_ids", "past", "status"],
  "properties": {
    "study_id": {"type": "string", "format": "uuid"},
    "signal": {"type": "string", "enum": ["drift", "framework_change", "bottleneck", "peer"]},
    "change_ar": {"type": "string", "minLength": 3, "maxLength": 500},
    "from_agent_id": {"type": ["string", "null"], "format": "uuid"},
    "decision_record_ids": {"type": "array", "minItems": 2, "items": {"type": "string", "format": "uuid"}},
    "past": {
      "type": "object",
      "minProperties": 1,
      "propertyNames": {"enum": ["accepted", "rejected", "completed", "stopped", "missing", "changed"]},
      "additionalProperties": {"type": "integer", "minimum": 1}
    },
    "status": {"type": "string", "enum": ["current", "closed"]}
  },
  "description": "مع source = rnd_study وحده. بلا رقم من أثر الدراسة ولا قرين: يقرؤهما من له قراءة الدراسة",
  "x-sensitivity": "internal"
}
```

## `proposal` 1.1.0

**السبب:** الفجوة تحفظ هويتها برمز البند عبر نسخ الإطار (Q-291 البند 10، Q-303 البند 6): البند المتغير موسوم، ومقترح البند المحذوف يُغلق بسببه.

**التوافق:** MINOR: قيمة في `status`، وحقل اختياري `framework_change`. الوثائق السابقة صالحة. ومن يعدّ كل حالة غير `open` قراراً بشرياً يستثني `closed`. ويُستبدل وصف `subject_id` بـ «معرّف ثابت للموضوع عبر التشغيلات ونسخ الإطار: معرّف الفجوة كما رآها الرادار أول مرة، أو معرّف الإنذار، أو موضوع المهارة»، ووصف `status` بـ «superseded حين يحل محله مقترح أحدث للموضوع نفسه، و closed حين حُذف بنده من نسخة إطار جديدة؛ وما عداهما قرار بشري».

**قبل الضم:** لا إغلاق ولا علامة، والتتبع نفسه يعمل فلا تتكرر الإنذارات.

```json proposal-status
["closed"]
```

```json proposal-framework-change
{
  "type": ["object", "null"],
  "additionalProperties": false,
  "required": ["state", "version_no", "note_ar"],
  "properties": {
    "state": {"type": "string", "enum": ["changed", "removed"]},
    "version_no": {"type": "integer", "minimum": 2},
    "note_ar": {"type": "string", "minLength": 1, "maxLength": 200}
  },
  "description": "ما فعلته نسخة إطار أحدث ببند المقترح بعد رفعه؛ null: لا شيء",
  "x-sensitivity": "internal"
}
```

## أسطر `README.md` (سجل التغييرات)

- `audit-event` 1.48.0 (T-209-cont): `rnd.build_requested` و `rnd.study_closed` و `advisor.proposals_closed`. MINOR.
- `agent-team-plan` 1.3.0 (T-209-cont): `source` يقبل `rnd_study`، ومثله سبب الاستدعاء، و `study` اختياري. MINOR.
- `proposal` 1.1.0 (T-209-cont): `status` يقبل `closed`، و `framework_change` اختياري. MINOR.
