# مقترح عقد T-202-cont (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `link_contracts` في `tests/proposed_contracts.py` يقرأ كتلة JSON من هذا الملف نفسه، و `without_link_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** مسارات ربط الوظائف تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا تكتب شيئاً. فلا ربط معتمداً، واعتماد مسار الحذف أو الدمج يُرفض (409 `accountable_vacant`). وبقية الفرز تعمل كما هي.

## 1. `audit-event` 1.41.0

**السبب:** ربط المستخدم بوظيفته واعتماده وإنهاؤه كتابات تُدقَّق (Q-330 البند 7).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "org.position_link_saved",
  "org.position_link_decided",
  "org.position_ending_saved",
  "org.position_ending_decided"
]
```

`resource.type` هو `org_position_link` ومعرّفه الربط. و `details` معرّفات وتواريخ وحالة: `position_id` و `user_id` و `status` و `starts_on` و `ends_on`، ومع الإنهاء `ending_id` و `ending_status` و `ending_on`. لا اسم ولا بريد ولا سبب ولا ملاحظة. والرفض بـ `org.write_rejected` القائم، ويحمل من `operation` أيضاً: `position_link_save` و `position_link_decide` و `position_ending_save` و `position_ending_decide`. وكشف المستخدم واسمه بـ `org.personal_read` القائم.

ويحمل `zb.decision_approved` القائم مفتاحاً إضافياً في `details`: `accountable_link_id`.

## 2. سطر سجل التغييرات في `README.md`

| `audit-event` | 1.41.0 | `org.position_link_saved` و `org.position_link_decided` و `org.position_ending_saved` و `org.position_ending_decided` (T-202-cont) | MINOR: توسيع enum |
