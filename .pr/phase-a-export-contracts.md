# مقترح عقد T-113 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `export_contracts` في `tests/proposed_contracts.py` يقرأ كتلة JSON من هذا الملف نفسه، و `without_export_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

## `audit-event` 1.34.0: ملف صُدِّر

**السبب:** خروج بيانات سرية من النظام في ملف حدث يجب أن يُعرف صاحبه ووقته وبصمة ملفه (C8، A4).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة. (1.33.0 محجوز لفرع آخر.)

**قبل الضم:** كل مسارات التصدير تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا يُنتج ملف ولا يُكتب شيء.

```json audit-actions
[
  "export.generated"
]
```

`resource.type` هو `framework` و `resource.id` معرّف الإطار. `details` بلا نص ولا عنوان: `kind` (`drafts` أو `gaps` أو `audit_report`) و `format` و `version_no` و `partial` و `sha256` و `size_bytes` و `classification` و `counts` (أعداد المسودات أو الفجوات أو الملاحظات والأدلة).

سطر سجل التغييرات في `README.md`:

| `audit-event` | 1.34.0 | `export.generated` (T-113) | MINOR: توسيع enum |
