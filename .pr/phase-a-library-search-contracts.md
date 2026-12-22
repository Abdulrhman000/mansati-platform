# مقترح عقد T-120 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `library_contracts` في `tests/proposed_contracts.py` يقرأ كتلة JSON من هذا الملف نفسه، و `without_library_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

## `audit-event` 1.34.0: بحث في مكتبة المراجع

**السبب:** كل بحث في نص محفوظ الحقوق، من إنسان أو وكيل، يجب أن يُعرف صاحبه وغرضه وما أعيد إليه (CR-005 البندان 4 و 5).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

**قبل الضم:** البحث يعيد 409 `contract_pending` بعد فحص الصلاحية، ولا يُقرأ من الفهرس شيء.

```json audit-actions
[
  "library.searched"
]
```

`resource.type` هو `reference` و `resource.id` معرّف المرجع المطلوب أو `library`. `details` بلا سؤال ولا مقطع: `purpose` و `framework_id` (لإنسان) أو `skill_id` (لوكيل) و `requested_reference_id` (إن كان في السجل، ولو رُفض) و `searched_reference_ids` و `found_reference_ids` و `results` (عدد). الفاعل `user` أو `agent` بمعرّف تعريفه.

سطر سجل التغييرات في `README.md`:

| `audit-event` | 1.34.0 | `library.searched` (T-120) | MINOR: توسيع enum |
