# مقترح عقد T-205-cont (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `roi_contracts` في `tests/proposed_contracts.py` يقرأ كتلة JSON من هذا الملف نفسه، و `without_series_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** ربط سلاسل المؤشرات وحده يعيد 409 `contract_pending` بعد فحص الصلاحية، ولا يكتب شيئاً. فلا وفر مباشراً جديداً قبله (409 `series_not_linked`). وبقية الدفتر تعمل بعقد 1.39.0 القائم.

## 1. `audit-event` 1.40.0

**السبب:** ربط السلسلة بالإجراء واعتماده وسحبه كتابات تُدقَّق (Q-331 البند 6).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "roi.series_linked",
  "roi.series_approved",
  "roi.series_rejected",
  "roi.series_withdrawn"
]
```

`resource.type` هو `roi_series`، و `details` بلا نص حر: `procedure_id` و `series_id` و `role`. والرفض بـ `roi.write_rejected` القائم، ويحمل من `operation` أيضاً: `series_link` و `series_approved` و `series_rejected` و `series_withdrawn` و `cascade_record`.

## 2. سطر سجل التغييرات في `README.md`

| `audit-event` | 1.40.0 | `roi.series_linked` و `roi.series_approved` و `roi.series_rejected` و `roi.series_withdrawn` (T-205-cont) | MINOR: توسيع enum |
