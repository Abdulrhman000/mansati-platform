## المهمة
T-020: واجهات `audit`: `GET /audit` و `POST /audit/verify` و `GET /audit/export` (تصدير موقّع بنقطة رأس السلسلة)، خلف `authorize()`. C10، Q-07، Q-08.

## معرّفات DS المتأثرة (إلزامي)
- DS-11.R013 (سجل تدقيق غير قابل للتعديل، والتصدير ملفاً)
- DS-11.R001 (سجلات التدقيق جزء من الطبقة السابعة)
- DS-11.R003 (حجب البيانات الشخصية، وتصدير السجل)
- DS-11.R010 (أقل صلاحية: إجراءات جديدة في `authorize()` وحزمة Rego)

## ما الذي تغيّر
| الالتزام | المحتوى | أسطر التغيير (دون الاختبارات و `data.json`) |
|---|---|---|
| T-020a | الإجراءات `audit.read` و `audit.personal.read` و `audit.verify` و `audit.export` في `authorize.py`، وإعادة توليد `data.json` والحزمة 1.2.0، وإعدادات `audit.api.*` و `AuditApiSettings` | 91 |
| T-020b | `check_chain` و `verify` بنطاق `[from_seq, to_seq]` وسبب الكسر (`gap` و `prev_hash` و `hash`) ومهلة؛ مهمة `audit.verify_chain`؛ القراءة بالمؤشر والمرشحات والحجب (`query.py`) | 264 |
| T-020c | `export.py`: ملف JSON Lines حتمي، وبيان موقع بـ Ed25519 بنوع مستقل، والتحقق دون اتصال (دالة وأداة سطر أوامر) | 223 |
| T-020d | `routes.py` والربط في `main.py`، وتوثيق الواجهات في `app/audit/README.md` | 250 |
| T-020e | `kid` محلي في `export.py` بدل استيراد داخلي من `licensing` (اختبار حدود السياقات)، وقائمة المسارات المراجعة، ومعرّف معيار في اختبار سجل القرارات كان يصطدم بإصدار الحزمة 1.2.0 | 8 |
| T-020f | جدول الحالة في `05-builder-handoff.md` وهذا الوصف | — |

### الصلاحيات
| الإجراء | الأدوار | فئة العملية | `expired` و `clock_rollback` | `invalid` |
|---|---|---|---|---|
| `audit.read` | `system_admin`، `reviewer` (منحة نطاق المستأجر فقط) | `audit` | مسموح | مرفوض |
| `audit.personal.read` | `system_admin` | `audit` | مسموح | مرفوض |
| `audit.verify` | `system_admin` | `audit` | مسموح | مرفوض |
| `audit.export` | `system_admin` | `export` | مسموح | مرفوض |

المورد `audit_log` بمستأجر الجلسة دائماً، والقراءة داخل `tenant_scope` (RLS)؛ فلا عبور بين المستأجرين بطبقتين.

### `GET /audit`
- صفحات بالمؤشر (keyset) على `seq` وحده: `cursor` = آخر `seq` في الصفحة، و `order` = `desc` (افتراضياً) أو `asc`. الصفحة نفسها تعود بالأحداث نفسها ولو أُلحق بعدها.
- المرشحات: `action` و `actor_id` و `actor_type` و `resource_type` و `resource_id` ومدى `[since, until)` (تاريخ بلا منطقة زمنية ← 422). حجم الصفحة أكبر من `audit.api.page_max` ← 422 لا قصّ.
- الحجب: مسارات الحقول المحجوبة تُشتق من عقد `audit-event` نفسه (`personal` و `confidential`، والمتداخل يرث وسم أبيه)، فهي اليوم `actor.id` و `actor.ip` و `actor.agent_id` وتصير `***`. `actor.type` قيمة تعدادية فتبقى. دون `audit.personal.read` يعود `masked: true`.

### `POST /audit/verify`
- يعيد `intact` و `checked` و `first_broken_seq` و `reason`، ويسجّل `audit.verified` (`failure` إن كانت مكسورة) بالنطاق والسبب.
- النطاق يبدأ من `hash` الحدث `from_seq - 1` كما خُزّن، وغياب أي صف في النطاق كسر `gap` بموضعه.
- الحدود: أكثر من `audit.api.verify_sync_max_events` حدثاً، أو تجاوز `audit.api.verify_sync_max_seconds` ← 202 بـ `job_id` لمهمة `audit.verify_chain` (فئة `read`، تستمر في `expired`). المهلة لا تسجّل نتيجة ناقصة؛ المهمة تسجّل `audit.verified` باسم من طلبها، وتُقرأ بـ `GET /audit?action=audit.verified`.

### `GET /audit/export`
- الملف: سطر لكل حدث بـ `canonical_json` (الصيغة نفسها التي تُجزّأ)، ثم سطر أخير `{"manifest": "<JWS>"}`. لقطة واحدة `REPEATABLE READ`، فالملف متسق ولو أُلحقت أحداث أثناء البث.
- البيان: `format` و `format_version` و `tenant_id` و `from_seq` و `to_seq` و `count` و `prev_hash` و `first_hash` و `last_hash` و `head` `{seq, hash}` و `events_sha256` و `exported_at`.
- التوقيع: JWS مضغوط بـ `EdDSA` بالكود نفسه لتوقيع الرخصة، لكن `typ` = `mansati-audit-export+jwt`؛ فلا يُقبل بيان مكان رخصة أو كتالوج ولا العكس (مختبر).
- المفتاح: مفتاح تثبيت خاص بالتصدير، ملف PEM في `MANSATI_AUDIT_EXPORT_KEY_FILE`. **لم أستعمل مفتاح الرخص**، فخاصّه لا يغادر المالك (ADR-001 §5). غياب المفتاح ← 503 `export_key_missing`، لا توقيع بمفتاح آخر. انظر البند المقترح O-13.
- الحد: أكثر من `audit.api.export_max_events` ← 422. الأكبر يُصدَّر أجزاءً، و `prev_hash` في بيان كل جزء يساوي `last_hash` في سابقه.
- التحقق دون اتصال: `python -m app.audit.export <ملف.jsonl> <مفتاح-عام.pem>` (أو `verify_export`). يثبت التوقيع والنوع، ويعيد حساب كل تجزئة ورابط، ويطابق العدد والحدود والبصمة ورأس السلسلة.
- تدقيق التصدير: يُكتب قبل سطر البيان؛ إن فشل لا يُكتب البيان، فالملف لا يثبت. الإجراء `audit.exported` حين يضمه العقد، وحتى ذلك `export.generated` بمورد `audit_log` (إجراء قائم)، فلا يمر تصدير بلا أثر.

**Q-07:** البيان يحمل رأس السلسلة موقّعاً. مقارنة `head` بين تصديرات متتابعة تكشف حذف الذيل بعد التصدير، لكنها لا تغني عن مرساة WORM (T-311).

## معايير القبول المتأثرة (A1–A17)
- A6 (العزل والصلاحيات): مصفوفة الأدوار × حالات الرخصة للواجهات الثلاث، والعزل بين المستأجرين.
- A9: لا تبعيات جديدة، و `pip-audit` نظيف.
- قبول T-020: مصفوفة صلاحيات الواجهات الثلاث.

## الاختبارات
- [x] الاختبارات تمر محلياً: النتيجة في قسم "نتائج الفحوص".
- [x] اختبارات صلاحيات لكل نقطة API جديدة: مصفوفة `authorize()` كاملة (5 أدوار بما فيها "بلا منحة" × 6 حالات رخصة بما فيها المجهولة × 4 إجراءات)، و 403 عبر HTTP لكل خلية مرفوضة قبل لمس القاعدة، ومصفوفة الرخصة عبر HTTP على PostgreSQL.
- [x] سجل تدقيق لكل حدث مهم: `audit.verified` للتحقق المتزامن والمهمة، والتصدير بـ `export.generated` حتى يضم العقد `audit.exported`.
- [x] فحص التبعيات: صفر ثغرات.
- [ ] العقود المتأثرة: `audit.exported` مقترح أدناه في PR عقد مستقل؛ لم أعدّل `03-data-contracts/`.
- [x] `python docs/architecture/deep-specs/_build/build.py --check` ينجح.

تغطية الاختبارات الجديدة:
- العزل بين المستأجرين.
- الحجب: للمراجع ولمدير النظام، ومسارات الحجب من العقد.
- حتمية الصفحات: صفحات كاملة متفرقة، والصفحة ثابتة بعد إلحاق.
- كشف التلاعب بموضعه وسببه: تعديل حقل ← `hash`، و `prev_hash` خاطئ ← `prev_hash`، وحذف صف ← `gap`، والنطاق بلا مرساة.
- التصدير:
  - ذهاباً وإياباً، والحتمية، والأجزاء المتتابعة.
  - ملف معدّل ← `hash` و `prev_hash` و `gap` و `not_canonical` و `malformed`.
  - سلسلة أُعيد حسابها كاملة ← `manifest_mismatch` (البصمة الموقعة).
  - `typ` الرخصة مرفوض، ومفتاح غير موثوق مرفوض، ورخصة في مكان البيان مرفوضة.
  - تصدير سلسلة متلاعب بها لا يثبت دون اتصال.
- الحدود: العدد والزمن يحوّلان التحقق إلى مهمة، ونبض الإيجار في المهمة، وسقف التصدير والصفحة.

## نتائج الفحوص
| الفحص | النتيجة |
|---|---|
| `scripts/ci/lockfile.py verify` | ينجح |
| `ruff check .` و `ruff format --check .` | ينجحان |
| `mypy` (strict) | لا أخطاء في 138 ملفاً |
| `scripts/ci/check_claims.py` | ينجح |
| `pip-audit -r requirements.lock --require-hashes --disable-pip` | لا ثغرات معروفة |
| `build.py --check` | `errors=0` |
| `python -m app.policy.bundle --check` | ينجح (الحزمة 1.2.0) |
| `opa test app/policy/rego tests/rego` (صورة OPA 1.23.0 المثبتة) | 28/28 |
| `pytest` بارداً مرتين على حاويتي PostgreSQL 16.16 جديدتين، بالمحرك الافتراضي | 4054 ناجحاً و 80 متخطى في كل مرة، والتغطية 99.19% |

تغطية الملفات الجديدة: `routes.py` و `query.py` و `log.py` و `settings.py` و `jobs/verify.py` بنسبة 100%، و `export.py` بنسبة 98%.

## التزام القواعد الصلبة (CLAUDE.md §3)
- [x] لا ميزة أو مكتبة خارج النطاق (لا تبعية جديدة؛ `cryptography` قائمة).
- [x] لا أرقام بلا إسناد، ولا ادعاءات مطلقة؛ الحدود الخمسة في `config/defaults.toml` موسومة `تقدير`.
- [x] لا اتصال صادر جديد، ولا أسرار: مفتاح التصدير من ملف سر خارج المستودع، والاختبارات تولّد مفاتيحها.

## مقترح عقد (PR عقد مستقل يراجعه الـ Consultant)
`audit-event` 1.13.0 ← **1.14.0** (MINOR: توسيع `enum` الإجراء):

```json
"x-version": "1.14.0",
```

وفي `properties.action.enum` بعد `"policy.engine_unavailable"`:

```json
        "policy.engine_unavailable",
        "audit.exported"
```

- `resource`: `{"type": "audit_log", "id": "<tenant_id>"}`.
- `details`: `{"from_seq", "to_seq", "count", "last_hash", "events_sha256", "head_seq", "kid"}`.
- بعد دمجه يتحول الكود تلقائياً من `export.generated` إلى `audit.exported` (`routes.export_action()`، مختبر في الحالتين). `audit.verified` قائم في العقد فلم يحتج شيئاً.

## بنود للمالك والمعماري
- **O-13 (مقترح، إجراء المالك):** توليد زوج مفاتيح Ed25519 لتوقيع تصدير التدقيق لكل تثبيت، خارج المستودع، وتسليم الخاص سراً بـ `MANSATI_AUDIT_EXPORT_KEY_FILE`، ونشر العام للجهة لتتحقق دون اتصال. حتى ذلك يرد `GET /audit/export` بـ 503 (فشل مغلق مقصود). لم أُعِد استعمال مفتاح الرخص أو الكتالوج.
- **للمعماري:** ربط السر في `compose.yaml` و `.env.example` (خدمة `api`) خارج نطاق هذه المهمة كما حُدّد؛ أقترحه في T-023 مع تدوير المفاتيح.

## افتراضات وأسئلة
- `[افتراض]` **المراجع يقرأ السجل محجوباً:** ADR-003 لا يسند التدقيق لدور. أعطيت `audit.read` لـ `system_admin` و `reviewer` (بمنحة نطاق المستأجر فقط؛ منحة المعيار لا تغطي `audit_log`)، والباقي لـ `system_admin` وحده. بلا ذلك لا مستهلك للحجب في V1.0. هل يُقبل، أم يقتصر `audit.read` على `system_admin`؟
- `[افتراض]` **`export.generated` بديلاً مؤقتاً:** كي لا يمر تصدير بلا تدقيق قبل دمج `audit.exported`. هل يُقبل، أم يُؤجَّل تدقيق التصدير حتى العقد كنمط `audit_wired` الصرف؟
- `[افتراض]` **صيغة الملف:** JSON Lines بسطر بيان أخير، لا ملف بيان منفصل، كي يبقى البث بطلب واحد. المواصفة (02 C10) تذكر JSON Lines فقط.
- `[افتراض]` **التصدير بنطاق `seq` فقط** لا بمدى زمني: السلسلة لا تُتحقق إلا متصلة.
- `[افتراض]` **`GET /audit` لا يُدقَّق** كبقية القراءات (`user.read` وغيرها).
- سؤال: **نتيجة مهمة التحقق** تُقرأ من `GET /audit?action=audit.verified`. لا واجهة لحالة المهام في V1.0. هل تكفي؟
- سؤال: **الحدود الخمسة** (`page_default` 50، و `page_max` 500، و `verify_sync_max_events` 10000، و `verify_sync_max_seconds` 5، و `export_max_events` 100000) تقديرات. هل تُقاس في T-308 مع زمن الواجهة؟
- **حد معروف:** الحدث المحجوب في `GET /audit` لا تطابق تجزئته محتواه. التحقق من السلسلة بـ `verify` أو بالتصدير الكامل.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
