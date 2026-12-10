# سجل التدقيق الإلحاقي (C10، T-005)

جدول واحد: `audit.events`، ولكل مستأجر سلسلة تجزئة مستقلة.

## التجزئة

```
hash = sha256( prev_hash_ascii || canonical_json(الحدث دون hash) )   → 64 حرفاً hex صغيرة
```

- `prev_hash` لأول حدث في سلسلة المستأجر: 64 صفراً (`GENESIS_HASH`).
- `prev_hash_ascii`: الأحرف الـ 64 نفسها بترميز ASCII، تسبق بايتات الـ canonical JSON مباشرة بلا فاصل.
- الحقول المجزأة بالضبط (`HASHED_FIELDS`): `seq` و `id` و `tenant_id` و `occurred_at` و `actor` و `action`
  و `resource` و `outcome` و `details` و `prev_hash`. `details` حاضر دائماً (كائن قد يكون فارغاً).

## canonical JSON

| القاعدة | التعريف |
|---|---|
| ترتيب المفاتيح | تصاعدي بنقاط ترميز Unicode، في كل مستوى (في SQL: `ORDER BY key COLLATE "C"`، أي ترتيب بايتات UTF-8، وهو الترتيب نفسه) |
| المسافات | لا شيء: الفاصل `,` و `:` بلا مسافة |
| الترميز | UTF-8. الأحرف غير ASCII (العربية مثلاً) تُكتب كما هي دون `\uXXXX` |
| النصوص | تهريب JSON القياسي فقط: `\"` و `\\` و `\b` و `\f` و `\n` و `\r` و `\t`، وبقية محارف التحكم `< 0x20` بصيغة `\u00xx` (hex صغيرة) |
| الأعداد | أعداد صحيحة فقط (`-?(0\|[1-9][0-9]*)`). العشرية مرفوضة في الجانبين، لأن تمثيلها يختلف بين اللغات |
| القيم الأخرى | `true` و `false` و `null` |
| التواريخ | `occurred_at` نص UTC بدقة الميكروثانية ولاحقة `Z` دائماً: `YYYY-MM-DDTHH:MM:SS.ffffffZ` |
| المعرّفات | `id` و `tenant_id` و `actor.agent_id`: UUID بأحرف صغيرة |
| الحقول الاختيارية | `actor.ip` و `actor.agent_id` يُحذفان إن لم توجد قيمة (لا `null`)؛ `resource.id` يبقى ولو `null` |

التنفيذان متطابقان ومختبران على المتجه المعروف نفسه (`tests/unit/test_audit_chain.py` و `tests/integration/test_audit_pg.py`):

- Python: `app/audit/chain.py` (`canonical_json` و `event_hash`).
- SQL: `audit.canonical_json` و `audit.event_document` و `audit.event_hash` (`migrations/0001_audit_events.sql`).

## الضمانات على مستوى القاعدة

- **إلحاق فقط:** trigger يرفض `UPDATE` و `DELETE` و `TRUNCATE` حتى للمالك. ودور التطبيق (`mansati_app`)
  لا يملك إلا `SELECT` و `INSERT`.
- **أي INSERT**، من الواجهة أو خارجها، يمر بـ trigger يتحقق من: `seq` = آخر `seq` + 1، و `prev_hash` = آخر `hash`،
  و `hash` = التجزئة المحسوبة في القاعدة. قفل استشاري لكل مستأجر يرتّب الكتّاب المتزامنين.
- **العقد:** `append` يتحقق من كل حدث بـ `validate("audit-event", ...)` قبل الكتابة.

## العزل بين المستأجرين (T-006a)

`audit.events` تحت Row Level Security (`migrations/0002`): لا يرى الاتصال ولا يكتب إلا سلسلة المستأجر
المضبوط في `app.tenant_id` لمعاملته. لذلك يُستدعى `append` و `check_chain` و `verify` داخل
`tenant_scope(conn, tenant_id)` (`app/shared/tenancy.py`)؛ ودونه لا يُرى شيء ويُرفض كل إلحاق.

## التحقق

`verify(conn, tenant_id, actor=...)` يعيد أول `seq` مكسور (أو `None`) ويسجّل حدث `audit.verified`
(`outcome = failure` إن كانت السلسلة مكسورة). يُكتشف: تعديل أي حقل، وحذف صف (فجوة)، وإعادة الترتيب،
و `prev_hash` خاطئ ولو أُعيد حساب `hash` الصف.

**حدّ معروف:** حذف آخر الأحداث من ذيل السلسلة (بتجاوز الـ trigger بصلاحية مميزة) لا تكشفه السلسلة وحدها؛
كشفه يحتاج مرساة خارجية لآخر `hash` (تخزين WORM حسب البيئة، DS-11.R013)، وعلاجه في المهمة T-311
(مرساة WORM، قرار المعماري Q-07). حتى ذلك الحين: `verify` يثبت سلامة ما بقي من السلسلة، لا اكتمالها.

## المهام والرخصة (T-014-cont، Q-71، Q-59)

كل نوع مهمة يعلن فئته عند التسجيل: `register(..., job_class=)` من `read` و `export` و `retention` و
`other` (الافتراضي). قبل تنفيذ المهمة وقبل إطلاق الجدول يُسأل `authorize()` بفاعل النظام
(`Subject.for_system`) والإجراء `job.run.<الفئة>`:
- `expired` و `clock_rollback`: تمر `read` و `export` و `retention`؛ `other` تُؤجَّل.
- `invalid`: تؤجَّل كل الفئات.
- المهمة المؤجلة تعود `queued` دون احتساب محاولة، بعد `jobs.license_deferral_seconds`، و `last_error`
  = `license_<الحالة>`. الجدول يتقدم إلى موعده التالي دون إدراج، ولا تعويض للمواعيد الفائتة.
- `JobRunner` و `JobWorker` و `fire_due` تأخذ `licensing` (`LicenseService`) إلزامياً؛ العامل يبنيه من
  البيئة (`compose.yaml`: متغيرات الرخصة والمفاتيح).
