# مقترح عقود T-210 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `siem_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_siem_contracts` يختبر الحال قبل الضم.

**قبل الضم:** حفظ الوجهة واعتمادها وتبديلها يعيد 409 `contract_pending` بعد فحص الصلاحية ولا يكتب شيئاً، والموزع لا يُدرج مهمة. والقراءة تعمل.

## `audit-event` 1.49.0

**السبب:** تصدير السجل إلى SIEM الجهة (C10، DS-11.R013، CR-003). تسليم السجل إلى نظام آخر وانقطاعه وتغيير وجهته أحداث تُدقَّق.

**التوافق:** MINOR، توسيع `enum` بخمس قيم؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "audit.siem_delivered",
  "audit.siem_failed",
  "audit.siem_destination_saved",
  "audit.siem_destination_approved",
  "audit.siem_switched"
]
```

المورد `siem_destination` ومعرّفه رقم النسخة. ولا يحمل أي حدث اسم المضيف ولا شهادة ولا مفتاحاً. `details`:

| الحدث | الحقول |
|---|---|
| `audit.siem_delivered` | `version` و `from_seq` و `to_seq` و `count`، و `failures` منذ التقرير السابق، و `failing_since` إن كان بعد انقطاع |
| `audit.siem_failed` (`outcome` = `failure`) | `version` و `code` و `failures` المتتالية و `failing_since` و `last_sent_seq` |
| `audit.siem_destination_saved` | `version` و `content_sha256` و `client_certificate` (نعم أو لا) و `replay` |
| `audit.siem_destination_approved` | `version` و `content_sha256` و `replay` |
| `audit.siem_switched` | `version` و `enabled` |

الأولان نص CR-003 §3. والثلاثة الأخرى إضافة من هذا الفرع: القائم في العقد `tenant.settings_updated` لا يميز اعتماد وجهة تستقبل السجل كله.

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.49.0 (T-210، CR-003): `audit.siem_delivered` و `audit.siem_failed` و `audit.siem_destination_saved` و `audit.siem_destination_approved` و `audit.siem_switched`. MINOR.
