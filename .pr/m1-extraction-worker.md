# T-410، الشريحة 3: عامل المصادر المنفصل، وربط المصدر بالمشروع

**سأعيد استعمال** نبض العامل القائم وطابور `sources` ومهمة الجرد ومخزن الملفات وصورة `python` ونمط العضوية في `work`، **ولن أبني** صندوق عزل للمحللات ولا استخراج متن ولا طابوراً ولا صورة ولا صلاحية جديدة.

## المهمة
T-410 (C19)، الشريحة 3 ومعها ربط المصدر بالمشروع (قرار المعماري في Q-359). البنود في السجل: **G-25** و **P-18** و **I-01**، ودليلها محدّث وحالتها «جزئي» كما هي. لا بند يُغلق.

## معرّفات DS المتأثرة (إلزامي)
- **DS-10.R026** و **DS-10.R032**: الجرد دفعات في عملية خارج أي سياق نموذج.
- **DS-11.R007** و **DS-11.R014**: قراءة فقط من قائمة بيضاء، وعزل الشبكة.
- **DS-11.R010** و **DS-10.R003**: صلاحية الربط، وعزل الجهة، والكتابة في مشروع مفتوح.

## ما الذي تغيّر
**العملية** `app/source_worker.py`: تنفذ طابور `sources` وحده بـ `scan.configure(...)`، وتفرغ سجل قرارات السياسة الخاص بها. تخرج بالرمز 2 ورسالة باسم الناقص بلا ملف الجذور أو مجلد الملفات أو المفتاح. نبض الحياة نُقل من `app/worker.py` إلى `app/shared/heartbeat.py` بنصه، لأن استيراده من هناك كان يصل إلى بوابة النماذج.

**الخدمة** `source-worker` في Compose: العزل كله وما ينقصه في `app/integration/sources/README.md`. قراران:
- **ملف تعريف `sources` لا متغير إلزامي:** `${SOURCE_DIR:?}` يوقف Compose كله حتى لمن لا يستعمل المصادر، لأن المتغيرات تُحسب لكل الخدمات. فالخدمة خلف ملف تعريف، والمسار الافتراضي تحت ملف عادي، فيرفض Docker بدءها وحدها. التشغيل الفعلي كشف أن Docker Desktop يتجاهل `create_host_path: false` وينشئ المسار الناقص فارغاً، فصار العامل يرفض الإقلاع أيضاً إن لم يكن في أي جذر شيء: مسار مكتوب خطأ كان سيعد كل ما حُفظ مفقوداً. ومتغيراتها الجديدة كلها بقيم افتراضية، فملف `.env` قائم يبقى صالحاً.
- **شبكة `extraction` منفصلة:** `model-local` على `backend`، فالعامل على `backend` كان يصل إلى النموذج. الشبكة الجديدة فيها `postgres` و `opa` وحدهما، فلا يصل إلى `api` و `web` أيضاً. **الأثر:** أول `up` بعد الدمج يعيد إنشاء حاويتي `postgres` و `opa` مرة، والبيانات في مجلدها.

`api` تأخذ ملف الجذور للقراءة وحده. والعامل القائم لا يأخذ شيئاً.

**الربط:** `GET /projects/{id}/sources`، و `PUT` و `DELETE /projects/{id}/sources/{source_id}`، وكلاهما يعاد بلا أثر ثانٍ.
- يقرره مالك المشروع الذي له `source.manage` أيضاً. لا إجراء سياسة جديداً، فلا رفع للحزمة.
- العضو يرى اسم المصدر ومعرّفه ومن ربطه ومتى. لا جذر ولا مجلد ولا ملفات ولا مصادر أخرى.
- الهجرة 0079: مشروع مفتوح بـ `touch_project`، ومالك نشط، وفك بدالة وحدها. لا DELETE ولا UPDATE لدور التطبيق.
- `work` لا يستورد `integration`: الأسماء عبر منفذ يحقنه `app/main.py`.
- قبل ضم `audit-event` 1.56.0 يرد الربط والفك `contract_pending`، وبقية `work` تعمل.

## معايير القبول المتأثرة
| المطلوب | الاختبار |
|---|---|
| لا طريق استيراد إلى بوابة النماذج | `test_source_worker.py::test_no_import_path_leads_to_the_model_gateway`، ومنه الاستيراد داخل الدوال |
| رفض الإقلاع باسم الناقص | `test_it_refuses_to_start_and_names_what_is_missing` (6 حالات)، و `test_an_empty_or_absent_source_folder_is_a_refusal` |
| طابور `sources` وحده | `test_source_scan_pg.py::test_the_source_worker_process_runs_the_scan_queue_only` |
| العزل والحدود والتركيب على إعداد Compose المحسوب | `test_compose.py`: `test_the_source_worker_is_confined`، و `..._reads_the_folder_and_writes_the_store_only`، و `..._shares_no_network_with_a_model`، و `test_who_else_gets_the_roots_file_the_files_or_the_folder` |
| بلا متغير: لا بدء، والباقي كما كان | `test_without_a_source_folder_the_stack_is_as_before_and_the_worker_cannot_start` |
| الربط: من يقرر ومن يرى وما تفرضه القاعدة | `tests/integration/test_project_sources_pg.py` |

## التشغيل الفعلي على Compose (2026-12-26)
Docker Desktop 29.9.3 و Compose 5.7.0، بمشروع Compose باسم `mansati-t410c` وصورتين باسمه، و 243 ملفاً مصطنعاً بأسماء عربية في مجلد مؤقت اسمه عربي. الهجرة كانت مرقمة 0078 محلياً. `DC` اختصار `docker compose -p mansati-t410c -f compose.yaml -f <أسماء الصور> --env-file <env>`، و `API` نداء HTTP من داخل حاوية `api` بجلسة مدير دخل بكلمة مرور و MFA. الأسطر الطويلة مختصرة بـ `...`.

```
# 1) بلا SOURCE_DIR: البقية تعمل، والعامل وحده لا يبدأ
$ DC up -d postgres opa api            -> api healthy, opa healthy, postgres healthy
$ DC --profile sources up -d source-worker
Error response from daemon: mkdir ...\docker\source-roots.absent.toml: The system cannot find the path specified.

# 2) مسار مكتوب خطأ (Docker Desktop أنشأه فارغاً)
$ DC logs --tail 1 source-worker
عامل المصادر لم يبدأ. SOURCE_DIR: مجلد المصدر فارغ أو غير موجود أو لا يُقرأ

# 3) المسار الصحيح
$ DC --profile sources up -d --wait api source-worker   -> api healthy, source-worker healthy
$ docker inspect ...
user=10001 ro=true capdrop=[ALL] sec=[no-new-privileges:true] mem=1073741824 swap=1073741824 cpus=1000000000 pids=64
tmpfs=map[/tmp:size=64m,mode=1777,noexec,nosuid,nodev] nets=mansati-t410c_extraction
$ DC exec source-worker python -    # محاولات من داخل الحاوية
CapEff 0000000000000000, NoNewPrivs 1
write source folder refused | write roots file refused | write root fs refused | write files store ALLOWED
connect postgres:5432 ALLOWED | opa:8181 ALLOWED | api:8000 refused | 1.1.1.1:443 refused
$ DC exec api python -c ...            -> api sees roots True folder False

# 4) الإنشاء والجرد، والقتل في منتصفه
$ API POST /sources {"root":"documents","folder":"", ...}        -> 201
$ API POST /sources {"folder":"../..", ...}                      -> 422 folder_not_allowed
$ API POST /sources/{id}/scan                                    -> 10:26:23
$ DC kill -s KILL source-worker                                  -> 10:26:28, exit 137
sources: running, found 50 | source_items: 50 صفاً و 50 مساراً | jobs: 1 succeeded, 1 running

# 5) الاستئناف: ينتظر إيجار الدفعة المقطوعة (jobs.lease_seconds = 300)
$ DC --profile sources up -d source-worker
sources: done, found 243, 00:05:10 | source_items: 243 صفاً و 243 مساراً و 240 ملفاً
jobs: 4 succeeded من محاولة، و 1 succeeded من محاولتين
$ API GET /sources/{id}/items?limit=2
200 {"scan": {"number": 1, "status": "done", "found": 243, ...}, "missing": 0,
 "counts": {"imported": {"stored": 240}, "rejected": {"archive_not_opened": 1, "empty": 1, "unsupported_type": 1}},
 "items": [{"path": "تقارير الأداء/ملف تجريبي 000.csv", "state": "imported", ...}]}

# 6) جرد ثانٍ بلا تغيير
قبل: 243|380b1d5b6a018769d0bda154278063c1  files|240      (عدد الصفوف وبصمة معرّفاتها وحالاتها)
بعد: 243|380b1d5b6a018769d0bda154278063c1  files|240      المدة 00:00:05.4
audit: source.created 1، source.scan_started 2، source.scan_completed 2
ملفات المجلد بعد الجردين: 243 | ملفات المخزن التي يظهر فيها النص مقروءاً: 0 من 240

# 7) الإزالة
$ DC --profile sources --profile bootstrap down -v ; docker rmi <الصورتان>
حُذفت حاويات المشروع mansati-t410c ومجلداه وشبكتاه وصورتاه. حاويات erp-* الأربع بقيت تعمل.
```

## الاختبارات
- [x] ملفات الاختبار المتأثرة نجحت واحداً واحداً على PostgreSQL و OPA حقيقيين: الجرد، والمصادر، والاحتفاظ، والربط، والعمل، وخروج الجهة، والنسخ الاحتياطي، والعزل، و Compose، والعاملان، والمسارات، والمهام، والهجرات.
- [x] صلاحية كل نقطة جديدة، وسجل تدقيق للربط والفك، والرخصة المنتهية تقرأ ولا تكتب.
- [x] `ruff` و `mypy` و `build.py --check` و `check_claims` و `lockfile verify` وحزمة السياسات (لم تتغير).
- [ ] المجموعة الكاملة والتغطية: لم تُشغَّلا بطلب المعماري، وتُشغَّلان عند الدمج.
- [ ] الهجرة مودعة برقم 0079 واختُبرت برقم 0078. على هذا الفرع وحده تفشل اختبارات القاعدة حتى تُضم 0078 (T-421).

## التزام القواعد الصلبة (CLAUDE.md §3)
لا مكتبة جديدة، ولا اتصال صادر، ولا نموذج، ولا مسار محمي معدّل.

## ما يبقى لمهام تالية
- عزل المحلل عن المفتاح والقاعدة قبل أول محلل متن: القائمة بمهامها في `app/integration/sources/README.md` (T-412 و T-417).
- نبض الحياة يُكتب بين المهام لا داخلها: دفعة تتجاوز نصف دقيقة قد تُظهر العامل `unhealthy` مؤقتاً. لا يعيد Compose تشغيله لذلك.
- قطع العامل ينتظر حتى 5 دقائق قبل الاستئناف، لأن إيجار المهام مشترك مع كل الطوابير.
- **خارج هذه المهمة:** الخطوة 3 في رأس `compose.yaml` (`licensing info`) تفشل بالقيمة الوهمية `LICENSE_DEV_PUBLIC_KEY` في `.env.example` («ليس مفتاح Ed25519 عاماً صالحاً»)، وتنجح وهي فارغة. من يتبع الخطوات حرفياً يتوقف عندها.
- شاشة المصادر والربط (T-416).

## افتراضات وأسئلة
في Q-362.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
