# مقترح عقود T-410، الشريحتان 1 و 2 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `source_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_source_contracts` يختبر الحال قبل الضم.

**قبل الضم:** القراءة تعمل. إضافة مصدر وطلب جرد يردان 409 `contract_pending` بعد فحص الصلاحية، ولا يُكتب شيء.

## `audit-event` 1.54.0

**السبب:** ملفات الجهة تدخل المنصة من مجلد بلا رفع من مستخدم، فيُدقَّق من أضاف المصدر وأقر بأنه ليس من مشاريع عملاء سابقين (G5)، وكل جرد طُلب وكيف انتهى (C19، DS-11.R007).

**التوافق:** MINOR، توسيع `enum` بأربع قيم؛ الأحداث السابقة صالحة. كل ملف حُفظ أو رُفض يبقى بحدثيه القائمين `connector.file_imported` و `connector.file_rejected`.

```json audit-actions
[
  "source.created",
  "source.scan_started",
  "source.scan_completed",
  "source.scan_failed"
]
```

المورد `file_source` بمعرّف المصدر. `details` أعداد ورموز وحدها، بلا اسم المصدر ولا مجلده ولا اسم ملف:

| الحدث | الفاعل | الحقول |
|---|---|---|
| `source.created` | المستخدم | `kind` و `root` (اسم الجذر لا مساره) و `declared` |
| `source.scan_started` | المستخدم | `scan_no` |
| `source.scan_completed` | النظام | `scan_no` و `found` و `counts` (حالة ثم سبب ثم عدد) و `missing` |
| `source.scan_failed` | النظام | `scan_no` و `code` و `found` (ما وُجد قبل التوقف) |

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.54.0 (T-410): أربعة أحداث لمصدر المجلد المحلي وجرده. MINOR.
