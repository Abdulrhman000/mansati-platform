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

## الواجهات (T-020؛ DS-11.R013، Q-07، Q-08)

كلها خلف `authorize()` بمورد `audit_log` للمستأجر نفسه، وحالة الرخصة: في `expired` و `clock_rollback` تبقى
(تدقيق وتصدير، Q-59)، وفي `invalid` تُرفض (Q-139).

| الواجهة | الإجراء | الأدوار | ما تفعله |
|---|---|---|---|
| `GET /audit` | `audit.read` | `system_admin`، `reviewer` (نطاق المستأجر) | صفحات بالمؤشر `cursor` (آخر `seq`)، و `order` (`desc` افتراضياً)، ومرشحات `action` و `actor_id` و `actor_type` و `resource_type` و `resource_id` و `[since, until)` |
| (ضمني) | `audit.personal.read` | `system_admin` | دونه تُحجب الحقول `personal`/`confidential` من العقد (`actor.id` و `actor.ip` و `actor.agent_id`) بـ `***` |
| `POST /audit/verify` | `audit.verify` | `system_admin` | `{from_seq, to_seq}` اختياريان؛ يعيد `first_broken_seq` و `reason` (`gap` أو `prev_hash` أو `hash`) ويسجّل `audit.verified` |
| `GET /audit/export` | `audit.export` | `system_admin` | JSON Lines حتمي + سطر بيان موقع؛ يُدقَّق (`audit.exported` حين يضمه العقد، وحتى ذلك `export.generated` بمورد `audit_log`) |

**الحدود (`config/defaults.toml`، `audit.api.*`):** حجم الصفحة الافتراضي وسقفه؛ والتحقق داخل الطلب حتى
`verify_sync_max_events` و `verify_sync_max_seconds`، وما يتجاوزهما مهمة `audit.verify_chain` (فئة `read`)
ترد 202 بـ `job_id` وتسجل نتيجتها `audit.verified` باسم الطالب؛ والتصدير حتى `export_max_events` لكل ملف،
والأكبر يُطلب أجزاءً يربطها `prev_hash` في البيان.

**التصدير الموقع:** البيان JWS بـ Ed25519 بنوع `mansati-audit-export+jwt` (لا يُقبل مكان رخصة أو كتالوج)،
يحمل النطاق والعدد وأول `hash` وآخره و `prev_hash` قبل النطاق ورأس السلسلة `head` وقت التصدير وبصمة
SHA-256 للأسطر ووقت التصدير. المفتاح الخاص ملف PEM في `MANSATI_AUDIT_EXPORT_KEY_FILE`؛ غيابه ← 503
`export_key_missing`.

**إعداد المفتاح في Compose (O-13):** يولّده المشغّل مرة لكل تثبيت، خارج المستودع:

```
openssl genpkey -algorithm ed25519 -out <مجلد خارج المستودع>/audit-export.pem
openssl pkey -in <المجلد>/audit-export.pem -pubout -out <المجلد>/audit-export-public.pem
```

ضع مسار الأول في `AUDIT_EXPORT_SIGNER_FILE` داخل `.env`، ثم
`docker compose up -d --force-recreate --no-deps api`: بدون `--force-recreate` لا يلاحظ Compose تغيّر مسار
السر، فيبقى التصدير 503. يصل إلى `api` وحده سراً في `/run/secrets/audit_export_key`، ويقرؤه مستخدم الحاوية 10001، فعلى مضيف Linux اجعل الملف
مقروءاً له وحده. سلّم الملف الثاني لمن يتحقق من التصدير. والخاص لا يُودَع ولا يُرسل، واحتفظ بالعام القديم
بعد كل استبدال، فهو ما يثبت به ما صُدّر قبله.

بلا المتغير يشير السر إلى `docker/audit-export-key.absent`، وهو ملف نصي ليس مفتاحاً: Compose يقبله
فتقلع الخدمات كلها، و `ExportSigner` يرفضه فيبقى التصدير 503.

التحقق دون اتصال:

```
python -m app.audit.export audit-1-500.jsonl export-public-key.pem
```

يثبت التوقيع والنوع، ويعيد حساب كل تجزئة ورابط، ويطابق العدد والحدود والبصمة ورأس السلسلة. مقارنة `head`
في تصديرات متتابعة تكشف حذف الذيل بعد التصدير (Q-07)؛ ولا تغني عن مرساة WORM (T-311).

## التصدير إلى SIEM الجهة (T-210؛ CR-003، DS-11.R013)

`app/audit/siem/`: كل حدث في السلسلة يصل SIEM الجهة رسالة CEF على Syslog-TLS (RFC 5424 و RFC 5425).

| الملف | ما فيه |
|---|---|
| `address.py` | العناوين الممنوعة، وفحص العنوان عند كل اتصال |
| `message.py` | الرسالة وتهريبها وحد طولها |
| `transport.py` | TLS والإرسال وتأكيد الإغلاق |
| `destination.py` | الوجهة: مسودة واعتماد وإيقاف |
| `delivery.py` | الموضع والقاطع ومهمة `audit.siem_deliver` |
| `status.py` و `routes.py` | الحال والواجهة |
| `check.py` | فاحص المستقبل، ملف واحد بالمكتبة القياسية |

**قبل التشغيل:** العامل (`worker`) على شبكة Compose داخلية لا تصل خارجها. على المشغّل أن يفتح له طريقاً إلى
مضيف SIEM ومنفذه وحدهما. بدونه تبقى الأحداث في انتظارها والحال `unreachable` أو `dns_failed`.

**عند المستقبل:** يحفظ كل رسالة كاملة في سطر، ويقبل رسائل حتى 8192 بايت، ويزيل المكرر بـ `externalId`
(أو `cn1` مع `cs3`). ثم ينسخ `check.py` ويشغله على ما حفظ:

```
python check.py siem.log --from <أول تسلسل متوقع> --head <last_delivered_seq>:<last_delivered_hash>
```

قيمتا `--head` من `GET /audit/siem`. ما يثبته الفاحص وما لا يثبته مكتوب في أوله، والتصدير الموقّع أعلاه هو
المرجع عند الخلاف.

**حدود معلنة:**
- التسليم مرة على الأقل. المكرر ممكن بعد انقطاع، وبالمعرّف نفسه.
- «سُلّم» تعني أن المستقبل أغلق جلسة TLS بعدنا إغلاقاً صحيحاً، لا أنه حفظ على قرصه.
- حدث أطول من الحد يصل بلا نصه الكامل، وتقول رسالته ذلك.
