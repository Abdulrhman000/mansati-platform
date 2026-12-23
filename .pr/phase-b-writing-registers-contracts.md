# مقترح عقود T-206 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `register_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_register_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** واجهات مصفوفة الجهة الثلاث تعيد 409 `contract_pending` بعد فحص الصلاحية، ولا يُكتب شيء، وتسري مصفوفة المنصة. بطاقات التبرير وأنماط البوابة لا تنتظر الضم: البطاقة قراءة لا تكتب، ورموز `TG-060` إلى `TG-064` يقبلها نمط `rule_id` القائم في `draft-section`.

## 1. `audit-event` 1.44.0

**السبب:** لكل كتابة على مصفوفة الجهة حدثها، وللرفض حدثه (CLAUDE.md §3.7، DS-05.R006).

**التوافق:** MINOR، أسماء تُضاف إلى قائمة `action`:

```json audit-actions
["register.matrix_saved", "register.matrix_approved", "register.write_rejected"]
```

`details` للحفظ والاعتماد: رقم النسخة وبصمتها، بلا نص منها. وللرفض: العملية (`matrix_save` أو `matrix_approve`) ورمز السبب، بلا شيء من الطلب.

ويُرفع `x-version` إلى `1.44.0`.

## 2. لا يُقترح الآن

- **`draft-section`:** تحمل المسودة `register_matrix_version`، ونسخ المنصة ونسخ الجهة مرقمة كل على حدة. المصدر محفوظ في سياق المسودة وفي تفاصيل `draft.requested` (`register_matrix_source`). إظهاره حقلاً في العقد سؤال مفتوح في وصف الـ PR.
- **بطاقة التبرير:** لا عقد لها في `03-data-contracts`، ولا تُخزن ولا تُصدَّر. إن أراد المعماري عقداً فشكلها في `CardService._written`.
