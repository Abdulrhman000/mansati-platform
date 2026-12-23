# مقترحات عقود T-202 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النصوص أدناه هي المقترح حرفياً ويطبقها المعماري عند الدمج. المثبّت `zb_contracts` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه بعد مقترح T-201، و `without_triage_contracts` يختبر الحال قبل ضم T-202 وحده. الكود يعمل قبل الضم وبعده.

**قبل الضم:** كل عمليات الفرز والقواعد والترتيب تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا تكتب شيئاً. وخط الأساس يعمل كما هو: لا يظهر المنفذ في الوثيقة، وحفظ خطوة بمنفذ محدد يعيد 409 `contract_pending`.

## 1. `audit-event` 1.38.0

**السبب:** كل قرار في الفرز وكل تغيير في قواعده يُدقَّق (T-200 §4، ZB-2 و ZB-3).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "zb.ruleset_saved",
  "zb.ruleset_approved",
  "zb.triaged",
  "zb.decision_approved",
  "zb.decision_rejected",
  "zb.portfolio_ranked"
]
```

`resource.type` هو `zb_procedure`، و `resource.id` معرّف الإجراء، أو `null` للقواعد والترتيب. `details` بلا نص حر ولا مرجع ولا سبب:
- `zb.ruleset_saved` و `zb.ruleset_approved`: `version` و `content_sha256`.
- `zb.triaged`: `version` (خط الأساس) و `ruleset_version` و `decision_record_id`، والأعداد `steps` و `proposed` و `missing`.
- `zb.decision_approved` و `zb.decision_rejected`: `decision_id` و `step_no` و `path` و `decision_record_id` و `accountable_position_id`.
- `zb.portfolio_ranked`: `ruleset_version` و `decision_record_id`، والعددان `ranked` و `unranked`.
- `zb.write_rejected` القائم يحمل من `operation` أيضاً: `ruleset_save` و `ruleset_approve` و `triage` و `decision_approve` و `decision_reject` و `portfolio_rank`.

## 2. `procedure` 1.1.0

**السبب:** من ينفذ الخطوة، المتعامل أم الموظف (Q-328 البند 9): بُعد «خطوات المتعامل» في جهد الأثر.

**التوافق:** MINOR. الحقلان يُضافان إلى `$defs.step.properties` ولا يدخلان `required`، فوثائق 1.0.0 صالحة. ما حُصر قبلها `unspecified`، ولا تتغير بصمته: المنفذ يدخل `content_sha256` حين يُحدد وحده.

```json procedure-step
{
  "performer": {"type": "string", "enum": ["customer", "employee", "unspecified"], "description": "من ينفذ الخطوة؛ unspecified لما لم يُحدد أو حُصر قبل 1.1.0"},
  "performer_ar": {"type": "string", "minLength": 1, "maxLength": 100}
}
```

لا عقد جديد للقواعد ولا للقرار: القواعد يحكمها نموذج `RuleSet` في `app/engines/triage_rules.py`، والفرز سجل `decision-record` 1.0.0 كما هو (سؤال في وصف PR).

## 3. سطرا سجل التغييرات في `README.md`

| `audit-event` | 1.38.0 | `zb.ruleset_saved` و `zb.ruleset_approved` و `zb.triaged` و `zb.decision_approved` و `zb.decision_rejected` و `zb.portfolio_ranked` (T-202) | MINOR: توسيع enum |
| `procedure` | 1.1.0 | `performer` و `performer_ar` لكل خطوة، بـ `unspecified` لما قبلها (T-202، Q-328 البند 9) | MINOR: حقلان اختياريان |
