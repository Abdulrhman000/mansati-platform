# مقترح عقود T-411 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `coverage_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_coverage_contracts` يختبر الحال قبل الضم.

**قبل الضم:** الجرد وسجل التغطية وقراءته وواجهة المستخرج تعمل. الاستبعاد والإعادة وحدهما يردان 409 `contract_pending` بعد فحص الصلاحية، ولا يُكتب شيء.

## `audit-event` 1.59.0

**السبب:** استبعاد ملف يخرجه من كل ما تقرؤه المنصة، فيُدقَّق من أخرجه ومن أعاده (DS-11.R010).

**التوافق:** MINOR، توسيع `enum` بقيمتين؛ الأحداث السابقة صالحة. الأرقام بين 1.56.0 و 1.59.0 محجوزة لبنّائين آخرين؛ إن ضُم هذا قبلها فالرقم هو التالي.

```json audit-actions
[
  "source.file_excluded",
  "source.file_included"
]
```

المورد `file_source` بمعرّف المصدر، والفاعل المستخدم، و `details` فيها `item_id` و `state_before` و `state_after`، بلا مسار الملف ولا نص السبب. نص السبب مشفر في `integration.file_processing`.

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.59.0 (T-411): `source.file_excluded` و `source.file_included`: استبعاد ملف من المصدر وإعادته بسبب. MINOR.
