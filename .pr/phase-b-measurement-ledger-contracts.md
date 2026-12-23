# مقترح عقد T-205 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `roi_contracts` في `tests/proposed_contracts.py` يقرأ كتلة JSON من هذا الملف نفسه، و `without_roi_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** كل عمليات `/measurement`، قراءة وكتابة، تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا تكتب شيئاً.

## 1. `audit-event` 1.39.0

**السبب:** كل كتابة في دفتر القياس والعائد تُدقَّق، ومنها الرفض (C31، DS-07.R008).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "roi.reference_saved",
  "roi.reference_approved",
  "roi.reference_rejected",
  "roi.evidence_linked",
  "roi.entry_recorded",
  "roi.entry_approved",
  "roi.entry_rejected",
  "roi.entry_withdrawn",
  "roi.write_rejected"
]
```

`details` بلا مبلغ ولا نص حر:
- `roi.reference_*` (`resource.type` هو `roi_reference`): `kind` و `key`.
- `roi.evidence_linked` (`zb_procedure`): `version` (خط الأساس) و `links` (العدد).
- `roi.entry_*` (`roi_entry`): `kind` و `decision_record_id` و `baseline_version` (أو `null`) و `evidence` (العدد).
- `roi.write_rejected` بنتيجة `failure`: `operation` و `code`.

لا عقد للقيد نفسه: لا شاشة ولا وثيقة تقرؤه بعد، والحساب سجل `decision-record` 1.0.0 كما هو (سؤال في وصف PR).

## 2. سطر سجل التغييرات في `README.md`

| `audit-event` | 1.39.0 | `roi.reference_saved` و `roi.reference_approved` و `roi.reference_rejected` و `roi.evidence_linked` و `roi.entry_recorded` و `roi.entry_approved` و `roi.entry_rejected` و `roi.entry_withdrawn` و `roi.write_rejected` (T-205) | MINOR: توسيع enum |
