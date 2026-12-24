# مقترح عقود T-209 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `rnd_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_rnd_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** كل كتابة في `/rnd` تعيد 409 `contract_pending` بعد فحص الصلاحية ولا تكتب شيئاً. والمهمة المجدولة ومشترك `framework.published` لا يفعلان شيئاً. وبقية بوابة النضج تعمل كما هي.

## `audit-event` 1.47.0

**السبب:** عتبات الإشارات واعتمادها، وكل رصد، وكل دراسة فُتحت، وكل حكم على أثرها الصافي، تُدقَّق (C24، DS-09.R007، DS-09.R010). والساقط صامت للقيادة لا للسجل: سببه في `rnd.study_assessed`.

**التوافق:** MINOR، توسيع `enum` بخمس قيم؛ الأحداث السابقة صالحة. إن ضُم فرع آخر قبله فالرقم التالي له.

```json audit-actions
[
  "rnd.policy_saved",
  "rnd.policy_approved",
  "rnd.scan_run",
  "rnd.study_opened",
  "rnd.study_assessed"
]
```

`details`، بلا نصوص ولا أسماء:

| الحدث | الحقول |
|---|---|
| `rnd.policy_saved` و `rnd.policy_approved` | `version` و `content_sha256` |
| `rnd.scan_run` | `policy_version` و `triggered_by`، وأعداد كل إشارة: ما قيس، وما لم يُقس، وما تجاوز، وما فُتح، وما تعذّر |
| `rnd.study_opened` | `signal` و `agent_id` و `unit_id` و `value` و `threshold` و `policy_version` و `decision_record_id` |
| `rnd.study_assessed` | `number` و `verdict` و `reason` و `missing` و `policy_version` و `decision_record_id` |

الرفض يُكتب بالحدث القائم `maturity.write_rejected`، و `operation` يبدأ بـ `rnd_`. والفاعل في الرصد المجدول وعند الحدث `system: maturity.rnd`.

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.47.0 (T-209): `rnd.policy_saved` و `rnd.policy_approved` و `rnd.scan_run` و `rnd.study_opened` و `rnd.study_assessed`، إشارات البحث والتطوير ودراساتها. MINOR.
