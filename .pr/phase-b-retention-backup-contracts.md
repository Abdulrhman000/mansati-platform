# مقترح عقود T-213، الجزء الأول (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `backup_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_backup_contracts` يختبر الحال قبل الضم.

**قبل الضم:** النسخ والاستعادة يعملان، ولا يُكتب لهما حدث، ويقول الأمر ذلك في مخرجاته. لم نوقفهما: تعطيل النسخ أشد ضرراً من نقص حدثه.

## `audit-event` 1.50.0

**السبب:** نسخ بيانات الجهة كلها، ثم عودتها إلى وقت سابق، حدثان يجب أن يراهما من يراجع سجلها (C12، ADR-005، DS-11.R014).

**التوافق:** MINOR، توسيع `enum` بقيمتين؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "backup.created",
  "backup.restored"
]
```

المورد `backup` ومعرّفه معرّف النسخة. الفاعل `system` باسم `audit.backup`. يُكتب الحدث في سلسلة كل جهة. `details`:

| الحدث | الحقول |
|---|---|
| `backup.created` | `backup_id` و `sha256` الملف و `migration` |
| `backup.restored` | `backup_id` و `backup_created_at` و `migration` و `sessions_ended` (جلسات الجهة وحدها) |

لا مسار ولا اسم خادم ولا مفتاح، ولا عدد أو حجم يجمع جهات الخادم. حدث الإنشاء يُكتب بعد اكتمال الملف، فلا تحمله النسخة نفسها.

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.50.0 (T-213): `backup.created` و `backup.restored`. MINOR.
