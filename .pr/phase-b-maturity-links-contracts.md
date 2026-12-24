# مقترح عقود T-208-cont (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `maturity_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_withdrawal_contract` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** سحب التفويض وحده يعيد 409 `contract_pending` بعد فحص الصلاحية ولا يكتب شيئاً. وفحص التفويض والدرجة المجدولة وربط الأثر تعمل من الآن، لأن أحداثها قائمة في العقد.

## `audit-event` 1.46.0

**السبب:** سحب تفويض مكتوب قرار إنسان يُدقَّق (C24، DS-09.R013، Q-336 البند 10).

**التوافق:** MINOR، توسيع `enum` بقيمة واحدة؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "maturity.delegation_withdrawn"
]
```

`details`: معرّف التفويض، ومستواه، وهل كان الوكيل يعمل به (`in_use`). بلا نص السبب.

والأحداث القائمة تكفي للباقي: `maturity.notice_raised` لاقتراح سقوط التفويض (`cause` = `delegation_lapsed`، و `code` سببه)، و `maturity.notice_decided`، و `agent.demotion_approved` (ومعه `delegation_id`)، و `agent.maturity_scored` بفاعل النظام `maturity.schedule` للدرجة المجدولة، و `job.schedule_created` للجدولين.

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.46.0 (T-208-cont): `maturity.delegation_withdrawn`، سحب تفويض L3 أو L4 بسبب مكتوب. MINOR.
